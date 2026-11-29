"""Bounded, read-only attention waits; real storage and a fake terminal."""
import contextlib
import copy
import importlib
import io
import json
import os
import select
import signal
import sqlite3
import subprocess
import sys
import unittest
from unittest import mock

from lib.control import cli, session_refresh
from lib.control.database import ControlDatabase
from lib.control.session_hub import Hub
from lib.control.session_store import SCHEMA
from tests.python.test_control_session_refresh import Clock, RefreshFixture


DEFAULT = ('needs-input', 'finished', 'failed', 'ended')


class StatesTests(unittest.TestCase):
    def test_1_presented_states(self):
        module = importlib.import_module('lib.control.session_wait')
        self.assertEqual(module.STATES, (*DEFAULT, 'idle'))
        cases = [
            ({'activity': 'needs-input'}, {'needs-input'}),
            ({'activity': 'waiting-input'}, {'needs-input'}),
            ({'activity': 'finished'}, {'finished'}),
            ({'activity': 'failed'}, {'failed'}),
            ({'activity': 'uncertain'}, {'failed'}),
            ({'activity': 'budget-exhausted'}, {'failed'}),
            ({'activity': 'working', 'lifecycle': 'interrupted'}, {'failed'}),
            ({'group': 'ended'}, {'ended'}),
            ({'group': 'history'}, {'ended'}),
            ({'activity': 'idle'}, {'idle'}),
            ({'activity': 'working'}, set()),
            ({'activity': 'working', 'reported_activity': 'finished'}, set()),
            ({'activity': 'working', 'report': {'state': 'finished'}}, set()),
            ({'activity': 'stopped', 'group': 'ended', 'report': {'state': 'finished'}}, {'finished', 'ended'}),
            ({'group': 'history', 'reported_activity': 'finished'}, {'finished', 'ended'}),
            ({'group': 'ended', 'generation': 2, 'assignment_epoch': 3,
              'completion_report': {'generation': 2, 'assignment_epoch': 3}}, {'finished', 'ended'}),
            ({'group': 'ended', 'generation': 2, 'assignment_epoch': 3,
              'completion_report': {'generation': 1, 'assignment_epoch': 3}}, {'ended'}),
            ({'activity': 'idle', 'reported_activity': 'finished', 'profile': 'room',
              'lifecycle': 'open'}, {'finished', 'idle'}),
        ]
        for row, expected in cases:
            with self.subTest(row=row):
                self.assertEqual(module.states_of(row), expected)


class WaitFixture(RefreshFixture):
    def setUp(self):
        super().setUp()
        self.clock = Clock(100.0)
        self.inventory = mock.Mock(side_effect=lambda deadline: (copy.deepcopy(self.tmux), []))
        self.enterContext(mock.patch('lib.control.session_wait.terminal_inventory', self.inventory, create=True))
        self.enterContext(mock.patch('lib.control.session_hub.TmuxAdapter', return_value=self.tmux))

    def working(self):
        sid = self.launch(name='Copper task', prompt='Count the copper tiles')['session_id']
        self.actor(sid).observe('prompt-submitted')
        self.assertEqual(self.hub.show(sid)['activity'], 'working')
        return sid

    def actor(self, sid):
        return Hub(self.config, env=dict(self.env, ASHA_HUB_SESSION_ID=sid,
                                        ASHA_HUB_GENERATION='1', ASHA_SESSION_PROFILE='worker'), tmux=self.tmux)

    def advance(self, seconds):
        self.clock.now += seconds

    def wait(self, ids, *, until=DEFAULT, timeout=2, sleep=None, inventory=None):
        module = importlib.import_module('lib.control.session_wait')
        return module.wait(self.config, self.env, ids, until=until, timeout=timeout,
                           clock=self.clock, sleep=sleep or self.advance, **({'inventory': inventory} if inventory else {}))

    def command(self, *args, env=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                rc = cli.main(['control', 'session', 'wait', *args], env=env or self.env)
            except SystemExit as exc:
                rc = exc.code
        return rc, out.getvalue(), err.getvalue()

    def tables(self):
        with self.hub.database() as db, db.transaction() as c:
            names = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            return {name: [tuple(row) for row in c.execute(f'SELECT * FROM {name} ORDER BY rowid')]
                    for name in ('hub_sessions', 'hub_messages', 'managed_sessions', 'session_events')
                    if name in names}


class WaitTests(WaitFixture):
    def test_2_already_needs_input_never_sleeps(self):
        sid = self.working()
        self.actor(sid).observe('permission-requested', body='May I count the tiles?')
        sleep = mock.Mock(side_effect=AssertionError('already matched: must not sleep'))
        result = self.wait([sid], sleep=sleep)
        self.assertEqual(result['outcome'], 'matched')
        self.assertEqual(result['matched'][0]['session_id'], sid)
        self.assertEqual(result['matched'][0]['state'], 'needs-input')
        self.assertIsNone(result['matched'][0]['last_said'])
        self.assertEqual(result['waited_seconds'], 0.0)
        sleep.assert_not_called()

    def test_3_transition_from_another_hub_carries_last_said(self):
        sid = self.working()
        actor = self.actor(sid)
        actor.observe('turn-stopped', said='The copper tiles are counted.')
        actor.observe('prompt-submitted')
        calls = []
        def sleep(seconds):
            calls.append(seconds)
            self.advance(seconds)
            if len(calls) == 1:
                actor.observe('permission-requested', body='May I count the silver tiles?')
        result = self.wait([sid], sleep=sleep)
        shown = self.hub.show(sid)
        self.assertEqual(result['contract'], 'asha.session-wait.v1')
        self.assertEqual(result['outcome'], 'matched')
        self.assertEqual(result['until'], list(DEFAULT))
        self.assertEqual(result['matched'], [dict(
            {key: shown.get(key) for key in ('session_id', 'project_name', 'name', 'activity',
                                            'next_step', 'reason', 'last_said')}, state='needs-input')])
        self.assertEqual(result['matched'][0]['last_said']['text'], 'The copper tiles are counted.')
        self.assertEqual(result['sessions'], [{key: shown[key] for key in ('session_id', 'activity', 'next_step')}])
        self.assertEqual(calls, [session_refresh.FAST_SECONDS])

    def test_4_finished_report_matches_only_when_requested(self):
        sid = self.working()
        for until, outcome in [(DEFAULT, 'matched'), (('needs-input',), 'timeout')]:
            with self.subTest(until=until):
                self.actor(sid).report(state='working')
                calls = []
                def sleep(seconds):
                    self.advance(seconds)
                    calls.append(seconds)
                    if len(calls) == 1:
                        self.actor(sid).report(state='finished', body='All tiles counted.')
                        self.actor(sid).observe('turn-stopped')
                result = self.wait([sid], until=until, sleep=sleep)
                self.assertEqual(result['outcome'], outcome)
                self.assertEqual([row['state'] for row in result['matched']],
                                 ['finished'] if outcome == 'matched' else [])
        module = importlib.import_module('lib.control.session_wait')
        with mock.patch.object(module, 'monotonic', self.clock, create=True), \
                mock.patch.object(module, '_sleep', self.advance, create=True):
            rc, out, err = self.command(sid, '--until', 'needs-input', '--timeout', '1', '--json')
        self.assertEqual(rc, 3, err)
        self.assertEqual(json.loads(out)['matched'], [])

    def test_5_timeout_and_cli_exit_three(self):
        sid = self.working()
        result = self.wait([sid])
        self.assertEqual(result['outcome'], 'timeout')
        self.assertEqual(result['matched'], [])
        self.assertEqual(result['waited_seconds'], 2.0)
        module = importlib.import_module('lib.control.session_wait')
        with mock.patch.object(module, 'monotonic', self.clock, create=True), \
                mock.patch.object(module, '_sleep', self.advance, create=True):
            rc, out, err = self.command(sid, '--timeout', '2', '--json')
        self.assertEqual(rc, 3, err)
        self.assertEqual(json.loads(out)['outcome'], 'timeout')
        self.assertEqual(len(out.splitlines()), 1)

    def test_6_slow_tick_notices_a_missing_pane_without_a_write(self):
        sid = self.working()
        before, gone = self.tables(), []
        def sleep(seconds):
            self.advance(seconds)
            if not gone:
                self.tmux.sessions.clear()
                gone.append(self.clock.now)
        result = self.wait([sid], until=('ended',), timeout=12, sleep=sleep)
        self.assertEqual(result['outcome'], 'matched')
        self.assertEqual(result['matched'][0]['state'], 'ended')
        self.assertLessEqual(self.clock.now - gone[0], session_refresh.SLOW_SECONDS)
        self.assertEqual(self.tables(), before)

    def test_7_matching_and_quiet_waits_are_read_only(self):
        sid = self.working()
        with self.hub.database() as db, db.transaction(write=True) as c:
            for statement in SCHEMA:
                c.execute(statement)
        for needs_input in (True, False):
            with self.subTest(needs_input=needs_input):
                self.actor(sid).observe('permission-requested' if needs_input else 'prompt-submitted')
                # Ensure a usage refresh would actually persist new evidence.
                self.hub._update(sid, usage=None)
                before = self.tables()
                with ControlDatabase(self.config, read_only=True) as observer:
                    version = observer.data_version()
                    result = self.wait([sid])
                    self.assertEqual(result['outcome'], 'matched' if needs_input else 'timeout')
                    self.assertEqual(self.tables(), before)
                    self.assertEqual(observer.data_version(), version)

    def test_8_quiet_fast_ticks_only_poll_data_version(self):
        sid = self.working()
        module = importlib.import_module('lib.control.session_wait')
        feed, statements, sleeps = self.feed(), [], []
        show = self.hub.show
        with mock.patch.object(module.ChangeFeed, 'for_config', return_value=feed), \
                mock.patch.object(module, 'Hub', return_value=self.hub), \
                mock.patch.object(self.hub, 'show', wraps=show) as shown:
            def sleep(seconds):
                if not sleeps:
                    feed._db.set_trace(statements.append)
                self.assertEqual(shown.call_args_list, [mock.call(sid)])
                sleeps.append(seconds)
                self.advance(seconds)
            result = self.wait([sid], timeout=2, sleep=sleep)
            self.assertEqual(result['outcome'], 'timeout')
            self.assertEqual(shown.call_args_list, [mock.call(sid)] * 2)
            self.assertEqual(self.inventory.call_count, 2)  # Fresh final evaluation.
        self.assertTrue(statements)
        self.assertEqual(set(statements), {'PRAGMA data_version'})
        self.assertLessEqual(len(statements), len(sleeps))
        self.assertIsNone(feed._db)

    def test_feed_is_primed_before_the_first_evaluation(self):
        sid = self.working()
        module = importlib.import_module('lib.control.session_wait')
        feed, show = self.feed(), self.hub.show
        def shown(session_id):
            self.assertIsNotNone(feed._db, 'show ran before the feed was primed')
            row = show(session_id)
            if row['activity'] == 'working':
                self.actor(sid).observe('permission-requested')
            return row
        with mock.patch.object(module.ChangeFeed, 'for_config', return_value=feed), \
                mock.patch.object(module, 'Hub', return_value=self.hub), \
                mock.patch.object(self.hub, 'show', side_effect=shown):
            result = self.wait([sid])
        self.assertEqual(result['outcome'], 'matched')
        self.assertEqual(result['waited_seconds'], session_refresh.FAST_SECONDS)

    def test_pruned_session_is_ended(self):
        sid = self.working()
        removed = []
        def sleep(seconds):
            self.advance(seconds)
            if not removed:
                with self.hub.database() as db, db.transaction(write=True) as c:
                    for table in ('hub_messages', 'hub_guidance_exposures', 'hub_memory_publications'):
                        c.execute(f'DELETE FROM {table} WHERE session_id=?', (sid,))
                    c.execute('DELETE FROM hub_sessions WHERE session_id=?', (sid,))
                removed.append(sid)
        result = self.wait([sid], timeout=8, sleep=sleep)
        self.assertEqual(result['outcome'], 'matched')
        self.assertEqual(result['matched'][0]['session_id'], sid)
        self.assertEqual(result['matched'][0]['state'], 'ended')

    def test_all_matching_sessions_and_state_priority(self):
        one = self.working()
        self.actor(one).report(state='finished')
        self.actor(one).observe('turn-stopped')
        two = self.other(one, profile='room')
        result = self.wait([one, two], until=('idle', 'finished'))
        self.assertEqual(result['until'], ['finished', 'idle'])
        self.assertEqual([row['session_id'] for row in result['matched']], [one, two])
        self.assertEqual([row['state'] for row in result['matched']], ['finished', 'finished'])

    def test_w1_inventory_is_shared_and_bounded_for_three_sessions(self):
        sid = self.working()
        ids = [sid, self.other(sid), self.other(sid)]
        started, deadlines = self.clock.now, []
        def inventory(deadline):
            self.assertLessEqual(deadline - self.clock.now, 2)
            self.assertLessEqual(deadline, started + 3)
            deadlines.append(deadline)
            self.advance(1)
            return copy.deepcopy(self.tmux), []
        result = self.wait(ids, timeout=1, inventory=inventory)
        self.assertEqual(result['outcome'], 'timeout')
        self.assertLessEqual(self.clock.now - started, 3)
        self.assertEqual(len(deadlines), 2)  # Initial and final full evaluations.

    def test_w1_one_change_shows_only_that_row_and_reuses_inventory(self):
        sid = self.working()
        other = self.other(sid)
        module = importlib.import_module('lib.control.session_wait')
        original, calls = Hub.show, []
        def show(hub, session_id):
            calls.append(session_id)
            return original(hub, session_id)
        def sleep(seconds):
            self.advance(seconds)
            self.actor(other).observe('permission-requested')
        with mock.patch.object(Hub, 'show', show):
            result = self.wait([sid, other], sleep=sleep)
        self.assertEqual(result['outcome'], 'matched')
        self.assertEqual(calls, [sid, other, other])
        self.assertEqual(self.inventory.call_count, 1)
        self.assertEqual(result['sessions'][0]['activity'], 'working')

    def test_w2_transient_reread_errors_retry_without_new_changes(self):
        from lib.control.database import DatabaseBusyError
        from lib.control.store import StoreError
        for error in (DatabaseBusyError('busy'), StoreError('temporarily unavailable'),
                      ValueError('bad sample'), OSError('read failed'), sqlite3.OperationalError('busy')):
            with self.subTest(error=type(error).__name__):
                sid = self.working()
                module = importlib.import_module('lib.control.session_wait')
                original, calls = Hub.show, []
                def show(hub, session_id):
                    calls.append(session_id)
                    if len(calls) == 2:
                        raise error
                    return original(hub, session_id)
                def sleep(seconds):
                    self.advance(seconds)
                    if len(calls) == 1:
                        self.actor(sid).observe('permission-requested')
                with mock.patch.object(Hub, 'show', show):
                    result = self.wait([sid], sleep=sleep)
                self.assertEqual(result['outcome'], 'matched')
                self.assertEqual(result['waited_seconds'], 2 * session_refresh.FAST_SECONDS)
                self.assertEqual(len(calls), 3)

    def test_w2_five_consecutive_failures_raise_last_error(self):
        from lib.control.database import DatabaseBusyError
        sid = self.working()
        original, calls, errors = Hub.show, [], []
        def show(hub, session_id):
            calls.append(session_id)
            if len(calls) > 1:
                error = DatabaseBusyError('busy evaluation ' + str(len(calls)))
                errors.append(error)
                raise error
            return original(hub, session_id)
        def sleep(seconds):
            self.advance(seconds)
            if len(calls) == 1:
                self.actor(sid).observe('permission-requested')
        with mock.patch.object(Hub, 'show', show), self.assertRaises(DatabaseBusyError) as raised:
            self.wait([sid], timeout=12, sleep=sleep)
        self.assertEqual(len(calls), 6)
        self.assertIs(raised.exception, errors[-1])

    def test_w2_first_failure_raises_immediately(self):
        from lib.control.database import DatabaseBusyError
        sid = self.working()
        sleep = mock.Mock(side_effect=AssertionError('must fail before sleeping'))
        with mock.patch.object(Hub, 'show', side_effect=DatabaseBusyError('busy')) as show, \
                self.assertRaises(DatabaseBusyError):
            self.wait([sid], sleep=sleep)
        self.assertEqual(show.call_count, 1)
        sleep.assert_not_called()

    def test_w3_final_inventory_notices_pane_death_between_ticks(self):
        sid = self.working()
        end = self.clock.now + 1
        def sleep(seconds):
            self.advance(seconds)
            if self.clock.now >= end:
                self.tmux.sessions.clear()
        result = self.wait([sid], until=('ended',), timeout=1, sleep=sleep)
        self.assertEqual(result['outcome'], 'matched')
        self.assertEqual(result['matched'][0]['state'], 'ended')
        self.assertEqual(self.inventory.call_count, 2)

    def test_w4_finished_then_stopped_matches_finished(self):
        sid = self.working()
        self.actor(sid).report(state='finished', body='Copper tiles counted.')
        self.hub.stop(sid)
        result = self.wait([sid], until=('finished',))
        self.assertEqual(result['outcome'], 'matched')
        self.assertEqual(result['matched'][0]['state'], 'finished')
        self.assertEqual(result['waited_seconds'], 0)

    def test_w4_all_ended_is_unreachable_and_cli_exits_four(self):
        sid = self.working()
        other = self.other(sid, lifecycle='closed')
        self.hub.stop(sid)
        result = self.wait([sid, other], until=('needs-input',))
        self.assertEqual(result['outcome'], 'unreachable')
        self.assertEqual(result['waited_seconds'], 0)
        rc, out, err = self.command(sid, other, '--until', 'needs-input', '--json')
        self.assertEqual(rc, 4, err)
        self.assertEqual(json.loads(out)['outcome'], 'unreachable')

    def test_w4_one_ended_and_one_working_keeps_waiting(self):
        sid = self.working()
        other = self.other(sid, lifecycle='closed')
        result = self.wait([other, sid], until=('needs-input',))
        self.assertEqual(result['outcome'], 'timeout')
        self.assertEqual(result['waited_seconds'], 2)

    def test_changes_everything_refreshes_all_watched_rows(self):
        sid = self.working()
        other = self.other(sid)
        module = importlib.import_module('lib.control.session_wait')
        feed = mock.Mock()
        feed.poll.return_value = session_refresh.Changes(frozenset(), True)
        def sleep(seconds):
            self.advance(seconds)
            self.actor(other).observe('permission-requested')
        with mock.patch.object(module.ChangeFeed, 'for_config', return_value=feed), \
                mock.patch.object(module, 'Hub', return_value=self.hub), \
                mock.patch.object(self.hub, 'show', wraps=self.hub.show) as show:
            result = self.wait([sid, other], sleep=sleep)
        self.assertEqual(result['outcome'], 'matched')
        self.assertEqual(result['waited_seconds'], session_refresh.FAST_SECONDS)
        self.assertEqual(show.call_args_list, [mock.call(sid), mock.call(other)] * 2)

    def test_unwatched_change_does_not_show_any_row(self):
        sid = self.working()
        other = self.other(sid)
        module = importlib.import_module('lib.control.session_wait')
        def sleep(seconds):
            self.advance(seconds)
            self.actor(other).observe('permission-requested')
        with mock.patch.object(module, 'Hub', return_value=self.hub) as factory, \
                mock.patch.object(self.hub, 'show', wraps=self.hub.show) as show:
            result = self.wait([sid], timeout=1, sleep=sleep)
        self.assertEqual(result['outcome'], 'timeout')
        self.assertEqual(show.call_args_list, [mock.call(sid)] * 2)  # Initial and final only.
        self.assertEqual(factory.call_count, 2)

    def test_second_slow_tick_is_not_delayed(self):
        sid = self.working()
        started = self.clock.now
        def sleep(seconds):
            self.advance(seconds)
            if self.clock.now - started > session_refresh.SLOW_SECONDS:
                self.tmux.sessions.clear()
        result = self.wait([sid], until=('ended',), timeout=30, sleep=sleep)
        self.assertEqual(result['outcome'], 'matched')
        self.assertEqual(result['waited_seconds'], 2 * session_refresh.SLOW_SECONDS)

    def test_e1_inventory_unavailable_uses_plain_missing_pane_reads(self):
        from lib.control.hub_cli import terminal_inventory
        from lib.control.tmux import TmuxError
        sid = self.working()
        self.tmux.sessions.clear()
        real_facts, real_has = self.tmux.pane_facts, self.tmux.has_session
        deadlines = []
        def facts(pane, *, deadline_seconds):
            deadlines.append(deadline_seconds)
            return real_facts(pane)
        def has(name, *, deadline_seconds):
            deadlines.append(deadline_seconds)
            return real_has(name)
        with mock.patch('lib.control.tmux.BoundedTmux.inventory', side_effect=TmuxError('no server')), \
                mock.patch.object(self.tmux, 'pane_facts', side_effect=facts), \
                mock.patch.object(self.tmux, 'has_session', side_effect=has):
            result = self.wait([sid], until=('ended',), inventory=terminal_inventory)
        self.assertEqual(result['outcome'], 'matched')
        self.assertTrue(deadlines)
        self.assertTrue(all(0 < value <= 2 for value in deadlines))

    def test_e1_plain_reads_share_evaluation_deadline(self):
        module = importlib.import_module('lib.control.session_wait')
        from lib.control.tmux import TmuxError
        source = mock.Mock()
        adapter = module._PlainDeadline(source, self.clock.now + 2, self.clock)
        adapter.pane_facts('%1')
        self.advance(1.5)
        adapter.has_session('fixture')
        self.assertEqual(source.pane_facts.call_args.kwargs['deadline_seconds'], 2)
        self.assertEqual(source.has_session.call_args.kwargs['deadline_seconds'], .5)
        self.advance(.5)
        with self.assertRaisesRegex(TmuxError, 'deadline'):
            adapter.pane_option('%1', '@fixture')
        source.pane_option.assert_not_called()

    def test_t7_plain_fallback_accepts_all_hub_probe_arguments(self):
        from lib.control.session_wait import _PlainDeadline
        from lib.control.tmux import BoundedTmux
        source = mock.create_autospec(BoundedTmux, instance=True)
        adapter = _PlainDeadline(source, self.clock.now + 2, self.clock)
        probes = [
            ('has_session', ('fixture',), {}),
            ('pane_facts', ('%1',), {}),
            ('pane_option', ('%1', '@asha_room_id'), {}),
            ('session_option', ('fixture', '@asha_room_id'), {}),
            ('session_id', ('%1',), {}),
            ('window_pane_facts', ('fixture', 'main'), {}),
            ('pane_tail', ('%1',), {}),
            ('pane_tail', ('%1',), {'lines': 12}),
        ]
        for name, args, kwargs in probes:
            with self.subTest(method=name, kwargs=kwargs):
                getattr(adapter, name)(*args, **kwargs)
                expected = kwargs if name == 'pane_tail' else dict(kwargs, deadline_seconds=2)
                getattr(source, name).assert_called_with(*args, **expected)

    def test_e2_live_standing_report_waits_until_stopped(self):
        sid = self.working()
        self.actor(sid).report(state='finished', body='Standing report')
        self.assertEqual(self.hub.show(sid)['activity'], 'working')
        calls = []
        def sleep(seconds):
            self.advance(seconds)
            calls.append(seconds)
            self.hub.stop(sid)
        result = self.wait([sid], until=('finished',), sleep=sleep)
        self.assertEqual(calls, [session_refresh.FAST_SECONDS])
        self.assertEqual(result['outcome'], 'matched')
        self.assertEqual(result['matched'][0]['state'], 'finished')

    def test_e3_five_sqlite_failures_are_one_cli_error_line(self):
        module = importlib.import_module('lib.control.session_wait')
        sid = self.working()
        original, calls = Hub.show, []
        def show(hub, session_id):
            calls.append(session_id)
            if len(calls) > 1:
                raise sqlite3.OperationalError('fixture database busy')
            return original(hub, session_id)
        with mock.patch.object(Hub, 'show', show), \
                mock.patch.object(module, 'monotonic', self.clock), \
                mock.patch.object(module, '_sleep', self.advance):
            rc, out, err = self.command(sid, '--timeout', '1', '--json')
        self.assertEqual(len(calls), 6)
        self.assertEqual(rc, 2)
        self.assertEqual(out, '')
        self.assertEqual(len(err.splitlines()), 1)
        self.assertIn('fixture database busy', err)

    def test_e4_fresh_unreachable_evaluation_notices_resumed_session(self):
        sid = self.working()
        other = self.other(sid)
        calls = []
        def inventory(deadline):
            calls.append(deadline)
            sample = copy.deepcopy(self.tmux)
            if len(calls) == 1:
                sample.sessions.clear()
            return sample, []
        result = self.wait([sid, other], until=('needs-input',), inventory=inventory)
        self.assertEqual(result['outcome'], 'timeout')
        self.assertEqual([row['activity'] for row in result['sessions']], ['working', 'working'])
        self.assertEqual(len(calls), 3)

    def test_e5_success_resets_failure_count(self):
        module = importlib.import_module('lib.control.session_wait')
        from lib.control.store import StoreError
        sid = self.working()
        original, calls = Hub.show, []
        def show(hub, session_id):
            calls.append(session_id)
            if len(calls) in (2, 3, 4, 6, 7, 8):
                raise StoreError('transient fixture error')
            row = original(hub, session_id)
            if len(calls) == 9:
                row['activity'] = 'needs-input'
            return row
        feed = mock.Mock()
        feed.poll.return_value = session_refresh.Changes(frozenset({sid}), False)
        with mock.patch.object(Hub, 'show', show), \
                mock.patch.object(module.ChangeFeed, 'for_config', return_value=feed):
            result = self.wait([sid], timeout=12)
        self.assertEqual(result['outcome'], 'matched')
        self.assertEqual(len(calls), 9)

    def test_e5_final_failure_retries_pause_and_budget(self):
        from lib.control.store import StoreError
        sid = self.working()
        original, times = Hub.show, []
        def show(hub, session_id):
            times.append(self.clock.now)
            if len(times) > 1:
                raise StoreError('fixture retry')
            return original(hub, session_id)
        with mock.patch.object(Hub, 'show', show), self.assertRaisesRegex(StoreError, 'fixture retry'):
            self.wait([sid], timeout=1)
        self.assertEqual(len(times), 6)
        self.assertEqual(times[2:], [times[1] + session_refresh.FAST_SECONDS * n for n in range(1, 5)])
        self.assertTrue(all(call.args[0] <= 103 for call in self.inventory.call_args_list))

    def test_e5_inventory_ages_on_change_ticks(self):
        module = importlib.import_module('lib.control.session_wait')
        sid = self.working()
        feed = mock.Mock()
        feed.poll.return_value = session_refresh.Changes(frozenset({sid}), False)
        samples = []
        def inventory(deadline):
            samples.append(self.clock.now)
            # Tighten cache freshness after scheduling the first slow tick.
            # This isolates age expiry from the independent slow-tick refresh.
            module.SLOW_SECONDS = .1
            return copy.deepcopy(self.tmux), []
        with mock.patch.object(module.ChangeFeed, 'for_config', return_value=feed), \
                mock.patch.object(module, 'SLOW_SECONDS', 10):
            result = self.wait([sid], timeout=2, inventory=inventory)
        self.assertEqual(result['outcome'], 'timeout')
        self.assertEqual(samples, [100 + session_refresh.FAST_SECONDS * n for n in range(9)])

    def test_e5_unavailable_inventory_is_not_cached(self):
        module = importlib.import_module('lib.control.session_wait')
        sid = self.working()
        real = self.hub.show
        calls = []
        def inventory(deadline):
            calls.append(deadline)
            return (mock.Mock(), ['unavailable']) if len(calls) == 1 else (self.tmux, [])
        # Return the real row without probing the fixture's non-deadline adapter.
        def sleep(seconds):
            self.advance(seconds)
            self.actor(sid).observe('permission-requested')
        with mock.patch.object(module.Hub, 'show', side_effect=real):
            result = self.wait([sid], sleep=sleep, inventory=inventory)
        self.assertEqual(result['outcome'], 'matched')
        self.assertEqual(len(calls), 2)

    def test_e5_final_unreachable_precedes_timeout(self):
        sid = self.working()
        def sleep(seconds):
            self.advance(seconds)
            self.tmux.sessions.clear()
        result = self.wait([sid], until=('needs-input',), timeout=1, sleep=sleep)
        self.assertEqual(result['outcome'], 'unreachable')
        self.assertEqual(self.inventory.call_count, 3)

    def test_w5_level_triggered_contract_is_documented(self):
        module = importlib.import_module('lib.control.session_wait')
        self.assertIn('level-triggered', module.__doc__)
        self.assertIn('before the send', module.__doc__)
        for text in ('0 matched', '3 timeout', '4 unreachable', '2 error'):
            self.assertIn(text, module.__doc__)


class WaitCLITests(WaitFixture):
    def test_10_validation(self):
        sid = self.working()
        unowned = '00000000-0000-4000-8000-000000000001'
        with self.hub.database() as db, db.transaction(write=True) as c:
            for statement in SCHEMA:
                c.execute(statement)
            c.execute('INSERT INTO managed_sessions(session_id,harness,cwd,state,max_turns,created_at,updated_at)'
                      ' VALUES(?,?,?,?,?,?,?)', (unowned, 'codex', str(self.project), 'idle', 5, 1.0, 1.0))
        cases = [([], 'session_ids'), ([sid] * 33, '32'), ([sid, '--until', 'dancing'], 'needs-input'),
                 ([sid, '--timeout', '0'], '43200'), ([sid, '--timeout', '43201'], '43200'),
                 ([sid, '--timeout', '1.5'], 'int'), (['missing-session'], 'missing-session'),
                 ([unowned], unowned)]
        for args, message in cases:
            with self.subTest(args=args):
                rc, _, err = self.command(*args)
                self.assertEqual(rc, 2, err)
                self.assertIn(message, err)
                if '--until' in args:
                    for state in (*DEFAULT, 'idle'):
                        self.assertIn(state, err)

    def test_e5_thirty_three_ids_rejected_before_wait(self):
        sid = self.working()
        with mock.patch('lib.control.session_wait.wait', side_effect=AssertionError('count bound bypassed')) as wait:
            rc, _, err = self.command(*([sid] * 33))
        self.assertEqual(rc, 2)
        self.assertIn('one to 32', err)
        wait.assert_not_called()

    def test_10_second_session_prefixes_and_duplicates(self):
        one = self.working()
        two = self.other(one)
        self.actor(two).observe('permission-requested')
        with mock.patch('lib.control.sessions.restart_missing_owners', side_effect=AssertionError('owner restart')), \
                mock.patch.object(Hub, 'reconcile_closes', side_effect=AssertionError('close reconciliation')):
            rc, out, err = self.command(one[:8], two[:8], two, '--json')
        self.assertEqual(rc, 0, err)
        result = json.loads(out)
        self.assertEqual([row['session_id'] for row in result['matched']], [two])
        self.assertEqual([row['session_id'] for row in result['sessions']], [one, two])
        self.assertEqual(len(out.splitlines()), 1)

    def test_11_worker_can_wait_on_its_own_session(self):
        sid = self.working()
        actor = self.actor(sid)
        actor.observe('permission-requested')
        rc, out, err = self.command(sid, '--json', env=actor.env)
        self.assertEqual(rc, 0, err)
        self.assertEqual(json.loads(out)['matched'][0]['session_id'], sid)

    def test_9_sigterm_leaves_no_files_or_writes(self):
        sid = self.working()
        # A fresh interpreter runs the real CLI. Only its terminal seam and a
        # readiness notification on the first real sleep are injected.
        terminal = dict(sessions=list(self.tmux.sessions), session_identity=self.tmux.session_identity,
                        session_options=[[*key, value] for key, value in self.tmux.session_options.items()],
                        pane_options=[[*key, value] for key, value in self.tmux.pane_options.items()])
        program = '''
import json, sys, time
from unittest.mock import patch
from tests.python.test_control_rooms import FakeTmux
from lib.control.cli import main
terminal = FakeTmux()
values = json.loads(sys.argv[1])
terminal.sessions = set(values['sessions'])
terminal.session_identity = values['session_identity']
for key in ('session_options', 'pane_options'):
    setattr(terminal, key, {(a, b): value for a, b, value in values[key]})
real_sleep = time.sleep
def sleep(seconds):
    print('waiting', flush=True)
    real_sleep(seconds)
with patch('lib.control.session_wait.terminal_inventory', return_value=(terminal, [])), patch('lib.control.session_wait._sleep', sleep):
    raise SystemExit(main(sys.argv[2:]))
'''
        state = self.config.tasks_dir.parent
        files = lambda: {str(path.relative_to(state)) for path in state.rglob('*')}
        before, before_files = self.tables(), files()
        child = subprocess.Popen([sys.executable, '-c', program, json.dumps(terminal), 'control', 'session',
                                  'wait', sid, '--timeout', '600', '--json'], cwd=self.asha_root,
                                 env=dict(self.env, PATH=os.environ.get('PATH', ''), PYTHONDONTWRITEBYTECODE='1'),
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            ready, _, _ = select.select([child.stdout], [], [], 10)
            self.assertTrue(ready, 'waiter did not reach its first sleep')
            line = child.stdout.readline()
            if line != 'waiting\n':
                _, err = child.communicate(timeout=5)
                self.fail(f'waiter exited before waiting: rc={child.returncode}, output={line!r}, error={err}')
            child.send_signal(signal.SIGTERM)
            child.communicate(timeout=5)
            self.assertEqual(child.returncode, -signal.SIGTERM)
        finally:
            if child.poll() is None:
                child.kill()
            child.communicate(timeout=5)
        with self.subTest(check='files'):
            self.assertEqual(files() - before_files, {'control.sqlite3-wal', 'control.sqlite3-shm'})
            self.assertFalse(before_files - files())
            self.assertEqual((state / 'control.sqlite3-wal').stat().st_size, 0)
        with self.subTest(check='tables'):
            self.assertEqual(self.tables(), before)


if __name__ == '__main__':
    unittest.main()
