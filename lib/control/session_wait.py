"""Foreground attention waits over presented sessions; no durable waiter state.

Waits are level-triggered: a state that already holds matches immediately.
A wait started right after a send can therefore match the state from before the send.
CLI exit codes: 0 matched, 3 timeout, 4 unreachable, 2 error.
"""
import sqlite3
from time import monotonic, sleep as _sleep

from .hub_cli import terminal_inventory
from .session_hub import Hub, report_of
from .session_presentation import process_ended
from .session_refresh import ChangeFeed, FAST_SECONDS, SLOW_SECONDS
from .store import StoreError

STATES = ('needs-input', 'finished', 'failed', 'ended', 'idle')


def ended_or_closed(row):
    """A row whose session has ended or closed, including one kept current only by a running helper."""
    return row.get('group') == 'history' or process_ended(row)


def states_of(row):
    """The attention states that hold for a row already presented by Hub.show."""
    activity = row.get('activity')
    report = report_of(row) if row.get('report') or row.get('completion_report') else None
    states = set()
    if activity in {'needs-input', 'waiting-input'}:
        states.add('needs-input')
    if (activity == 'finished' or
            activity == 'idle' and row.get('reported_activity') == 'finished' or
            ended_or_closed(row) and
            (row.get('reported_activity') == 'finished' or (report or {}).get('state') == 'finished')) \
            and not row.get('failure'):
        # An unattended Copilot run's typed failure outranks its finished report.
        states.add('finished')
    if activity in {'failed', 'uncertain', 'budget-exhausted'} or row.get('lifecycle') == 'interrupted':
        states.add('failed')
    if ended_or_closed(row):
        states.add('ended')
    if activity == 'idle':
        states.add('idle')
    return states


class _PlainDeadline:
    """Keep plain adapter missing-pane semantics, sharing one probe budget."""
    def __init__(self, source, deadline, clock):
        self.source, self.deadline, self.clock = source, deadline, clock

    def __getattr__(self, name):
        method = getattr(self.source, name)
        if name not in {'has_session', 'pane_facts', 'pane_option', 'session_option',
                        'session_id', 'window_pane_facts'}:
            return method
        def bounded(*args, **kwargs):
            from .tmux import TmuxError
            remaining = self.deadline - self.clock()
            if remaining <= 0:
                raise TmuxError('wait observation deadline reached')
            return method(*args, **dict(kwargs, deadline_seconds=remaining))
        return bounded


def _read(hub, session_ids):
    rows = []
    for sid in session_ids:
        try:
            rows.append(hub.show(sid))
        except StoreError as exc:
            # A pruned row ends the watch; an unavailable database is still an
            # error, not evidence that a session ended.
            if str(exc) != 'session not found':
                raise
            rows.append(dict(session_id=sid, activity='exited', group='ended',
                             next_step='Session record no longer available', reason='Session record was pruned'))
    return rows


def wait(config, env, session_ids, *, until, timeout, clock=None, sleep=None, inventory=None):
    """Wait for any requested state, checking unwritten facts on the slow tick."""
    clock, sleep = clock or monotonic, sleep or _sleep
    inventory = inventory or terminal_inventory
    requested = set(until)
    until = [state for state in STATES if state in requested]
    session_ids = list(dict.fromkeys(session_ids))
    watched = set(session_ids)
    started = clock()
    deadline, slow_at = started + timeout, started + SLOW_SECONDS
    tmux, taken = None, started

    def evaluate(ids, *, fresh=False):
        nonlocal tmux, taken
        now = clock()
        if fresh or tmux is None or now - taken > 2 * SLOW_SECONDS:
            sample, errors = inventory(min(now + 2.0, deadline + 2.0))
            tmux, taken = (None if errors else sample), now
        else:
            sample = tmux
        hub = Hub(config, env=env, tmux=tmux) if tmux is not None else Hub(config, env=env)
        if tmux is None:
            # All probes in this evaluation share at most two seconds, also
            # capped by the final evaluation's two-second grace period.
            hub.tmux = _PlainDeadline(hub.tmux, min(clock() + 2.0, deadline + 2.0), clock)
        return {row['session_id']: row for row in _read(hub, [sid for sid in session_ids if sid in ids])}

    feed = ChangeFeed.for_config(config, clock=clock)
    try:
        # Prime before showing anything: a commit during the initial reads is
        # then visible to the next poll, rather than swallowed by its cursors.
        feed.poll()
        rows = evaluate(watched, fresh=True)
        pending, failures, final_done = set(), 0, False
        confirmed_unreachable = False
        while True:
            matched = []
            for row in rows.values():
                states = states_of(row)
                state = next((state for state in until if state in states), None)
                if state is not None:
                    matched.append(dict(
                        {key: row.get(key) for key in ('session_id', 'project_name', 'name', 'activity',
                                                      'next_step', 'reason', 'last_said')}, state=state))
            now = clock()
            unreachable = all(ended_or_closed(row) for row in rows.values())
            if unreachable and not matched and not confirmed_unreachable:
                try:
                    rows = evaluate(watched, fresh=True)
                    failures = 0
                    confirmed_unreachable = True
                    continue
                except (StoreError, ValueError, OSError, sqlite3.Error) as exc:
                    failures += 1
                    if failures >= 5:
                        raise StoreError(str(exc)) from exc
                    sleep(FAST_SECONDS)
                    continue
            if matched or unreachable or final_done:
                outcome = 'matched' if matched else 'unreachable' if unreachable else 'timeout'
                return dict(contract='asha.session-wait.v1', outcome=outcome,
                            until=until, matched=matched,
                            sessions=[{key: row.get(key) for key in ('session_id', 'activity', 'next_step')}
                                      for row in rows.values()], waited_seconds=float(now - started))
            if now < deadline:
                sleep(min(FAST_SECONDS, deadline - now))
            elif failures:
                sleep(FAST_SECONDS)
            now = clock()
            final, slow = now >= deadline, now >= slow_at
            ids = watched  # A failed poll retries all rows on the next tick.
            try:
                changes = None if final else feed.poll()
                ids = (watched if final or slow or (changes and changes.everything) else
                       pending | (watched.intersection(changes.ids) if changes else set()))
                if not ids:
                    continue
                updates = evaluate(ids, fresh=final or slow)
                rows.update(updates)
                pending.difference_update(ids)
                failures = 0
                confirmed_unreachable = False
                final_done = final
                if slow:
                    slow_at = now + SLOW_SECONDS
            except (StoreError, ValueError, OSError, sqlite3.Error) as exc:
                pending.update(ids)
                failures += 1
                if failures >= 5:
                    if isinstance(exc, StoreError):
                        raise
                    raise StoreError(str(exc)) from exc
    finally:
        feed.close()
