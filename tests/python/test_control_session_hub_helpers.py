"""The helpers a hub session starts, on its row (#3): observation only."""
import base64
import contextlib
import io
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from lib.control import session_helpers
from lib.control.store import StoreError
from tests.python.test_control_session_helpers import _write_proc
from tests.python import test_control_session_hub as hub_fixture


class HubHelperTests(unittest.TestCase):
    def setUp(self):
        hub_fixture.SessionHubTests.setUp(self)
        proc = tempfile.TemporaryDirectory()
        self.addCleanup(proc.cleanup)
        self.proc = proc.name
        Path(self.proc, 'stat').write_text('cpu  1\nbtime 1000\n')
        self.hub.proc_root = self.proc
        session_helpers.clear_scan_cache()
        self.addCleanup(session_helpers.clear_scan_cache)
        self.tick = os.sysconf('SC_CLK_TCK')

    def room(self, harness='claude'):
        row = self.hub.launch(project=str(self.project), prompt='Trim the games', name='Room ' + harness,
                              harness=harness)
        sid = row['session_id']
        self.enterContext(mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid)))
        marker = {'ASHA_HUB_SESSION_ID': sid}
        # The fake pane's process (pid 1234) is the Room's own interactive harness.
        if not Path(self.proc, '1234').exists():
            _write_proc(self.proc, 1234, 1, 5 * self.tick, [harness], marker)
            _write_proc(self.proc, 1300, 1234, 6 * self.tick, ['zsh', '-c', 'x'], marker)
        return sid, marker

    def process(self, pid, argv, *, at, parent=1300, env=None):
        session_helpers.clear_scan_cache()
        _write_proc(self.proc, pid, parent, int((at - 1000) * self.tick), argv, env or {})

    def exits(self, pid):
        session_helpers.clear_scan_cache()
        for name in ('stat', 'cmdline', 'environ'):
            Path(self.proc, str(pid), name).unlink()
        Path(self.proc, str(pid)).rmdir()

    def helpers(self, sid):
        session_helpers.clear_scan_cache()
        return self.hub.show(sid)['helpers']

    def test_a_rooms_subagents_and_direct_runs_show_on_its_row(self):
        sid, _ = self.room()
        self.hub.observe('session-start', native_id='conv', source='startup')
        self.hub.observe('prompt-submitted', native_id='conv')
        self.assertEqual(self.helpers(sid)['label'], '')
        self.hub.observe('subagent-started', native_id='conv', agent_id='a1', agent_type='general-purpose')
        # A direct run is read from the process table under the Room's pane.
        self.process(1301, ['/n/bin/node', '/n/bin/codex', 'exec', '-m', 'o9', 'hi'], at=time.time() + 0.5)
        shown = self.helpers(sid)
        self.assertEqual(shown['label'], '2 helpers (1 subagent, 1 codex run)')
        self.assertEqual(shown['started'], 2)
        self.assertEqual([(e['kind'], e.get('type') or e.get('harness')) for e in shown['running']],
                         [('subagent', 'general-purpose'), ('run', 'codex')])
        self.assertEqual(shown['by_kind'], [dict(kind='subagent', type='general-purpose', count=1),
                                            dict(kind='run', harness='codex', count=1)])
        listed = next(r for r in self.hub.list()['rows'] if r['session_id'] == sid)
        self.assertEqual(listed['helpers']['label'], shown['label'])
        # The turn ends; the subagent ended, the run outlives the turn.
        self.hub.observe('subagent-stopped', native_id='conv', agent_id='a1', agent_type='general-purpose')
        self.hub.observe('turn-stopped', native_id='conv', subagents=[])
        after = self.hub.show(sid)
        self.assertEqual(after['activity'], 'idle')
        self.assertEqual(self.helpers(sid)['label'], '1 helper (1 codex run)')
        # Seen again, the same process is not counted twice; once it exits the row is quiet.
        self.assertEqual(self.helpers(sid)['started'], 2)
        self.exits(1301)
        quiet = self.helpers(sid)
        self.assertEqual((quiet['label'], quiet['started'], quiet['running']), ('', 2, []))

    def test_the_overview_summary_counts_running_helpers_only_when_some_run(self):
        from lib.control import hub_cli
        from lib.control.session_hub import Hub
        sid, marker = self.room()
        self.enterContext(mock.patch.object(Hub, 'proc_root', self.proc))
        self.assertNotIn('helper', hub_cli.overview(self.config, env=self.env, tmux=self.tmux)['summary'])
        self.process(1700, ['claude', '-p', 'x'], at=time.time())
        page = hub_cli.overview(self.config, env=self.env, tmux=self.tmux)
        self.assertIn('; 1 helper running', page['summary'])
        self.assertEqual(next(r for r in page['rows'] if r['session_id'] == sid)['helpers']['label'],
                         '1 helper (1 claude run)')

    def test_another_conversations_helper_events_are_refused(self):
        # A nested `claude -p` in the pane inherits the Room's environment; its
        # hooks name its own conversation and never count as the Room's.
        sid, _ = self.room()
        self.hub.observe('session-start', native_id='conv', source='startup')
        for event, extra in (('subagent-started', dict(agent_id='a1', agent_type='Explore')),
                             ('subagent-stopped', dict(agent_id='a1', agent_type='Explore'))):
            with self.subTest(event=event), self.assertRaisesRegex(StoreError, 'another native conversation'):
                self.hub.observe(event, native_id='nested', **extra)
        self.assertEqual(self.helpers(sid)['started'], 0)

    def test_a_run_with_the_rooms_marker_counts_once_when_seen(self):
        sid, marker = self.room()
        # A script the session ran started it; the process carries the Room's marker.
        self.process(1400, ['claude', '-p', '--model', 'haiku', 'x'], at=3000.0, parent=1, env=marker)
        first = self.helpers(sid)
        self.assertEqual((first['label'], first['started']), ('1 helper (1 claude run)', 1))
        self.assertEqual(first['by_kind'], [dict(kind='run', harness='claude', count=1)])
        self.assertEqual(self.helpers(sid)['started'], 1)
        # Another session's run, or a stranger's, is never this one's.
        self.process(1401, ['codex', 'exec', 'y'], at=3001.0, parent=1, env={'ASHA_HUB_SESSION_ID': 'other'})
        self.process(1402, ['pi', '-p', 'z'], at=3002.0, parent=1)
        self.assertEqual(self.helpers(sid)['started'], 1)

    def test_an_open_room_whose_pane_is_unread_reads_runs_unknown(self):
        # Without the pane its own harness cannot be told from a run it started,
        # so nothing is counted until the pane reads again.
        sid, marker = self.room()
        self.process(1500, ['claude', '-p', 'x'], at=3000.0, parent=1, env=marker)
        with mock.patch.object(self.hub, '_pane_pid', return_value=None):
            shown = self.helpers(sid)
        self.assertIsNone(shown['runs']['running'])
        self.assertEqual(shown['runs']['detail'], session_helpers.RUNS_UNKNOWN)
        self.assertEqual((shown['label'], shown['started']), ('', 0))
        self.assertEqual(self.helpers(sid)['started'], 1)
        # A close that cannot read the pane names no run as running at it, and says it could not.
        self.hub.observe('session-start', native_id='conv', source='startup')
        self.hub.observe('subagent-started', native_id='conv', agent_id='a1', agent_type='Explore')
        with mock.patch.object(self.hub, '_pane_pid', return_value=None), \
                mock.patch('lib.control.session_hub.close_room', return_value={'killed': True}):
            closed = self.hub.stop(sid, close=True)
        self.assertEqual(closed['helpers_at_close']['note'],
                         'Closed with 1 helper (1 subagent) running; its direct runs could not be read')
        other, _ = self.room()
        with mock.patch.object(self.hub, '_pane_pid', return_value=None), \
                mock.patch('lib.control.session_hub.close_room', return_value={'killed': True}):
            closed = self.hub.stop(other, close=True)
        self.assertEqual(closed['helpers_at_close']['note'], 'Closed; its direct runs could not be read')

    def test_a_room_whose_pane_ended_still_names_a_run_it_left(self):
        sid, marker = self.room()
        self.process(1800, ['codex', 'exec', 'x'], at=5000.0, parent=1, env=marker)
        self.tmux.dead = True
        with mock.patch('lib.control.session_hub.close_room',
                        return_value={'killed': False, 'observed_detail': 'harness process exited'}):
            closed = self.hub.stop(sid, close=True)
        self.assertEqual(closed['helpers_at_close']['note'], 'Closed with 1 helper (1 codex run) running')

    def test_subagent_starts_and_stop_reconciliation_and_restart(self):
        sid, _ = self.room()
        self.hub.observe('session-start', native_id='conv', source='startup')
        self.hub.observe('subagent-started', native_id='conv', agent_id='a1', agent_type='Explore')
        self.hub.observe('subagent-started', native_id='conv', agent_id='a2', agent_type='Plan')
        # Stop lists a2 still running in the background: a1's own stop was lost.
        self.hub.observe('turn-stopped', native_id='conv', background_tasks=1, subagents=[('a2', 'Plan')])
        shown = self.helpers(sid)
        self.assertEqual((shown['label'], shown['started']), ('1 helper (1 subagent)', 2))
        self.assertEqual(self.hub.show(sid)['activity'], 'working')
        # A new harness process (resume) runs none of the old one's subagents.
        self.hub.observe('session-start', native_id='conv', source='resume')
        self.assertEqual(self.helpers(sid)['label'], '')
        self.hub.observe('subagent-started', native_id='conv', agent_id='a3', agent_type='Plan')
        self.hub.observe('session-ended', native_id='conv')
        self.assertEqual((self.helpers(sid)['label'], self.helpers(sid)['started']), ('', 3))

    def test_helper_evidence_is_validated(self):
        self.room()
        for event, kwargs in (('subagent-started', dict(agent_id=None, agent_type='x')),
                              ('subagent-started', dict(agent_id='bad id!', agent_type='x')),
                              ('turn-started', dict()),
                              ('tool-completed', dict(agent_id='a1')),
                              ('prompt-submitted', dict(subagents=[])),
                              ('subagent-stopped', dict(agent_id='a1', subagents=[]))):
            with self.subTest(event=event, kwargs=kwargs), self.assertRaises(StoreError):
                self.hub.observe(event, native_id='conv', **kwargs)
        # A worker report never carries helper evidence: only hooks do.
        for kwargs in (dict(agent_id='a1'), dict(subagents=[])):
            with self.subTest(report=kwargs), self.assertRaisesRegex(StoreError, 'helper evidence comes from hooks'):
                self.hub.observe(None, state='working', body='x', **kwargs)

    def test_a_harness_without_a_subagent_seam_reads_unknown(self):
        sid, _ = self.room('codex')
        shown = self.helpers(sid)
        self.assertIsNone(shown['subagents']['running'])
        self.assertIn('unknown', shown['subagents']['detail'])
        self.assertEqual(shown['runs']['running'], 0)
        # A run under its pane is still seen in the process table.
        self.process(1500, ['claude', '-p', 'hi'], at=4000.0)
        self.assertEqual(self.helpers(sid)['label'], '1 helper (1 claude run)')

    def test_closing_with_a_helper_running_says_so(self):
        sid, marker = self.room()
        self.hub.observe('session-start', native_id='conv', source='startup')
        self.process(1600, ['setsid', 'codex', 'exec', 'x'], at=5000.0, parent=1, env=marker)
        self.process(1601, ['codex', 'exec', 'x'], at=5000.0, parent=1600, env=marker)
        with mock.patch('lib.control.session_hub.close_room', return_value={'killed': True}):
            closed = self.hub.stop(sid, close=True)
        self.assertEqual(closed['lifecycle'], 'closed')
        self.assertEqual(closed['helpers_at_close']['label'], '1 helper (1 codex run)')
        self.assertEqual(closed['helpers_at_close']['note'], 'Closed with 1 helper (1 codex run) running')
        # The run outlives the Room; the closed row still shows it until it exits.
        self.assertEqual(self.helpers(sid)['label'], '1 helper (1 codex run)')
        self.exits(1601)
        self.assertEqual(self.helpers(sid)['label'], '')
        # The note belongs to its generation: a later one does not carry it.
        self.assertIn('helpers_at_close', self.hub.show(sid))
        self.hub._update(sid, generation=closed['generation'] + 1)
        self.assertNotIn('helpers_at_close', self.hub.show(sid))
        # A close with nothing running carries no note.
        other, _ = self.room()
        with mock.patch('lib.control.session_hub.close_room', return_value={'killed': True}):
            self.assertIsNone(self.hub.stop(other, close=True).get('helpers_at_close'))

    def test_a_close_looks_once_before_the_kill_and_never_waits_for_runs_to_end(self):
        sid, marker = self.room()
        self.hub.observe('session-start', native_id='conv', source='startup')
        self.process(1700, ['claude', '-p', 'hi'], at=5000.0, env=marker)

        def kill(*_args, **_kwargs):
            # The Room's kill hangs its runs up; the look already happened.
            self.exits(1700)
            return {'killed': True}
        with mock.patch('lib.control.session_hub.close_room', side_effect=kill), \
                mock.patch('lib.control.session_hub.time.sleep') as slept:
            closed = self.hub.stop(sid, close=True)
        self.assertEqual(closed['helpers_at_close']['note'], 'Closed with 1 helper (1 claude run) running')
        self.assertNotIn('still_running', closed['helpers_at_close'])
        slept.assert_not_called()
        self.assertEqual(self.helpers(sid)['label'], '')

    def test_the_bridge_verb_carries_helper_evidence(self):
        from lib.control import hub_cli
        sid, _ = self.room()
        env = dict(self.env, ASHA_HUB_SESSION_ID=sid, ASHA_HUB_GENERATION='1')

        def event(args, **extra):
            out = io.StringIO()
            with mock.patch.object(hub_cli, 'Hub', return_value=self.hub), contextlib.redirect_stdout(out), \
                    mock.patch('sys.stdin', io.TextIOWrapper(io.BytesIO(b''))):
                self.assertEqual(hub_cli.dispatch(['event', '--native-id', 'conv'] + args,
                                                  env=dict(env, **extra)), 0)
            return out.getvalue()

        event(['--event', 'session-start', '--source', 'startup'])
        event(['--event', 'subagent-started', '--agent-id', 'a1', '--agent-type', 'Explore'])
        self.assertEqual(self.hub.get(sid)['helper_log']['seen'], {'a1': 'Explore'})
        self.assertEqual(event(['--event', 'turn-stopped', '--subagents', 'a1=Explore,a7=Plan']).strip(), '{}')
        self.assertEqual(sorted(self.hub.get(sid)['helper_log']['running']), ['a1', 'a7'])
        event(['--event', 'turn-stopped', '--subagents', 'none'])
        self.assertEqual(self.hub.get(sid)['helper_log']['running'], {})
        # Malformed evidence is a rejected report, never an error the hook sees.
        self.assertEqual(event(['--event', 'subagent-started', '--agent-id', 'bad id']).strip(), '{}')
        # The verb takes no tool call id any more.
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            event(['--event', 'tool-started', '--tool-id', 'toolu_1'])

    def test_structured_worker_reports_helper_events_only(self):
        from lib.control.session_hub import Hub
        from lib.control.session_store import SessionStore
        sid = self.hub.launch(project=str(self.project), prompt='Review notes', name='Notes',
                              harness='claude', transport='structured')['session_id']
        with SessionStore(self.config) as sessions, sessions.db.transaction(write=True) as c:
            c.execute('UPDATE managed_sessions SET native_id=? WHERE session_id=?', ('worker-conv', sid))
        worker = Hub(self.config, env=dict(self.env, ASHA_MANAGED_SESSION_ID=sid), tmux=self.tmux)
        worker.proc_root = self.proc
        self.hub.proc_root = self.proc
        self.enterContext(mock.patch.object(worker, 'managed_actor', side_effect=lambda: worker.get(sid)))
        worker.observe('subagent-started', native_id='worker-conv', agent_id='a1', agent_type='Explore')
        # A nested run inside the worker reports its own conversation: refused.
        with self.assertRaisesRegex(StoreError, 'another native conversation'):
            worker.observe('subagent-started', native_id='nested', agent_id='a2', agent_type='Plan')
        # The observed axis belongs to the structured stream, never to these hooks;
        # a /clear or compaction start is the same process and says nothing either.
        for event, extra in (('prompt-submitted', {}), ('permission-requested', {}), ('tool-started', {}),
                             ('session-start', dict(source='clear')), ('session-start', dict(source='compact')),
                             ('session-start', {})):
            with self.subTest(event=event, extra=extra), self.assertRaisesRegex(StoreError, 'helper'):
                worker.observe(event, native_id='worker-conv', **extra)
        for source in (['startup'], 'start up', 7):
            with self.subTest(source=source), self.assertRaisesRegex(StoreError, 'source'):
                worker.observe('session-start', native_id='worker-conv', source=source)
        managed = {'ASHA_MANAGED_SESSION_ID': sid}
        _write_proc(self.proc, 2201, 1, 10 * self.tick,
                    ['/bin/python3', '/r/lib/control/session_child.py', '10', '1', '/r/bin/asha', 'claude', '-p'], managed)
        _write_proc(self.proc, 2202, 2201, 10 * self.tick, ['claude', '-p', '--output-format', 'stream-json'], managed)
        session_helpers.clear_scan_cache()
        _write_proc(self.proc, 2203, 2202, int((time.time() - 1000) * self.tick), ['opencode', 'run', '-m', 'p/m', 'hi'],
                    managed)
        shown = self.helpers(sid)
        self.assertEqual(shown['subagents']['running'], 1)
        self.assertEqual(shown['started'], 2)
        self.assertEqual([(e['kind'], e.get('harness')) for e in shown['running'] if e['kind'] == 'run'],
                         [('run', 'opencode')])
        worker.observe('turn-stopped', native_id='worker-conv', subagents=[])
        self.assertEqual(self.helpers(sid)['label'], '1 helper (1 opencode run)')


class FixRoundTests(unittest.TestCase):
    """The fix round's decisions A to G and the orderings in FIX-ORDERINGS (numbered as there)."""

    T0 = 1_800_000_000.0

    setUp = HubHelperTests.setUp
    room = HubHelperTests.room
    process = HubHelperTests.process
    helpers = HubHelperTests.helpers

    def event(self, event, at, **extra):
        return self.hub.observe(event, native_id='conv', emitted_at=self.T0 + at, **extra)

    def started_room(self):
        sid, marker = self.room()
        self.event('session-start', 0, source='startup')
        return sid, marker

    def running_subagents(self, sid):
        return self.helpers(sid)['subagents']['running']

    # A: no shell text reaches the hub; B: nothing is taken from a run's arguments.

    def test_a_shell_command_reaches_no_count(self):
        from lib.control import hub_cli
        sid, _ = self.started_room()
        env = dict(self.env, ASHA_HUB_SESSION_ID=sid, ASHA_HUB_GENERATION='1', ASHA_HOOK_COMMAND_STDIN='1')
        out = io.StringIO()
        with mock.patch.object(hub_cli, 'Hub', return_value=self.hub), contextlib.redirect_stdout(out), \
                mock.patch('sys.stdin', io.TextIOWrapper(io.BytesIO(b'claude -p --model haiku hi'))):
            hub_cli.dispatch(['event', '--native-id', 'conv', '--event', 'tool-started'], env=env)
        self.assertEqual(self.helpers(sid)['started'], 0)

    def test_b_no_argument_text_of_a_run_is_kept_or_shown(self):
        sid, marker = self.started_room()
        self.process(2300, ['codex', 'exec', '--', '-mPRIVATE_SECRET'], at=5000.0, parent=1, env=marker)
        self.process(2301, ['claude', '-p', '--model', 'PRIVATE_SECRET2', 'x'], at=5001.0, parent=1, env=marker)
        shown = self.hub.show(sid)
        self.assertEqual(shown['helpers']['label'], '2 helpers (1 codex run, 1 claude run)')
        listed = next(r for r in self.hub.list()['rows'] if r['session_id'] == sid)
        for where, value in (('stored row', self.hub.get(sid)), ('show', shown), ('list', listed)):
            with self.subTest(where=where):
                self.assertNotIn('PRIVATE_SECRET', json.dumps(value))

    # G: per-subagent order.

    def test_ordering_01_a_stop_before_its_older_start_never_resurrects_it(self):
        sid, _ = self.started_room()
        self.event('subagent-stopped', 102, agent_id='a1', agent_type='Explore')
        self.event('subagent-started', 101, agent_id='a1', agent_type='Explore')
        shown = self.helpers(sid)
        self.assertEqual(shown['subagents']['running'], 0)
        self.assertEqual(shown['started'], 1)

    def test_ordering_02_a_late_duplicate_start_after_the_stop_never_resurrects_it(self):
        sid, _ = self.started_room()
        self.event('subagent-started', 100, agent_id='a1', agent_type='Explore')
        self.event('subagent-stopped', 105, agent_id='a1', agent_type='Explore')
        self.event('subagent-started', 102, agent_id='a1', agent_type='Explore')
        self.assertEqual(self.running_subagents(sid), 0)

    def test_ordering_03_a_genuine_resume_runs_in_either_arrival_order(self):
        sid, _ = self.started_room()
        # a1: its resume start (110) arrives before the earlier stop (105).
        self.event('subagent-started', 100, agent_id='a1', agent_type='Explore')
        self.event('subagent-started', 110, agent_id='a1', agent_type='Explore')
        self.event('subagent-stopped', 105, agent_id='a1', agent_type='Explore')
        # a2: in order.
        self.event('subagent-started', 100, agent_id='a2', agent_type='Plan')
        self.event('subagent-stopped', 105, agent_id='a2', agent_type='Plan')
        self.event('subagent-started', 110, agent_id='a2', agent_type='Plan')
        # a3: started and stopped, no resume.
        self.event('subagent-started', 100, agent_id='a3', agent_type='Plan')
        self.event('subagent-stopped', 105, agent_id='a3', agent_type='Plan')
        shown = self.helpers(sid)
        self.assertEqual(shown['subagents']['running'], 2)
        self.assertEqual(shown['started'], 3)

    # D: caps limit detail and never distort counts.

    def test_ordering_04_the_same_live_runs_rendered_again_never_change_the_total(self):
        sid, marker = self.started_room()
        for n in range(33):
            self.process(2000 + n, ['codex', 'exec', 'x'], at=5000.0 + n, parent=1, env=marker)
        renders = [self.helpers(sid) for _ in range(3)]
        self.assertEqual([r['started'] for r in renders], [renders[0]['started']] * 3)
        self.assertEqual(renders[0]['started'], 32)
        self.assertTrue(renders[0].get('started_more'))
        # Running runs come from the table and stay exact.
        self.assertEqual(renders[-1]['label'], '33 helpers (33 codex runs)')

    def test_ordering_05_a_duplicate_start_past_the_cap_changes_nothing(self):
        sid, _ = self.started_room()
        for n in range(33):
            self.event('subagent-started', 100 + n, agent_id=f'a{n}', agent_type='Explore')
        before = self.helpers(sid)
        self.event('subagent-started', 200, agent_id='a32', agent_type='Explore')
        after = self.helpers(sid)
        self.assertEqual((after['started'], after['subagents']['running']),
                         (before['started'], before['subagents']['running']))
        self.assertEqual(after['label'], '32 or more helpers (32 or more subagents)')
        self.assertEqual(after['subagents']['running'], 32)
        self.assertTrue(after['subagents'].get('running_more'))

    def test_ordering_06_a_duplicate_stop_past_the_cap_counts_once(self):
        sid, _ = self.started_room()
        for n in range(33):
            self.event('subagent-started', 100 + n, agent_id=f'a{n}', agent_type='Explore')
        self.event('subagent-stopped', 300, agent_id='a5', agent_type='Explore')
        once = self.running_subagents(sid)
        self.event('subagent-stopped', 301, agent_id='a5', agent_type='Explore')
        self.assertEqual(self.running_subagents(sid), once)
        # The untracked one's stop cannot be told from a repeat: it changes nothing either.
        self.event('subagent-stopped', 302, agent_id='a32', agent_type='Explore')
        self.assertEqual(self.running_subagents(sid), once)
        self.assertEqual(self.helpers(sid)['label'], '31 or more helpers (31 or more subagents)')

    def test_d_thirty_three_runs_three_renders_and_a_duplicate_start_and_stop(self):
        # The decision's own proof: totals hold through every repeat past the cap.
        sid, marker = self.started_room()
        for n in range(33):
            self.process(2000 + n, ['claude', '-p', 'x'], at=5000.0 + n, parent=1, env=marker)
            self.event('subagent-started', 100 + n, agent_id=f'a{n}', agent_type='Explore')
        seen = []
        for _ in range(3):
            seen.append(self.helpers(sid)['started'])
        self.event('subagent-started', 200, agent_id='a32', agent_type='Explore')
        seen.append(self.helpers(sid)['started'])
        self.event('subagent-stopped', 300, agent_id='a3', agent_type='Explore')
        self.event('subagent-stopped', 301, agent_id='a3', agent_type='Explore')
        seen.append(self.helpers(sid)['started'])
        self.assertEqual(seen, [64] * 5)
        shown = self.helpers(sid)
        self.assertTrue(shown['started_more'])
        self.assertEqual(shown['subagents']['running'], 31)

    def test_ordering_07_two_renders_from_one_stale_row_count_a_new_run_once(self):
        # Passed before the fix as well (bind recomputes in the transaction); kept as a guard.
        sid, marker = self.started_room()
        self.process(2100, ['claude', '-p', 'x'], at=5000.0, parent=1, env=marker)
        stale = self.hub.get(sid)
        for _ in range(2):
            session_helpers.clear_scan_cache()
            self.hub._present_helpers(dict(stale), live=True, runs=self.hub._look(stale)['runs'])
        self.assertEqual(self.helpers(sid)['started'], 1)

    def test_ordering_08_a_delayed_stop_list_keeps_a_newer_subagent(self):
        sid, _ = self.started_room()
        self.event('subagent-started', 101, agent_id='b1', agent_type='Explore')
        self.event('turn-stopped', 100, subagents=[])
        self.assertEqual(self.running_subagents(sid), 1)

    def test_ordering_09_a_delayed_restart_keeps_the_new_processes_subagent(self):
        sid, _ = self.started_room()
        self.event('subagent-started', 101, agent_id='b1', agent_type='Explore')
        self.event('session-start', 100, source='resume')
        self.assertEqual(self.running_subagents(sid), 1)

    # F: a restart or resume clears the running set, for every transport.

    def test_ordering_10_11_resume_clears_running_subagents_and_keeps_totals(self):
        from lib.control.session_store import SessionStore
        for path in ('terminal', 'structured-missing', 'structured-retained'):
            with self.subTest(path=path), mock.patch.object(self.hub, '_wake_structured'):
                sid = self.hub.launch(project=str(self.project), prompt='Trim the games', name='F ' + path,
                                      harness='claude',
                                      transport='structured' if path == 'structured-retained' else 'terminal')['session_id']
                # Started before the resume: the resume is stamped with the wall clock.
                self.hub._update(sid, helper_fn=lambda log: session_helpers.subagent_started(
                    log, 'a1', 'Explore', at=time.time() - 60))
                self.hub.stop(sid)
                digest = None
                if path == 'structured-missing':
                    self.hub._update(sid, transport='structured')
                elif path == 'structured-retained':
                    with SessionStore(self.config) as sessions:
                        digest = sessions.recovery_digest(sessions.get(sid))
                self.hub.resume(sid, prompt='Continue', expected_digest=digest)
                view = session_helpers.present(self.hub.get(sid).get('helper_log'), harness='claude', runs=[],
                                               subagents_live=True)
                self.assertEqual((view['subagents']['running'], view['started']), (0, 1))

    def test_ordering_12_a_structured_owner_restart_clears_running_subagents(self):
        from lib.control.session_hub import Hub
        from lib.control.session_store import SessionStore
        sid = self.hub.launch(project=str(self.project), prompt='Review notes', name='Notes',
                              harness='claude', transport='structured')['session_id']
        with SessionStore(self.config) as sessions, sessions.db.transaction(write=True) as c:
            c.execute('UPDATE managed_sessions SET native_id=? WHERE session_id=?', ('worker-conv', sid))
        worker = Hub(self.config, env=dict(self.env, ASHA_MANAGED_SESSION_ID=sid), tmux=self.tmux)
        worker.proc_root = self.proc
        self.enterContext(mock.patch.object(worker, 'managed_actor', side_effect=lambda: worker.get(sid)))
        worker.observe('subagent-started', native_id='worker-conv', agent_id='a1', agent_type='Explore',
                       emitted_at=self.T0 + 1)
        # The owner died and a new one resumed the conversation in the same generation.
        worker.observe('session-start', native_id='worker-conv', source='resume', emitted_at=self.T0 + 5)
        view = session_helpers.present(self.hub.get(sid).get('helper_log'), harness='claude', runs=[],
                                       subagents_live=True)
        self.assertEqual((view['subagents']['running'], view['started']), (0, 1))
        worker.observe('subagent-started', native_id='worker-conv', agent_id='a2', agent_type='Plan',
                       emitted_at=self.T0 + 6)
        worker.observe('session-ended', native_id='worker-conv', emitted_at=self.T0 + 7)
        view = session_helpers.present(self.hub.get(sid).get('helper_log'), harness='claude', runs=[],
                                       subagents_live=True)
        self.assertEqual((view['subagents']['running'], view['started']), (0, 2))

    # E: attribution only when identity is established.

    def test_ordering_14_an_unreadable_process_under_the_pane_reads_unknown(self):
        sid, _ = self.started_room()
        self.process(2400, ['claude', '-p', 'x'], at=5000.0)   # under the pane, no marker readable
        Path(self.proc, '2400', 'environ').unlink()
        shown = self.helpers(sid)
        self.assertIsNone(shown['runs']['running'])
        self.assertEqual((shown['label'], shown['started']), ('', 0))

    # C: a close never waits on observation.

    def slow_close(self, *, scan=False, tmux=False):
        import threading
        sid, marker = self.started_room()
        self.process(2500, ['codex', 'exec', 'x'], at=5000.0, parent=1, env=marker)
        release = threading.Event()
        self.addCleanup(release.set)
        real_scan, real_facts = session_helpers.scan, self.tmux.pane_facts
        deadlines = []

        def slow_scan(root='/proc'):
            release.wait(3)
            return real_scan(root)

        def slow_facts(pane, **options):
            deadlines.append(options.get('deadline_seconds'))
            release.wait(3)
            return real_facts(pane)
        patches = [mock.patch('lib.control.session_hub.close_room', return_value={'killed': True})]
        if scan:
            patches.append(mock.patch.object(session_helpers, 'scan', side_effect=slow_scan))
        if tmux:
            patches.append(mock.patch.object(self.tmux, 'pane_facts', side_effect=slow_facts))
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            begun = time.monotonic()
            closed = self.hub.stop(sid, close=True)
            elapsed = time.monotonic() - begun
        return closed, elapsed, deadlines

    def test_ordering_15_a_close_with_a_slow_process_table_proceeds_within_a_second(self):
        closed, elapsed, _ = self.slow_close(scan=True)
        self.assertLess(elapsed, 1.8)
        self.assertEqual(closed['lifecycle'], 'closed')
        self.assertIn('helpers could not be read', closed['helpers_at_close']['note'])

    def test_ordering_15_a_close_with_a_slow_tmux_proceeds_within_a_second(self):
        closed, elapsed, deadlines = self.slow_close(tmux=True)
        self.assertLess(elapsed, 1.8)
        self.assertEqual(closed['lifecycle'], 'closed')
        self.assertIn('helpers could not be read', closed['helpers_at_close']['note'])
        self.assertTrue(deadlines and all(d is not None and d <= 1.0 for d in deadlines), deadlines)


if __name__ == '__main__':
    unittest.main()


class UnattendedCopilotWorkerHelperTests(unittest.TestCase):
    """An unattended Copilot worker's pane runs ``copilot --prompt=BRIEF``, the shape of a direct run."""

    setUp = HubHelperTests.setUp
    process = HubHelperTests.process

    def test_its_own_copilot_process_is_never_a_helper_and_a_run_under_its_pane_is(self):
        from lib.control import hub_cli
        from lib.control.session_hub import Hub
        self.hub.env.update(ASHA_COPILOT_CMD='/usr/bin/true', COPILOT_HOME=str(Path(self.proc, 'copilot-home')))
        sid = self.hub.launch(project=str(self.project), prompt='Trim the games', name='Worker copilot',
                              harness='copilot')['session_id']
        marker = {'ASHA_HUB_SESSION_ID': sid}
        # The pane's process (pid 1234) is the worker's own copilot: bin/asha execs it with
        # the launch's flags, and the brief the respawn carried encoded comes last.
        respawned = self.tmux.respawned[-1][1]
        launcher = next(i for i, arg in enumerate(respawned) if arg.endswith('/bin/asha'))
        own = ['/n/bin/copilot', *respawned[launcher + 2:], base64.b64decode(respawned[launcher - 1]).decode()]
        self.assertEqual(session_helpers.classify_argv(own), 'copilot')
        _write_proc(self.proc, 1234, 1, 5 * self.tick, own, marker)
        session_helpers.clear_scan_cache()
        alone = self.hub.show(sid)
        self.assertEqual(alone['reason'], 'Copilot prompt-mode run in progress')
        self.assertEqual((alone['helpers']['label'], alone['helpers']['started'], alone['helpers']['running']),
                         ('', 0, []))
        self.assertEqual(alone['helpers']['runs']['running'], 0)
        # Its shell starts two runs. Only the pane can give it the one that dropped the marker;
        # another copilot run is a helper like any other.
        _write_proc(self.proc, 1300, 1234, 6 * self.tick, ['bash', '-c', 'x'], marker)
        self.process(1301, ['/n/bin/node', '/n/bin/codex', 'exec', 'hi'], at=3000.0)
        self.process(1302, ['/n/bin/copilot', '-p', 'y'], at=3001.0, env=marker)
        shown = self.hub.show(sid)
        self.assertEqual(shown['helpers']['label'], '2 helpers (1 codex run, 1 copilot run)')
        self.assertEqual([entry['pid'] for entry in shown['helpers']['running']], [1301, 1302])
        self.assertEqual(shown['helpers']['started'], 2)
        self.enterContext(mock.patch.object(Hub, 'proc_root', self.proc))
        page = hub_cli.overview(self.config, env=self.hub.env, tmux=self.tmux)
        self.assertIn('0 need input; 2 helpers running', page['summary'])


class StoredTimestampTests(unittest.TestCase):
    """A helper record read back from the store may hold a time no clock can show."""

    def test_a_time_too_large_to_show_is_left_out_not_raised(self):
        from lib.control.session_presentation import helper_lines
        for stamp in (253402300800, 9.9e11, float('inf'), float('nan')):
            with self.subTest(stamp=stamp):
                row = {'helpers': {'label': '1 helper (1 subagent)', 'running': [
                    {'kind': 'subagent', 'type': 'general-purpose', 'started_at': stamp}]}}
                lines = helper_lines(row)
                self.assertIn('  general-purpose subagent', lines)
