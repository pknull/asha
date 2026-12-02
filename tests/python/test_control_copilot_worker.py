"""Unattended Copilot worker: one prompt-mode run per generation under a credit cap.

An attended Copilot Room is unchanged and keeps every prompt. The run's own
record (model, credits, how it ended) is covered in test_control_copilot_record.
"""
import base64
import unittest
from pathlib import Path
from unittest import mock

from lib.control.rooms import MAX_PROMPT_BYTES, RoomError, room_launch_argv, room_tmux_argv
from lib.control.session_hub import report_of, room_brief
from lib.control.session_wait import states_of
from lib.control.store import StoreError
from tests.python.test_control_copilot_record import error, said, shutdown, start, usage, write_record
from tests.python.test_control_session_closure import ClosureFixture

ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = str(ROOT / 'bin/asha')
NATIVE = '22222222-0000-4000-8000-000000000001'
UNATTENDED = ['--allow-tool=shell', '--allow-tool=write', '--no-ask-user', '--disable-builtin-mcps']
MODEL = 'claude-sonnet-5.5'


class CopilotWorkerArgvTests(unittest.TestCase):
    def test_worker_runs_one_prompt_mode_session_with_cap_and_id(self):
        # --prompt=TEXT, not -p TEXT: Copilot's parser takes a dash-led value
        # after -p as an unknown option.
        argv = room_launch_argv(ROOT, 'copilot', '-a dash-led brief', profile='worker',
                                selection={'model': MODEL}, max_credits=40, native_id=NATIVE)
        self.assertEqual(argv, [LAUNCHER, 'copilot', '--model', MODEL, *UNATTENDED,
                                '--max-ai-credits', '40', '--session-id', NATIVE, '--prompt=-a dash-led brief'])

    def test_room_keeps_its_interactive_prompts(self):
        for profile in ('room', None):
            with self.subTest(profile=profile):
                kwargs = {} if profile is None else {'profile': profile}
                self.assertEqual(room_launch_argv(ROOT, 'copilot', 'P', **kwargs), [LAUNCHER, 'copilot', '--interactive', 'P'])

    def test_worker_requires_a_cap_and_a_session_id(self):
        for kwargs in ({}, {'max_credits': 40}, {'native_id': NATIVE}):
            with self.subTest(**kwargs), self.assertRaises(RoomError):
                room_launch_argv(ROOT, 'copilot', 'P', profile='worker', **kwargs)

    def test_cap_and_session_id_belong_to_a_copilot_worker_only(self):
        for harness, profile in (('claude', 'worker'), ('codex', 'worker'), ('pi', 'worker'),
                                 ('opencode', 'worker'), ('copilot', 'room')):
            with self.subTest(harness=harness, profile=profile), self.assertRaises(RoomError):
                room_launch_argv(ROOT, harness, 'P', profile=profile, max_credits=40, native_id=NATIVE)

    def test_cap_and_session_id_are_validated(self):
        for credits in (29, 0, -1, 1001, True, '40', 40.0, None):
            with self.subTest(credits=credits), self.assertRaises(RoomError):
                room_launch_argv(ROOT, 'copilot', 'P', profile='worker', max_credits=credits, native_id=NATIVE)
        for native in ('-x', 'not-a-uuid', '', '../' + NATIVE, NATIVE.upper() + ' ', None):
            with self.subTest(native=native), self.assertRaises(RoomError):
                room_launch_argv(ROOT, 'copilot', 'P', profile='worker', max_credits=40, native_id=native)

    def test_the_brief_reaches_tmux_only_encoded(self):
        brief = 'line one\nline two; still data'
        argv = room_tmux_argv(ROOT, 'copilot', brief, profile='worker', max_credits=40, native_id=NATIVE)
        self.assertNotIn('line two', ' '.join(argv))
        self.assertEqual(argv[-1], NATIVE)
        encoded = argv[argv.index(LAUNCHER) - 1]
        self.assertEqual(base64.b64decode(encoded).decode(), '--prompt=' + brief)


class CopilotWorkerHubTests(ClosureFixture):
    def setUp(self):
        super().setUp()
        self.hub.env.update(ASHA_COPILOT_CMD='/usr/bin/true', COPILOT_HOME=str(self.root / 'copilot-home'))

    def copilot_args(self):
        argv = self.tmux.respawned[-1][1]
        return argv[argv.index(LAUNCHER) + 2:]

    def flag(self, name):
        args = self.copilot_args()
        return args[args.index(name) + 1]

    def brief(self):
        argv = self.tmux.respawned[-1][1]
        return base64.b64decode(argv[argv.index(LAUNCHER) - 1]).decode()

    def reported(self, state, body, **launch):
        sid = self.launch(harness='copilot', **launch)['session_id']
        with self.acting_as(sid):
            self.hub.report(state=state, body=body)
        self.tmux.dead = True
        return sid

    # Launch

    def test_a_worker_defaults_to_a_cap_of_100_and_a_fresh_session_id(self):
        row = self.launch(harness='copilot', model=MODEL)
        self.assertEqual((row['transport'], row['profile'], row['spec']['max_credits']), ('terminal', 'worker', 100))
        self.assertEqual(self.flag('--max-ai-credits'), '100')
        self.assertEqual(self.flag('--session-id'), row['copilot_session_id'])
        self.assertEqual(row['native_ids'], [row['copilot_session_id']])
        self.assertNotIn('--interactive', self.copilot_args())
        self.assertEqual(self.copilot_args()[:2], ['--model', MODEL])

    def test_a_stated_cap_is_used(self):
        self.launch(harness='copilot', max_credits=40)
        self.assertEqual(self.flag('--max-ai-credits'), '40')

    def test_a_cap_out_of_range_is_refused_before_any_record(self):
        for credits in (29, 1001, True, '50'):
            with self.subTest(credits=credits), self.assertRaises(StoreError):
                self.launch(harness='copilot', max_credits=credits)
        self.assertEqual(self.tmux.respawned, [])
        self.assertEqual(self.hub.list()['rows'], [])

    def test_a_cap_is_refused_for_other_harnesses_and_rooms(self):
        for changes in (dict(harness='claude'), dict(harness='codex'), dict(harness='pi'),
                        dict(harness='copilot', profile='room')):
            with self.subTest(**changes), self.assertRaises(StoreError):
                self.launch(max_credits=40, **changes)
        self.assertEqual(self.tmux.respawned, [])

    def test_a_copilot_room_is_unchanged(self):
        row = self.launch(harness='copilot', profile='room')
        self.assertEqual(self.copilot_args()[0], '--interactive')
        self.assertNotIn('max_credits', row['spec'])
        self.assertIsNone(row.get('copilot_session_id'))

    def test_a_resumed_worker_runs_a_new_session_under_the_same_cap(self):
        row = self.launch(harness='copilot', max_credits=40)
        first = row['copilot_session_id']
        self.tmux.dead = True
        self.hub.stop(row['session_id'])
        self.tmux.dead = False
        resumed = self.hub.resume(row['session_id'], prompt='Continue')
        self.assertNotEqual(resumed['copilot_session_id'], first)
        self.assertEqual(self.flag('--session-id'), resumed['copilot_session_id'])
        self.assertEqual(self.flag('--max-ai-credits'), '40')
        self.assertEqual(resumed['native_ids'], [first, resumed['copilot_session_id']])

    def test_a_worker_whose_hook_bound_its_run_resumes_as_a_new_run(self):
        # Asha's Copilot hooks report the run's session ID; a resume never asks
        # Copilot to continue that session, it starts a new one with the context.
        row = self.launch(harness='copilot', max_credits=40)
        sid, first = row['session_id'], row['copilot_session_id']
        with self.acting_as(sid):
            self.hub.observe('session-start', native_id=first, cwd=str(self.project))
        self.assertEqual(self.hub.get(sid)['native_id'], first)
        self.tmux.dead = True
        resumed = self.hub.resume(sid, prompt='Continue with the tests')
        self.assertNotEqual(resumed['copilot_session_id'], first)
        self.assertEqual(self.flag('--session-id'), resumed['copilot_session_id'])
        self.assertFalse(any(arg.startswith('--resume') for arg in self.copilot_args()))
        argv = self.tmux.respawned[-1][1]
        brief = base64.b64decode(argv[argv.index(LAUNCHER) - 1]).decode()
        self.assertTrue(brief.startswith('--prompt=Previous assignment:'), brief[:80])
        self.assertIn('Continue with the tests', brief)

    def test_an_ended_run_resumes_whatever_its_outcome(self):
        # An exited, failed, budget-exhausted or asking run is stopped by the resume itself.
        cases = (('exited', [start(), usage(1), said('Done.'), shutdown(credits=1)], None),
                 ('failed', [start(), usage(1), error('rate_limit', 'Rate limited.'), shutdown()], None),
                 ('budget-exhausted', [start(cap=30), usage(28), shutdown(credits=28)], None),
                 ('needs-input', [start(), usage(1), shutdown(credits=1)], 'needs-input'))
        for index, (activity, events, report) in enumerate(cases):
            with self.subTest(activity=activity):
                self.tmux.dead = False
                row = self.launch(harness='copilot', max_credits=30,
                                  session_id=f'55555555-0000-4000-8000-00000000000{index}')
                sid = row['session_id']
                write_record(self.root / 'copilot-home', row['copilot_session_id'], events)
                if report:
                    with self.acting_as(sid):
                        self.hub.report(state=report, body='Which branch?')
                self.tmux.dead = True
                self.assertEqual(self.hub.show(sid)['activity'], activity)
                self.assertEqual(self.hub.resume(sid, prompt='Use main')['lifecycle'], 'open')

    def test_resuming_a_stopped_or_closed_worker_stops_nothing_again(self):
        for index, final in enumerate(('stopped', 'closed')):
            with self.subTest(final=final):
                self.tmux.dead = False
                sid = self.launch(harness='copilot', session_id=f'66666666-0000-4000-8000-00000000000{index}')['session_id']
                self.tmux.dead = True
                if final == 'stopped':
                    self.hub.stop(sid)
                else:
                    self.hub.close(sid, wait=1)
                self.assertEqual(self.hub.get(sid)['lifecycle'], final)
                with mock.patch.object(self.hub, '_stop', wraps=self.hub._stop) as stop:
                    self.assertEqual(self.hub.resume(sid, prompt='Continue')['lifecycle'], 'open')
                stop.assert_not_called()

    def test_a_resume_after_a_question_briefs_that_question(self):
        row = self.launch(harness='copilot', max_credits=40)
        sid = row['session_id']
        with self.acting_as(sid):
            self.hub.report(state='needs-input', body='Which branch should I use?')
        self.tmux.dead = True
        self.hub.resume(sid, prompt='Use main')
        argv = self.tmux.respawned[-1][1]
        brief = base64.b64decode(argv[argv.index(LAUNCHER) - 1]).decode()
        self.assertIn('Which branch should I use?', brief)
        self.assertLess(brief.index('Which branch should I use?'), brief.index('Use main'))

    def test_report_text_a_pane_cannot_take_is_cleaned_for_the_brief(self):
        # A Room prompt refuses control and format characters; report text may hold them.
        cases = (('needs-input', 'Which branch\u200b should I use?', 'Which branch should I use?'),
                 ('needs-input', '\x1b[31mWhich branch?\x1b[0m', 'Which branch?'),
                 ('needs-input', 'Ship it? \U0001F469\u200d\U0001F4BB', 'Ship it?'),
                 ('finished', 'Done\u200b, see\tthe notes', 'Done, see the notes'))
        for index, (state, body, shown) in enumerate(cases):
            with self.subTest(body=body):
                self.tmux.dead = False
                sid = self.reported(state, body, session_id=f'77777777-0000-4000-8000-00000000000{index}')
                self.assertEqual(self.hub.resume(sid, prompt='Use main')['lifecycle'], 'open')
                self.assertIn(shown, self.brief())

    def test_a_finished_report_adds_no_question(self):
        sid = self.reported('finished', 'Done')
        self.hub.resume(sid, prompt='Also add tests')
        self.assertIn('Previous reported result:\nDone', self.brief())
        self.assertNotIn('stopped to ask', self.brief())

    def test_a_long_question_is_cut(self):
        sid = self.reported('needs-input', 'Q' * 9000)
        self.hub.resume(sid, prompt='Use main')
        self.assertLess(self.brief().count('Q'), 2100)

    def test_a_brief_too_large_for_the_pane_is_refused_before_anything_changes(self):
        suffix = len(room_brief(dict(profile='worker', harness='copilot', transport='terminal',
                                     spec={'max_credits': 100}), '').encode())
        sid = self.reported('needs-input', 'Q' * 1900 + '?', prompt='A' * (MAX_PROMPT_BYTES - suffix - 200))
        before = self.hub.get(sid)
        with mock.patch.object(self.hub, '_stop', wraps=self.hub._stop) as stop, \
                self.assertRaisesRegex(StoreError, 'exceeds'):
            self.hub.resume(sid, prompt='Use main')
        stop.assert_not_called()
        after = self.hub.get(sid)
        self.assertEqual((after['generation'], after['lifecycle'], report_of(after)),
                         (before['generation'], before['lifecycle'], report_of(before)))

    def test_a_copilot_room_brief_gains_no_question(self):
        sid = self.launch(harness='copilot', profile='room')['session_id']
        with self.acting_as(sid):
            self.hub.report(state='needs-input', body='Which branch should I use?')
        self.tmux.dead = True
        self.hub.stop(sid)
        self.hub.resume(sid, prompt='Use main')
        self.assertNotIn('stopped to ask', self.brief())

    def test_an_exited_worker_from_before_credit_caps_is_refused_untouched(self):
        row = self.launch(harness='copilot')
        sid = row['session_id']
        self.hub._update(sid, spec={k: v for k, v in row['spec'].items() if k != 'max_credits'})
        self.tmux.dead = True
        with mock.patch.object(self.hub, '_stop', wraps=self.hub._stop) as stop, \
                self.assertRaisesRegex(StoreError, 'predates'):
            self.hub.resume(sid, prompt='Continue')
        stop.assert_not_called()
        self.assertEqual(self.hub.get(sid)['lifecycle'], 'open')

    # Other sessions resume as before.

    def test_another_worker_with_a_dead_pane_and_a_report_is_still_refused(self):
        sid = self.launch(harness='claude')['session_id']
        with self.acting_as(sid):
            self.hub.report(state='finished', body='Done')
        self.tmux.dead = True
        with self.assertRaisesRegex(StoreError, 'stop the previous session'):
            self.hub.resume(sid, prompt='Continue')

    def test_a_copilot_room_resumes_as_before(self):
        sid = self.launch(harness='copilot', profile='room')['session_id']
        self.tmux.dead = True
        self.hub.stop(sid)
        self.tmux.dead = False
        self.assertEqual(self.hub.resume(sid, prompt='Continue')['lifecycle'], 'open')
        self.assertEqual(self.copilot_args()[0], '--interactive')

    def test_a_copilot_room_with_a_hook_bound_id_still_refuses_native_resume(self):
        row = self.launch(harness='copilot', profile='room')
        sid = row['session_id']
        with self.acting_as(sid):
            self.hub.observe('session-start', native_id=NATIVE, cwd=str(self.project))
        self.tmux.dead = True
        self.hub.stop(sid)
        with self.assertRaisesRegex(StoreError, 'native resume unavailable'):
            self.hub.resume(sid, prompt='Continue')

    def test_a_copilot_worker_from_before_credit_caps_cannot_resume(self):
        row = self.launch(harness='copilot')
        sid = row['session_id']
        self.hub._update(sid, spec={k: v for k, v in row['spec'].items() if k != 'max_credits'})
        self.tmux.dead = True
        self.hub.stop(sid)
        with self.assertRaisesRegex(StoreError, 'predates'):
            self.hub.resume(sid, prompt='Continue')
        self.assertEqual(self.hub.get(sid)['lifecycle'], 'stopped')

    def test_a_worker_can_be_resumed(self):
        sid = self.launch(harness='copilot')['session_id']
        self.assertTrue(self.hub.show(sid)['capabilities']['resume'])

    # Running

    def test_a_live_run_reads_working_until_it_exits(self):
        # Prompt mode never waits for input, so a live pane is a running worker.
        row = self.launch(harness='copilot')
        sid = row['session_id']
        write_record(self.root / 'copilot-home', row['copilot_session_id'],
                     [start(), usage(1), said('Done.'), shutdown(credits=1)])
        live = self.hub.show(sid)
        self.assertEqual((live['observed'], live['activity']), ('working', 'working'))
        with self.acting_as(sid):
            self.hub.report(state='finished', body='Done')
        reported = self.hub.show(sid)
        self.assertEqual((reported['activity'], reported['reported_activity']), ('working', 'finished'))
        self.assertNotIn('finished', states_of(reported))
        self.tmux.dead = True
        self.assertIn('finished', states_of(self.hub.show(sid)))

    # Close

    def test_close_types_nothing_into_a_running_worker(self):
        sid = self.launch(harness='copilot')['session_id']
        self.hub._point(self.hub.get(sid), self.request(sid)['closure'])
        self.assertEqual(self.tmux.sent, [])

    def test_close_of_an_ended_worker_needs_no_wait(self):
        sid = self.launch(harness='copilot')['session_id']
        self.tmux.dead = True
        closed = self.hub.close(sid, wait=1)
        self.assertEqual(closed['lifecycle'], 'closed')
        self.assertEqual(self.tmux.sent, [])


if __name__ == '__main__':
    unittest.main()
