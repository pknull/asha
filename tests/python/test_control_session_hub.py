import contextlib
import io
import unittest
import os
import json
import shutil
import sys
import time
import uuid
from unittest import mock

from lib.control.config import load_config
from lib.control.store import StoreError
from tests.python import test_control_rooms as rooms_fixture


class SessionHubTests(unittest.TestCase):
    def setUp(self):
        rooms_fixture.RoomTests.setUp(self)
        self.addCleanup(self.temp.cleanup)
        self.config = load_config(self.env)
        from lib.control.session_hub import Hub
        self.hub = Hub(self.config, env=self.env, tmux=self.tmux)
        self.owner_start = self.enterContext(mock.patch(
            'lib.control.sessions.ensure_owners',
            return_value={'managed_sessions': 1, 'owners_started': 1}))

    def launch(self, **changes):
        return self.hub.launch(project=str(self.project), prompt='Trim the games',
                               name='Termart cleanup', harness='claude', **changes)

    def test_show_does_not_resolve_a_hub_sessions_own_room(self):
        # #127: `list` never shows a hub session's internal Room, so `show` must not either.
        from lib.control import hub_cli
        row = self.launch()
        with mock.patch.object(hub_cli, 'Hub', return_value=self.hub):
            self.assertIsNone(hub_cli.dispatch(['show', row['room_id'], '--json'], env=self.env))

    def test_launch_is_project_bound_without_initiative_and_idempotent(self):
        row = self.launch()
        self.assertEqual(row['profile'], 'worker')
        self.assertEqual(row['transport'], 'terminal')
        self.assertEqual(len(self.tmux.created), 1)
        env = self.tmux.created[0]['environment']
        self.assertEqual(env['ASHA_SESSION_PROFILE'], 'worker')
        self.assertEqual(env['ASHA_HUB_SESSION_ID'], row['session_id'])
        again = self.launch(session_id=row['session_id'])
        self.assertEqual(again['session_id'], row['session_id'])
        self.assertEqual(len(self.tmux.created), 1)
        with self.hub.database() as db, db.transaction() as c:
            self.assertIsNone(c.execute("SELECT 1 FROM sqlite_master WHERE name='managed_sessions'").fetchone())

    def test_worker_and_sandboxed_harness_sessions_cannot_launch_send_or_operate(self):
        # K4 (2026-10-05): a worker on any harness, or a non-chair Codex
        # session, could otherwise start an unsandboxed session or type into
        # another one. Refused before any tmux or record mutation.
        from lib.control.session_hub import Hub
        row = self.launch()
        messages = self.hub.messages(row['session_id'])
        callers = {
            'worker': dict(ASHA_SESSION_PROFILE='worker', ASHA_HARNESS='claude',
                           ASHA_HUB_SESSION_ID=row['session_id'], ASHA_HUB_GENERATION='1'),
            'codex room': dict(ASHA_SESSION_PROFILE='room', ASHA_HARNESS='codex',
                               ASHA_HUB_SESSION_ID=row['session_id'], ASHA_HUB_GENERATION='1'),
            'codex worker': dict(ASHA_SESSION_PROFILE='worker', ASHA_HARNESS='codex',
                                 ASHA_HUB_SESSION_ID=row['session_id'], ASHA_HUB_GENERATION='1'),
        }
        refusal = 'cannot perform session operator actions'
        for label, extra in callers.items():
            with self.subTest(label):
                hub = Hub(self.config, env=dict(self.env, **extra), tmux=self.tmux)
                created, respawned = len(self.tmux.created), len(self.tmux.respawned)
                with self.assertRaisesRegex(StoreError, refusal):
                    hub.launch(project=str(self.project), prompt='Escape', name='escape ' + label,
                               harness='claude')
                with self.assertRaisesRegex(StoreError, refusal):
                    hub.send(row['session_id'], 'Type this', key='escape-' + label)
                with self.assertRaisesRegex(StoreError, refusal):
                    hub.stop(row['session_id'])
                with self.assertRaisesRegex(StoreError, refusal):
                    hub.close(row['session_id'], force=True)
                with self.assertRaisesRegex(StoreError, refusal):
                    hub.resume(row['session_id'], prompt='Continue')
                self.assertEqual((len(self.tmux.created), len(self.tmux.respawned)), (created, respawned))
        self.assertEqual(self.hub.messages(row['session_id']), messages)
        self.assertEqual(self.hub.get(row['session_id'])['lifecycle'], row['lifecycle'])

    def test_unsandboxed_room_and_chair_may_still_launch(self):
        # K4: Claude, Copilot and OpenCode run unsandboxed with native
        # permissions, so the refusal adds nothing for their Room or chair.
        from lib.control.session_hub import Hub
        callers = {
            'claude room': dict(ASHA_SESSION_PROFILE='room', ASHA_HARNESS='claude'),
            'claude chair': dict(ASHA_SESSION_PROFILE='chair', ASHA_HARNESS='claude', ASHA_SEAT='1'),
            'opencode room': dict(ASHA_SESSION_PROFILE='room', ASHA_HARNESS='opencode'),
        }
        for label, extra in callers.items():
            with self.subTest(label):
                hub = Hub(self.config, env=dict(self.env, **extra), tmux=self.tmux)
                row = hub.launch(project=str(self.project), prompt='Trim the games',
                                 name='launch from ' + label, harness='claude')
                self.assertEqual(row['profile'], 'worker')
                message = hub.send(row['session_id'], 'Keep the clock', key='from-' + label)
                self.assertEqual(message['state'], 'queued')
                # The shared Room fake models one pane at a time.
                self.assertEqual(hub.close(row['session_id'], force=True)['lifecycle'], 'closed')

    def test_codex_chair_is_the_operator(self):
        # K4 chair correction: the chair is exempt on every harness. A Codex
        # chair reaches these verbs only through a sandbox escalation the Keeper
        # approves at the native prompt, which is consent, not an escape.
        from lib.control.session_hub import Hub
        hub = Hub(self.config, env=dict(self.env, ASHA_SESSION_PROFILE='chair',
                                        ASHA_HARNESS='codex', ASHA_SEAT='1'), tmux=self.tmux)
        row = hub.launch(project=str(self.project), prompt='Trim the games',
                         name='launch from codex chair', harness='claude')
        self.assertEqual(row['profile'], 'worker')
        self.assertEqual(hub.send(row['session_id'], 'Keep the clock', key='codex-chair')['state'], 'queued')
        hub.stop(row['session_id'])
        resumed = hub.resume(row['session_id'], prompt='Continue with my followup')
        self.assertEqual((resumed['session_id'], resumed['generation']), (row['session_id'], 2))
        self.assertEqual(hub.close(row['session_id'], force=True)['lifecycle'], 'closed')

    def test_queued_message_is_not_claimed_delivered(self):
        row = self.launch()
        message = self.hub.send(row['session_id'], 'Keep the clock', key='followup')
        self.assertEqual(message['state'], 'queued')
        # delivery/delivery_detail describe each call; the retained message is identical.
        retained = lambda value: {k: v for k, v in value.items() if not k.startswith('delivery')}
        again = self.hub.send(row['session_id'], 'Keep the clock', key='followup')
        self.assertEqual(retained(again), retained(message))
        self.assertEqual(message['delivery'], 'queued-until-read')
        self.assertEqual(again['delivery'], 'retained')
        with self.assertRaises(StoreError):
            self.hub.send(row['session_id'], 'Different', key='followup')
        self.assertEqual(len(self.tmux.respawned), 1)

    def test_missing_telemetry_does_not_stop_or_complete_work(self):
        row = self.launch()
        observed = self.hub.show(row['session_id'])
        self.assertEqual((observed['observed'], observed['activity']), ('launched', 'starting'))
        self.assertEqual(self.tmux.killed, [])

    def test_finished_process_exit_is_distinct_from_unreported_exit(self):
        row = self.launch()
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(row['session_id'])):
            self.hub.observe(None, state='finished', body='Memory saved and work landed')
        self.tmux.sessions.clear()
        ended = self.hub.show(row['session_id'])
        self.assertEqual(ended['process_state'], 'ended')
        self.assertEqual(ended['next_step'], 'Done: close record')
        self.assertEqual(ended['group'], 'ended')
        self.assertIsNone(ended['memory_saved_at'], 'worker prose cannot manufacture a save receipt')
        self.hub._update(row['session_id'], report=None)
        unreported = self.hub.show(row['session_id'])
        self.assertEqual(unreported['next_step'], 'Ended unreported: check work')

    def test_dashboard_save_uses_current_receipt_and_force_close_keeps_it_visible(self):
        from lib.control.session_closure import memory_v2
        row = self.launch(profile='room')
        with mock.patch.dict(os.environ, {'ASHA_HUB_SESSION_ID': row['session_id']}), mock.patch(
                'lib.control.session_publication.publication_actor', return_value=(self.hub, row)):
            memory_v2.publish(self.project, memory_v2.ACTIVE_TEMPLATE, memory_v2.DECISIONS_TEMPLATE)
        shown = self.hub.show(row['session_id'])
        self.assertIsNotNone(shown['memory_saved_at'])
        closed = self.hub.close(row['session_id'], force=True)
        self.assertTrue(closed['reason'].startswith('Closed, saved '), closed['reason'])
        # D8: a later assignment in the same generation keeps the save time visible.
        self.hub._update(row['session_id'], assignment_epoch='later-assignment')
        self.assertIsNotNone(self.hub.show(row['session_id'])['memory_saved_at'])

    def test_close_missing_session_preserves_record_and_messages(self):
        row = self.launch()
        self.hub.send(row['session_id'], 'Retain me', key='one')
        self.tmux.sessions.clear()
        self.hub.request_close(row['session_id'], wait=60)
        self.assertEqual(self.hub.get(row['session_id'])['lifecycle'], 'closed')
        self.assertEqual(len(self.hub.messages(row['session_id'])), 1)
        # No agent was left to ask: closed at once, unsaved, and off the default page.
        self.assertEqual(self.hub.show(row['session_id'])['reason'], 'Closed, unsaved')
        self.assertEqual(self.hub.list()['rows'], [])

    def test_stop_keeps_history_and_resume_keeps_session_identity(self):
        row = self.launch()
        self.hub._update(row['session_id'], background_tasks=3)
        self.hub.stop(row['session_id'])
        resumed = self.hub.resume(row['session_id'], prompt='Continue with my followup')
        self.assertIsNone(self.hub.get(row['session_id']).get('background_tasks'))
        self.assertEqual(resumed['session_id'], row['session_id'])
        self.assertEqual(resumed['generation'], 2)
        self.assertNotEqual(resumed['room_id'], row['room_id'])

    def test_close_refuses_reused_pane(self):
        row = self.launch()
        self.tmux.session_identity = '$99'
        with self.assertRaises(ValueError):
            self.hub.request_close(row['session_id'], wait=60)
        self.assertEqual(self.hub.get(row['session_id'])['lifecycle'], 'open')
        self.assertEqual(self.tmux.killed, [])

    # #140: after a host reboot the tmux server is gone, or a new one handed the
    # recorded IDs to a foreign session. Stop records the row stopped and kills
    # nothing; resume then reuses the captured native conversation.
    NATIVE = 'dea1fa2e-49d2-421a-be8e-4647d06680a8'
    NO_SERVER = rooms_fixture.RoomTests.NO_SERVER

    def _orphan(self, *, resumed_before, reused):
        sid = self.launch()['session_id']
        if resumed_before:
            self.hub.stop(sid)
            self.tmux.next_ids = [('%43', '$8')]
            self.assertEqual(self.hub.resume(sid, prompt='Carry on')['generation'], 2)
            # That stop killed the row's own live pane; count kills from the reboot.
            self.assertEqual(self.tmux.killed, ['$7'])
            self.tmux.killed.clear()
            self.tmux.kill_attempts.clear()
        self.hub._update(sid, native_id=self.NATIVE)
        self.tmux.sessions.clear()
        self.tmux.session_options.clear()
        self.tmux.pane_options.clear()
        if reused:
            # The Keeper's own terminal now holds the recorded pane and session IDs.
            self.tmux.sessions.add('0')
            self.tmux.session_names = {self.tmux.session_identity: '0'}
        else:
            self.tmux.server_error = self.NO_SERVER
        self._reboot_now()
        self.tmux.next_ids = [('%50', '$20')]
        return self.hub.get(sid)

    def _reboot_now(self):
        """The host booted now: every Room created so far predates it."""
        self.enterContext(mock.patch('lib.control.rooms._boot_time', return_value=time.time()))

    def _assert_resumed(self, before, resumed):
        self.assertEqual(resumed['lifecycle'], 'open')
        self.assertEqual(resumed['generation'], before['generation'] + 1)
        self.assertEqual(resumed['room_history'], before['room_history'] + [before['room_id']])
        self.assertEqual(resumed['native_id'], self.NATIVE)
        self.assertIn(self.NATIVE, self.tmux.respawned[-1][1])
        self.assertEqual(self.tmux.kill_attempts, [])

    def _stop_then_resume(self, before):
        stopped = self.hub.stop(before['session_id'])
        self.assertEqual(stopped['lifecycle'], 'stopped')
        self.assertIn('nothing was killed', stopped['reason'])
        self.assertEqual(self.tmux.kill_attempts, [])
        return self.hub.resume(before['session_id'], prompt='Continue after the reboot')

    def test_reboot_reused_ids_generation_one_resumes_directly(self):
        before = self._orphan(resumed_before=False, reused=True)
        resumed = self.hub.resume(before['session_id'], prompt='Continue after the reboot')
        self._assert_resumed(before, resumed)
        self.assertIn('0', self.tmux.sessions)

    def test_reboot_without_server_generation_one_stops_then_resumes(self):
        before = self._orphan(resumed_before=False, reused=False)
        self._assert_resumed(before, self._stop_then_resume(before))

    def test_reboot_reused_ids_after_one_resume_stops_then_resumes(self):
        before = self._orphan(resumed_before=True, reused=True)
        self.assertEqual(len(before['room_history']), 1)
        self._assert_resumed(before, self._stop_then_resume(before))
        self.assertIn('0', self.tmux.sessions)

    def test_reboot_without_server_after_one_resume_resumes_directly(self):
        before = self._orphan(resumed_before=True, reused=False)
        resumed = self.hub.resume(before['session_id'], prompt='Continue after the reboot')
        self._assert_resumed(before, resumed)

    def test_absent_socket_in_this_boot_refuses_stop_and_resume(self):
        # The socket file may be gone while the server and the harness still
        # run; a resume here would start a second harness on the conversation.
        sid = self.launch()['session_id']
        self.tmux.server_error = self.NO_SERVER
        with self.assertRaisesRegex(ValueError, 'ownership is unavailable'):
            self.hub.stop(sid)
        with self.assertRaisesRegex(ValueError, 'stop the previous session'):
            self.hub.resume(sid, prompt='Continue')
        self.assertEqual(self.hub.get(sid)['lifecycle'], 'open')
        self.assertEqual(self.hub.get(sid)['generation'], 1)
        self.assertEqual(self.tmux.kill_attempts, [])
        self.assertEqual(len(self.tmux.created), 1)

    def test_reused_ids_in_this_boot_refuse_stop_and_resume(self):
        sid = self.launch()['session_id']
        other = '65ec305e-f3fe-47e1-8b97-b8c77c3087d7'
        self.tmux.sessions = {'asha-room-65ec305e'}
        self.tmux.session_names = {self.tmux.session_identity: 'asha-room-65ec305e'}
        self.tmux.session_options = {('asha-room-65ec305e', rooms_fixture.SESSION_ROOM_OPTION): other}
        self.tmux.pane_options = {(self.tmux.pane_id, rooms_fixture.PANE_ROOM_OPTION): other}
        with self.assertRaisesRegex(ValueError, 'ownership mismatch'):
            self.hub.stop(sid)
        with self.assertRaisesRegex(ValueError, 'stop the previous session'):
            self.hub.resume(sid, prompt='Continue')
        self.assertEqual(self.hub.get(sid)['lifecycle'], 'open')
        self.assertEqual(self.tmux.kill_attempts, [])
        self.assertEqual(len(self.tmux.created), 1)

    def test_stop_whose_kill_outcome_is_unknown_claims_no_kill_either_way(self):
        sid = self.launch()['session_id']
        self.tmux.before_kill = self.tmux.sessions.clear
        stopped = self.hub.stop(sid)
        self.assertEqual(stopped['lifecycle'], 'stopped')
        self.assertNotIn('nothing was killed', stopped['reason'])

    def test_room_resumed_first_after_reboot_takes_ids_another_row_records(self):
        # The live ordering: life resumed first and its new Room took the IDs
        # BRIAR's record still named. BRIAR must recover without touching it.
        briar = self.launch()
        self.tmux.next_ids = [('%43', '$8')]
        life = self.launch()
        self.tmux.sessions.clear()
        self.tmux.session_options.clear()
        self.tmux.pane_options.clear()
        self.tmux.session_names.clear()
        self._reboot_now()
        self.tmux.next_ids = [('%42', '$7')]
        self.assertEqual(self.hub.resume(life['session_id'], prompt='Continue')['generation'], 2)
        self.assertEqual(self.hub.show(life['session_id'])['process_state'], 'live')
        stopped = self.hub.stop(briar['session_id'])
        self.assertEqual(stopped['lifecycle'], 'stopped')
        self.assertIn('nothing was killed', stopped['reason'])
        self.assertEqual(self.tmux.kill_attempts, [])
        self.assertEqual(self.tmux.sent, [])
        self.assertEqual(self.hub.show(life['session_id'])['process_state'], 'live')
        self.tmux.next_ids = [('%44', '$9')]
        resumed = self.hub.resume(briar['session_id'], prompt='Continue after the reboot')
        self.assertEqual(resumed['generation'], 2)
        self.assertEqual(resumed['room_history'], [briar['room_id']])
        self.assertEqual(self.tmux.killed, [])

    def test_repeated_friendly_names_create_distinct_sessions(self):
        first = self.launch()
        # The shared Room fake models one pane at a time; a graceful close would
        # leave the first agent running, so end it explicitly.
        self.hub.close(first['session_id'], force=True)
        second = self.launch()
        self.assertEqual(first['name'], second['name'])
        self.assertNotEqual(first['session_id'], second['session_id'])
        self.assertEqual(len(self.tmux.created), 2)

    def test_explicit_result_survives_report_command_hooks(self):
        row = self.launch()
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(row['session_id'])):
            self.hub.observe(None, state='finished', body='Games removed')
            for event in ('tool-completed', 'turn-stopped', 'session-ended'):
                self.hub.observe(event)
            retained = self.hub.show(row['session_id'])
            self.assertEqual(retained['activity'], 'finished')
            self.assertEqual(retained['result'], 'Games removed')
            self.hub.observe('prompt-submitted')
            self.assertEqual(self.hub.show(row['session_id'])['activity'], 'working')

    def test_explicit_question_survives_report_command_hooks(self):
        row = self.launch()
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(row['session_id'])):
            self.hub.observe(None, state='needs-input', body='Keep the clock?')
            self.hub.observe('tool-completed')
            self.hub.observe('turn-stopped')
        self.assertEqual(self.hub.show(row['session_id'])['question'], 'Keep the clock?')
        self.assertEqual(self.hub.show(row['session_id'])['activity'], 'needs-input')

    def test_native_permission_clears_after_tool_completion(self):
        row = self.launch()
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(row['session_id'])):
            self.hub.observe('permission-requested')
            self.assertEqual(self.hub.show(row['session_id'])['activity'], 'needs-input')
            self.hub.observe('tool-completed')
            self.assertEqual(self.hub.show(row['session_id'])['activity'], 'working')
            self.hub.observe('turn-stopped')
            self.assertEqual(self.hub.show(row['session_id'])['activity'], 'idle')

    def test_stop_with_background_work_outstanding_is_not_idle(self):
        row = self.launch()
        sid = row['session_id']
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid)):
            self.hub.observe('prompt-submitted')
            self.hub.observe('turn-stopped', background_tasks=2)
            waiting = self.hub.show(sid)
            self.assertEqual((waiting['activity'], waiting['native_activity']), ('working', 'working'))
            self.assertEqual(waiting['background_tasks'], 2)
            self.assertIn('2 background task(s)', waiting['reason'])
            self.assertEqual(waiting['next_step'], 'Working: background tasks')
            # A long suite outlives the five-minute staleness rule: the Stop
            # payload proved a wake-up is still owed, so it is not demoted,
            # up to a bound: an unproven wake-up cannot hold the row forever.
            from lib.control.session_hub import BACKGROUND_WAIT_SECONDS
            self.hub._update(sid, native_observed_at=time.time() - 3600)
            self.assertEqual(self.hub.show(sid)['activity'], 'working')
            late = time.time() - BACKGROUND_WAIT_SECONDS - 60
            self.hub._update(sid, native_observed_at=late)
            self.assertEqual(self.hub.show(sid)['activity'], 'unknown')
            # A worker report is the report axis: it never touches the observed one.
            self.hub.observe(None, state='working', body='Still testing')
            self.assertEqual(self.hub.get(sid).get('background_tasks'), 2)
            self.hub.observe('turn-stopped', background_tasks=2)
            # The wake-up turn's own Stop with nothing outstanding is idle.
            self.hub.observe('tool-started')
            self.assertIsNone(self.hub.get(sid).get('background_tasks'))
            self.hub.observe('tool-completed')
            self.hub.observe('turn-stopped', background_tasks=0)
            idle = self.hub.show(sid)
            self.assertEqual(idle['activity'], 'idle')
            self.assertIsNone(idle.get('background_tasks'))
            self.hub.observe('turn-stopped', background_tasks=1)
            self.hub.observe('session-ended')
            self.assertEqual(self.hub.get(sid)['native_activity'], 'exited')
            with self.assertRaises(StoreError):
                self.hub.observe('turn-stopped', background_tasks=-1)

    def test_explicit_input_state_without_text_survives_its_own_hooks(self):
        row = self.launch()
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(row['session_id'])):
            self.hub.observe(None, state='needs-input')
            self.hub.observe('tool-completed')
            self.hub.observe('turn-stopped')
        self.assertEqual(self.hub.show(row['session_id'])['activity'], 'needs-input')

    def test_report_does_not_overwrite_successor_generation(self):
        row = self.launch()
        self.hub.stop(row['session_id'])
        self.hub.resume(row['session_id'], prompt='Continue')
        with mock.patch.object(self.hub, 'actor', return_value=row), self.assertRaisesRegex(StoreError, 'stale'):
            self.hub.observe(None, state='finished', body='Old result')
        self.assertIsNone(self.hub.get(row['session_id'])['result'])

    def test_reports_take_their_session_from_the_environment_only(self):
        # Hub decision (subtraction B2): no Room marker or process-ancestry
        # proof. The session comes from the environment; the generation and
        # lifecycle fences stop stale actors.
        row = self.launch()
        sid = row['session_id']
        self.hub.env.update(ASHA_HUB_SESSION_ID=sid, ASHA_HUB_GENERATION='1')
        unproven = AssertionError('the reporter proof consulted tmux or process ancestry')
        with mock.patch('lib.control.harness.caller_descends_from', side_effect=unproven), \
                mock.patch('lib.control.session_hub._owned_state', side_effect=unproven), \
                mock.patch('lib.control.session_hub.RoomStore', side_effect=unproven):
            self.hub.observe(None, state='finished', body='From the environment')
            self.hub.observe('prompt-submitted', native_id='thread-env')
        self.assertEqual(self.hub.get(sid)['result'], 'From the environment')
        self.hub.env['ASHA_HUB_GENERATION'] = '2'
        with self.assertRaisesRegex(StoreError, 'stale'):
            self.hub.observe(None, state='needs-input', body='From a successor label')
        self.hub.env['ASHA_HUB_GENERATION'] = '1'
        self.hub.stop(sid)
        with self.assertRaisesRegex(StoreError, 'stale'):
            self.hub.observe(None, state='needs-input', body='From a stopped session')
        self.hub.env['ASHA_HUB_SESSION_ID'] = 'not-a-session'
        with self.assertRaises(StoreError):
            self.hub.observe(None, state='needs-input', body='From no session')

    def test_a_session_start_rebinds_only_on_clear_or_after_the_bound_conversation_ended(self):
        # F6: with no ancestry proof, a nested `claude -p` in the pane reports
        # under this session's environment. Its SessionStart (startup) must not
        # take the binding; /clear does, and so does a start once the bound
        # conversation has ended.
        row = self.launch()
        sid = row['session_id']
        project = str(self.project.resolve())
        binding = lambda: self.hub.get(sid)['native_binding']['native_id']
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid)):
            self.hub.observe('prompt-submitted', native_id='thread-own', cwd=project)
            for source in ('startup', 'resume', 'compact', None):
                with self.subTest(source=source), \
                        self.assertRaisesRegex(StoreError, 'another native conversation'):
                    self.hub.observe('session-start', native_id='thread-nested', cwd=project, source=source)
            self.assertEqual(binding(), 'thread-own')
            self.assertEqual(self.hub.get(sid)['native_id'], 'thread-own')
            # A nested conversation's own end never releases the binding.
            with self.assertRaisesRegex(StoreError, 'another native conversation'):
                self.hub.observe('session-ended', native_id='thread-nested')
            with self.assertRaisesRegex(StoreError, 'another native conversation'):
                self.hub.observe('session-start', native_id='thread-nested', cwd=project, source='startup')
            self.hub.observe('session-start', native_id='thread-cleared', cwd=project, source='clear')
            self.assertEqual(binding(), 'thread-cleared')
            self.hub.observe('session-ended', native_id='thread-cleared')
            self.hub.observe('session-start', native_id='thread-after', cwd=project, source='startup')
            self.assertEqual(binding(), 'thread-after')
            with self.assertRaisesRegex(StoreError, 'source'):
                self.hub.observe('turn-stopped', native_id='thread-after', source='clear')

    def test_first_native_conversation_binds_the_generation(self):
        # A hook run by a shared Codex daemon, or any other conversation under
        # the same pane, inherits this session's identity (#100). The first
        # native conversation of a generation binds it; ordinary events from a
        # different conversation are refused whatever their cwd.
        row = self.launch()
        sid = row['session_id']
        project = self.project.resolve()
        (project / 'sub').mkdir(exist_ok=True)
        outside = self.root / 'elsewhere'
        outside.mkdir(exist_ok=True)
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid)):
            self.hub.observe('prompt-submitted', native_id='thread-own', cwd=str(project))
            for event, cwd in (('turn-stopped', str(project)), ('tool-started', None),
                               ('permission-requested', str(project / 'sub')), ('tool-completed', str(outside))):
                with self.subTest(event=event, cwd=cwd), \
                        self.assertRaisesRegex(StoreError, 'another native conversation'):
                    self.hub.observe(event, native_id='thread-foreign', cwd=cwd)
            current = self.hub.get(sid)
            self.assertEqual((current['native_activity'], current['native_id']), ('working', 'thread-own'))
            # The bound conversation may report from anywhere (Claude's hook
            # cwd follows Bash cd and EnterWorktree), or without an ID at all.
            self.hub.observe('tool-started', native_id='thread-own', cwd=str(outside))
            self.hub.observe('tool-completed', native_id='thread-own', cwd=str(outside))
            self.hub.observe('turn-stopped', cwd='relative/ignored')
            self.assertEqual(self.hub.get(sid)['native_activity'], 'idle')
            # An explicit new conversation (/clear, /new) rebinds inside the
            # project; a foreign SessionStart from another project does not.
            with self.assertRaisesRegex(StoreError, 'outside this session'):
                self.hub.observe('session-start', native_id='thread-far', cwd=str(outside), source='clear')
            self.hub.observe('session-start', native_id='thread-next', cwd=str(project / 'sub'), source='clear')
            with self.assertRaisesRegex(StoreError, 'another native conversation'):
                self.hub.observe('turn-stopped', native_id='thread-own')
            self.hub.observe('turn-stopped', native_id='thread-next')
            self.assertEqual(self.hub.get(sid)['native_id'], 'thread-next')
            with self.assertRaises(StoreError):
                self.hub.observe(None, state='working', cwd=str(outside))
        # Resume is a new generation: its first conversation binds afresh.
        self.hub.stop(sid)
        self.hub.resume(sid, prompt='Continue')
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid)):
            self.hub.observe('prompt-submitted', native_id='thread-resumed')
            self.assertEqual(self.hub.get(sid)['native_id'], 'thread-resumed')
            with self.assertRaisesRegex(StoreError, 'another native conversation'):
                self.hub.observe('turn-stopped', native_id='thread-next')

    def test_unbound_generation_refuses_a_foreign_first_event_from_outside(self):
        row = self.launch()
        outside = self.root / 'elsewhere'
        outside.mkdir(exist_ok=True)
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(row['session_id'])):
            with self.assertRaisesRegex(StoreError, 'outside this session'):
                self.hub.observe('turn-stopped', native_id='thread-foreign', cwd=str(outside))
            self.assertIsNone(self.hub.get(row['session_id'])['native_id'])
            self.hub.observe('session-start', native_id='thread-own', cwd=str(self.project.resolve()))
            self.assertEqual(self.hub.get(row['session_id'])['native_binding'],
                             {'generation': 1, 'native_id': 'thread-own'})

    def test_permission_request_shows_needs_input_with_its_request_text(self):
        # Answering a terminal approval through Control is out of scope (#101);
        # the request must still be visible in Control, not only in the pane.
        row = self.launch()
        text = 'Permission requested: Bash: make clean'
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(row['session_id'])):
            self.hub.observe('prompt-submitted', native_id='thread-own')
            self.hub.observe('permission-requested', native_id='thread-own', body=text)
        shown = self.hub.show(row['session_id'])
        self.assertEqual(shown['activity'], 'needs-input')
        self.assertEqual(shown['question'], text)
        self.assertIn('make clean', shown['reason'])
        self.assertEqual(shown['next_step'], 'Answer in terminal (attach)')

    def _stop_message(self, sid, message):
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid)):
            return self.hub.observe('turn-stopped', said=message)['last_said']['text']

    def test_last_said_password_label_before_tail_is_redacted(self):
        for password in ('orchidCopperNine', '"orchidCopperNine blueHiddenValue"'):
            with self.subTest(password=password):
                ending = password + ' '
                ending += ('ending ' * 40)[:240 - len(ending)]
                self.assertEqual(len(ending), 240)
                message = 'beginning ' * 65 + 'password: ' + ending
                stored = self._stop_message(self.launch()['session_id'], message)
                self.assertNotIn('orchidCopperNine', stored)
                self.assertNotIn('blueHiddenValue', stored)

    def test_last_said_token_prefix_before_tail_leaves_no_fragment(self):
        token = 'ghp_' + 'Ab3dE5gH7jK9mN2pQ4sT6vW8yZ0cF1iL3oR5'
        self.assertEqual(len(token), 40)
        # The review boundary, plus a cut at the wider piece boundary that
        # becomes visible when redaction shortens the rest of that piece.
        endings = (token + ' ' + 'ending ' * 29, token + ' password: ' + 'Q' * 393)
        self.assertEqual([len(ending) for ending in endings], [244, 444])
        for ending in endings:
            with self.subTest(boundary=len(ending)):
                sid = self.launch()['session_id']
                with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid)):
                    last_said = self.hub.observe('turn-stopped', said='beginning ' * 65 + ending)['last_said']
                if len(ending) == 444:
                    # The password redaction consumes a private marker, so
                    # the whole source must now be dropped.
                    self.assertIsNone(last_said)
                    stored = ''
                else:
                    self.assertIsNotNone(last_said)
                    stored = last_said['text']
                for i in range(len(token) - 7):
                    self.assertNotIn(token[i:i + 8], stored)

    def test_last_said_unbroken_tail_token_is_dropped(self):
        stored = self._stop_message(self.launch()['session_id'], 'beginning ' * 65 + 'Z' * 900)
        self.assertNotIn('Z', stored)
        self.assertTrue(stored.endswith('[long-token-omitted]'))

    def test_last_said_assignment_labels_have_redaction_context(self):
        for label in ('api_key = ', 'Authorization: Bearer '):
            with self.subTest(label=label):
                secret = 'S' * 80 + 'cobaltValue'
                ending = secret + ' ' + 'ending ' * 29 + 'z' * 5
                self.assertLess(len(ending) - 240, 200)
                self.assertGreater(len(ending), 240)
                stored = self._stop_message(self.launch()['session_id'], 'beginning ' * 65 + label + ending)
                self.assertNotIn('cobaltValue', stored)
                self.assertNotIn('SSSSSSSS', stored)

    def test_last_said_keeps_only_whole_words(self):
        message = ' '.join(f'word{i:04d}' for i in range(260))
        stored = self._stop_message(self.launch()['session_id'], message)
        original = set(message.split())
        self.assertIn('[...]', stored)
        for token in stored.split():
            if token not in {'[...]', '[REDACTED]'}:
                self.assertIn(token, original)

    def test_last_said_bounds_input_before_redaction(self):
        sid = self.launch()['session_id']
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid)), \
                mock.patch('recovery_state._redact', side_effect=lambda value: value) as redact:
            self.hub.observe('turn-stopped', said='a-' * 2500 + ' ' + 'b-' * 2500)
        self.assertEqual([call.args[0] for call in redact.call_args_list], ['\ue000' + 'a-' * 32 + ' \ue000' + 'b-' * 32])

    def test_last_said_timestamp_uses_hub_clock(self):
        sid = self.launch()['session_id']
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid)), \
                mock.patch('lib.control.session_hub.time.time', return_value=1700000000.25):
            for stamp in (9e11, None):
                with self.subTest(emitted_at=stamp):
                    result = self.hub.observe('turn-stopped', said='Completed the scan.', emitted_at=stamp)
                    self.assertEqual(result['last_said']['at'], 1700000000.25)
                    self.assertIsInstance(result['last_said']['at'], float)

    def test_last_said_cli_stdin_is_flagged_stop_only(self):
        from lib.control import hub_cli
        fake = mock.Mock()
        fake.observe.return_value = {'observation': 'applied'}
        fake.stop_decision.return_value = None
        with mock.patch.object(hub_cli, 'Hub', return_value=fake), contextlib.redirect_stdout(io.StringIO()):
            for event in ('turn-stopped', 'tool-completed', 'session-start', 'session-ended'):
                for flag in (None, '', '1'):
                    with self.subTest(event=event, flag=flag):
                        env = dict(self.env)
                        if flag is not None:
                            env['ASHA_HOOK_SAID_STDIN'] = flag
                        stdin = mock.Mock()
                        stdin.buffer.read.side_effect = ([b'Whole reply', b''] if flag == '1' and event == 'turn-stopped'
                                                        else AssertionError('unflagged stdin read'))
                        with mock.patch.object(hub_cli.sys, 'stdin', stdin):
                            self.assertEqual(hub_cli.dispatch(['event', '--event', event], env=env), 0)
                        self.assertEqual(fake.observe.call_args.kwargs['said'],
                                         'Whole reply' if flag == '1' and event == 'turn-stopped' else None)

    def test_last_said_cli_stdin_byte_bound_and_replacement_decode(self):
        from lib.control import hub_cli
        fake = mock.Mock()
        fake.observe.return_value = {'observation': 'applied'}
        fake.stop_decision.return_value = None
        stream = io.BytesIO(b'\xff' + b'a' * 300000)
        with mock.patch.object(hub_cli, 'Hub', return_value=fake), \
                mock.patch.object(hub_cli.sys, 'stdin', mock.Mock(buffer=stream)), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(hub_cli.dispatch(['event', '--event', 'turn-stopped'],
                                             env=dict(self.env, ASHA_HOOK_SAID_STDIN='1')), 0)
        self.assertEqual(stream.tell(), 262144)
        self.assertEqual(fake.observe.call_args.kwargs['said'], '\ufffd' + 'a' * 262143)

    def test_last_said_reaches_show_list_and_event_cli(self):
        from lib.control import hub_cli
        sid = self.launch()['session_id']
        stamp = time.time() - 1
        now = time.time()
        said = 'Done. Which chapter next?'
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid)), \
                mock.patch('lib.control.session_hub.time.time', return_value=now):
            applied = self.hub.observe('turn-stopped', said=said, emitted_at=stamp)
        expected = dict(text=said, at=now)
        self.assertEqual(applied['last_said'], expected)
        self.assertEqual(self.hub.show(sid)['last_said'], expected)
        self.assertEqual(self.hub.list()['rows'][0]['last_said'], expected)
        with mock.patch.object(hub_cli, 'Hub', return_value=self.hub), \
                mock.patch.object(hub_cli, 'terminal_inventory', return_value=(self.tmux, [])), \
                mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid)):
            for argv in (['show', sid, '--json'], ['list', '--json']):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.assertEqual(hub_cli.dispatch(argv, env=self.env), 0)
                result = json.loads(out.getvalue())
                self.assertEqual((result['rows'][0] if argv[0] == 'list' else result)['last_said'], expected)
            with contextlib.redirect_stdout(io.StringIO()), \
                    mock.patch.object(hub_cli.sys, 'stdin', mock.Mock(buffer=io.BytesIO(b'-x'))):
                self.assertEqual(hub_cli.dispatch(['event', '--event', 'turn-stopped'],
                                                 env=dict(self.env, ASHA_HOOK_SAID_STDIN='1')), 0)
            self.assertEqual(self.hub.get(sid)['last_said']['text'], '-x')
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
                hub_cli.dispatch(['report', '--state', 'finished', '--said=No'], env=self.env)
            self.assertEqual(raised.exception.code, 2)
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
                hub_cli.dispatch(['event', '--event', 'turn-stopped', '--said=No'], env=self.env)
            self.assertEqual(raised.exception.code, 2)

    def test_last_said_is_bounded_redacted_and_one_line(self):
        sid = self.launch()['session_id']
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid)):
            for said, expected in [('x' * 5000, '[long-token-omitted]'),
                                   ('api_key=abc123', 'api_key=[REDACTED]'),
                                   (' \x00Done.\nNext\tstep\rnow\x7f ', 'Done. Next step now '),
                                   ('x' * 590 + ' api_key=' + 'a' * 500, '[long-token-omitted] [long-token-omitted]')]:
                with self.subTest(said=said[:40]):
                    self.hub.observe('turn-stopped', said=said)
                    self.assertEqual(self.hub.get(sid)['last_said']['text'], expected)

    def test_last_said_unusable_values_do_not_cost_the_observation(self):
        sid = self.launch()['session_id']
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid)):
            for said in (123, '', '   ', None, [], {}, '\x00\x7f'):
                with self.subTest(said=said):
                    self.hub._update(sid, last_said=dict(text='Old turn', at=1))
                    applied = self.hub.observe('turn-stopped', said=said)
                    self.assertEqual(applied['observation'], 'applied')
                    self.assertEqual(self.hub.show(sid)['activity'], 'idle')
                    self.assertIsNone(self.hub.get(sid)['last_said'])

    def test_last_said_other_events_leave_the_previous_turn_unchanged(self):
        sid = self.launch()['session_id']
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid)):
            expected = self.hub.observe('turn-stopped', said='Previous turn')['last_said']
            for event in ('tool-completed', 'prompt-submitted', 'tool-started', 'permission-requested',
                          'session-start', 'session-ended'):
                with self.subTest(event=event):
                    self.hub.observe(event, said='Not a Stop')
                    self.assertEqual(self.hub.get(sid)['last_said'], expected)

    def test_last_said_stop_without_excerpt_clears_previous_turn(self):
        sid = self.launch()['session_id']
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid)):
            self.hub.observe('turn-stopped', said='Previous turn')
            self.hub.observe('turn-stopped')
        self.assertIsNone(self.hub.get(sid)['last_said'])

    def test_last_said_and_reports_keep_separate_axes(self):
        sid = self.launch()['session_id']
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid)):
            before = self.hub.observe(None, state='finished', body='Scanner fixed')
            applied = self.hub.observe('turn-stopped', said='Which chapter next?')
            self.assertEqual(applied['report'], before['report'])
            self.assertEqual(applied['result'], before['result'])
            self.assertIsNone(applied['asks'])
            self.assertEqual(applied['reason'], 'turn-stopped')
            self.assertNotIn('Which chapter next?', self.hub.show(sid).get('question') or '')
            reported = self.hub.observe(None, state='finished', body='Scanner verified')
            self.assertEqual(reported['last_said'], applied['last_said'])

    def test_last_said_stale_or_foreign_stop_stores_nothing(self):
        sid = self.launch()['session_id']
        stamp = time.time()
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid)):
            self.hub.observe('prompt-submitted', native_id='own-thread', emitted_at=stamp)
            for previous in (None, dict(text='Previous turn', at=stamp - 10)):
                with self.subTest(previous=previous):
                    self.hub._update(sid, last_said=previous)
                    applied = self.hub.observe('turn-stopped', said='Stale turn', emitted_at=stamp - 3)
                    self.assertEqual(applied['observation'], 'ignored')
                    self.assertEqual(self.hub.get(sid)['last_said'], previous)
                    with self.assertRaisesRegex(StoreError, 'another native conversation'):
                        self.hub.observe('turn-stopped', native_id='foreign-thread', said='Foreign turn')
                    self.assertEqual(self.hub.get(sid)['last_said'], previous)

    def test_last_said_is_refused_on_worker_reports(self):
        for pieces in ({'said': 'Native words'}, {'said': ''}):
            with self.subTest(pieces=pieces), self.assertRaisesRegex(StoreError, 'hook evidence'):
                self.hub.observe(None, state='finished', body='Reported result', **pieces)

    def test_last_said_resume_clears_the_previous_generation(self):
        from lib.control.session_store import SessionStore
        for path in ('terminal', 'structured-missing', 'structured-retained'):
            with self.subTest(path=path), mock.patch.object(self.hub, '_wake_structured'):
                sid = self.launch(transport='structured' if path == 'structured-retained' else 'terminal')['session_id']
                with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid)):
                    self.hub.observe('turn-stopped', said='Previous generation')
                self.assertIsNotNone(self.hub.get(sid)['last_said'])
                self.hub.stop(sid)
                digest = None
                if path == 'structured-missing':
                    self.hub._update(sid, transport='structured')
                    self.assertFalse(self.hub._has_structured_record(sid))
                elif path == 'structured-retained':
                    self.assertTrue(self.hub._has_structured_record(sid))
                    with SessionStore(self.config) as sessions:
                        digest = sessions.recovery_digest(sessions.get(sid))
                resumed = self.hub.resume(sid, prompt='Continue', expected_digest=digest)
                self.assertEqual(resumed['generation'], 2)
                self.assertIsNone(resumed.get('last_said'))
                self.assertIsNone(self.hub.get(sid).get('last_said'))

    def test_last_said_whole_message_and_size(self):
        from lib.control.session_hub import _said_text
        message = 'First words ' + 'middle words ' * 300 + 'Last words'
        with mock.patch('recovery_state._redact', side_effect=str) as redact:
            result = _said_text(message)
        self.assertEqual([call.args[0] for call in redact.call_args_list], [message])
        self.assertLessEqual(len(result), 407)
        self.assertTrue(result.startswith('First words'))
        self.assertTrue(result.endswith('Last words'))
        sid = self.launch()['session_id']
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid)):
            row = self.hub.observe('turn-stopped', said=message)
        self.assertEqual(row['last_said']['text'], result)

    def test_last_said_whole_message_leaks(self):
        from lib.control.session_hub import _said_text
        from tests.python.test_control_text_excerpt import leak_cases
        sid = self.launch()['session_id']
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid)):
            for message, secret in leak_cases():
                result = _said_text(message)
                row = self.hub.observe('turn-stopped', said=message)
                self.assertEqual((row['last_said'] or {}).get('text'), result)
                for offset in range(len(secret) - 7):
                    self.assertNotIn(secret[offset:offset + 8], result or '')

    def test_last_said_non_latin_and_pathological_bound(self):
        from lib.control.session_hub import _said_text
        self.assertTrue(_said_text('日本語' * 200))
        import signal
        def expired(*_):
            raise TimeoutError('redaction exceeded one second')
        previous = signal.signal(signal.SIGALRM, expired)
        started = time.monotonic()
        signal.setitimer(signal.ITIMER_REAL, 1)
        try:
            result = _said_text('a-' * 150000)
            self.assertLess(time.monotonic() - started, 1)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)
        self.assertIsNone(result)  # Both shortened sources are too close to raw cuts.

    def test_last_said_rebinding_clears_previous_conversation(self):
        sid = self.launch()['session_id']
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid)):
            self.hub.observe('session-start', native_id='old-thread')
            self.hub.observe('turn-stopped', said='Old conversation')
            row = self.hub.observe('session-start', native_id='new-thread', source='clear', cwd=str(self.project))
        self.assertIsNone(row['last_said'])

    def test_last_said_redactor_failure_drops_excerpt_and_applies_stop(self):
        sid = self.launch()['session_id']
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid)):
            for unavailable in (mock.patch.dict(sys.modules, recovery_state=None),
                                mock.patch('recovery_state._redact', side_effect=ValueError('unavailable'))):
                with unavailable:
                    self.hub._update(sid, last_said=dict(text='Old turn', at=1))
                    applied = self.hub.observe('turn-stopped', said='api_key=abc123')
                    self.assertEqual(applied['observation'], 'applied')
                    self.assertIsNone(applied['last_said'])
                    self.assertEqual(applied['native_activity'], 'idle')

    def test_a_launched_session_reads_starting_then_shows_how_long_it_has_been_silent(self):
        # `launched` holds until the first native event (subtraction B2). It
        # reads Starting, not "Inspect session", and after 90 s a hook harness
        # shows how long it has been silent.
        from lib.control import session_hub
        row = self.launch()
        sid = row['session_id']
        fresh = self.hub.show(sid)
        self.assertEqual((fresh['observed'], fresh['activity'], fresh['next_step']),
                         ('launched', 'starting', 'Starting'))
        self.assertIsNotNone(self.hub.get(sid)['launched_at'])
        self.hub._update(sid, launched_at=time.time() - session_hub.HOOK_SILENCE_SECONDS - 5)
        silent = self.hub.show(sid)
        self.assertEqual((silent['observed'], silent['activity']), ('launched', 'unknown'))
        self.assertIn('no native event in the 1 min since launch', silent['reason'])
        self.assertEqual(silent['next_step'], 'Hooks not reporting: attach')
        # A worker report is not hook evidence; one native event is.
        with mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid)):
            self.hub.observe(None, state='needs-input', body='Which branch?')
            self.assertEqual(self.hub.show(sid)['observed'], 'launched')
            self.hub.observe('prompt-submitted')
        observed = self.hub.show(sid)
        self.assertEqual((observed['observed'], observed['activity']), ('working', 'working'))

    def test_harnesses_without_a_hook_bridge_are_never_labelled_hooks_not_reporting(self):
        from lib.control import session_hub
        row = self.launch()
        for harness in ('copilot', 'opencode'):
            with self.subTest(harness=harness):
                self.hub._update(row['session_id'], harness=harness,
                                 launched_at=time.time() - session_hub.HOOK_SILENCE_SECONDS - 5)
                shown = self.hub.show(row['session_id'])
                self.assertEqual((shown['observed'], shown['activity']), ('unknown', 'unknown'))
                self.assertEqual(shown['next_step'], 'Inspect session')

    def test_rejected_hook_event_is_logged_to_a_bounded_local_diagnostic(self):
        from lib.control import hub_cli, session_hub
        row = self.launch()
        env = dict(self.env, ASHA_HUB_SESSION_ID=row['session_id'], ASHA_HUB_GENERATION='7')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = hub_cli.dispatch(['event', '--event', 'turn-stopped', '--native-id', 'thread-x',
                                     '--cwd', '/elsewhere/project'], env=env)
        self.assertEqual((code, out.getvalue().strip()), (0, '{}'))
        log = session_hub.rejection_log_path(self.config)
        self.assertEqual(log.stat().st_mode & 0o777, 0o600)
        entry = json.loads(log.read_text().splitlines()[-1])
        self.assertEqual((entry['event'], entry['session_id'], entry['generation'], entry['native_id']),
                         ('turn-stopped', row['session_id'], '7', 'thread-x'))
        self.assertIn('stale or inactive session reporter', entry['error'])
        self.assertEqual(entry['cwd'], '/elsewhere/project')
        for _ in range(3000):
            session_hub.record_rejection(self.config, env, event='tool-started', native_id='n' * 200,
                                         error='x' * 2000, cwd='/' + 'c' * 900)
        self.assertLessEqual(log.stat().st_size, session_hub.REJECTION_LOG_BYTES)
        self.assertTrue(all(json.loads(line)['event'] for line in log.read_text().splitlines()))

    def test_message_count_and_page_do_not_hide_more_than_100_queued(self):
        row = self.launch()
        # Bulk insertion represents an established inbox, independent of the
        # send API's idempotency test above.
        import uuid
        from lib.control.session_store import digest
        with self.hub.database() as db, db.transaction(write=True) as c:
            c.executemany('INSERT INTO hub_messages VALUES(?,?,?,?,?,?,?)', [
                (str(uuid.uuid4()), row['session_id'], str(i), 'context', digest('context'), 'queued', i)
                for i in range(105)])
        self.assertEqual(self.hub.show(row['session_id'])['pending_messages'], 105)
        first = self.hub.message_page(row['session_id'])
        self.assertFalse(first['complete'])
        self.assertEqual(first['next_offset'], 100)
        second = self.hub.message_page(row['session_id'], offset=100)
        self.assertEqual(len(second['messages']), 5)
        self.assertTrue(second['complete'])

    def test_structured_pending_request_is_oldest_with_id_tiebreak_and_on_list(self):
        from lib.control.session_store import SessionStore
        sid = self.hub.launch(project=str(self.project), prompt='Review notes', name='Notes',
                              harness='claude', transport='structured')['session_id']
        with SessionStore(self.config) as sessions:
            generation = sessions.claim_owner(sid)['generation']
            turn = sessions.claim_turn(sid, generation)['turn_id']
            ids = [str(uuid.UUID(int=i)) for i in (3, 2, 1)]
            with sessions.db.transaction(write=True) as c:
                for rid, at in zip(ids, (20, 10, 10)):
                    c.execute('INSERT INTO session_requests VALUES(?,?,?,?,?,?,?,?,?,?)',
                              (rid, sid, turn, 'native-permission', 'Question ' + rid,
                               'digest-' + rid, 'pending', None, at, None))
            for rid in reversed(ids):
                shown = self.hub.show(sid)
                self.assertEqual(shown['pending_request'], dict(request_id=rid, kind='native-permission',
                                                                digest='digest-' + rid))
                self.assertEqual((shown['activity'], shown['question'], shown['reason']),
                                 ('needs-input', 'Question ' + rid, 'Question ' + rid))
                listed = next(r for r in self.hub.list()['rows'] if r['session_id'] == sid)
                self.assertEqual(listed['pending_request'], shown['pending_request'])
                with sessions.db.transaction(write=True) as c:
                    c.execute("UPDATE session_requests SET state='answered' WHERE request_id=?", (rid,))
            self.assertIsNone(self.hub.show(sid)['pending_request'])

    def test_structured_session_decision_counts_are_scoped_and_operator_free(self):
        from lib.control.session_store import SessionStore
        sid = self.hub.launch(project=str(self.project), prompt='Review notes', name='Notes',
                              harness='claude', transport='structured')['session_id']
        zero = dict(own_allowed=0, own_denied=0, relayed=0)
        self.assertEqual(self.hub.show(sid)['session_decisions'], zero)
        other = self.hub.launch(project=str(self.project), prompt='Other notes', name='Other',
                                harness='claude', transport='structured')['session_id']
        with SessionStore(self.config) as sessions:
            turns = {}
            for target in (sid, other):
                generation = sessions.claim_owner(target)['generation']
                turns[target] = sessions.claim_turn(target, generation)['turn_id']
            with sessions.db.transaction(write=True) as c:
                for index, (target, basis, decision, who, state, kind) in enumerate((
                        (sid, 'own', 'allow', 'session:chair:claude:one', 'answered', 'native-permission'),
                        (sid, 'own', 'allow', 'session:chair:codex:two', 'answered', 'native-permission'),
                        (sid, 'own', 'deny', 'session:chair:claude:one', 'answered', 'native-permission'),
                        (sid, 'keeper', 'deny', 'session:room:claude:three', 'answered', 'native-permission'),
                        (sid, None, 'allow', 'operator:uid:1', 'answered', 'native-permission'),
                        (sid, 'own', 'allow', 'operator:uid:1', 'answered', 'native-permission'),
                        (sid, 'own', 'allow', 'session:chair:claude:one', 'pending', 'native-permission'),
                        (sid, 'own', 'allow', 'session:chair:claude:one', 'cancelled', 'native-permission'),
                        (sid, 'own', 'allow', 'session:chair:claude:one', 'answered', 'native-clarification'),
                        (other, 'own', 'allow', 'session:chair:claude:one', 'answered', 'native-permission'))):
                    rid = str(uuid.uuid4())
                    c.execute('INSERT INTO session_requests VALUES(?,?,?,?,?,?,?,?,?,?)',
                              (rid, target, turns[target], kind, 'Review notes', 'digest', state, decision, 1, 2))
                    c.execute('INSERT INTO session_native_requests(request_id,turn_id,generation,provider_request_id,payload,response_state,decided_by,decision_reason) VALUES(?,?,?,?,?,?,?,?)',
                              (rid, turns[target], 1, str(index), '{}', 'queued',
                               who + (':' + basis if basis else ''), 'Reviewed notes'))
                sessions._event(c, sid, 'native-permission-decided',
                                dict(basis='own', decision='allow', decided_by='session:chair:claude:phantom'))
        from lib.control.database import Transaction
        execute = Transaction.execute
        plans = []
        pending_plans = []
        def inspect(c, sql, args=()):
            if 'AS own_allowed' in sql:
                self.assertNotIn('session_events', sql)
                plans.extend(row[3] for row in execute(c, 'EXPLAIN QUERY PLAN ' + sql, args))
            if 'SELECT question,request_id,kind,digest FROM session_requests' in sql:
                pending_plans.append([row[3] for row in execute(c, 'EXPLAIN QUERY PLAN ' + sql, args)])
            return execute(c, sql, args)
        expected = dict(own_allowed=2, own_denied=1, relayed=1)
        with mock.patch.object(Transaction, 'execute', inspect):
            self.assertEqual(self.hub.show(sid)['session_decisions'], expected)
            self.assertEqual(self.hub.show(other)['session_decisions'], dict(own_allowed=1, own_denied=0, relayed=0))
            listed = {r['session_id']: r['session_decisions'] for r in self.hub.list()['rows']}
            self.assertEqual(listed[sid], expected)
            self.assertEqual(listed[other], dict(own_allowed=1, own_denied=0, relayed=0))
        self.assertTrue(any('session_requests_pending' in plan and 'session_id=?' in plan for plan in plans), plans)
        self.assertFalse(any('session_events' in plan for plan in plans), plans)
        self.assertTrue(pending_plans)
        for plan in pending_plans:
            self.assertTrue(any('session_requests_pending' in row and 'session_id=?' in row
                                for row in plan), plan)
            self.assertFalse(any('session_request_state' in row for row in plan), plan)

    def test_structured_missing_record_has_empty_permission_fields(self):
        sid = self.hub.launch(project=str(self.project), prompt='Review notes', name='Notes',
                              harness='claude', transport='structured')['session_id']
        with mock.patch.object(self.hub, '_has_structured_record', return_value=False):
            shown = self.hub.show(sid)
        self.assertIsNone(shown['pending_request'])
        self.assertEqual(shown['session_decisions'], dict(own_allowed=0, own_denied=0, relayed=0))

    def test_structured_result_is_retained_without_initiative_or_open_utility(self):
        from lib.control.session_store import SessionStore
        row = self.launch(transport='structured')
        sid = row['session_id']
        with SessionStore(self.config) as sessions:
            session = sessions.claim_owner(sid)
            message = sessions.claim_turn(sid, session['generation'])
            sessions.observe(sid, session['generation'], message['turn_id'], 'completed', {'summary': 'Important email: editor reply'})
            sessions.finish(sid, session['generation'], message['turn_id'], success=True)
            self.assertIsNone(sessions.get(sid)['initiative_id'])
            # This in-process fixture impersonated an owner; model its exit
            # before acting as the operator again.
            with sessions.db.transaction(write=True) as c:
                c.execute('UPDATE managed_sessions SET owner_pid=NULL,owner_identity=NULL WHERE session_id=?', (sid,))
        completed = self.hub.show(sid)
        self.assertEqual(completed['activity'], 'finished')
        self.assertEqual(completed['result'], 'Important email: editor reply')
        self.assertEqual(self.hub.list()['rows'], [])
        self.assertEqual(self.hub.list(include_closed=True)['rows'][0]['session_id'], sid)
        self.hub.send(sid, 'Now summarize that reply', key='followup')
        self.assertNotEqual(self.hub.show(sid)['activity'], 'finished')
        self.assertEqual(self.owner_start.call_count, 2)

    def test_failed_structured_turn_names_its_reason_on_the_row(self):
        # #6: a failed turn's row said only "failed"; the recorded reason sat in
        # recovery, so the list showed an empty result and no cause.
        from lib.control.session_store import SessionStore
        row = self.launch(transport='structured')
        sid = row['session_id']
        with SessionStore(self.config) as sessions:
            session = sessions.claim_owner(sid)
            message = sessions.claim_turn(sid, session['generation'])
            sessions.finish(sid, session['generation'], message['turn_id'], success=False,
                            reason='Codex frame belongs to another thread')
            with sessions.db.transaction(write=True) as c:
                c.execute('UPDATE managed_sessions SET owner_pid=NULL,owner_identity=NULL WHERE session_id=?', (sid,))
        failed = self.hub.show(sid)
        self.assertEqual(failed['activity'], 'failed')
        self.assertEqual(failed['reason'], 'Turn failed (transport): Codex frame belongs to another thread')
        listed = self.hub.list()['rows']
        self.assertEqual([item['reason'] for item in listed if item['session_id'] == sid], [failed['reason']])

    def test_failed_launch_can_resume_after_ownership_check(self):
        sid = str(uuid.uuid4())
        with mock.patch('lib.control.session_hub.open_room', side_effect=ValueError('missing harness')):
            with self.assertRaisesRegex(ValueError, 'missing harness'):
                self.launch(session_id=sid)
        self.assertEqual(self.hub.get(sid)['lifecycle'], 'interrupted')
        resumed = self.hub.resume(sid, prompt='Now installed; continue')
        self.assertEqual(resumed['lifecycle'], 'open')
        self.assertEqual(resumed['generation'], 2)
        self.assertEqual(len(self.tmux.created), 1)

    def test_failed_owner_start_is_reported_with_durable_assignment(self):
        self.owner_start.side_effect = OSError('fork failed')
        row = self.launch(transport='structured')
        self.assertEqual(row['reason'], 'Owner could not start: fork failed')
        self.assertEqual(row['pending_messages'], 1)
        self.owner_start.side_effect = None
        receipt = self.hub.send(row['session_id'], 'More context', key='followup')
        self.assertIsNone(receipt['dispatch_warning'])
        self.assertIsNone(self.hub.get(row['session_id'])['runtime_warning'])

    @unittest.skipUnless(shutil.which('tmux'), 'tmux is required')
    def test_real_terminal_report_message_ack_finish_and_close(self):
        from lib.control.rooms import open_room
        from tests.python.socket_reaper import TmuxSocketReaper
        from lib.control.tmux import TmuxAdapter
        socket = 'asha-hub-test-' + uuid.uuid4().hex[:12]
        self.enterContext(TmuxSocketReaper(socket))
        adapter = TmuxAdapter(socket=socket, config_file=rooms_fixture.Path('/dev/null'))
        if adapter._run_status(['list-commands', 'new-session'])[0]:
            self.skipTest('isolated tmux sockets are unavailable in this execution sandbox')
        self.hub.tmux = adapter
        probe_root = self.root / 'native-probe'
        (probe_root / 'bin').mkdir(parents=True)
        ready, go, done = (self.root / name for name in ('ready', 'go', 'done'))
        probe = probe_root / 'bin' / 'asha'
        probe.write_text(f'''#!{sys.executable}
import json, os, sys, time
from pathlib import Path
sys.path.insert(0, {str(self.asha_root)!r})
from lib.control.config import load_config
from lib.control.session_hub import Hub
from lib.control.tmux import TmuxAdapter
hub = Hub(load_config(os.environ), tmux=TmuxAdapter(socket={socket!r}))
for _ in range(400):
    if Path({str(go)!r}).exists():
        break
    time.sleep(.02)
else:
    raise AssertionError('probe exceeded 400 start polls')
hub.observe(None, state='needs-input', body='Keep the clock?', native_id='native-test')
Path({str(ready)!r}).write_text(json.dumps(dict(profile=os.environ['ASHA_SESSION_PROFILE'], cwd=os.getcwd())))
for _ in range(400):
    messages = hub.messages(os.environ['ASHA_HUB_SESSION_ID'])
    if messages:
        hub.acknowledge(messages[0]['message_id'])
        hub.observe(None, state='finished', body='Clock retained')
        hub.observe('tool-completed')
        hub.observe('session-ended')
        Path({str(done)!r}).write_text('done')
        break
    time.sleep(.02)
else:
    raise AssertionError('probe exceeded 400 message polls')
''')
        probe.chmod(0o700)
        def native_launch(**kwargs):
            kwargs.update(asha_root=probe_root, executable_finder=lambda _: sys.executable)
            return open_room(**kwargs)
        with mock.patch('lib.control.session_hub.open_room', side_effect=native_launch):
            row = self.launch()
        self.addCleanup(lambda: self.hub.close(row['session_id'], force=True))
        go.touch()
        def await_file(path):
            for _ in range(250):
                if path.exists():
                    break
                time.sleep(.02)
            else:
                self.fail('native probe exceeded 250 polls for ' + path.name)
        await_file(ready)
        self.assertEqual(json.loads(ready.read_text()), {'profile': 'worker', 'cwd': str(self.project)})
        self.assertEqual(self.hub.show(row['session_id'])['activity'], 'needs-input')
        self.hub.send(row['session_id'], 'Yes, keep it', key='answer')
        await_file(done)
        self.assertEqual(self.hub.show(row['session_id'])['activity'], 'finished')
        self.assertEqual(self.hub.messages(row['session_id'])[0]['state'], 'acknowledged')
        self.hub.request_close(row['session_id'], wait=60)
        self.assertEqual(self.hub.get(row['session_id'])['result'], 'Clock retained')


class SessionDashboardTests(unittest.TestCase):
    def test_action_feedback_survives_full_list_and_observation_error(self):
        from lib.control.session_tui import lines
        row = dict(session_id='id', activity='unknown', name='Job', project_name='termart', harness='claude')
        rendered = lines({'rows': [row] * 100, 'errors': ['Observation incomplete']},
                         height=24, width=80, message='Queued; not delivered yet')
        self.assertIn('Queued; not delivered yet', rendered)

    def test_help_wraps_without_overrun_or_terminal_escape_sequences(self):
        from lib.control.session_tui import lines
        snapshot = {'summary': '1 session', 'rows': [dict(session_id='id', activity='working',
            name='unsafe\x1b[2Jname', project_name='termart', harness='claude', reason='still working')]}
        for width, height in ((40, 20), (80, 24), (120, 30), (20, 5)):
            with self.subTest(width=width, height=height):
                rendered = lines(snapshot, width=width, height=height)
                self.assertLessEqual(len(rendered), height)
                self.assertTrue(all(len(line) <= width and '\x1b' not in line for line in rendered))
                self.assertIn('q quit', '\n'.join(rendered))
