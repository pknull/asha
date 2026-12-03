"""An unattended Copilot run's own record: tokens, model, credits and how it ended.

Record shapes follow Copilot CLI 1.0.118's ``session-state/<id>/events.jsonl``;
every value here is invented.
"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from lib.control import copilot_record, session_usage
from lib.control.store import StoreError
from lib.control.session_wait import states_of
from tests.python.test_control_session_closure import ClosureFixture

NATIVE = '22222222-0000-4000-8000-000000000001'
MODEL = 'claude-sonnet-5.5'
CREDIT = 10 ** 9    # nano AI units per credit


def start(model=MODEL, cap=30):
    return {'type': 'session.start', 'data': {'sessionId': NATIVE, 'selectedModel': model, 'reasoningEffort': 'medium',
                                             'sessionLimits': {'maxAiCredits': cap}}}


def usage(credits, model=MODEL, *, inputs=1000, cache_read=600, cache_write=300, output=50):
    return {'type': 'session.usage_record', 'data': {'usage': {
        'model': model, 'reasoningEffort': 'medium', 'inputTokens': inputs, 'cacheReadTokens': cache_read,
        'cacheWriteTokens': cache_write, 'outputTokens': output, 'reasoningTokens': 0,
        'copilotUsage': {'totalNanoAiu': int(credits * CREDIT)}}}}


def said(text, model=MODEL):
    return {'type': 'assistant.message', 'data': {'model': model, 'content': text, 'toolRequests': []}}


def error(kind, message, code=None):
    return {'type': 'session.error', 'data': {'errorType': kind, 'message': message,
                                             **({'errorCode': code} if code else {})}}


def shutdown(kind='routine', credits=None):
    data = {'shutdownType': kind}
    if credits is not None:
        data['accountingSnapshot'] = {'totalNanoAiu': float(credits * CREDIT)}
    return {'type': 'session.shutdown', 'data': data}


def write_record(home, native, events, *, torn=False):
    folder = Path(home) / 'session-state' / native
    folder.mkdir(parents=True, exist_ok=True)
    text = ''.join(json.dumps(event) + '\n' for event in events)
    (folder / 'events.jsonl').write_text(text + ('{"type": "session.usage_rec' if torn else ''))


class CopilotUsageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)

    def read(self, env=None):
        return session_usage.read('copilot', [NATIVE], env=env or {'COPILOT_HOME': str(self.home / 'copilot')})

    def test_tokens_model_effort_and_credits_come_from_the_record(self):
        write_record(self.home / 'copilot', NATIVE, [start(), usage(2.5), usage(1.25, output=70), said('Done.'),
                                                     shutdown(credits=3.75)], torn=True)
        result = self.read()
        self.assertEqual(result['status'], 'known', result)
        # Copilot's inputTokens include the cache reads and writes.
        self.assertEqual(result['tokens'], {'input': 200, 'cache_read': 1200, 'cache_write': 600, 'output': 120,
                                            'reasoning': 0, 'total': 2120})
        self.assertEqual((result['model'], result['effort']), (MODEL, 'medium'))
        self.assertEqual(result['credits'], {'used': 3.75, 'cap': 30})
        self.assertIn('credits 3.75/30', session_usage.line(result))

    def test_the_shutdown_total_is_final(self):
        write_record(self.home / 'copilot', NATIVE, [start(), usage(2), shutdown(credits=2.4)])
        self.assertEqual(self.read()['credits']['used'], 2.4)

    def test_negative_counts_are_ignored(self):
        write_record(self.home / 'copilot', NATIVE, [start(), {'type': 'session.usage_record', 'data': {'usage': {
            'model': MODEL, 'inputTokens': -1000, 'outputTokens': -5, 'copilotUsage': {'totalNanoAiu': -5e9}}}}])
        result = self.read()
        self.assertEqual(result['credits']['used'], 0)
        self.assertEqual((result['tokens']['input'], result['tokens']['output']), (0, 0))

    def test_a_label_that_cannot_be_text_is_ignored(self):
        lone = '\ud800'
        write_record(self.home / 'copilot', NATIVE, [
            {'type': 'session.start', 'data': {'selectedModel': lone, 'reasoningEffort': lone}},
            {'type': 'session.usage_record', 'data': {'usage': {'model': lone, 'inputTokens': 10}}},
            {'type': 'session.error', 'data': {'errorType': lone, 'errorCode': lone, 'message': 'Odd.'}},
            {'type': 'session.shutdown', 'data': {'shutdownType': lone}}])
        summary = copilot_record.summarize(self.home / 'copilot' / 'session-state' / NATIVE / 'events.jsonl')
        # An error event whose type cannot be read is still an error, so it is counted, but it names no category.
        self.assertEqual((summary['model'], summary['effort'], summary['error'], summary['errors'],
                          summary['undecodable'], summary['shutdown']),
                         (None, None, None, 1, True, 'unknown'))

    def test_a_live_record_counts_its_usage_records(self):
        write_record(self.home / 'copilot', NATIVE, [start(cap=100), usage(2.5), usage(1.25)])
        self.assertEqual(self.read()['credits'], {'used': 3.75, 'cap': 100})

    def test_default_home_and_a_missing_record(self):
        write_record(self.home / '.copilot', NATIVE, [start(), usage(1)])
        self.assertEqual(self.read({'HOME': str(self.home)})['status'], 'known')
        missing = session_usage.read('copilot', ['33333333-0000-4000-8000-000000000001'], env={'HOME': str(self.home)})
        self.assertEqual((missing['status'], missing['reason']), ('unknown', 'native record not found'))

    def test_credits_label(self):
        self.assertEqual(session_usage.credits_label({'credits': {'used': 3, 'cap': 30}}), 'credits 3/30')
        self.assertEqual(session_usage.credits_label({'credits': {'used': 3.5, 'cap': None}}), 'credits 3.5')
        self.assertEqual(session_usage.credits_label({'tokens': {}}), '')

    def test_a_refused_model_spent_nothing_and_ran_no_model(self):
        write_record(self.home / 'copilot', NATIVE, [start(model='unknown-model'),
                                                     error('query', 'Execution failed: Model "unknown-model" is not available.'),
                                                     shutdown()])
        result = self.read()
        self.assertEqual((result['model'], result['credits']), (None, {'used': 0.0, 'cap': 30}))


class CopilotOutcomeFixture(ClosureFixture):
    def setUp(self):
        super().setUp()
        self.copilot_home = self.root / 'copilot-home'
        self.hub.env.update(ASHA_COPILOT_CMD='/usr/bin/true', COPILOT_HOME=str(self.copilot_home))

    def ended(self, events, *, report=None, **launch):
        self.tmux.dead = False
        row = self.launch(harness='copilot', model=MODEL, **launch)
        sid = row['session_id']
        if events is not None:
            write_record(self.copilot_home, row['copilot_session_id'], events)
        if report:
            with self.acting_as(sid):
                self.hub.report(state='finished', body=report)
        self.tmux.dead = True
        return self.hub.show(sid)

    def assert_failed(self, shown, activity, category, text):
        self.assertEqual(shown['activity'], activity, shown.get('reason'))
        self.assertEqual(shown['failure']['category'], category)
        self.assertIn(text, shown['reason'])
        self.assertIn('failed', states_of(shown))
        self.assertIn('ended', states_of(shown))

    def hidden(self, sid):
        """Show while the pane is not seen: a Room still creating its pane, or a
        reused tmux sample taken before the pane existed, reads it as missing."""
        sessions = set(self.tmux.sessions)
        self.tmux.sessions.clear()
        try:
            return self.hub.show(sid)
        finally:
            self.tmux.sessions.update(sessions)

    def stored(self, sid):
        return self.hub.get(sid).get('copilot_outcome')


class CopilotRunOutcomeTests(CopilotOutcomeFixture):
    def test_a_clean_exit_without_a_report_reads_failed_with_its_last_words(self):
        # R3: with no report the run is a failure, whatever the shutdown says.
        shown = self.ended([start(), usage(2), said('Created the file.'), shutdown(credits=2)])
        self.assert_failed(shown, 'failed', 'transport', 'without a report')
        self.assertEqual(shown['last_said']['text'], 'Created the file.')
        self.assertEqual(states_of(shown), {'failed', 'ended'})

    def test_a_finished_report_reads_finished(self):
        shown = self.ended([start(), usage(2), said('Done.'), shutdown(credits=2)], report='Created the file')
        self.assertEqual(shown['activity'], 'finished')
        self.assertIn('finished', states_of(shown))

    def test_a_refused_model_reads_failed_provider(self):
        shown = self.ended([start(model='unknown-model'),
                            error('query', 'Execution failed: Model "unknown-model" is not available.'), shutdown()])
        self.assert_failed(shown, 'failed', 'provider', 'is not available')

    def test_a_usage_limit_reads_failed_quota(self):
        shown = self.ended([start(), usage(1), error('rate_limit', 'Rate limited.', 'user_weekly_rate_limited'), shutdown()])
        self.assert_failed(shown, 'failed', 'quota', 'Rate limited.')

    def test_other_typed_errors_keep_their_categories(self):
        for kind, category in (('quota', 'billing'), ('authentication', 'authentication'),
                               ('authorization', 'authentication'), ('session_limits', 'native-budget'),
                               ('policy', 'provider'), ('something_new', 'provider')):
            with self.subTest(kind=kind):
                shown = self.ended([start(), error(kind, 'Typed failure ' + kind), shutdown()],
                                   session_id=None)
                self.assertEqual(shown['failure']['category'], category)
                self.assertIn('failed', states_of(shown))

    def test_an_error_is_never_forgiven_by_what_follows_it(self):
        # R1: a later model call, an empty usage event, a replayed usage event and a routine shutdown
        # all leave an error standing, whatever the report says.
        cases = {
            'a later model call': [start(), usage(1), error('rate_limit', 'Rate limited.'), usage(1), said('Done.'),
                                   shutdown(credits=2)],
            'an empty usage event': [start(), usage(1), error('rate_limit', 'Rate limited.'),
                                     {'type': 'session.usage_record', 'data': {'usage': {}}}, shutdown(credits=1)],
            'a replayed usage event': [start(), usage(1), error('rate_limit', 'Rate limited.'), usage(1),
                                       shutdown(credits=1)],
            'a routine shutdown': [start(), usage(1), error('rate_limit', 'Rate limited.'), shutdown(credits=1)],
        }
        for label, events in cases.items():
            for report in (None, 'Done'):
                with self.subTest(after=label, report=report):
                    self.assert_failed(self.ended(events, report=report), 'failed', 'quota', 'Rate limited.')

    def test_an_error_event_that_cannot_be_decoded_fails_the_run(self):
        # R1: wrong type or missing fields in the error or shutdown family never read as a success.
        cases = {
            'data is a list': [start(), usage(1), {'type': 'session.error', 'data': []}, shutdown(credits=1)],
            'no data': [start(), usage(1), {'type': 'session.error'}, shutdown(credits=1)],
            'no type': [start(), usage(1), {'type': 'session.error', 'data': {'message': 'm'}}, shutdown(credits=1)],
            'type is a mapping': [start(), usage(1), {'type': 'session.error', 'data': {'errorType': {'a': 1}}},
                                  shutdown(credits=1)],
            'shutdown data is a list': [start(), usage(1), {'type': 'session.shutdown', 'data': []}],
            'shutdown has no type': [start(), usage(1), {'type': 'session.shutdown', 'data': {}}],
            'shutdown type is unknown': [start(), usage(1), {'type': 'session.shutdown', 'data': {'shutdownType': 'odd'}}],
        }
        for label, events in cases.items():
            for report in (None, 'Done'):
                with self.subTest(case=label, report=report):
                    shown = self.ended(events, report=report)
                    self.assertEqual((shown['activity'], shown['failure']['category']), ('failed', 'transport'))
                    self.assertNotIn('finished', states_of(shown))

    def test_a_torn_error_or_shutdown_line_fails_the_run(self):
        for label, tail in (('error', '{"type": "session.error", "data": {"errorTyp'),
                            ('shutdown', '{"type": "session.shutdown", "data": {"shutd')):
            with self.subTest(torn=label):
                self.tmux.dead = False
                row = self.launch(harness='copilot', model=MODEL)
                write_record(self.copilot_home, row['copilot_session_id'], [start(), usage(1), said('Done.')])
                with open(self.copilot_home / 'session-state' / row['copilot_session_id'] / 'events.jsonl', 'a') as handle:
                    handle.write(tail)
                with self.acting_as(row['session_id']):
                    self.hub.report(state='finished', body='Done')
                self.tmux.dead = True
                shown = self.hub.show(row['session_id'])
                self.assertEqual((shown['activity'], shown['failure']['category']), ('failed', 'transport'))

    def test_the_category_is_the_first_error_that_decodes(self):
        shown = self.ended([start(), {'type': 'session.error', 'data': {'errorType': {'a': 1}}},
                            error('rate_limit', 'Rate limited.'), error('authentication', 'Bad key.'), shutdown()])
        self.assert_failed(shown, 'failed', 'quota', 'Rate limited.')

    def test_a_typed_error_outranks_a_finished_report(self):
        shown = self.ended([start(), usage(1), error('rate_limit', 'Rate limited.'), shutdown()], report='Done')
        self.assert_failed(shown, 'failed', 'quota', 'Rate limited.')
        # Both facts stay on the row: the worker reported finished, and the run failed.
        self.assertEqual((shown['reported_activity'], shown['next_step']), ('finished', 'Failed: check work'))
        # A wait names the failure, not the report.
        self.assertNotIn('finished', states_of(shown))

    def test_a_copilot_policy_error_still_fails_a_finished_report(self):
        # #4 changed structured Claude alone: any error in Copilot's record still fails the run.
        shown = self.ended([start(), usage(1), error('policy', 'Blocked.'), shutdown()], report='Done')
        self.assert_failed(shown, 'failed', 'provider', 'Blocked.')

    def test_a_question_reported_before_the_run_ended_stays_on_the_row(self):
        # The brief tells a blocked worker to report needs-input, then stop.
        row = self.launch(harness='copilot', model=MODEL)
        sid = row['session_id']
        with self.acting_as(sid):
            self.hub.report(state='needs-input', body='Which branch should I use?')
        write_record(self.copilot_home, row['copilot_session_id'],
                     [start(), usage(1), said('Which branch should I use?'), shutdown(credits=1)])
        self.tmux.dead = True
        shown = self.hub.show(sid)
        self.assertEqual((shown['activity'], shown['question']), ('needs-input', 'Which branch should I use?'))
        self.assertEqual(states_of(shown), {'needs-input', 'ended'})
        self.assertEqual(shown['next_step'], 'Ended asking: launch a new job to answer')

    def test_a_question_outranks_an_engaged_cap(self):
        row = self.launch(harness='copilot', model=MODEL, max_credits=30)
        sid = row['session_id']
        with self.acting_as(sid):
            self.hub.report(state='needs-input', body='May I widen the scope?')
        write_record(self.copilot_home, row['copilot_session_id'], [start(cap=30), usage(28), shutdown(credits=28)])
        self.tmux.dead = True
        shown = self.hub.show(sid)
        self.assertEqual((shown['activity'], shown['failure']), ('needs-input', None))

    def test_a_typed_error_outranks_a_question(self):
        row = self.launch(harness='copilot', model=MODEL)
        sid = row['session_id']
        with self.acting_as(sid):
            self.hub.report(state='needs-input', body='Which branch should I use?')
        write_record(self.copilot_home, row['copilot_session_id'],
                     [start(), usage(1), error('rate_limit', 'Rate limited.'), shutdown()])
        self.tmux.dead = True
        shown = self.hub.show(sid)
        self.assert_failed(shown, 'failed', 'quota', 'Rate limited.')
        self.assertEqual(states_of(shown), {'failed', 'ended'})
        self.assertEqual(shown['next_step'], 'Failed: check work')

    def test_a_wrongly_typed_field_never_breaks_the_read(self):
        for events in ([start(), usage(1), {'type': 'session.shutdown', 'data': {'shutdownType': []}}],
                       [start(), {'type': 'session.error', 'data': {'errorType': {'a': 1}, 'message': ['m']}},
                        {'type': 'session.shutdown', 'data': {'shutdownType': {'b': 2}, 'totalNanoAiu': [1]}}]):
            with self.subTest(events=events):
                shown = self.ended(events)
                self.assertEqual(shown['activity'], 'failed')
                self.assertEqual(shown['failure']['category'], 'transport')

    def test_an_error_message_is_redacted_and_printable(self):
        shown = self.ended([start(), error('authentication', 'Bad credentials: token=abc123secretvalue \x1b[31mred'),
                            shutdown()])
        self.assert_failed(shown, 'failed', 'authentication', 'Bad credentials')
        stored = json.dumps(self.hub.get(shown['session_id'])['copilot_outcome'])
        for text in (shown['reason'], shown['failure']['reason'], stored):
            self.assertNotIn('abc123secretvalue', text)
            self.assertNotIn('\x1b', text)

    # Only a conclusive outcome is stored.

    def test_a_pane_not_yet_seen_stores_no_outcome(self):
        row = self.launch(harness='copilot', model=MODEL)
        sid = row['session_id']
        self.hidden(sid)
        self.assertIsNone(self.stored(sid))
        write_record(self.copilot_home, row['copilot_session_id'],
                     [start(), usage(2), said('Done.'), shutdown(credits=2)])
        with self.acting_as(sid):
            self.hub.report(state='finished', body='Done')
        self.tmux.dead = True
        shown = self.hub.show(sid)
        self.assertEqual((shown['activity'], shown['failure']), ('finished', None))

    def test_a_missing_pane_with_an_unfinished_record_is_shown_but_not_stored(self):
        row = self.launch(harness='copilot', model=MODEL)
        sid = row['session_id']
        write_record(self.copilot_home, row['copilot_session_id'], [start(), usage(1)])
        self.assert_failed(self.hidden(sid), 'failed', 'transport', 'did not shut down')
        self.assertIsNone(self.hub.get(sid).get('copilot_outcome'))
        write_record(self.copilot_home, row['copilot_session_id'],
                     [start(), usage(1), said('Done.'), shutdown(credits=1)])
        with self.acting_as(sid):
            self.hub.report(state='finished', body='Done')
        self.assertEqual(self.hidden(sid)['activity'], 'finished')

    def test_an_ended_run_stores_its_outcome_once(self):
        row = self.launch(harness='copilot', model=MODEL)
        sid = row['session_id']
        write_record(self.copilot_home, row['copilot_session_id'],
                     [start(), usage(1), error('rate_limit', 'Rate limited.'), shutdown()])
        self.tmux.dead = True
        self.assertEqual(self.hub.show(sid)['failure']['category'], 'quota')
        # Stored once: the record is not read again.
        write_record(self.copilot_home, row['copilot_session_id'],
                     [start(), usage(1), said('Done.'), shutdown(credits=1)])
        self.assertEqual(self.hub.show(sid)['failure']['category'], 'quota')

    def test_a_shut_down_record_is_stored_before_the_pane_is_seen(self):
        row = self.launch(harness='copilot', model=MODEL)
        sid = row['session_id']
        write_record(self.copilot_home, row['copilot_session_id'],
                     [start(), usage(1), error('rate_limit', 'Rate limited.'), shutdown()])
        self.assert_failed(self.hidden(sid), 'failed', 'quota', 'Rate limited.')
        self.assertEqual(self.hub.get(sid)['copilot_outcome']['outcome']['category'], 'quota')

    def test_a_pane_seen_dead_does_not_store_an_unfinished_record(self):
        # R5: stored only once the record is complete. A record with no shutdown can never complete,
        # so it is shown on every read and never stored.
        row = self.launch(harness='copilot', model=MODEL)
        sid = row['session_id']
        write_record(self.copilot_home, row['copilot_session_id'], [start(), usage(1)])
        self.tmux.dead = True
        for _ in range(2):
            self.assert_failed(self.hub.show(sid), 'failed', 'transport', 'did not shut down')
            self.assertIsNone(self.stored(sid))

    def test_a_standing_question_never_outlives_a_stop(self):
        row = self.launch(harness='copilot', model=MODEL)
        sid = row['session_id']
        with self.acting_as(sid):
            self.hub.report(state='needs-input', body='Which branch should I use?')
        write_record(self.copilot_home, row['copilot_session_id'], [start(), usage(1), shutdown(credits=1)])
        self.tmux.dead = True
        self.hub.stop(sid)
        self.assertNotIn('needs-input', states_of(self.hub.show(sid)))

    def test_the_overview_counts_an_ended_worker_that_is_asking(self):
        from lib.control.hub_cli import overview
        row = self.launch(harness='copilot', model=MODEL)
        sid = row['session_id']
        with self.acting_as(sid):
            self.hub.report(state='needs-input', body='Which branch should I use?')
        write_record(self.copilot_home, row['copilot_session_id'], [start(), usage(1), shutdown(credits=1)])
        self.tmux.dead = True
        self.assertEqual(self.hub.show(sid)['activity'], 'needs-input')
        page = overview(self.config, env=self.hub.env, tmux=self.tmux)
        self.assertIn('1 need input', page['summary'])

    def test_only_a_copilot_worker_reads_asking_after_its_pane_exits(self):
        sid = self.launch(harness='claude')['session_id']
        with self.acting_as(sid):
            self.hub.report(state='needs-input', body='Which branch should I use?')
        self.tmux.dead = True
        self.assertEqual(self.hub.show(sid)['activity'], 'exited')

    def test_an_out_of_range_record_never_breaks_the_list(self):
        # No real record holds these; a corrupt one must still leave the list readable.
        huge = 10 ** 400
        cases = {
            'credits': ([start(cap=30), usage(1), {'type': 'session.shutdown',
                                                   'data': {'shutdownType': 'routine', 'totalNanoAiu': huge}}], ''),
            'cap': ([start(cap=huge), usage(1), shutdown(credits=1)], ''),
            'tokens': ([start(), {'type': 'session.usage_record', 'data': {'usage': {
                'inputTokens': huge, 'cacheReadTokens': huge, 'outputTokens': huge}}}, shutdown(credits=1)], ''),
            'nesting': ([start(), error('rate_limit', 'Rate limited.'), shutdown()],
                        '{"type": "session.error", "data": ' + '[' * 100000 + ']' * 100000 + '}\n'),
        }
        for label, (events, raw) in cases.items():
            with self.subTest(case=label):
                self.tmux.dead = False
                row = self.launch(harness='copilot', model=MODEL)
                write_record(self.copilot_home, row['copilot_session_id'], events)
                with open(self.copilot_home / 'session-state' / row['copilot_session_id'] / 'events.jsonl', 'a') as handle:
                    handle.write(raw)
                self.tmux.dead = True
                shown = self.hub.show(row['session_id'])
                expected = ('failed', 'quota') if label == 'nesting' else ('failed', 'transport')
                self.assertEqual((shown['activity'], (shown['failure'] or {}).get('category')), expected)
                self.assertIn(row['session_id'], [item['session_id'] for item in self.hub.list()['rows']])

    def test_an_error_message_that_is_not_text_reads_as_none(self):
        shown = self.ended([start(), {'type': 'session.error', 'data': {'errorType': 'rate_limit',
                                                                        'message': [['nested']]}}, shutdown()])
        self.assert_failed(shown, 'failed', 'quota', 'no message')
        self.assertNotIn('nested', shown['reason'])

    def test_no_session_record_is_never_stored(self):
        row = self.launch(harness='copilot', model=MODEL)
        sid = row['session_id']
        self.tmux.dead = True
        self.assert_failed(self.hub.show(sid), 'failed', 'transport', 'no session record')
        self.assertIsNone(self.hub.get(sid).get('copilot_outcome'))

    def test_no_outcome_is_read_while_the_run_is_starting(self):
        row = self.launch(harness='copilot', model=MODEL)
        sid = row['session_id']
        self.hub._update(sid, lifecycle='starting')
        self.tmux.dead = True
        self.assertIsNone(self.hub.show(sid)['failure'])

    def test_reaching_the_credit_cap_reads_budget_exhausted(self):
        # At 90% of the cap Copilot makes one last call with tools disabled.
        shown = self.ended([start(cap=30), usage(15), usage(12.1), said('I stopped at step 62.'), shutdown(credits=27.1)],
                           max_credits=30)
        self.assert_failed(shown, 'budget-exhausted', 'native-budget', '27.1 of 30')
        self.assertEqual(shown['last_said']['text'], 'I stopped at step 62.')

    def test_a_finished_report_under_an_engaged_cap_stays_finished(self):
        # R2, by the owner's ruling of 2026-12-02: "if the report signifies it was finished it can turn that
        # over as finished". A worker that reports finished on its last, tool-less call has finished, so the
        # credit cap, reached or nearly so, never overrides its own report. A reviewer working from an
        # older instruction asked for the opposite (finding 2); this test stays as built.
        for credits in (28, 30):
            with self.subTest(credits=credits):
                shown = self.ended([start(cap=30), usage(credits), said('Done.'), shutdown(credits=credits)],
                                   report='Done', max_credits=30)
                self.assertEqual((shown['activity'], shown['failure']), ('finished', None))

    def test_below_ninety_percent_the_cap_never_engaged(self):
        shown = self.ended([start(cap=30), usage(26.9), said('Done.'), shutdown(credits=26.9)], max_credits=30)
        self.assert_failed(shown, 'failed', 'transport', 'without a report')

    def test_the_cap_is_compared_in_exact_units_not_rounded_credits(self):
        # R3 (finding 6): 26.996 displays as 27, but it is below 90% of 30.
        for nano, activity, category in ((26_996_000_000, 'failed', 'transport'),
                                         (26_999_999_999, 'failed', 'transport'),
                                         (27_000_000_000, 'budget-exhausted', 'native-budget'),
                                         (27_000_000_001, 'budget-exhausted', 'native-budget')):
            with self.subTest(nano=nano):
                events = [start(cap=30), {'type': 'session.usage_record', 'data': {'usage': {
                    'model': MODEL, 'inputTokens': 10, 'copilotUsage': {'totalNanoAiu': nano}}}}, shutdown()]
                shown = self.ended(events, max_credits=30)
                self.assert_failed(shown, activity, category, '')

    def test_an_engaged_cap_with_no_shutdown_and_no_report_reads_budget(self):
        shown = self.ended([start(cap=30), usage(28)], max_credits=30)
        self.assert_failed(shown, 'budget-exhausted', 'native-budget', '28 of 30')

    def test_a_crash_shutdown_reads_failed_provider(self):
        shown = self.ended([start(), usage(1), shutdown(kind='error', credits=1)])
        self.assert_failed(shown, 'failed', 'provider', 'Copilot')

    def test_a_crash_shutdown_outranks_a_finished_report(self):
        shown = self.ended([start(), usage(1), shutdown(kind='error', credits=1)], report='Done')
        self.assert_failed(shown, 'failed', 'provider', 'Copilot')
        self.assertNotIn('finished', states_of(shown))

    # Only Copilot's own typed failure outranks a report: a missing, unfinished
    # or unreadable record says nothing about how the work went.

    def test_a_finished_report_outranks_a_record_that_says_nothing(self):
        for label, events in (('missing', None), ('unfinished', [start(), usage(1)])):
            with self.subTest(record=label):
                shown = self.ended(events, report='Done')
                self.assertEqual((shown['activity'], shown['failure']), ('finished', None))
                self.assertIn('finished', states_of(shown))

    def test_an_unreadable_record_never_hides_a_finished_report(self):
        with mock.patch.object(copilot_record, 'summarize', side_effect=copilot_record.Unreadable('read timed out')):
            shown = self.ended([start(), usage(1), shutdown(credits=1)], report='Done')
        self.assertEqual((shown['activity'], shown['failure']), ('finished', None))
        self.assertIn('finished', states_of(shown))

    def test_a_question_outranks_a_missing_record(self):
        row = self.launch(harness='copilot', model=MODEL)
        sid = row['session_id']
        with self.acting_as(sid):
            self.hub.report(state='needs-input', body='Which branch should I use?')
        self.tmux.dead = True
        shown = self.hub.show(sid)
        self.assertEqual((shown['activity'], shown['failure']), ('needs-input', None))
        self.assertIn('needs-input', states_of(shown))

    def test_no_session_record_reads_failed_transport(self):
        self.assert_failed(self.ended(None), 'failed', 'transport', 'no session record')

    def test_an_unreadable_record_reads_failed_transport(self):
        from unittest import mock
        from lib.control import copilot_record
        with mock.patch.object(copilot_record, 'SIZE_LIMIT', 10):
            shown = self.ended([start(), usage(1), shutdown(credits=1)])
        self.assert_failed(shown, 'failed', 'transport', 'unreadable')
        self.assertTrue(shown['failure']['retry_condition'])

    def test_a_record_without_a_shutdown_reads_failed_transport(self):
        self.assert_failed(self.ended([start(), usage(1)]), 'failed', 'transport', 'did not shut down')

    def test_the_show_verb_reports_the_model_used_and_the_credits(self):
        row = self.launch(harness='copilot', model='requested-model')
        write_record(self.copilot_home, row['copilot_session_id'],
                     [start(model='requested-model', cap=100), usage(3.5, model=MODEL), said('Done.'), shutdown(credits=3.5)])
        self.tmux.dead = True
        shown = self.hub.show(row['session_id'], refresh_usage=True)
        self.assertEqual(shown['selection']['model'],
                         {'requested': 'requested-model', 'effective': MODEL, 'provenance': 'reported'})
        self.assertIn('credits 3.5/100', shown['usage_line'])

    def test_a_refused_model_stays_marked_requested(self):
        row = self.launch(harness='copilot', model='unknown-model')
        write_record(self.copilot_home, row['copilot_session_id'],
                     [start(model='unknown-model'), error('query', 'Model "unknown-model" is not available.'), shutdown()])
        self.tmux.dead = True
        shown = self.hub.show(row['session_id'], refresh_usage=True)
        self.assertEqual(shown['selection']['model']['provenance'], 'requested')

    def test_the_outcome_is_read_once_the_pane_has_ended(self):
        row = self.launch(harness='copilot')
        write_record(self.copilot_home, row['copilot_session_id'], [start(), usage(1), error('rate_limit', 'Rate limited.')])
        live = self.hub.show(row['session_id'])
        self.assertNotEqual(live['activity'], 'failed')
        self.assertIsNone(live['failure'])


class CopilotOutcomeLifecycleTests(CopilotOutcomeFixture):
    """R4: the decided outcome survives close and stop. R5: it is stored once, whatever the order."""

    def wait_matches(self, sid, state, env=None):
        from lib.control import session_wait
        result = session_wait.wait(self.config, env or self.env, [sid], until=[state], timeout=2,
                                   inventory=lambda deadline: (self.tmux, []))
        return result['outcome'] == 'matched'

    def failed_run(self, events, **launch):
        self.tmux.dead = False
        row = self.launch(harness='copilot', model=MODEL, **launch)
        write_record(self.copilot_home, row['copilot_session_id'], events)
        self.tmux.dead = True
        return row['session_id']

    # R4

    def test_a_closed_or_stopped_worker_still_shows_its_failure(self):
        cases = {'quota': ([start(), usage(1), error('rate_limit', 'Rate limited.'), shutdown()],
                           'failed', 'quota', {}),
                 'budget': ([start(cap=30), usage(28), shutdown(credits=28)], 'budget-exhausted', 'native-budget',
                            {'max_credits': 30})}
        for label, (events, activity, category, launch) in cases.items():
            for how in ('close', 'stop'):
                with self.subTest(failure=label, then=how):
                    sid = self.failed_run(events, session_id=None, **launch)
                    self.assert_failed(self.hub.show(sid), activity, category, '')
                    ended = self.hub.close(sid, wait=1) if how == 'close' else self.hub.stop(sid)
                    self.assertEqual(ended['lifecycle'], 'closed' if how == 'close' else 'stopped')
                    self.assert_failed(ended, activity, category, '')
                    self.assert_failed(self.hub.show(sid), activity, category, '')
                    self.assertTrue(self.wait_matches(sid, 'failed'))

    def test_closing_before_any_read_still_decides_the_outcome(self):
        # O7: nobody showed the row while the pane was alive; the close's own show is the first read.
        sid = self.failed_run([start(), usage(1), error('rate_limit', 'Rate limited.'), shutdown()])
        closed = self.hub.close(sid, wait=1)
        # A closed row's reason is the closure's; the failure keeps the run's own.
        self.assert_failed(closed, 'failed', 'quota', '')
        self.assertIn('Rate limited.', closed['failure']['reason'])
        self.assertEqual(self.stored(sid)['outcome']['category'], 'quota')

    def test_a_stop_is_the_account_of_a_worker_that_ended_without_one(self):
        # O10 and O11: the operator's stop explains an unreported end; nothing is invented.
        for label, events in (('no shutdown', [start(), usage(1)]),
                              ('routine shutdown', [start(), usage(1), said('Working.'), shutdown(credits=1)])):
            with self.subTest(record=label):
                self.tmux.dead = False
                row = self.launch(harness='copilot', model=MODEL, session_id=None)
                write_record(self.copilot_home, row['copilot_session_id'], events)
                stopped = self.hub.stop(row['session_id'])
                self.assertEqual((stopped['activity'], stopped['failure']), ('stopped', None))
                self.assertNotIn('failed', states_of(stopped))

    # R5

    def test_two_readers_of_one_complete_record_store_one_outcome(self):
        # O1 (guard): the same complete record gives the same stored value, whoever writes first.
        sid = self.failed_run([start(), usage(1), error('rate_limit', 'Rate limited.'), shutdown()])
        first, second = self.hub.show(sid), self.hub.show(sid)
        self.assertEqual(first['failure'], second['failure'])
        self.assertEqual(self.stored(sid)['outcome']['category'], 'quota')

    def test_a_reader_with_an_older_read_cannot_overwrite_a_stored_outcome(self):
        # O2 (finding 4): A read the record before B stored the outcome of its later read.
        sid = self.failed_run([start(), usage(1), said('Done.'), shutdown(credits=1)])
        real, calls = copilot_record.summarize, []
        def older(path, **kwargs):
            result = real(path, **kwargs)           # reader A's snapshot, taken before B's read
            if not calls:
                calls.append(1)
                write_record(self.copilot_home, self.hub.get(sid)['copilot_session_id'],
                             [start(), usage(1), error('rate_limit', 'Rate limited.'), shutdown()])
                self.hub.show(sid)                  # reader B stores quota
            return result
        with mock.patch.object(copilot_record, 'summarize', side_effect=older):
            shown = self.hub.show(sid)              # reader A writes last
        self.assertEqual(self.stored(sid)['outcome']['category'], 'quota')
        self.assert_failed(shown, 'failed', 'quota', 'Rate limited.')

    def test_a_close_between_the_read_and_the_write_loses_nothing(self):
        # O5: the operator closes the row after A read the record and before A stores.
        sid = self.failed_run([start(), usage(1), error('rate_limit', 'Rate limited.'), shutdown()])
        real, calls = copilot_record.summarize, []
        def closing(path, **kwargs):
            result = real(path, **kwargs)
            if not calls:
                calls.append(1)
                self.hub._update(sid, lifecycle='closed')
            return result
        with mock.patch.object(copilot_record, 'summarize', side_effect=closing):
            self.hub.show(sid)
        self.assertEqual(self.stored(sid)['outcome']['category'], 'quota')
        self.assert_failed(self.hub.show(sid), 'failed', 'quota', 'Rate limited.')

    def test_a_live_pane_reads_working_and_stores_nothing(self):
        # O3
        self.tmux.dead = False
        row = self.launch(harness='copilot', model=MODEL)
        write_record(self.copilot_home, row['copilot_session_id'],
                     [start(), usage(1), error('rate_limit', 'Rate limited.'), shutdown()])
        self.assertEqual(self.hub.show(row['session_id'])['activity'], 'working')
        self.assertIsNone(self.stored(row['session_id']))

    def test_a_restarted_hub_shows_the_stored_outcome_without_reading_the_record(self):
        # O8: the new process has another home in its environment and the record is gone.
        sid = self.failed_run([start(), usage(1), error('rate_limit', 'Rate limited.'), shutdown()])
        self.hub.show(sid)
        record = self.copilot_home / 'session-state' / self.hub.get(sid)['copilot_session_id'] / 'events.jsonl'
        record.write_text('')
        from lib.control.session_hub import Hub
        restarted = Hub(self.config, env=dict(self.env, COPILOT_HOME=str(self.root / 'elsewhere')), tmux=self.tmux)
        self.assert_failed(restarted.show(sid), 'failed', 'quota', 'Rate limited.')

    # R6

    def test_the_record_is_found_where_the_launch_said_it_would_be_written(self):
        # O9 (finding 5): the reader's environment names another home, or none.
        sid = self.failed_run([start(), usage(1), error('rate_limit', 'Rate limited.'), shutdown()])
        from lib.control.session_hub import Hub
        for label, env in (('another home', dict(self.env, COPILOT_HOME=str(self.root / 'elsewhere'))),
                           ('no home', {k: v for k, v in self.env.items() if k != 'COPILOT_HOME'})):
            with self.subTest(reader=label):
                reader = Hub(self.config, env=env, tmux=self.tmux)
                self.assert_failed(reader.show(sid), 'failed', 'quota', 'Rate limited.')
                self.assertTrue(self.wait_matches(sid, 'failed', env=env))

    def test_usage_is_read_from_the_stored_home_too(self):
        sid = self.failed_run([start(cap=100), usage(3.5), said('Done.'), shutdown(credits=3.5)])
        from lib.control.session_hub import Hub
        reader = Hub(self.config, env=dict(self.env, COPILOT_HOME=str(self.root / 'elsewhere')), tmux=self.tmux)
        self.assertIn('credits 3.5/100', reader.show(sid, refresh_usage=True)['usage_line'])

    def test_the_launch_stores_the_home_and_passes_it_to_the_pane(self):
        row = self.launch(harness='copilot', model=MODEL)
        self.assertEqual(row['copilot_home'], str(self.copilot_home))
        self.assertEqual(self.tmux.created[-1]['environment']['COPILOT_HOME'], str(self.copilot_home))

    def test_the_default_home_is_resolved_at_launch(self):
        del self.hub.env['COPILOT_HOME']
        self.hub.env['HOME'] = str(self.root / 'someone')
        row = self.launch(harness='copilot', model=MODEL)
        expected = str(self.root / 'someone' / '.copilot')
        self.assertEqual(row['copilot_home'], expected)
        self.assertEqual(self.tmux.created[-1]['environment']['COPILOT_HOME'], expected)

    def test_a_relative_home_is_refused_before_any_pane(self):
        self.hub.env['COPILOT_HOME'] = 'relative/home'
        with self.assertRaises(StoreError):
            self.launch(harness='copilot', model=MODEL)
        self.assertEqual(self.tmux.created, [])

    # R7

    def test_guidance_for_a_failed_worker_never_says_to_resume(self):
        cases = {'quota': [start(), error('rate_limit', 'x'), shutdown()],
                 'billing': [start(), error('quota', 'x'), shutdown()],
                 'authentication': [start(), error('authentication', 'x'), shutdown()],
                 'provider': [start(), error('policy', 'x'), shutdown()],
                 'native-budget': [start(cap=30), usage(28), shutdown(credits=28)],
                 'transport': [start(), usage(1)]}
        for category, events in cases.items():
            with self.subTest(category=category):
                self.tmux.dead = False
                shown = self.ended(events, session_id=None, **({'max_credits': 30} if category == 'native-budget' else {}))
                self.assertEqual(shown['failure']['category'], category)
                guidance = shown['failure']['retry_condition']
                self.assertNotIn('resume', guidance.lower())
                self.assertIn('new job', guidance)
                self.assertIn('retained', guidance)


if __name__ == '__main__':
    unittest.main()
