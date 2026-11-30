"""CLI transport policy and per-session structured turn deadlines."""
import contextlib
import io
import json
import unittest
from pathlib import Path
from unittest import mock

from lib.control.config import load_config
from lib.control.store import StoreError
from tests.python import test_control_rooms as rooms_fixture


class LaunchFixture(unittest.TestCase):
    def setUp(self):
        rooms_fixture.RoomTests.setUp(self)
        self.addCleanup(self.temp.cleanup)
        from lib.control.session_hub import Hub
        self.config = load_config(self.env)
        self.hub = Hub(self.config, env=self.env, tmux=self.tmux)
        self.owner_start = self.enterContext(mock.patch(
            'lib.control.sessions.ensure_owners',
            return_value={'managed_sessions': 1, 'owners_started': 1}))
        self.enterContext(mock.patch('lib.control.hub_cli.Hub', return_value=self.hub))

    def cli(self, *argv):
        from lib.control import sessions
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = sessions.main(list(argv), env=self.env)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def launch_cli(self, *argv):
        return self.cli('launch', '--project', str(self.project), '--prompt', 'Sort the pebbles',
                        '--json', *argv)

    def assert_nothing_created(self):
        if self.hub.initialized():
            with self.hub.database() as db, db.transaction() as c:
                self.assertEqual(c.execute('SELECT count(*) FROM hub_sessions').fetchone()[0], 0)
                if c.execute("SELECT 1 FROM sqlite_master WHERE name='managed_sessions'").fetchone():
                    self.assertEqual(c.execute('SELECT count(*) FROM managed_sessions').fetchone()[0], 0)
        self.assertEqual(self.tmux.created, [])
        self.assertEqual(self.tmux.respawned, [])
        self.owner_start.assert_not_called()


class DefaultTransportTests(LaunchFixture):
    def test_default_transport_for_all_harnesses_and_profiles(self):
        from lib.control.session_hub import default_transport
        for harness in ('claude', 'codex', 'copilot', 'opencode', 'pi'):
            for profile in ('worker', 'room'):
                with self.subTest(harness=harness, profile=profile):
                    expected = 'structured' if profile == 'worker' and harness in {'claude', 'codex'} else 'terminal'
                    self.assertEqual(default_transport(harness, profile), expected)

    def test_cli_resolves_defaults_and_preserves_explicit_transports(self):
        cases = [
            ((), 'structured'),
            (('--harness', 'claude'), 'structured'),
            (('--harness', 'codex'), 'structured'),
            (('--harness', 'copilot'), 'terminal'),
            (('--harness', 'opencode'), 'terminal'),
            (('--harness', 'pi'), 'terminal'),
            (('--profile', 'room', '--harness', 'claude'), 'terminal'),
            (('--transport', 'terminal', '--harness', 'claude'), 'terminal'),
            (('--transport', 'structured', '--harness', 'copilot'), None),
        ]
        for flags, expected in cases:
            with self.subTest(flags=flags):
                panes = len(self.tmux.created)
                owners = self.owner_start.call_count
                code, out, err = self.launch_cli(*flags)
                if expected is None:
                    self.assertEqual(code, 2)
                    self.assertEqual(out, '')
                    self.assertEqual(err, 'asha control session: structured execution is supported only for Claude and Codex\n')
                    self.assertEqual(len(self.tmux.created), panes)
                    self.assertEqual(self.owner_start.call_count, owners)
                else:
                    self.assertEqual((code, err), (0, ''))
                    row = json.loads(out)
                    self.assertEqual(row['transport'], expected)
                    self.assertEqual(self.hub.get(row['session_id'])['spec']['transport'], expected)
                    self.assertEqual(len(self.tmux.created) - panes, int(expected == 'terminal'))
                    self.assertEqual(self.owner_start.call_count - owners, int(expected == 'structured'))


class LaunchTimeoutTests(LaunchFixture):
    def test_cli_turn_timeout_rejects_invalid_values(self):
        for value in ('59', '43201', 'abc', '1.5', '6_00', '+600', ' 600 ',
                      '600\n', '0600', '\u0666\u0660\u0660', '\uff16\uff10\uff10', '600.5', '', '000600'):
            with self.subTest(value=value):
                code, out, err = self.launch_cli('--turn-timeout', value)
                self.assert_nothing_created()
                self.assertEqual((code, out), (2, ''))
                self.assertEqual(err, 'asha control session: turn timeout must be an integer from 60 through 43200 seconds\n')

    def test_cli_turn_timeout_accepts_bounds_and_omission(self):
        for value in (60, 600, 43200, None):
            with self.subTest(value=value):
                flags = () if value is None else ('--turn-timeout', str(value))
                code, out, err = self.launch_cli('--harness', 'claude', *flags)
                self.assertEqual((code, err), (0, ''))
                row = json.loads(out)
                self.assertEqual(row['transport'], 'structured')
                code, out, err = self.cli('show', row['session_id'], '--json')
                self.assertEqual((code, err), (0, ''))
                spec = json.loads(out)['spec']
                if value is None:
                    self.assertNotIn('turn_timeout', spec)
                else:
                    self.assertEqual(spec['turn_timeout'], value)
                    self.assertIs(type(spec['turn_timeout']), int)

    def test_cli_turn_timeout_refuses_terminal_before_creation(self):
        for flags in (('--profile', 'room'), ('--harness', 'pi'), ('--harness', 'copilot'),
                      ('--harness', 'opencode'), ('--transport', 'terminal')):
            with self.subTest(flags=flags):
                code, out, err = self.launch_cli('--turn-timeout', '600', *flags)
                self.assert_nothing_created()
                self.assertEqual((code, out), (2, ''))
                self.assertEqual(err, 'asha control session: a terminal session has no turn deadline\n')

    def test_hub_turn_timeout_rejects_invalid_values(self):
        for value in (59, 43201, 'abc', '1.5', '600', 1.5, 60.0, True, False):
            with self.subTest(value=value):
                with self.assertRaisesRegex(StoreError, 'turn timeout must be an integer from 60 through 43200 seconds'):
                    self.hub.launch(project=str(self.project), prompt='Sort the pebbles',
                                    transport='structured', turn_timeout=value)
                self.assert_nothing_created()

    def test_hub_turn_timeout_refuses_terminal_before_creation(self):
        for options in ({}, {'profile': 'room'}, {'harness': 'pi'}, {'harness': 'copilot'},
                        {'harness': 'opencode'}, {'transport': 'terminal', 'harness': 'codex'}):
            with self.subTest(options=options):
                with self.assertRaisesRegex(StoreError, 'a terminal session has no turn deadline'):
                    self.hub.launch(project=str(self.project), prompt='Sort the pebbles',
                                    turn_timeout=600, **options)
                self.assert_nothing_created()

    def test_hub_turn_timeout_accepts_bounds_and_preserves_omitted_spec(self):
        for value in (60, 43200, None):
            with self.subTest(value=value):
                options = {} if value is None else {'turn_timeout': value}
                row = self.hub.launch(project=str(self.project), prompt='Sort the pebbles',
                                      transport='structured', **options)
                spec = self.hub.get(row['session_id'])['spec']
                expected = dict(project=str(self.project), prompt='Sort the pebbles', harness='claude',
                                profile='worker', name='Sort the pebbles', transport='structured')
                if value is not None:
                    expected['turn_timeout'] = value
                self.assertEqual(spec, expected)
                again = self.hub.launch(project=str(self.project), prompt='Sort the pebbles',
                                        transport='structured', session_id=row['session_id'], **options)
                self.assertEqual(again['session_id'], row['session_id'])


class LaunchBudgetTests(LaunchFixture):
    def test_cli_max_turns_rejects_invalid_values(self):
        for value in ('0', '101', '-1', 'abc', '1.5', '6_00', '+600', ' 600 ',
                      '600\n', '0600', '\u0666\u0660\u0660', '600.5', '', '000001',
                      '1_2', '+12', ' 12 ', '12\n', '012', '\u0661\u0662', '\uff11\uff12', '12.5'):
            with self.subTest(value=value):
                code, out, err = self.launch_cli('--max-turns', value)
                self.assertEqual((code, out), (2, ''))
                self.assertEqual(err, 'asha control session: max turns must be an integer from 1 through 100\n')
                self.assert_nothing_created()

    def test_hub_max_turns_rejects_invalid_values(self):
        for value in (0, 101, -1, '12', 'abc', 1.5, 12.0, True, False):
            with self.subTest(value=value):
                with self.assertRaisesRegex(StoreError, 'max turns must be an integer from 1 through 100'):
                    self.hub.launch(project=str(self.project), prompt='Sort the pebbles',
                                    transport='structured', max_turns=value)
                self.assert_nothing_created()

    def test_cli_max_turns_reaches_store_and_omission_preserves_default(self):
        from lib.control.session_store import SessionStore
        for harness in ('claude', 'codex'):
            for value in (1, 12, 100, None):
                with self.subTest(harness=harness, value=value):
                    flags = () if value is None else ('--max-turns', str(value))
                    code, out, err = self.launch_cli('--harness', harness, *flags)
                    self.assertEqual((code, err), (0, ''))
                    sid = json.loads(out)['session_id']
                    spec = self.hub.get(sid)['spec']
                    if value is None:
                        self.assertNotIn('max_turns', spec)
                    else:
                        self.assertEqual(spec['max_turns'], value)
                        self.assertIs(type(spec['max_turns']), int)
                    with SessionStore(self.config) as sessions:
                        self.assertEqual(sessions.get(sid)['max_turns'], 12 if value is None else value)

    def test_hub_max_turns_accepts_bounds_and_preserves_spec_identity(self):
        from lib.control.session_store import SessionStore
        for value in (1, 100, None):
            with self.subTest(value=value):
                options = {} if value is None else {'max_turns': value}
                row = self.hub.launch(project=str(self.project), prompt='Sort the pebbles',
                                      transport='structured', **options)
                sid = row['session_id']
                expected = dict(project=str(self.project), prompt='Sort the pebbles', harness='claude',
                                profile='worker', name='Sort the pebbles', transport='structured')
                if value is not None:
                    expected['max_turns'] = value
                self.assertEqual(self.hub.get(sid)['spec'], expected)
                with SessionStore(self.config) as sessions:
                    self.assertEqual(sessions.get(sid)['max_turns'], 12 if value is None else value)
                again = self.hub.launch(project=str(self.project), prompt='Sort the pebbles',
                                        transport='structured', session_id=sid, **options)
                self.assertEqual(again['session_id'], sid)
                with self.assertRaisesRegex(StoreError, 'session ID already has another assignment'):
                    self.hub.launch(project=str(self.project), prompt='Sort the pebbles',
                                    transport='structured', session_id=sid, max_turns=2)

    def test_cli_max_turns_refuses_terminal_resolutions_before_creation(self):
        for flags in (('--profile', 'room'), ('--harness', 'pi'), ('--harness', 'copilot'),
                      ('--harness', 'opencode'), ('--transport', 'terminal')):
            with self.subTest(flags=flags):
                code, out, err = self.launch_cli('--max-turns', '12', *flags)
                self.assertEqual((code, out), (2, ''))
                self.assertEqual(err, 'asha control session: a terminal session has no turn budget\n')
                self.assert_nothing_created()

    def test_hub_max_turns_refuses_terminal_and_unsupported_structured_launches(self):
        cases = (
            ({}, 'a terminal session has no turn budget'),
            ({'profile': 'room'}, 'a terminal session has no turn budget'),
            ({'harness': 'pi'}, 'a terminal session has no turn budget'),
            ({'harness': 'copilot'}, 'a terminal session has no turn budget'),
            ({'harness': 'opencode'}, 'a terminal session has no turn budget'),
            ({'transport': 'structured', 'profile': 'room'}, 'Rooms use interactive terminal sessions'),
            ({'transport': 'structured', 'harness': 'pi'}, 'structured execution is supported only for Claude and Codex'),
            ({'transport': 'structured', 'harness': 'copilot'}, 'structured execution is supported only for Claude and Codex'),
            ({'transport': 'structured', 'harness': 'opencode'}, 'structured execution is supported only for Claude and Codex'),
        )
        for options, error in cases:
            with self.subTest(options=options):
                with self.assertRaisesRegex(StoreError, error):
                    self.hub.launch(project=str(self.project), prompt='Sort the pebbles', max_turns=12, **options)
                self.assert_nothing_created()

    def test_launch_help_describes_transport_and_limits(self):
        code, out, err = self.cli('launch', '--help')
        self.assertEqual((code, err), (0, ''))
        help_text = ' '.join(out.split())
        self.assertIn('default: Claude/Codex workers use structured; everything else uses a terminal', help_text)
        self.assertIn('structured turn budget, 1 to 100 (default: 12)', help_text)
        self.assertIn('structured turn deadline, 60 to 43200 seconds (default: 1800)', help_text)
        self.assert_nothing_created()


class ResumeBudgetTests(LaunchFixture):
    def complete_turn(self, sessions, sid, generation):
        from lib.control.sessions import run_turn
        turn = sessions.claim_turn(sid, generation)
        self.assertIsNotNone(turn)
        with mock.patch('lib.control.session_ipc.SessionRequestServer'), \
             mock.patch('lib.control.sessions.ClaudeTransport') as transport:
            transport.return_value.events.return_value = iter([('completed', {'summary': 'Sorted'})])
            run_turn(sessions, sessions.get(sid), turn, env=self.env,
                     root=Path(__file__).resolve().parents[2])
        self.assertEqual(sessions.get(sid)['state'], 'idle')
        return turn

    def exhausted_session(self):
        from lib.control.session_store import SessionStore
        # Create through the pre-existing default path so resume regressions
        # exercise recovery independently of the new launch flag.
        row = self.hub.launch(project=str(self.project), prompt='Sort the pebbles', transport='structured')
        sid = row['session_id']
        with SessionStore(self.config) as sessions:
            owner = sessions.claim_owner(sid)
            for number in range(12):
                if number:
                    self.hub.send(sid, 'Count the pebbles', key='count-' + str(number))
                self.complete_turn(sessions, sid, owner['generation'])
            self.hub.send(sid, 'Polish the pebbles', key='polish')
            self.assertIsNone(sessions.claim_turn(sid, owner['generation']))
            self.assertEqual(sessions.get(sid)['state'], 'budget-exhausted')
            sessions.release_owner(sid, owner['generation'])
            digest = sessions.recovery_digest(sessions.get(sid))
        self.owner_start.reset_mock()
        self.assertEqual(self.hub.show(sid)['activity'], 'budget-exhausted')
        return sid, digest

    def test_cli_higher_budget_resumes_and_runs_another_turn(self):
        from lib.control.session_store import SessionStore
        sid, digest = self.exhausted_session()
        code, out, err = self.cli('resume', sid, '--text', 'Finish polishing', '--digest', digest,
                                  '--max-turns', '13', '--json')
        self.assertEqual((code, err), (0, ''))
        self.assertEqual(json.loads(out)['session_id'], sid)
        self.owner_start.assert_called_once()
        with SessionStore(self.config) as sessions:
            self.assertEqual(sessions.get(sid)['max_turns'], 13)
            owner = sessions.claim_owner(sid)
            turn = self.complete_turn(sessions, sid, owner['generation'])
            self.assertTrue(turn['body'].startswith('Finish polishing'))
            self.assertEqual(sessions.get(sid)['turns'], 13)
        # A recovery amendment does not rewrite the original launch spec.
        self.assertNotIn('max_turns', self.hub.get(sid)['spec'])

    def test_cli_exhausted_budget_refuses_lower_equal_and_omitted(self):
        from lib.control.session_store import SessionStore
        sid, digest = self.exhausted_session()
        before = self.hub.get(sid)
        with SessionStore(self.config) as sessions:
            snapshot = sessions.snapshot(sid)
            for value in ('11', '12', None):
                with self.subTest(value=value):
                    flags = () if value is None else ('--max-turns', value)
                    code, out, err = self.cli('resume', sid, '--text', 'Finish polishing',
                                              '--digest', digest, '--json', *flags)
                    self.assertEqual((code, out), (2, ''))
                    self.assertEqual(err, 'asha control session: recovery requires a remaining turn budget (at most 100)\n')
                    self.assertEqual(sessions.snapshot(sid), snapshot)
                    self.assertEqual(self.hub.get(sid), before)
                    self.owner_start.assert_not_called()

    def test_cli_resume_budget_rejects_bad_values(self):
        from lib.control.session_store import SessionStore
        sid, digest = self.exhausted_session()
        with SessionStore(self.config) as sessions:
            before = sessions.snapshot(sid)
            for value in ('0', '101', '1_3', '+13', ' 13 ', '13\n', '013', '\u0661\u0663', '\uff11\uff13', '13.5', '', '000013'):
                with self.subTest(value=value):
                    code, out, err = self.cli('resume', sid, '--text', 'Finish polishing',
                                              '--digest', digest, '--max-turns', value, '--json')
                    self.assertEqual((code, out), (2, ''))
                    self.assertEqual(err, 'asha control session: max turns must be an integer from 1 through 100\n')
                    self.assertEqual(sessions.snapshot(sid), before)
                    self.owner_start.assert_not_called()

    def test_hub_resume_preserves_digest_guards_with_budget(self):
        from lib.control.session_store import SessionStore
        sid, digest = self.exhausted_session()
        with SessionStore(self.config) as sessions:
            before = sessions.snapshot(sid)
            row = self.hub.get(sid)
            for supplied, error in ((None, 'supply --digest'), ('stale-review', 'session changed since recovery was reviewed')):
                with self.subTest(digest=supplied):
                    with self.assertRaisesRegex(StoreError, error):
                        self.hub.resume(sid, prompt='Finish polishing', expected_digest=supplied, max_turns=100)
                    self.assertEqual(sessions.snapshot(sid), before)
                    self.assertEqual(self.hub.get(sid), row)
                    self.owner_start.assert_not_called()
            self.hub.resume(sid, prompt='Finish polishing', expected_digest=digest, max_turns=100)
            self.assertEqual(sessions.get(sid)['max_turns'], 100)

    def test_store_refuses_reduction_even_with_turns_remaining_and_accepts_unchanged_budget(self):
        from lib.control.session_store import SessionStore
        row = self.hub.launch(project=str(self.project), prompt='Sort the pebbles', transport='structured')
        sid = row['session_id']
        self.hub.stop(sid)
        self.owner_start.reset_mock()
        with SessionStore(self.config) as sessions:
            digest = sessions.recovery_digest(sessions.get(sid))
            before = sessions.snapshot(sid)
            with self.assertRaisesRegex(StoreError, 'recovery requires a remaining turn budget'):
                self.hub.resume(sid, prompt='Count the pebbles', expected_digest=digest, max_turns=11)
            self.assertEqual(sessions.snapshot(sid), before)
            self.owner_start.assert_not_called()
            self.hub.resume(sid, prompt='Count the pebbles', expected_digest=digest, max_turns=12)
            self.assertEqual(sessions.get(sid)['max_turns'], 12)

    def test_terminal_resume_refuses_budget_but_accepts_omission(self):
        row = self.hub.launch(project=str(self.project), prompt='Sort the pebbles')
        sid = row['session_id']
        self.hub.stop(sid)
        before = self.hub.get(sid)
        panes, respawns = list(self.tmux.created), list(self.tmux.respawned)
        code, out, err = self.cli('resume', sid, '--text', 'Count the pebbles', '--max-turns', '12', '--json')
        self.assertEqual((code, out), (2, ''))
        self.assertEqual(err, 'asha control session: a terminal session has no turn budget\n')
        with self.assertRaisesRegex(StoreError, 'a terminal session has no turn budget'):
            self.hub.resume(sid, prompt='Count the pebbles', max_turns=12)
        self.assertEqual(self.hub.get(sid), before)
        self.assertEqual(self.tmux.created, panes)
        self.assertEqual(self.tmux.respawned, respawns)
        self.owner_start.assert_not_called()
        code, out, err = self.cli('resume', sid, '--text', 'Count the pebbles', '--json')
        self.assertEqual((code, err), (0, ''))
        self.assertEqual(json.loads(out)['generation'], 2)

    def test_resume_after_failed_creation_applies_budget(self):
        from lib.control.session_store import SessionStore
        import uuid
        sid = str(uuid.uuid4())
        with mock.patch.object(SessionStore, '_create_in_transaction', side_effect=StoreError('creation interrupted')):
            with self.assertRaisesRegex(StoreError, 'creation interrupted'):
                self.hub.launch(project=str(self.project), prompt='Sort the pebbles',
                                transport='structured', session_id=sid)
        code, out, err = self.cli('resume', sid, '--text', 'Count the pebbles', '--max-turns', '20', '--json')
        self.assertEqual((code, err), (0, ''))
        self.assertEqual(json.loads(out)['session_id'], sid)
        with SessionStore(self.config) as sessions:
            self.assertEqual(sessions.get(sid)['max_turns'], 20)
        self.assertNotIn('max_turns', self.hub.get(sid)['spec'])


class RunTurnTimeoutTests(LaunchFixture):
    def assert_turn_timeouts(self, stored, expected):
        from lib.control.session_harness import ClaudeTransport, CodexTransport
        from lib.control.session_store import SessionStore
        from lib.control.sessions import run_turn
        # The deadline reaches the real transport constructor; sockets and
        # provider events are independent services and remain local doubles.
        with mock.patch('lib.control.session_ipc.SessionRequestServer'), \
             mock.patch('lib.control.codex_actor.CodexActor'):
            for harness in ('claude', 'codex'):
                with self.subTest(harness=harness):
                    row = self.hub.launch(project=str(self.project), prompt='Sort the pebbles',
                                          harness=harness, transport='structured')
                    sid = row['session_id']
                    self.hub._update(sid, spec=dict(row['spec'], **stored))
                    seen = []

                    def factory(argv, **kwargs):
                        transport = (ClaudeTransport if harness == 'claude' else CodexTransport)(argv, **kwargs)
                        seen.append((kwargs.get('timeout'), transport.timeout, transport.permission_timeout))
                        transport.events = lambda *_args, **_kwargs: iter([('completed', {'summary': 'Sorted'})])
                        return transport

                    with SessionStore(self.config) as sessions:
                        owner = sessions.claim_owner(sid)
                        for phase in ('opening', 'followup', 'close'):
                            if phase == 'followup':
                                self.hub.send(sid, 'Count the pebbles', key='count')
                            elif phase == 'close':
                                closing = self.hub.request_close(sid, wait=60)
                                self.assertEqual(closing['lifecycle'], 'closing')
                            turn = sessions.claim_turn(sid, owner['generation'])
                            self.assertIsNotNone(turn, phase)
                            run_turn(sessions, sessions.get(sid), turn, env=self.env,
                                     root=Path(__file__).resolve().parents[2], transport_factory=factory)
                        self.assertEqual(sessions.get(sid)['turns'], 3)
                    self.assertEqual(seen, [(expected, expected, 86400)] * 3)

    def test_stored_timeout_reaches_opening_followup_and_close_turns(self):
        self.assert_turn_timeouts({'turn_timeout': 600}, 600)

    def test_missing_timeout_uses_default_on_every_turn(self):
        self.assert_turn_timeouts({}, 1800)

    def test_hostile_timeouts_use_default_on_every_turn(self):
        for value in (True, '600', 0, 10 ** 9, None, 600.0):
            with self.subTest(value=value):
                self.assert_turn_timeouts({'turn_timeout': value}, 1800)
