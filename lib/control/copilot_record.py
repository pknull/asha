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
  optional ``errorCode``; a refused model is a ``query`` error.
* ``session.shutdown``: ``shutdownType`` routine or error, and the final
  ``totalNanoAiu`` (under ``accountingSnapshot`` once any call was made).

How an ended run went is one rule, from typed fields only (``outcome``):

1. An error is never forgiven: any error event, an error shutdown, or any
   event in the error or shutdown family that cannot be decoded, fails the run
   whatever follows it (a later model call, a replayed event, a routine
   shutdown) and whatever the worker reported.
2. Otherwise the worker's own report decides: finished reads finished, even
   when the credit cap was nearly or fully used, and a question reads as one.
3. With no report the run failed: ``native-budget`` when the unrounded credits
   used reach 90% of the cap (Copilot then runs its last call without tools),
   otherwise as the record says (``transport``).

The 90% announcement is display text, so the cap is read as reached from the
typed credit totals; display text never chooses a recovery category.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

NANO_PER_CREDIT = 10 ** 9
CAP_ENGAGED_PERCENT = 90    # the share of the cap at which Copilot's last call runs without tools
SIZE_LIMIT = 256 << 20      # bytes per record
READ_SECONDS = 10.0
_SAFE_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}', re.ASCII)
_FAMILY = (b'"session.error"', b'"session.shutdown"')
_FAMILY_TYPES = {'session.error', 'session.shutdown'}
_NEEDLES = (b'"session.start"', b'"session.usage_record"', b'"assistant.message"', *_FAMILY)
# Copilot errorType -> Asha recovery category (provider_recovery.GUIDANCE).
# HTTP 429 limits are quota and HTTP 402 allowance failures billing, as for Claude.
ERROR_CATEGORIES = {'rate_limit': 'quota', 'quota': 'billing', 'authentication': 'authentication',
                    'authorization': 'authentication', 'session_limits': 'native-budget'}
# An unattended Copilot worker is never resumed, so its failures send the operator to a new job
# (provider_recovery.GUIDANCE says resume, which is refused for these workers).
GUIDANCE = {
    'quota': 'Confirm provider quota is available, inspect retained work, then launch a new job carrying the retained context',
    'authentication': 'Restore provider authentication, inspect retained work, then launch a new job carrying the retained context',
    'billing': 'Resolve provider billing, inspect retained work, then launch a new job carrying the retained context',
    'native-budget': 'Review the credit cap and retained work, then launch a new job (with a larger cap if needed) carrying the retained context',
    'provider': 'Confirm provider availability, inspect retained work, then launch a new job carrying the retained context',
    'transport': 'Inspect retained work and the native record, then launch a new job carrying the retained context',
}
_REPORTS = {'finished', 'needs-input'}


class Unreadable(Exception):
    """The record exists but cannot be used."""


def home(env):
    """The Copilot home an environment names: ``COPILOT_HOME``, else ``~/.copilot``."""
    return env.get('COPILOT_HOME') or str(Path(env.get('HOME') or os.path.expanduser('~')) / '.copilot')


def locate(native_id, env):
    """The record path for ``native_id``, or ``None`` when the ID is unsafe as a path part."""
    if not isinstance(native_id, str) or _SAFE_ID.fullmatch(native_id) is None:
        return None
    return Path(home(env)) / 'session-state' / native_id / 'events.jsonl'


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
               'calls': 0, 'error': None, 'errors': 0, 'undecodable': False, 'shutdown': None, 'last_said': None}
    with open(path, 'rb') as handle:
        for number, line in enumerate(handle):
            if number % 4096 == 0 and time.monotonic() > deadline:
                raise Unreadable('native record read timed out')
            if not any(needle in line for needle in _NEEDLES):
                continue
            family = _FAMILY[0] in line or _FAMILY[1] in line
            try:
                event = json.loads(line)
            except (ValueError, RecursionError):
                # A torn or corrupt line: harmless unless it was an error or shutdown event.
                summary['undecodable'] = summary['undecodable'] or family
                continue
            data = event.get('data') if isinstance(event, dict) else None
            kind = event.get('type') if isinstance(event, dict) else None
            if not isinstance(data, dict):
                summary['undecodable'] = summary['undecodable'] or (family and kind in _FAMILY_TYPES)
                continue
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
                summary['model'] = _label(usage.get('model')) or summary['model']
                summary['effort'] = _label(usage.get('reasoningEffort')) or summary['effort']
                billed = usage.get('copilotUsage')
                summary['nano'] += (_nano(billed.get('totalNanoAiu')) or 0) if isinstance(billed, dict) else 0
            elif kind == 'assistant.message':
                content = data.get('content')
                if isinstance(content, str) and content.strip():
                    summary['last_said'] = content
            elif kind == 'session.error':
                summary['errors'] += 1
                error_type = _label(data.get('errorType'))
                if error_type is None:
                    summary['undecodable'] = True
                elif summary['error'] is None:      # the first error that decodes names the category
                    message = data.get('message')
                    summary['error'] = {'type': error_type, 'code': _label(data.get('errorCode')),
                                        'message': message[:1000] if isinstance(message, str) else ''}
            elif kind == 'session.shutdown':
                shutdown_type = _label(data.get('shutdownType'))
                summary['shutdown'] = shutdown_type if shutdown_type in {'routine', 'error'} else 'unknown'
                summary['undecodable'] = summary['undecodable'] or summary['shutdown'] == 'unknown'
                snapshot = data.get('accountingSnapshot')
                final = _nano(snapshot.get('totalNanoAiu')) if isinstance(snapshot, dict) else _nano(data.get('totalNanoAiu'))
                summary['final_nano'] = final
    return summary


def _spent(summary):
    return summary['final_nano'] if summary['final_nano'] is not None else summary['nano']


def credits_used(summary):
    """AI credits the run spent, to two places, for display: the shutdown's total, else the calls so far."""
    return round(_spent(summary) / NANO_PER_CREDIT, 2)


def cap_engaged(summary):
    """Whether the unrounded credits used reach 90% of the cap (exact units; rounding is for display only)."""
    cap = summary['cap']
    return bool(cap) and _spent(summary) * 100 >= CAP_ENGAGED_PERCENT * cap * NANO_PER_CREDIT


def _number(value):
    return f'{value:.2f}'.rstrip('0').rstrip('.')


def outcome(summary, reported, *, operator_ended=False, unreadable=None):
    """How an ended run went: ``{kind, category, reason}``, or ``None`` when the worker's report stands.

    ``summary`` is ``summarize``'s, or ``None`` when no record was found (or,
    with ``unreadable`` naming why, one could not be read). ``reported`` is the
    worker's report state. ``operator_ended`` is a closed or stopped row: the
    operator's stop accounts for a run that ended without a report. ``kind`` is
    ``error``, ``crash`` (an error shutdown), ``cap``, ``unreported`` (a
    shutdown and no report), ``incomplete`` (no shutdown), ``missing`` or
    ``unreadable``; the rule is in the module docstring.
    """
    if summary is not None:
        error = summary['error']
        if error is not None:
            code = f", {error['code']}" if error['code'] else ''
            return {'kind': 'error', 'category': ERROR_CATEGORIES.get(error['type'], 'provider'),
                    'reason': f"Copilot {error['type']} error{code}: {error['message'] or 'no message'}"}
        if summary['shutdown'] == 'error':
            return {'kind': 'crash', 'category': 'provider', 'reason': 'Copilot shut down with an error'}
        if summary['errors'] or summary['undecodable']:
            return {'kind': 'error', 'category': 'transport',
                    'reason': 'Copilot error or shutdown events could not be read'}
    if reported in _REPORTS or operator_ended:
        return None
    if summary is None:
        if unreadable is not None:
            return {'kind': 'unreadable', 'category': 'transport',
                    'reason': 'Copilot session record unreadable: ' + unreadable[:200]}
        return {'kind': 'missing', 'category': 'transport',
                'reason': 'Copilot left no session record: the launch may have failed before Copilot started; '
                          'attach to read the pane'}
    if cap_engaged(summary):
        return {'kind': 'cap', 'category': 'native-budget',
                'reason': f"Copilot reached its credit cap: {_number(credits_used(summary))} of {summary['cap']} "
                          'credits used, so its last call ran without tools'}
    if summary['shutdown'] is None:
        return {'kind': 'incomplete', 'category': 'transport',
                'reason': 'Copilot did not shut down: it was killed or crashed mid-run; inspect the work'}
    return {'kind': 'unreported', 'category': 'transport',
            'reason': 'Copilot ended without a report: inspect the work'}


__all__ = ['CAP_ENGAGED_PERCENT', 'ERROR_CATEGORIES', 'GUIDANCE', 'NANO_PER_CREDIT', 'Unreadable', 'cap_engaged',
           'credits_used', 'home', 'locate', 'outcome', 'summarize']
