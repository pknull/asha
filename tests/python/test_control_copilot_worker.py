"""Unattended Copilot worker: one prompt-mode run per generation under a credit cap.

An attended Copilot Room is unchanged and keeps every prompt. The run's own
record (model, credits, how it ended) is covered in test_control_copilot_record.
"""
import base64
import unittest
from pathlib import Path

from lib.control.rooms import RoomError, room_launch_argv, room_tmux_argv
from lib.control.session_wait import states_of
from lib.control.store import StoreError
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
        self.hub.env['ASHA_COPILOT_CMD'] = '/usr/bin/true'

    def copilot_args(self):
        argv = self.tmux.respawned[-1][1]
        return argv[argv.index(LAUNCHER) + 2:]

    def flag(self, name):
        args = self.copilot_args()
        return args[args.index(name) + 1]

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

    # Running

    def test_a_live_run_reads_working_until_it_exits(self):
        # Prompt mode never waits for input, so a live pane is a running worker.
        sid = self.launch(harness='copilot')['session_id']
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
