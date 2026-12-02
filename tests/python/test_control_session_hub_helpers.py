"""The helpers a hub session starts, on its row (#3): observation only."""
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
        self.hub.observe('tool-started', native_id='conv', command='codex exec -m o9 "hi"', tool_id='toolu_1')
        # Mentions never count.
        self.hub.observe('tool-started', native_id='conv', command='grep -n "codex exec" notes.md', tool_id='toolu_2')
        self.hub.observe('tool-started', native_id='conv', command='claude --version', tool_id='toolu_3')
        self.process(1301, ['/n/bin/node', '/n/bin/codex', 'exec', '-m', 'o9', 'hi'], at=time.time() + 0.5)
        shown = self.helpers(sid)
        self.assertEqual(shown['label'], '2 helpers (1 subagent, 1 codex run)')
        self.assertEqual(shown['started'], 2)
        self.assertEqual([(e['kind'], e.get('type') or e.get('harness')) for e in shown['running']],
                         [('subagent', 'general-purpose'), ('run', 'codex')])
        self.assertEqual(shown['by_kind'], [dict(kind='subagent', type='general-purpose', count=1),
                                            dict(kind='run', harness='codex', model='o9', count=1)])
        listed = next(r for r in self.hub.list()['rows'] if r['session_id'] == sid)
        self.assertEqual(listed['helpers']['label'], shown['label'])
        # The turn ends; the subagent ended, the run outlives the turn.
        self.hub.observe('subagent-stopped', native_id='conv', agent_id='a1', agent_type='general-purpose')
        self.hub.observe('turn-stopped', native_id='conv', subagents=[])
        after = self.hub.show(sid)
        self.assertEqual(after['activity'], 'idle')
        self.assertEqual(self.helpers(sid)['label'], '1 helper (1 codex run)')
        # Seen again, the bound process is not counted twice; once it exits the row is quiet.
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
                             ('subagent-stopped', dict(agent_id='a1', agent_type='Explore')),
                             ('tool-started', dict(command='claude -p hi', tool_id='toolu_9'))):
            with self.subTest(event=event), self.assertRaisesRegex(StoreError, 'another native conversation'):
                self.hub.observe(event, native_id='nested', **extra)
        self.assertEqual(self.helpers(sid)['started'], 0)

    def test_a_run_no_hook_reported_counts_once_when_seen(self):
        sid, marker = self.room()
        # A script the session ran started it; the process carries the Room's marker.
        self.process(1400, ['claude', '-p', '--model', 'haiku', 'x'], at=3000.0, parent=1, env=marker)
        first = self.helpers(sid)
        self.assertEqual((first['label'], first['started']), ('1 helper (1 claude run)', 1))
        self.assertEqual(first['by_kind'], [dict(kind='run', harness='claude', model='haiku', count=1)])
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
        self.assertEqual((shown['label'], shown['started']), ('', 0))
        self.assertEqual(self.helpers(sid)['started'], 1)
        # A close that cannot read the pane names no run as running at it.
        with mock.patch.object(self.hub, '_pane_pid', return_value=None), \
                mock.patch('lib.control.session_hub.close_room', return_value={'killed': True}):
            self.assertNotIn('helpers_at_close', self.hub.stop(sid, close=True))

    def test_a_room_whose_pane_ended_still_names_a_run_outliving_it(self):
        sid, marker = self.room()
        self.process(1800, ['codex', 'exec', 'x'], at=5000.0, parent=1, env=marker)
        self.tmux.dead = True
        with mock.patch('lib.control.session_hub.close_room',
                        return_value={'killed': False, 'observed_detail': 'harness process exited'}):
            closed = self.hub.stop(sid, close=True)
        self.assertIn('1 helper (1 codex run) still running after it (pid 1800)', closed['helpers_at_close']['note'])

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
                              ('tool-completed', dict(command='claude -p hi')),
                              ('prompt-submitted', dict(subagents=[])),
                              ('subagent-stopped', dict(command='claude -p hi', agent_id='a1'))):
            with self.subTest(event=event, kwargs=kwargs), self.assertRaises(StoreError):
                self.hub.observe(event, native_id='conv', **kwargs)
        # A worker report never carries helper evidence: only hooks do.
        for kwargs in (dict(command='claude -p hi'), dict(agent_id='a1'), dict(subagents=[])):
            with self.subTest(report=kwargs), self.assertRaisesRegex(StoreError, 'helper evidence comes from hooks'):
                self.hub.observe(None, state='working', body='x', **kwargs)

    def test_a_harness_without_a_subagent_seam_reads_unknown(self):
        sid, _ = self.room('codex')
        shown = self.helpers(sid)
        self.assertIsNone(shown['subagents']['running'])
        self.assertIn('unknown', shown['subagents']['detail'])
        self.assertEqual(shown['runs']['running'], 0)
        # Its shell-command hook is not read for run starts: only Claude's is proven.
        self.hub.observe('tool-started', native_id='conv', command='claude -p hi', tool_id='toolu_c1')
        self.assertEqual((self.helpers(sid)['started'], self.helpers(sid)['by_kind']), (0, []))
        # A Codex run under the pane is still seen in the process table.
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
        self.assertIn('1 helper (1 codex run) still running', closed['helpers_at_close']['note'])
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

    def test_a_run_ending_with_its_room_is_not_reported_as_outliving_it(self):
        # Killing the Room hangs its runs up; one still exiting a moment later
        # must not read as a survivor. The close looks again, briefly.
        sid, marker = self.room()
        self.hub.observe('session-start', native_id='conv', source='startup')
        self.process(1700, ['claude', '-p', 'hi'], at=5000.0, env=marker)
        pauses = []

        def pause(seconds):
            if not pauses:
                self.exits(1700)
            pauses.append(seconds)
        with mock.patch('lib.control.session_hub.close_room', return_value={'killed': True}), \
                mock.patch('lib.control.session_hub._settle_pause', side_effect=pause):
            closed = self.hub.stop(sid, close=True)
        self.assertEqual(closed['helpers_at_close']['label'], '1 helper (1 claude run)')
        self.assertEqual(closed['helpers_at_close']['still_running'], 0)
        self.assertNotIn('still running after it', closed['helpers_at_close']['note'])
        self.assertTrue(pauses and sum(pauses) <= 1.0, pauses)

    def test_the_bridge_verb_carries_helper_evidence(self):
        from lib.control import hub_cli
        sid, _ = self.room()
        env = dict(self.env, ASHA_HUB_SESSION_ID=sid, ASHA_HUB_GENERATION='1')

        def event(args, stdin=None, **extra):
            out = io.StringIO()
            with mock.patch.object(hub_cli, 'Hub', return_value=self.hub), contextlib.redirect_stdout(out), \
                    mock.patch('sys.stdin', io.TextIOWrapper(io.BytesIO((stdin or '').encode()))):
                self.assertEqual(hub_cli.dispatch(['event', '--native-id', 'conv'] + args,
                                                  env=dict(env, **extra)), 0)
            return out.getvalue()

        event(['--event', 'session-start', '--source', 'startup'])
        event(['--event', 'subagent-started', '--agent-id', 'a1', '--agent-type', 'Explore'])
        event(['--event', 'tool-started', '--tool-id', 'toolu_1'], stdin='cd x && claude -p --model haiku hi',
              ASHA_HOOK_COMMAND_STDIN='1')
        log = self.hub.get(sid)['helper_log']
        self.assertEqual((log['started'], sorted(log['kinds'])), (2, ['run:claude:haiku', 'subagent:Explore']))
        self.assertEqual(log['runs'][0]['tool'], 'toolu_1')
        self.assertEqual(event(['--event', 'turn-stopped', '--subagents', 'a1=Explore,a7=Plan']).strip(), '{}')
        self.assertEqual(sorted(self.hub.get(sid)['helper_log']['subagents']), ['a1', 'a7'])
        event(['--event', 'turn-stopped', '--subagents', 'none'])
        self.assertEqual(self.hub.get(sid)['helper_log']['subagents'], {})
        # Malformed evidence is a rejected report, never an error the hook sees.
        self.assertEqual(event(['--event', 'subagent-started', '--agent-id', 'bad id']).strip(), '{}')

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
        worker.observe('tool-started', native_id='worker-conv', command='opencode run -m p/m hi', tool_id='t1')
        # A nested run inside the worker reports its own conversation: refused.
        with self.assertRaisesRegex(StoreError, 'another native conversation'):
            worker.observe('subagent-started', native_id='nested', agent_id='a2', agent_type='Plan')
        # The observed axis belongs to the structured stream, never to these hooks.
        for event in ('prompt-submitted', 'session-start', 'permission-requested'):
            with self.subTest(event=event), self.assertRaisesRegex(StoreError, 'helper'):
                worker.observe(event, native_id='worker-conv')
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


if __name__ == '__main__':
    unittest.main()
