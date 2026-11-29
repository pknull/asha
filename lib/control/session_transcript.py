"""Bounded, read-only conversation excerpts from main native records.

A human prompt beginning with a harness tag name (<ide_..., <bash-input>) counts as a system input.
"""
from __future__ import annotations
import json
import os
import re
import stat
import sys
from pathlib import Path
from time import monotonic

from .session_usage import _locate
from .store import StoreError
from .text import redacted_excerpt

CONTRACT = 'asha.session-read.v1'
_BLOCK_SIZE = 1 << 20
_LINE_LIMIT = 2 << 20
_SCAN_LIMIT = 64 << 20
_READ_SECONDS = 2.0
_SAFE_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}', re.ASCII)
_TOOL_NAME = re.compile(r'[A-Za-z][A-Za-z0-9_.:-]{0,63}', re.ASCII)
_TIMESTAMP = re.compile(r'[0-9T:.Z+-]{10,40}', re.ASCII)
_HARNESS_BLOCK = re.compile(
    r'<(?:task-notification|local-command-stdout|local-command-stderr|system-reminder|'
    r'bash-input|bash-stdout|bash-stderr|user-prompt-submit-hook|new-diagnostics|ide_[^\s>]*)(?:>|\s)')
_CODEX_TOOLS = {'CommandExecution', 'FileChange', 'McpToolCall', 'DynamicToolCall',
                'WebSearch', 'ImageView', 'CollabAgentToolCall'}


class _Scan:
    def __init__(self):
        self.deadline = monotonic() + _READ_SECONDS
        self.bytes = self.skipped_lines = 0
        self.complete = True

    def expired(self):
        if monotonic() >= self.deadline:
            self.complete = False
        return not self.complete


def _backwards(handle, scan):
    """Yield complete lines newest first, retaining at most one bounded fragment."""
    position = handle.seek(0, os.SEEK_END)
    pending, oversized, at_end = b'', False, True
    while position:
        if scan.expired():
            return
        if scan.bytes >= _SCAN_LIMIT:
            scan.complete = False
            return
        size = min(position, _BLOCK_SIZE, _SCAN_LIMIT - scan.bytes)
        position -= size
        handle.seek(position)
        block = handle.read(size)
        scan.bytes += len(block)
        if len(block) != size:
            scan.complete = False  # A concurrent truncation leaves an incomplete snapshot.
            return
        parts = block.split(b'\n')
        for part in reversed(parts[1:]):
            if scan.expired():
                return
            if not oversized:
                if len(part) + len(pending) > _LINE_LIMIT:
                    scan.skipped_lines += 1
                elif part or pending or not at_end:
                    yield part + pending
            pending, oversized, at_end = b'', False, False
        if not oversized:
            if len(parts[0]) + len(pending) > _LINE_LIMIT:
                scan.skipped_lines += 1
                pending, oversized = b'', True
            else:
                pending = parts[0] + pending
    if not oversized and (pending or not at_end) and not scan.expired():
        yield pending


def _items(entry, harness):
    """Only conversation fields cross this boundary; tool payloads never do."""
    if harness == 'claude':
        if entry.get('isSidechain') is True:
            return []
        message = entry.get('message')
        if not isinstance(message, dict):
            return []
        content, kind = message.get('content'), entry.get('type')
        if kind == 'user':
            if entry.get('isMeta') is True or entry.get('isCompactSummary') is True:
                return []
            if isinstance(content, str):
                texts = [content]
            elif isinstance(content, list):
                blocks = [b for b in content if isinstance(b, dict)]
                if any(b.get('type') == 'tool_result' for b in blocks):
                    return []
                texts = [b['text'] for b in blocks if b.get('type') == 'text' and isinstance(b.get('text'), str)]
            else:
                texts = []
            if texts:
                if entry.get('promptSource') == 'system':
                    return [('system_input', None)]
                texts = [text for text in texts if text.strip() and not _HARNESS_BLOCK.match(text.lstrip())
                         and not text.lstrip().startswith('[Request interrupted by user')]
                return [('prompt', '\n'.join(texts))] if texts else [('system_input', None)]
        elif kind == 'assistant' and isinstance(content, list):
            items = []
            for block in content:
                if not isinstance(block, dict):
                    continue
                if block.get('type') == 'text' and isinstance(block.get('text'), str):
                    items.append(('reply', block['text']))
                elif block.get('type') == 'tool_use':
                    items.append(('tool', block.get('name')))
            return items
        return []
    payload = entry.get('payload')
    if entry.get('type') != 'event_msg' or not isinstance(payload, dict) or payload.get('type') != 'item_completed':
        return []
    item = payload.get('item')
    if not isinstance(item, dict):
        return []
    kind = item.get('type')
    if kind in ('UserMessage', 'AgentMessage'):
        content = item.get('content')
        if isinstance(content, list):
            texts = [b['text'] for b in content if isinstance(b, dict) and
                     b.get('type') in ('text', 'Text', 'input_text', 'output_text') and isinstance(b.get('text'), str)]
            if texts:
                if kind == 'UserMessage' and not '\n'.join(texts).strip():
                    return [('system_input', None)]
                return [('prompt' if kind == 'UserMessage' else 'reply', '\n'.join(texts))]
    elif isinstance(kind, str) and kind in _CODEX_TOOLS:
        return [('tool', kind)]
    return []


def _text(value, redact, scan):
    text, truncated = redacted_excerpt(value, redact, head=1600, tail=2400,
                                      keep_newlines=True, deadline=scan.deadline)
    if scan.expired():
        raise _Deadline
    return (text, truncated) if text is not None else ('[omitted]', True)


class _Deadline(Exception):
    """Stop assembly without discarding exchanges already completed."""


def read(harness, native_ids, *, env, turns=3):
    """Read up to ``turns`` exchanges across native IDs supplied newest first."""
    if type(turns) is not int or not 1 <= turns <= 20:
        raise ValueError('turns must be between 1 and 20')
    result = dict(contract=CONTRACT, status='unknown', reason=None, harness=harness, native_ids=[],
                  exchanges=[], truncated=False, complete=True, skipped_lines=0)
    if harness not in ('claude', 'codex'):
        result['reason'] = f'reading the native record is not implemented for {harness}'
        return result
    if not native_ids:
        result['reason'] = 'no native conversation id'
        return result
    try:
        # Direct library callers need the same tools path as the hub's imports.
        tools_path = str(Path(__file__).resolve().parents[2] / 'plugins' / 'session' / 'tools')
        if tools_path not in sys.path:
            sys.path.insert(0, tools_path)
        from recovery_state import _redact
    except ImportError as exc:
        raise StoreError('session read requires secret redaction; recovery_state could not be imported') from exc
    scan = _Scan()
    def redact(value):
        if scan.expired():
            raise _Deadline
        value = _redact(value)
        if scan.expired():
            raise _Deadline
        return value
    exchanges, seen, unreadable = [], set(), False
    for native_id in native_ids:
        if scan.expired() or len(exchanges) >= turns:
            break
        if not isinstance(native_id, str) or not _SAFE_ID.fullmatch(native_id) or native_id in seen:
            continue
        seen.add(native_id)
        try:
            mains, _ = _locate(harness, native_id, env)
        except (OSError, ValueError):
            unreadable = True
            continue
        for path in reversed(mains):
            if len(exchanges) >= turns or scan.expired():
                break
            replies, omitted, tools, system_inputs = [], 0, [], 0
            try:
                descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                try:
                    if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                        unreadable = True
                        continue
                    handle = os.fdopen(descriptor, 'rb')
                    descriptor = None  # The file object now owns it.
                finally:
                    if descriptor is not None:
                        os.close(descriptor)
                with handle:
                    if native_id not in result['native_ids']:
                        result['native_ids'].append(native_id)
                    for line in _backwards(handle, scan):
                        try:
                            entry = json.loads(line)
                        except (ValueError, RecursionError):
                            scan.skipped_lines += 1
                            continue
                        if not isinstance(entry, dict):
                            continue
                        stamp = entry.get('timestamp')
                        at = stamp if isinstance(stamp, str) and _TIMESTAMP.fullmatch(stamp) else None
                        for kind, value in reversed(_items(entry, harness)):
                            if scan.expired():
                                raise _Deadline
                            if kind == 'prompt':
                                prompt, clipped = _text(value, redact, scan)
                                exchanges.append(dict(prompt=prompt, prompt_at=at, prompt_truncated=clipped,
                                                      replies=list(reversed(replies)), replies_omitted=omitted,
                                                      tools=tools, system_inputs=system_inputs))
                                replies, omitted, tools, system_inputs = [], 0, [], 0
                            elif kind == 'system_input':
                                system_inputs += 1
                            elif kind == 'reply':
                                if len(replies) == 8:
                                    omitted += 1
                                else:
                                    text, clipped = _text(value, redact, scan)
                                    replies.append(dict(text=text, at=at, truncated=clipped))
                            elif isinstance(value, str) and _TOOL_NAME.fullmatch(value):
                                if redact(value) != value:
                                    continue
                                # Scanning backwards moves each name to its earliest occurrence.
                                if value in tools:
                                    tools.remove(value)
                                tools.insert(0, value)
                                del tools[32:]
                        if len(exchanges) >= turns:
                            break
            except _Deadline:
                break
            except (OSError, ValueError):
                unreadable = True
    exchanges.reverse()
    total = sum(len(e['prompt']) + sum(len(r['text']) for r in e['replies']) for e in exchanges)
    while total > 200000:
        removed = exchanges.pop(0)
        total -= len(removed['prompt']) + sum(len(r['text']) for r in removed['replies'])
        result['truncated'] = True
    result.update(exchanges=exchanges, complete=scan.complete and not unreadable, skipped_lines=scan.skipped_lines)
    result['truncated'] |= any(e['prompt_truncated'] or e['replies_omitted'] or
                               any(r['truncated'] for r in e['replies']) for e in exchanges)
    if exchanges:
        result.update(status='known', reason=None)
    elif monotonic() >= scan.deadline:
        result['reason'] = 'read deadline passed before a prompt was found'
    elif not result['native_ids']:
        result['reason'] = 'native record unreadable' if unreadable else 'native record not found'
    else:
        result['reason'] = 'no conversation items in a recognised shape (' + ('Codex' if harness == 'codex' else 'Claude') + ' record)'
    return result


__all__ = ['read']
