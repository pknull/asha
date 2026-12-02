"""Copilot's own session record: what an unattended worker spent, used and ended with.

Copilot CLI 1.0.118 writes ``$COPILOT_HOME`` (default ``~/.copilot``)
``/session-state/<session id>/events.jsonl``, one typed event per line
(shapes checked against live prompt-mode records, 2026-12-02):

* ``session.start``: ``selectedModel``, ``reasoningEffort`` and
  ``sessionLimits.maxAiCredits``, the cap the run was given.
* ``session.usage_record``: one per model call, ``usage.model`` (the model
  that answered), ``usage.reasoningEffort``, token counts where
  ``inputTokens`` includes the cache reads and writes, and
  ``usage.copilotUsage.totalNanoAiu`` (10^9 nano units are one AI credit).
* ``assistant.message``: ``content``, the worker's words.
* ``session.error``: ``errorType`` (authentication, authorization, policy,
  quota, rate_limit, context_limit, query, session_limits, ...) with an
  optional ``errorCode``; a refused model is a ``query`` error. An error
  followed by another model call is one the run carried on past, not its
  outcome.
* ``session.shutdown``: ``shutdownType`` routine or error, and the final
  ``totalNanoAiu`` (under ``accountingSnapshot`` once any call was made).

At 90% of the cap Copilot announces that its next model call is the last and
runs it without tools; that announcement is display text, so the hub reads the
cap as reached from the typed credit totals instead. Display text never
chooses a recovery category.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

NANO_PER_CREDIT = 10 ** 9
CAP_ENGAGED = 0.9           # the share of the cap at which Copilot's last call runs without tools
SIZE_LIMIT = 256 << 20      # bytes per record
READ_SECONDS = 10.0
_SAFE_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}', re.ASCII)
_NEEDLES = (b'"session.start"', b'"session.usage_record"', b'"assistant.message"',
            b'"session.error"', b'"session.shutdown"')
# Copilot errorType -> Asha recovery category (provider_recovery.GUIDANCE).
# HTTP 429 limits are quota and HTTP 402 allowance failures billing, as for Claude.
ERROR_CATEGORIES = {'rate_limit': 'quota', 'quota': 'billing', 'authentication': 'authentication',
                    'authorization': 'authentication', 'session_limits': 'native-budget'}


class Unreadable(Exception):
    """The record exists but cannot be used."""


def locate(native_id, env):
    """The record path for ``native_id``, or ``None`` when the ID is unsafe as a path part."""
    if not isinstance(native_id, str) or _SAFE_ID.fullmatch(native_id) is None:
        return None
    home = env.get('COPILOT_HOME') or str(Path(env.get('HOME') or os.path.expanduser('~')) / '.copilot')
    return Path(home) / 'session-state' / native_id / 'events.jsonl'


def _label(value):
    # isprintable first: it rejects a lone surrogate, which cannot be encoded.
    if isinstance(value, str) and value and value.isprintable() and len(value.encode('utf-8')) <= 256:
        return value
    return None


# No real record comes near these; a larger value is corrupt, and would overflow
# the float arithmetic below.
_MAX_COUNT = 10 ** 15


def _count(value):
    return value if type(value) is int and 0 <= value <= _MAX_COUNT else 0


def _nano(value):
    return value if type(value) in {int, float} and 0 <= value <= _MAX_COUNT else None


def summarize(path, *, deadline=None):
    """Everything the hub reads from one record; raises ``OSError`` or ``Unreadable``."""
    if os.stat(path).st_size > SIZE_LIMIT:
        raise Unreadable(f'native record exceeds {SIZE_LIMIT >> 20} MiB')
    deadline = time.monotonic() + READ_SECONDS if deadline is None else deadline
    summary = {'selected_model': None, 'model': None, 'effort': None, 'cap': None, 'nano': 0, 'final_nano': None,
               'tokens': {'input': 0, 'cache_read': 0, 'cache_write': 0, 'output': 0, 'reasoning': 0},
               'calls': 0, 'error': None, 'shutdown': None, 'last_said': None}
    with open(path, 'rb') as handle:
        for number, line in enumerate(handle):
            if number % 4096 == 0 and time.monotonic() > deadline:
                raise Unreadable('native record read timed out')
            if not any(needle in line for needle in _NEEDLES):
                continue
            try:
                event = json.loads(line)
            except (ValueError, RecursionError):
                continue    # a torn final line while Copilot is writing, or a corrupt one
            data = event.get('data') if isinstance(event, dict) else None
            if not isinstance(data, dict):
                continue
            kind = event.get('type')
            if kind == 'session.start':
                summary['selected_model'] = _label(data.get('selectedModel'))
                summary['effort'] = _label(data.get('reasoningEffort')) or summary['effort']
                limits = data.get('sessionLimits')
                cap = limits.get('maxAiCredits') if isinstance(limits, dict) else None
                summary['cap'] = cap if type(cap) is int and 0 < cap <= _MAX_COUNT else None
            elif kind == 'session.usage_record' and isinstance(data.get('usage'), dict):
                usage = data['usage']
                total = _count(usage.get('inputTokens'))
                read, written = _count(usage.get('cacheReadTokens')), _count(usage.get('cacheWriteTokens'))
                tokens = summary['tokens']
                tokens['input'] += max(total - read - written, 0)
                tokens['cache_read'] += read
                tokens['cache_write'] += written
                tokens['output'] += _count(usage.get('outputTokens'))
                tokens['reasoning'] += _count(usage.get('reasoningTokens'))
                summary['calls'] += 1
                summary['error'] = None     # the run carried on past any earlier error
                summary['model'] = _label(usage.get('model')) or summary['model']
                summary['effort'] = _label(usage.get('reasoningEffort')) or summary['effort']
                billed = usage.get('copilotUsage')
                summary['nano'] += (_nano(billed.get('totalNanoAiu')) or 0) if isinstance(billed, dict) else 0
            elif kind == 'assistant.message':
                content = data.get('content')
                if isinstance(content, str) and content.strip():
                    summary['last_said'] = content
            elif kind == 'session.error':
                message = data.get('message')
                summary['error'] = {'type': _label(data.get('errorType')) or 'unknown',
                                    'code': _label(data.get('errorCode')),
                                    'message': message[:1000] if isinstance(message, str) else ''}
            elif kind == 'session.shutdown':
                shutdown_type = _label(data.get('shutdownType'))
                summary['shutdown'] = shutdown_type if shutdown_type in {'routine', 'error'} else 'unknown'
                snapshot = data.get('accountingSnapshot')
                final = _nano(snapshot.get('totalNanoAiu')) if isinstance(snapshot, dict) else _nano(data.get('totalNanoAiu'))
                summary['final_nano'] = final
    return summary


def credits_used(summary):
    """AI credits the run spent, to two places: the shutdown's total, else the calls so far."""
    nano = summary['final_nano'] if summary['final_nano'] is not None else summary['nano']
    return round(nano / NANO_PER_CREDIT, 2)


def _number(value):
    return f'{value:.2f}'.rstrip('0').rstrip('.')


def outcome(summary):
    """How an ended run went, from typed fields only: ``{kind, category, reason}`` or ``None``.

    ``kind`` is ``error`` (a typed session error), ``cap`` (the credits reached
    90% of the cap, so the last call ran without tools), ``crash`` (an error
    shutdown with no typed error) or ``incomplete`` (no shutdown: killed or
    crashed). ``summary`` ``None`` means no record was found.
    """
    if summary is None:
        return {'kind': 'missing', 'category': 'transport',
                'reason': 'Copilot left no session record: the launch may have failed before Copilot started; '
                          'attach to read the pane'}
    error = summary['error']
    if error is not None:
        category = ERROR_CATEGORIES.get(error['type'], 'provider')
        detail = error['message'] or 'no message'
        code = f", {error['code']}" if error['code'] else ''
        return {'kind': 'error', 'category': category,
                'reason': f"Copilot {error['type']} error{code}: {detail}"}
    if summary['shutdown'] is None:
        return {'kind': 'incomplete', 'category': 'transport',
                'reason': 'Copilot did not shut down: it was killed or crashed mid-run; inspect the work'}
    if summary['shutdown'] != 'routine':
        return {'kind': 'crash', 'category': 'provider', 'reason': 'Copilot shut down with an error'}
    used, cap = credits_used(summary), summary['cap']
    if cap and used >= CAP_ENGAGED * cap:
        return {'kind': 'cap', 'category': 'native-budget',
                'reason': f'Copilot reached its credit cap: {_number(used)} of {cap} credits used, '
                          'so its last call ran without tools'}
    return None


__all__ = ['CAP_ENGAGED', 'ERROR_CATEGORIES', 'NANO_PER_CREDIT', 'Unreadable', 'credits_used', 'locate',
           'outcome', 'summarize']
