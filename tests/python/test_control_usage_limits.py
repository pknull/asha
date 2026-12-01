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
