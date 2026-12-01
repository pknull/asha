"""Stage F1: what Control shows about provider usage limits.

B: Claude's "approaching the limit" warning on the session row and in show.
Facts only; nothing here changes what counts as a failure.
"""
import time
import unittest
import uuid

from lib.control.session_harness import decode_claude
from tests.python import test_control_session_hub as hub_fixture


def limit_event(status, reset=None, window="five_hour"):
    info = {"status": status, "rateLimitType": window}
    if reset is not None:
        info["resetsAt"] = reset
    return {"type": "rate_limit_event", "rate_limit_info": info}


SUCCESS = {"type": "result", "subtype": "success", "result": "Done"}


class StructuredTurns:
    """Drive structured Claude turns straight through the store, as a turn owner would."""

    def structured(self):
        return self.launch(transport='structured')['session_id']

    def turn(self, sid, frames, *, follow_up=False):
        from lib.control.session_store import SessionStore
        with SessionStore(self.config) as sessions:
            if follow_up:
                sessions.enqueue(sid, 'Next part', key=str(uuid.uuid4()))
            session = sessions.claim_owner(sid)
            message = sessions.claim_turn(sid, session['generation'])
            outcome = None
            for frame in frames:
                for kind, payload in decode_claude(frame):
                    sessions.observe(sid, session['generation'], message['turn_id'], kind, payload)
                    if kind in {'completed', 'failed'}:
                        outcome = kind == 'completed'
            sessions.finish(sid, session['generation'], message['turn_id'], success=bool(outcome))
            # The in-process owner exits before the operator reads the row.
            with sessions.db.transaction(write=True) as c:
                c.execute('UPDATE managed_sessions SET owner_pid=NULL,owner_identity=NULL WHERE session_id=?', (sid,))
            return message['turn_id']


class ProviderWarningTests(StructuredTurns, unittest.TestCase):
    setUp = hub_fixture.SessionHubTests.setUp
    launch = hub_fixture.SessionHubTests.launch

    def test_warning_is_on_show_and_list_with_its_reset(self):
        reset = int(time.time()) + 3600
        sid = self.structured()
        before = time.time()
        turn = self.turn(sid, [limit_event('allowed_warning', reset), SUCCESS])
        row = self.hub.show(sid)
        warning = row['provider_warning']
        self.assertEqual({k: warning[k] for k in ('provider', 'status', 'window', 'reset_at', 'turn_id')},
                         {'provider': 'claude', 'status': 'allowed_warning', 'window': 'five_hour',
                          'reset_at': reset, 'turn_id': turn})
        self.assertGreaterEqual(warning['observed_at'], before)
        # A warning is not a failure: the turn still reads finished, with no recovery.
        self.assertEqual(row['activity'], 'finished')
        self.assertIsNone(row['recovery'])
        listed = self.hub.list(include_closed=True)['rows'][0]
        self.assertEqual(listed['provider_warning']['reset_at'], reset)

    def test_later_allowed_for_the_same_window_clears_the_warning(self):
        sid = self.structured()
        self.turn(sid, [limit_event('allowed_warning', int(time.time()) + 3600), SUCCESS])
        self.turn(sid, [limit_event('allowed', int(time.time()) + 3600), SUCCESS], follow_up=True)
        self.assertIsNone(self.hub.show(sid)['provider_warning'])

    def test_a_turn_without_limit_news_keeps_the_earlier_warning(self):
        reset = int(time.time()) + 3600
        sid = self.structured()
        self.turn(sid, [limit_event('allowed_warning', reset), SUCCESS])
        self.turn(sid, [SUCCESS], follow_up=True)
        self.assertEqual(self.hub.show(sid)['provider_warning']['reset_at'], reset)

    def test_warning_then_rejection_of_the_window_is_the_failure_not_a_warning(self):
        reset = int(time.time()) + 3600
        sid = self.structured()
        self.turn(sid, [limit_event('allowed_warning', reset), limit_event('rejected', reset),
                        {"type": "result", "subtype": "error_during_execution", "is_error": True}])
        row = self.hub.show(sid)
        self.assertIsNone(row['provider_warning'])
        self.assertEqual(row['recovery']['category'], 'quota')
        self.assertEqual(row['recovery']['retry_not_before'], reset)

    def test_another_windows_warning_stands_beside_a_rejection(self):
        short, weekly = int(time.time()) + 3600, int(time.time()) + 86400
        sid = self.structured()
        self.turn(sid, [limit_event('allowed_warning', weekly, 'seven_day'), limit_event('rejected', short),
                        {"type": "result", "subtype": "error_during_execution", "is_error": True}])
        row = self.hub.show(sid)
        self.assertEqual((row['provider_warning']['window'], row['provider_warning']['reset_at']), ('seven_day', weekly))
        self.assertEqual(row['recovery']['retry_not_before'], short)

    def test_a_later_turn_with_no_limit_news_keeps_the_warning(self):
        # M7: a server error, cancellation or budget stop says nothing about limits.
        reset = int(time.time()) + 3600
        for ending in ({"type": "result", "subtype": "success", "is_error": True, "api_error_status": 500},
                       {"type": "result", "subtype": "error_max_turns", "is_error": True}):
            with self.subTest(ending=ending):
                sid = self.structured()
                self.turn(sid, [limit_event('allowed_warning', reset), SUCCESS])
                self.turn(sid, [ending], follow_up=True)
                self.assertEqual(self.hub.show(sid)['provider_warning']['reset_at'], reset)

    def test_a_later_turn_about_another_window_keeps_this_windows_warning(self):
        reset = int(time.time()) + 3600
        sid = self.structured()
        self.turn(sid, [limit_event('allowed_warning', reset), SUCCESS])
        self.turn(sid, [limit_event('allowed', reset + 86400, 'seven_day'), SUCCESS], follow_up=True)
        self.assertEqual(self.hub.show(sid)['provider_warning']['window'], 'five_hour')
        self.turn(sid, [limit_event('allowed', reset), SUCCESS], follow_up=True)
        self.assertIsNone(self.hub.show(sid)['provider_warning'])

    def test_row_fact_names_the_warning_only_while_its_reset_is_ahead(self):
        from lib.control.session_presentation import row_facts, when
        reset = int(time.time()) + 3600
        row = {'provider_warning': {'provider': 'claude', 'status': 'allowed_warning', 'window': 'five_hour',
                                    'reset_at': reset, 'turn_id': 't', 'observed_at': time.time()}}
        self.assertIn('Claude usage warning (five_hour), resets ' + when(reset), row_facts(row))
        row['provider_warning']['reset_at'] = int(time.time()) - 60
        self.assertFalse([fact for fact in row_facts(row) if 'usage warning' in fact])
        row['provider_warning']['reset_at'] = None
        self.assertIn('Claude usage warning (five_hour)', row_facts(row))

    def test_terminal_and_record_less_rows_carry_no_warning(self):
        terminal = self.launch()['session_id']
        self.assertIsNone(self.hub.show(terminal)['provider_warning'])


if __name__ == '__main__':
    unittest.main()


class AvailabilityTests(StructuredTurns, unittest.TestCase):
    """C: one read-only report of recorded limit facts per harness, with age and provenance."""
    setUp = hub_fixture.SessionHubTests.setUp
    launch = hub_fixture.SessionHubTests.launch

    def read(self, **kwargs):
        from lib.control.provider_availability import read
        return read(self.config, self.env, **kwargs)

    def codex_failure(self, reset):
        from lib.control.session_store import SessionStore
        from tests.python.test_control_provider_recovery import snapshot, USAGE_ERROR
        from tests.python.test_control_codex_protocol import CodexProtocolTests
        sid = self.hub.launch(project=str(self.project), prompt='Trim the games', name='Codex job',
                              harness='codex', transport='structured')['session_id']
        helper = CodexProtocolTests()
        protocol = helper.protocol()
        helper.ready(protocol)
        with SessionStore(self.config) as sessions:
            session = sessions.claim_owner(sid)
            message = sessions.claim_turn(sid, session['generation'])
            for frame in (snapshot(primary=(100, reset)),
                          {"method": "turn/completed", "params": {"threadId": "thread-1", "turnId": "turn-1",
                           "turn": {"id": "turn-1", "status": "failed", "error": USAGE_ERROR}}}):
                for kind, payload in protocol.feed(frame):
                    sessions.observe(sid, session['generation'], message['turn_id'], kind, payload)
            sessions.finish(sid, session['generation'], message['turn_id'], success=False)
        return sid

    def claude_quota(self, reset):
        sid = self.structured()
        self.turn(sid, [limit_event('rejected', reset), {"type": "result", "subtype": "error_during_execution", "is_error": True}])
        return sid

    def test_no_records_reports_null_facts_and_no_verdict(self):
        report = self.read()
        self.assertEqual(report['contract'], 'asha.provider-availability.v1')
        self.assertEqual(set(report['harnesses']), {'claude', 'codex'})
        for harness, facts in report['harnesses'].items():
            # Facts only: no field says which harness to use.
            self.assertEqual(set(facts), {'quota_failure', 'stated_reset_ahead', 'warning'}, harness)
            self.assertIsNone(facts['quota_failure'])
            self.assertIsNone(facts['stated_reset_ahead'])
            self.assertIsNone(facts['warning'])

    def test_newest_quota_failure_per_harness_with_reset_age_and_provenance(self):
        from unittest import mock
        now = time.time()
        with mock.patch('lib.control.provider_recovery.time.time', return_value=now - 7200):
            self.claude_quota(int(now) - 3600)
        with mock.patch('lib.control.provider_recovery.time.time', return_value=now - 60):
            newest = self.claude_quota(int(now) + 3600)
        codex = self.codex_failure(int(now) + 7200)
        report = self.read(now=now)
        claude = report['harnesses']['claude']['quota_failure']
        self.assertEqual(claude['session_id'], newest)
        self.assertEqual(claude['retry_not_before'], int(now) + 3600)
        self.assertTrue(claude['reset_ahead'])
        self.assertEqual(claude['reset_source'], 'rate_limit_event')
        self.assertAlmostEqual(claude['age_seconds'], 60, delta=2)
        self.assertEqual(claude['provenance'], 'structured turn recovery')
        codex_fact = report['harnesses']['codex']['quota_failure']
        self.assertEqual((codex_fact['session_id'], codex_fact['retry_not_before'], codex_fact['reset_source']),
                         (codex, int(now) + 7200, 'rate_limits_updated'))
        later = self.read(now=now + 7201)
        self.assertFalse(later['harnesses']['codex']['quota_failure']['reset_ahead'])

    def test_a_quota_failure_without_a_stated_reset_says_so(self):
        sid = self.structured()
        self.turn(sid, [{"type": "result", "subtype": "success", "is_error": True, "api_error_status": 429}])
        fact = self.read()['harnesses']['claude']['quota_failure']
        self.assertEqual(fact['session_id'], sid)
        self.assertIsNone(fact['retry_not_before'])
        self.assertIsNone(fact['reset_ahead'])
        self.assertIsNone(fact['reset_source'])

    def test_other_failures_are_not_quota_facts(self):
        sid = self.structured()
        self.turn(sid, [{"type": "assistant", "error": "authentication_failed"},
                        {"type": "result", "subtype": "error_during_execution", "is_error": True}])
        self.assertIsNone(self.read()['harnesses']['claude']['quota_failure'])

    def test_newest_standing_warning_is_reported_per_harness(self):
        reset = int(time.time()) + 3600
        sid = self.structured()
        self.turn(sid, [limit_event('allowed_warning', reset), SUCCESS])
        warning = self.read()['harnesses']['claude']['warning']
        self.assertEqual((warning['session_id'], warning['window'], warning['reset_at']), (sid, 'five_hour', reset))
        self.assertTrue(warning['reset_ahead'])
        self.assertIn('age_seconds', warning)
        self.assertIsNone(self.read()['harnesses']['codex']['warning'])

    def test_a_stated_reset_still_ahead_survives_a_newer_failure_without_one(self):
        # M2: the newest failure may state no reset; the provider's earlier statement still stands.
        from unittest import mock
        now = time.time()
        with mock.patch('lib.control.provider_recovery.time.time', return_value=now - 600):
            stated = self.claude_quota(int(now) + 3600)
        with mock.patch('lib.control.provider_recovery.time.time', return_value=now - 60):
            newest = self.structured()
            self.turn(newest, [{"type": "result", "subtype": "success", "is_error": True, "api_error_status": 429}])
        facts = self.read(now=now)['harnesses']['claude']
        self.assertEqual(facts['quota_failure']['session_id'], newest)
        self.assertIsNone(facts['quota_failure']['retry_not_before'])
        ahead = facts['stated_reset_ahead']
        self.assertEqual((ahead['session_id'], ahead['retry_not_before'], ahead['reset_source']),
                         (stated, int(now) + 3600, 'rate_limit_event'))
        self.assertIsNone(self.read(now=now + 3601)['harnesses']['claude']['stated_reset_ahead'])

    def test_a_reset_the_keeper_overrode_is_not_stated_ahead(self):
        from lib.control.session_store import SessionStore
        sid = self.claude_quota(int(time.time()) + 3600)
        with SessionStore(self.config) as sessions:
            current = sessions.get(sid)
            sessions.resume(sid, prompt='Quota confirmed', expected_digest=sessions.recovery_digest(current),
                            quota_reset_override='Account shows quota available')
        self.assertIsNone(self.read()['harnesses']['claude']['stated_reset_ahead'])

    def test_a_newer_sessions_allowed_ends_an_older_sessions_warning(self):
        # M7: limits are account-wide, so each window's newest status across sessions decides.
        from unittest import mock
        reset = int(time.time()) + 3600
        older = self.structured()
        self.turn(older, [limit_event('allowed_warning', reset), SUCCESS])
        with mock.patch('lib.control.session_store.time.time', return_value=time.time() + 60):
            newer = self.structured()
            self.turn(newer, [limit_event('allowed', reset), limit_event('allowed_warning', reset + 86400, 'seven_day'),
                              SUCCESS])
        warning = self.read()['harnesses']['claude']['warning']
        self.assertEqual((warning['session_id'], warning['window']), (newer, 'seven_day'))
        with mock.patch('lib.control.session_store.time.time', return_value=time.time() + 120):
            self.turn(newer, [limit_event('allowed', reset + 86400, 'seven_day'), SUCCESS], follow_up=True)
        self.assertIsNone(self.read()['harnesses']['claude']['warning'])

    def fake_argv(self):
        import sys
        from pathlib import Path
        return [sys.executable, str(Path(__file__).resolve().parents[1] / 'fixtures' / 'fake_codex_app_server.py')]

    def live(self, mode='ok', **kwargs):
        import tempfile
        from lib.control.provider_availability import codex_live
        log = tempfile.NamedTemporaryFile(delete=False, dir=self.temp.name, suffix='.log').name
        env = dict(self.env, FAKE_CODEX_MODE=mode, FAKE_CODEX_LOG=log, ASHA_HUB_SESSION_ID='hub-sid',
                   ASHA_CONTROL_TOKEN='x', TMUX='/tmp/tmux-1/default,1,0', ASHA_ROOM_ID='room')
        result = codex_live(env, argv=self.fake_argv(), **kwargs)
        import json
        with open(log) as fh:
            seen = [json.loads(line) for line in fh]
        return result, seen

    def test_live_codex_read_reports_limits_without_account_data_or_a_thread(self):
        import json
        result, seen = self.live()
        self.assertEqual(result['status'], 'read')
        self.assertIs(result['ordinary_usage_allowed'], False)
        self.assertEqual(result['limits']['codex']['windows']['primary'],
                         {'used_percent': 100, 'window_minutes': 300, 'resets_at': 2000000000})
        self.assertEqual(result['limits']['codex']['limit_reached'], 'rate_limit_reached')
        self.assertIn('no model call', result['provenance'])
        text = json.dumps(result)
        for private in ('acct-secret-123', 'accountId', 'credits', 'balance', 'planType', '"pro"'):
            self.assertNotIn(private, text)
        methods = [entry['method'] for entry in seen if 'method' in entry]
        self.assertEqual(methods, ['initialize', 'initialized', 'account/rateLimits/read'])
        env = seen[0]
        self.assertFalse([k for k in env['env'] if k.startswith(('ASHA_HUB_', 'ASHA_CONTROL_', 'TMUX'))
                          or k == 'ASHA_ROOM_ID'])
        self.assertEqual((env['profile'], env['persona']), ('worker', '0'))

    def test_live_read_failures_are_unavailable_never_raised(self):
        for mode in ('silent', 'error', 'garbage'):
            with self.subTest(mode=mode):
                started = time.monotonic()
                result, _ = self.live(mode, timeout=2)
                self.assertEqual(result['status'], 'unavailable')
                self.assertTrue(result['reason'])
                self.assertLess(time.monotonic() - started, 8)
        from lib.control.provider_availability import codex_live
        missing = codex_live(self.env, argv=['/nonexistent/codex-app-server'])
        self.assertEqual(missing['status'], 'unavailable')

    def test_live_read_stays_fail_open_on_hostile_output_and_hides_error_text(self):
        # M5, M6: the live read never raises, and Codex's own message never reaches the output.
        import json
        from unittest import mock
        for mode in ('listid', 'deep', 'errormail'):
            with self.subTest(mode=mode):
                result, _ = self.live(mode, timeout=5)
                self.assertEqual(result['status'], 'unavailable')
                self.assertNotIn('example.invalid', json.dumps(result))
                self.assertNotIn('acct-7f3a', json.dumps(result))
        errored, _ = self.live('errormail', timeout=5)
        self.assertIn('-32001', errored['reason'])
        from lib.control import provider_availability
        from lib.control.store import StoreError
        with mock.patch('lib.control.session_harness.codex_argv', side_effect=StoreError('Asha launcher unavailable')):
            self.assertEqual(provider_availability.codex_live(self.env)['status'], 'unavailable')
            self.assertEqual(provider_availability.read(self.config, self.env, live=True)['harnesses']['codex']['live']['status'],
                             'unavailable')

    def test_cli_reads_json_and_live_is_opt_in(self):
        import contextlib
        import io
        import json
        from unittest import mock
        from lib.control import hub_cli
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch('lib.control.provider_availability.codex_live') as live:
            self.assertEqual(hub_cli.dispatch(['availability', '--json'], env=self.env), 0)
        live.assert_not_called()
        self.assertEqual(json.loads(out.getvalue())['contract'], 'asha.provider-availability.v1')
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch('lib.control.provider_availability.codex_live',
                                                         return_value={'status': 'read'}) as live:
            self.assertEqual(hub_cli.dispatch(['availability', '--live', '--json'], env=self.env), 0)
        live.assert_called_once()
        self.assertEqual(json.loads(out.getvalue())['harnesses']['codex']['live'], {'status': 'read'})


class TerminalStopFailureTests(StructuredTurns, unittest.TestCase):
    """D: Claude fires StopFailure, not Stop, when an API error ends a turn (0p, Claude 2.1.333)."""
    setUp = hub_fixture.SessionHubTests.setUp
    launch = hub_fixture.SessionHubTests.launch

    def acting(self, sid):
        from unittest import mock
        return mock.patch.object(self.hub, 'actor', side_effect=lambda: self.hub.get(sid))

    def failed_terminal(self, error='rate_limit', said="You've hit your limit · resets 3pm"):
        sid = self.launch()['session_id']
        with self.acting(sid):
            self.hub.observe('prompt-submitted')
            self.hub.observe('turn-failed', error=error, said=said, native_id='native-fail')
        return sid

    def test_failed_turn_reads_failed_with_its_typed_error_and_message(self):
        from lib.control.session_wait import states_of
        sid = self.failed_terminal()
        row = self.hub.show(sid)
        self.assertEqual((row['observed'], row['activity']), ('waiting', 'failed'))
        self.assertIn('rate_limit', row['reason'])
        self.assertEqual(row['next_step'], 'Failed: check work')
        self.assertEqual(row['native_failure']['error'], 'rate_limit')
        self.assertEqual(row['native_failure']['generation'], row['generation'])
        self.assertIn('hit your limit', row['last_said']['text'])
        self.assertIn('failed', states_of(row))

    def test_failure_does_not_drift_to_unknown(self):
        from unittest import mock
        sid = self.failed_terminal()
        later = time.time() + 3600
        with mock.patch('lib.control.session_hub.time.time', return_value=later):
            self.assertEqual(self.hub.show(sid)['activity'], 'failed')

    def test_the_pane_stays_idle_for_close_and_a_new_prompt_ends_the_failure(self):
        from lib.control.session_closure import withheld
        sid = self.failed_terminal()
        row = self.hub.get(sid)
        self.assertEqual(row['native_activity'], 'idle')
        self.assertIsNone(withheld(row))  # a close may still point the idle pane at its request
        self.assertIsNone(row['waiting_since'])  # a failed turn is not a settled finish (D7)
        with self.acting(sid):
            self.hub.observe('prompt-submitted')
        shown = self.hub.show(sid)
        self.assertEqual(shown['activity'], 'working')
        self.assertEqual(shown['native_failure']['error'], 'rate_limit')  # kept as history

    def test_a_later_turn_that_ends_normally_is_not_failed(self):
        sid = self.failed_terminal()
        with self.acting(sid):
            self.hub.observe('prompt-submitted')
            self.hub.observe('turn-stopped', said='Done after the reset')
        row = self.hub.show(sid)
        self.assertEqual(row['activity'], 'idle')
        self.assertNotIn('Turn failed', row['reason'] or '')
        sid = self.failed_terminal()
        with self.acting(sid):
            self.hub.observe('session-start')  # /clear in the same pane
        self.assertNotEqual(self.hub.show(sid)['activity'], 'failed')

    def test_error_must_be_a_typed_token_and_only_on_a_failed_turn(self):
        from lib.control.store import StoreError
        sid = self.launch()['session_id']
        with self.acting(sid):
            for bad in ('Rate Limit', 'rate-limit', '', 'x' * 41, 'rate_limit\n'):
                with self.subTest(error=bad), self.assertRaises(StoreError):
                    self.hub.observe('turn-failed', error=bad)
            with self.assertRaises(StoreError):
                self.hub.observe('turn-stopped', error='rate_limit')
            # An unreadable payload still ends the turn as failed, with an unknown error.
            self.hub.observe('turn-failed')
        self.assertEqual(self.hub.show(sid)['native_failure']['error'], 'unknown')

    def test_cli_event_takes_error_and_the_message_on_standard_input(self):
        import contextlib
        import io
        import sys
        from unittest import mock
        from lib.control import hub_cli
        sid = self.launch()['session_id']
        stdin = mock.Mock()
        stdin.buffer = io.BytesIO("You've hit your limit · resets 3pm".encode())
        out = io.StringIO()
        with self.acting(sid), mock.patch.object(hub_cli, 'Hub', return_value=self.hub), \
                mock.patch.object(sys, 'stdin', stdin), contextlib.redirect_stdout(out):
            hub_cli.dispatch(['event', '--event', 'turn-failed', '--error', 'rate_limit', '--native-id', 'n1'],
                             env=dict(self.env, ASHA_HOOK_SAID_STDIN='1'))
        self.assertEqual(out.getvalue().strip(), '{}')
        row = self.hub.show(sid)
        self.assertEqual(row['native_failure']['error'], 'rate_limit')
        self.assertIn('hit your limit', row['last_said']['text'])

    def test_availability_reports_a_terminal_limit_beside_structured_ones(self):
        from unittest import mock
        from lib.control.provider_availability import read
        now = time.time()
        with mock.patch('lib.control.provider_recovery.time.time', return_value=now - 600):
            structured = self.structured()
            self.turn(structured, [limit_event('rejected', int(now) + 3600),
                                   {"type": "result", "subtype": "error_during_execution", "is_error": True}])
        terminal = self.failed_terminal()
        facts = read(self.config, self.env, now=now + 5)['harnesses']['claude']
        fact = facts['quota_failure']
        self.assertEqual(fact['session_id'], terminal)
        # The structured failure's stated reset still stands beside the newer terminal fact (M2).
        self.assertEqual(facts['stated_reset_ahead']['retry_not_before'], int(now) + 3600)
        self.assertEqual(fact['provenance'], 'terminal StopFailure hook')
        self.assertIsNone(fact['retry_not_before'])
        self.assertIsNone(fact['reset_ahead'])
        self.assertAlmostEqual(fact['age_seconds'], 5, delta=3)
        # An older terminal limit does not hide a newer structured one.
        with mock.patch('lib.control.provider_recovery.time.time', return_value=now + 600):
            newer = self.structured()
            self.turn(newer, [limit_event('rejected', int(now) + 7200),
                              {"type": "result", "subtype": "error_during_execution", "is_error": True}])
        self.assertEqual(read(self.config, self.env, now=now + 700)['harnesses']['claude']['quota_failure']['session_id'], newer)

    def test_other_terminal_failures_are_not_quota_facts(self):
        from lib.control.provider_availability import read
        self.failed_terminal(error='model_not_found', said='There is an issue with the selected model')
        self.assertIsNone(read(self.config, self.env)['harnesses']['claude']['quota_failure'])

    def test_availability_reads_terminal_limits_without_structured_tables(self):
        from lib.control.provider_availability import read
        sid = self.failed_terminal()
        with self.hub.database() as db, db.transaction() as c:
            self.assertIsNone(c.execute("SELECT 1 FROM sqlite_master WHERE name='managed_sessions'").fetchone())
        self.assertEqual(read(self.config, self.env)['harnesses']['claude']['quota_failure']['session_id'], sid)

    def test_s1_a_failure_after_a_finished_report_reads_failed_not_working(self):
        from unittest import mock
        from lib.control.session_wait import states_of
        sid = self.launch()['session_id']
        with self.acting(sid):
            self.hub.observe('prompt-submitted')
            self.hub.observe(None, state='finished', body='Done; saving')
            self.hub.observe('turn-failed', error='rate_limit')
        for at in (time.time(), time.time() + 3600):
            with self.subTest(at=at), mock.patch('lib.control.session_hub.time.time', return_value=at):
                row = self.hub.show(sid)
                self.assertEqual((row['activity'], row['reported_activity']), ('failed', 'finished'))
                self.assertEqual(row['next_step'], 'Failed: check work')
                self.assertIn('failed', states_of(row))

    def test_m3_only_a_claude_row_takes_a_turn_failure(self):
        from lib.control.store import StoreError
        sid = self.hub.launch(project=str(self.project), prompt='Trim the games', name='Codex pane',
                              harness='codex')['session_id']
        with self.acting(sid), self.assertRaisesRegex(StoreError, 'Claude'):
            self.hub.observe('turn-failed', error='rate_limit')
        self.assertIsNone(self.hub.get(sid).get('native_failure'))

    def test_m3_a_terminal_fact_says_whether_it_is_still_current(self):
        from lib.control.provider_availability import read
        sid = self.failed_terminal()
        self.assertTrue(read(self.config, self.env)['harnesses']['claude']['quota_failure']['current'])
        with self.acting(sid):
            self.hub.observe('prompt-submitted')
            self.hub.observe('turn-stopped')
        fact = read(self.config, self.env)['harnesses']['claude']['quota_failure']
        self.assertEqual(fact['session_id'], sid)
        self.assertFalse(fact['current'])

    def test_n3_an_error_token_may_carry_digits(self):
        sid = self.failed_terminal(error='rate_limit_v2')
        self.assertEqual(self.hub.show(sid)['native_failure']['error'], 'rate_limit_v2')
