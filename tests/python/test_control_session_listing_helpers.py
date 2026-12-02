"""A session stays listed while a helper it started is running (follow-up to #3, owner's decision 2026-12-02).

The default `session list`, the dashboard's current group and the overview's
"N helpers running" keep an open session that finished, or whose process
ended, while a helper it started still runs; it leaves by the existing rule
(#102) once the helper exits. Unknown never keeps a session listed.
"""
import time
import unittest
from unittest import mock

from lib.control import session_helpers
from lib.control.session_store import SessionStore
from tests.python import test_control_session_hub_helpers as hub_helpers


class ListedWhileHelpersRunTests(unittest.TestCase):
    # The #3 fixture, borrowed by attribute so its own tests are not collected twice.
    setUp = hub_helpers.HubHelperTests.setUp
    room = hub_helpers.HubHelperTests.room
    process = hub_helpers.HubHelperTests.process
    exits = hub_helpers.HubHelperTests.exits

    def finished_worker(self):
        """A structured worker whose only turn completed: by the #102 rule it leaves the default list."""
        sid = self.hub.launch(project=str(self.project), prompt='Review notes', name='Notes',
                              harness='claude', transport='structured')['session_id']
        with SessionStore(self.config) as sessions:
            generation = sessions.claim_owner(sid)['generation']
            turn = sessions.claim_turn(sid, generation)['turn_id']
            sessions.observe(sid, generation, turn, 'completed', {'summary': 'Reviewed'})
            sessions.finish(sid, generation, turn, success=True)
            with sessions.db.transaction(write=True) as c:
                c.execute('UPDATE managed_sessions SET owner_pid=NULL,owner_identity=NULL WHERE session_id=?', (sid,))
        return sid

    def listed_ids(self):
        session_helpers.clear_scan_cache()
        return [row['session_id'] for row in self.hub.list()['rows']]

    def test_a_finished_worker_stays_listed_while_its_run_runs_then_leaves(self):
        sid = self.finished_worker()
        self.assertEqual(self.hub.show(sid)['activity'], 'finished')
        self.assertNotIn(sid, self.listed_ids())
        self.process(2301, ['claude', '-p', 'x'], at=time.time(), parent=1, env={'ASHA_MANAGED_SESSION_ID': sid})
        self.assertIn(sid, self.listed_ids())
        row = next(r for r in self.hub.list()['rows'] if r['session_id'] == sid)
        self.assertEqual((row['group'], row['helpers']['label']), ('current', '1 helper (1 claude run)'))
        self.exits(2301)
        self.assertNotIn(sid, self.listed_ids())

    def test_the_overview_counts_a_finished_workers_running_helper(self):
        from lib.control import hub_cli
        from lib.control.session_hub import Hub
        self.enterContext(mock.patch.object(Hub, 'proc_root', self.proc))
        sid = self.finished_worker()
        self.process(2302, ['codex', 'exec', 'y'], at=time.time(), parent=1, env={'ASHA_MANAGED_SESSION_ID': sid})
        session_helpers.clear_scan_cache()
        page = hub_cli.overview(self.config, env=self.env, tmux=self.tmux)
        self.assertIn('; 1 helper running', page['summary'])
        self.assertIn(sid, [r['session_id'] for r in page['rows']])

    def test_unknown_helpers_never_keep_a_finished_worker_listed(self):
        sid = self.finished_worker()
        self.process(2303, ['claude', '-p', 'x'], at=time.time(), parent=1, env={'ASHA_MANAGED_SESSION_ID': sid})
        with mock.patch.object(session_helpers, 'scan', return_value=None):
            self.assertNotIn(sid, self.listed_ids())
        with mock.patch.object(session_helpers, 'within', return_value=(False, None)):
            self.assertNotIn(sid, self.listed_ids())

    def test_a_subagent_left_running_in_the_record_never_pins_a_finished_worker(self):
        # A finished worker's provider has exited, so no subagent of it runs; a lost
        # SessionEnd hook must not keep the row listed forever.
        from lib.control.session_hub import Hub
        sid = self.finished_worker()
        worker = Hub(self.config, env=dict(self.env, ASHA_MANAGED_SESSION_ID=sid), tmux=self.tmux)
        self.enterContext(mock.patch.object(worker, 'managed_actor', side_effect=lambda: worker.get(sid)))
        with SessionStore(self.config) as sessions, sessions.db.transaction(write=True) as c:
            c.execute('UPDATE managed_sessions SET native_id=? WHERE session_id=?', ('worker-conv', sid))
        worker.observe('subagent-started', native_id='worker-conv', agent_id='a1', agent_type='Explore')
        self.assertNotIn(sid, self.listed_ids())

    def test_a_terminal_session_whose_pane_ended_stays_current_while_its_run_runs(self):
        sid, marker = self.room()
        self.process(2304, ['codex', 'exec', 'x'], at=time.time(), parent=1, env=marker)
        self.tmux.dead = True
        session_helpers.clear_scan_cache()
        row = self.hub.show(sid)
        self.assertEqual((row['process_state'], row['group']), ('ended', 'current'))
        self.assertEqual(row['helpers']['label'], '1 helper (1 codex run)')
        # Its keys stay those of an ended session: nothing to stop or send to.
        from lib.control.session_keys import row_keys
        self.assertEqual(row_keys(row)[:2], ['x close', 'r resume'])
        # A wait for an ended session still matches it.
        from lib.control.session_wait import states_of
        self.assertIn('ended', states_of(row))
        self.exits(2304)
        session_helpers.clear_scan_cache()
        self.assertEqual(self.hub.show(sid)['group'], 'ended')

    def test_a_closed_session_leaves_the_list_whatever_still_runs(self):
        sid, marker = self.room()
        self.process(2305, ['claude', '-p', 'x'], at=time.time(), parent=1, env=marker)
        with mock.patch('lib.control.session_hub.close_room', return_value={'killed': True}):
            closed = self.hub.stop(sid, close=True)
        self.assertEqual(closed['helpers_at_close']['note'], 'Closed with 1 helper (1 claude run) running')
        self.assertNotIn(sid, self.listed_ids())
