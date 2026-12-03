"""Read-only next steps from observed process state and publication evidence."""
import time
from datetime import datetime, timezone

from .session_helpers import running_total


def when(stamp):
    """``HH:MM UTC``, dated ``MM-DD`` when not from today (#141)."""
    moment = datetime.fromtimestamp(stamp, timezone.utc)
    return moment.strftime('%H:%M UTC' if moment.date() == datetime.now(timezone.utc).date() else '%m-%d %H:%M UTC')


def memory_label(row):
    stamp = row.get('memory_saved_at')
    return '' if stamp is None else 'Memory saved ' + when(stamp)


def saved_label(row):
    """``saved HH:MM UTC`` from the hub's save evidence (#105); empty without one."""
    stamp = row.get('memory_saved_at')
    return '' if stamp is None else 'saved ' + datetime.fromtimestamp(stamp, timezone.utc).strftime('%H:%M UTC')


def finished_label(row):
    """``Finished, saved HH:MM UTC`` or ``Finished, unsaved`` (D3): finished is never gated on a save."""
    saved = saved_label(row)
    return 'Finished, ' + (saved if saved else 'unsaved')


def present(row):
    """The Keeper's words for a shown row. Hub rows arrive with both axes already combined:
    ``activity`` as shown and ``reported_activity`` when a finished report stands behind it."""
    activity = row.get('activity', 'unknown')
    process = row.get('process_state', 'unknown')
    record = row.get('closure') or {}
    if record.get('generation') != row.get('generation'):
        record = {}
    finished = activity == 'finished' or row.get('reported_activity') == 'finished'
    ended = process == 'ended' or (process != 'live' and activity in {'exited', 'stopped', 'closed'})
    # A legacy Room has no state past ended, so one ended with its pane gone is history (#127).
    final = row.get('lifecycle') == 'closed' or (row.get('transport') == 'room' and row.get('lifecycle') == 'ended'
                                                  and ended)
    group = 'history' if final else 'ended' if ended else 'current'
    # Follow-up to #3: an open session whose process ended stays in the current
    # group while a helper it started still runs; unknown counts none.
    kept = group == 'ended' and running_total(row.get('helpers')) > 0
    # An open Room is an ongoing conversation: a save or finished report never ends it (#105).
    room_open = row.get('profile') == 'room' and group == 'current' and row.get('lifecycle') == 'open'
    changes = {}
    if room_open and saved_label(row):
        changes['saved_label'] = saved_label(row)
    if group == 'history':
        hint = 'Closed: view history'
    elif ended and activity in {'failed', 'budget-exhausted'}:
        # An unattended Copilot run that ended on a typed failure (copilot_record).
        hint = 'Failed: check work' if activity == 'failed' else 'Budget exhausted: inspect'
    elif ended and activity == 'needs-input':
        # An unattended Copilot run that reported its question and stopped.
        hint = 'Ended asking: launch a new job to answer'
    elif ended:
        hint = 'Done: close record' if finished else 'Ended unreported: check work'
    elif activity in {'needs-input', 'waiting-input'}:
        hint = 'Answer in Control' if row.get('transport') == 'structured' else 'Answer in terminal (attach)'
    elif activity == 'closing':
        saved = row.get('memory_saved_at')
        hint = ('Closing: saved' if record.get('deadline') is not None and saved is not None
                and saved >= record.get('requested_at', float('inf')) else
                'Closing, likely unsaved: attach' if record.get('likely_unsaved') else 'Closing: waiting for a save')
    elif room_open and activity in {'finished', 'idle'}:
        # #105: a Room's save (or a finished report sent anyway) is a checkpoint.
        saved = saved_label(row)
        hint = saved[0].upper() + saved[1:] + ': waiting for you' if saved else 'Waiting for you'
        if activity == 'finished':
            changes.update(activity='idle', reported_activity='finished')
    elif activity == 'working' and row.get('background_tasks'):
        hint = 'Working: background tasks'
    elif activity == 'working' and finished:
        hint = 'Working: reported finished'
    elif activity == 'finished':
        hint = finished_label(row) if process == 'live' or row.get('transport') == 'structured' \
            else 'Done reported: inspect session'
    elif activity == 'unknown' and row.get('observed') == 'launched':
        hint = 'Hooks not reporting: attach'
    elif activity == 'idle':
        hint = 'Waiting for you' if row.get('profile') == 'room' else 'Stopped mid-task?'
    else:
        hint = {'working': 'Working', 'running': 'Working', 'queued': 'Queued',
                'starting': 'Starting', 'failed': 'Failed: check work',
                'uncertain': 'Uncertain: inspect',
                'budget-exhausted': 'Budget exhausted: inspect'}.get(activity, 'Inspect session')
    if row.get('denied'):
        # #4: a denied call fails nothing; it is noted after whatever the row says.
        count = row['denied']['count']
        hint += f", {count} call{'' if count == 1 else 's'} denied"
    shown = dict(row, next_step=hint, group='current' if kept else group, **changes)
    if kept:
        shown['kept_by_helpers'] = True
    else:
        shown.pop('kept_by_helpers', None)
    return shown


def process_ended(row):
    """Whether a presented, open row's session has ended: the ended group, or kept in
    the current group only while a helper it started runs (follow-up to #3)."""
    return row.get('group') == 'ended' or row.get('kept_by_helpers') is True


def _clock(stamp, pattern='%H:%M UTC'):
    return datetime.fromtimestamp(stamp, timezone.utc).strftime(pattern)


def row_facts(row):
    """Short facts for the line under a dashboard row (#102): close, background, staleness.

    Only fields the hub already presented are read; nothing here derives eligibility.
    """
    facts = []
    record = row.get('closure') or {}
    if (record.get('generation') == row.get('generation') and not record.get('stale')
            and row.get('lifecycle') == 'closing' and record.get('deadline') is not None):
        facts += ['close requested ' + _clock(record['requested_at']), 'closes by ' + _clock(record['deadline'])]
    if row.get('background_tasks'):
        facts.append(f"{row['background_tasks']} background tasks")
    if row.get('stale_since') is not None:
        facts.append('stale since ' + _clock(row['stale_since'], '%H:%M:%S UTC'))
    warning = row.get('provider_warning') or {}
    reset = warning.get('reset_at')
    if warning and (reset is None or reset > time.time()):
        # Stage F1: the provider's own "approaching the limit"; never a failure.
        facts.append(f"{str(warning.get('provider', '')).capitalize()} usage warning ({warning.get('window') or 'limit'})"
                     + (', resets ' + when(reset) if reset is not None else ''))
    helpers = row.get('helpers')
    if isinstance(helpers, dict) and isinstance(helpers.get('label'), str) and helpers['label']:
        # #3: the helpers running now; a session with none adds nothing.
        facts.append(helpers['label'])
    return facts


HELPER_LINES = 8


def _helper_kind(entry, view):
    """One kind in the Started breakdown; past its cap the count is a floor and says so."""
    count = entry.get('count')
    seam = view.get('subagents' if entry.get('kind') == 'subagent' else 'runs')
    more = isinstance(seam, dict) and seam.get('started_more') is True
    plural = '' if count == 1 and not more else 's'
    count = f"{count} or more" if more else count
    if entry.get('kind') == 'subagent':
        return f"{count} {entry.get('type')} subagent{plural}"
    return f"{count} {entry.get('harness')} run{plural}"


def helper_lines(row):
    """The session view's helper block (#3): running now, started, and what cannot be known.

    Nothing at all when nothing ran and every seam reports; malformed input reads as nothing.
    """
    view = row.get('helpers')
    if not isinstance(view, dict):
        return []
    lines = []
    label, running = view.get('label'), view.get('running')
    if isinstance(label, str) and label:
        lines.append('Helpers: ' + label)
    for entry in (running if isinstance(running, list) else [])[:HELPER_LINES]:
        if not isinstance(entry, dict):
            continue
        stamp = entry.get('started_at')
        try:  # a stored time no clock can show (corrupt, or far out of range) is left out
            since = ' since ' + _clock(stamp) if type(stamp) in (int, float) and 0 < stamp < 1e12 else ''
        except (ValueError, OverflowError, OSError):
            since = ''
        if entry.get('kind') == 'subagent':
            lines.append(f"  {entry.get('type')} subagent{since}")
        elif entry.get('kind') == 'run':
            lines.append(f"  {entry.get('harness')} run, pid {entry.get('pid')}" + (',' + since if since else ''))
    subagents = view.get('subagents')
    more = isinstance(subagents, dict) and subagents.get('running_more') is True
    if isinstance(running, list) and len(running) > HELPER_LINES:
        lines.append(f"  and {len(running) - HELPER_LINES}{' or' if more else ''} more")
    elif more:
        lines.append('  and more')
    started, kinds = view.get('started'), view.get('by_kind')
    if type(started) is int and started > 0:
        kinds = [_helper_kind(k, view) for k in (kinds if isinstance(kinds, list) else []) if isinstance(k, dict)]
        lines.append(f"Started: {started}{' or more' if view.get('started_more') is True else ''}"
                     + (f" ({', '.join(kinds)})" if kinds else ''))
    for key, title in (('subagents', 'Subagents'), ('runs', 'Direct runs')):
        seam = view.get(key)
        if isinstance(seam, dict) and seam.get('running', 0) is None and isinstance(seam.get('detail'), str):
            lines.append(f"{title}: {seam['detail']}")
    record = row.get('helpers_at_close')
    if isinstance(record, dict) and isinstance(record.get('note'), str):
        lines.append(record['note'])
    return lines
