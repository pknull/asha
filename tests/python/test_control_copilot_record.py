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
        self.assertEqual(result['credits'], {'used': 3.75, 'cap': 30, 'runs': 1})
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
        self.assertEqual((summary['model'], summary['effort'], summary['error']['type'], summary['shutdown']),
                         (None, None, 'unknown', 'unknown'))

    def test_a_live_record_counts_its_usage_records(self):
        write_record(self.home / 'copilot', NATIVE, [start(cap=100), usage(2.5), usage(1.25)])
        self.assertEqual(self.read()['credits'], {'used': 3.75, 'cap': 100, 'runs': 1})

    def test_default_home_and_a_missing_record(self):
        write_record(self.home / '.copilot', NATIVE, [start(), usage(1)])
        self.assertEqual(self.read({'HOME': str(self.home)})['status'], 'known')
        missing = session_usage.read('copilot', ['33333333-0000-4000-8000-000000000001'], env={'HOME': str(self.home)})
        self.assertEqual((missing['status'], missing['reason']), ('unknown', 'native record not found'))

    def test_credits_over_several_runs(self):
        usage = {'credits': {'used': 7.5, 'cap': 100, 'runs': 2}}
        self.assertEqual(session_usage.credits_label(usage), 'credits 7.5 over 2 runs (cap 100 each)')
        self.assertEqual(session_usage.credits_label({'credits': {'used': 3, 'cap': 30, 'runs': 1}}), 'credits 3/30')
        self.assertEqual(session_usage.credits_label({'tokens': {}}), '')

    def test_a_refused_model_spent_nothing_and_ran_no_model(self):
        write_record(self.home / 'copilot', NATIVE, [start(model='unknown-model'),
                                                     error('query', 'Execution failed: Model "unknown-model" is not available.'),
                                                     shutdown()])
        result = self.read()
        self.assertEqual((result['model'], result['credits']), (None, {'used': 0.0, 'cap': 30, 'runs': 1}))


class CopilotRunOutcomeTests(ClosureFixture):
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

    def test_a_clean_exit_without_a_report_reads_exited_with_its_last_words(self):
        shown = self.ended([start(), usage(2), said('Created the file.'), shutdown(credits=2)])
        self.assertEqual(shown['activity'], 'exited')
        self.assertIsNone(shown['failure'])
        self.assertEqual(shown['last_said']['text'], 'Created the file.')
        self.assertEqual(states_of(shown), {'ended'})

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

    def test_an_error_the_run_recovered_from_is_not_its_outcome(self):
        # A model call after the error means Copilot carried on past it.
        shown = self.ended([start(), usage(1), error('context_limit', 'Context full.'), usage(1), said('Done.'),
                            shutdown(credits=2)])
        self.assertEqual((shown['activity'], shown['failure']), ('exited', None))

    def test_a_typed_error_outranks_a_finished_report(self):
        shown = self.ended([start(), usage(1), error('rate_limit', 'Rate limited.'), shutdown()], report='Done')
        self.assert_failed(shown, 'failed', 'quota', 'Rate limited.')
        # Both facts stay on the row: the worker reported finished, and the run failed.
        self.assertEqual((shown['reported_activity'], shown['next_step']), ('finished', 'Failed: check work'))
        # A wait names the failure, not the report.
        self.assertNotIn('finished', states_of(shown))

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
        self.assertEqual(shown['next_step'], 'Ended asking: resume to answer')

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
                self.assertEqual(shown['failure']['category'], 'provider')

    def test_an_error_message_is_redacted_and_printable(self):
        shown = self.ended([start(), error('authentication', 'Bad credentials: token=abc123secretvalue \x1b[31mred'),
                            shutdown()])
        self.assert_failed(shown, 'failed', 'authentication', 'Bad credentials')
        stored = json.dumps(self.hub.get(shown['session_id'])['copilot_outcome'])
        for text in (shown['reason'], shown['failure']['reason'], stored):
            self.assertNotIn('abc123secretvalue', text)
            self.assertNotIn('\x1b', text)

    # Only a conclusive outcome is stored.

    def hidden(self, sid):
        """Show while the pane is not seen: a Room still creating its pane, or a
        reused tmux sample taken before the pane existed, reads it as missing."""
        sessions = set(self.tmux.sessions)
        self.tmux.sessions.clear()
        try:
            return self.hub.show(sid)
        finally:
            self.tmux.sessions.update(sessions)

    def test_a_pane_not_yet_seen_stores_no_outcome(self):
        row = self.launch(harness='copilot', model=MODEL)
        sid = row['session_id']
        self.hidden(sid)
        write_record(self.copilot_home, row['copilot_session_id'],
                     [start(), usage(2), said('Done.'), shutdown(credits=2)])
        self.tmux.dead = True
        shown = self.hub.show(sid)
        self.assertEqual((shown['activity'], shown['failure']), ('exited', None))

    def test_a_missing_pane_with_an_unfinished_record_is_shown_but_not_stored(self):
        row = self.launch(harness='copilot', model=MODEL)
        sid = row['session_id']
        write_record(self.copilot_home, row['copilot_session_id'], [start(), usage(1)])
        self.assert_failed(self.hidden(sid), 'failed', 'transport', 'did not shut down')
        self.assertIsNone(self.hub.get(sid).get('copilot_outcome'))
        write_record(self.copilot_home, row['copilot_session_id'],
                     [start(), usage(1), said('Done.'), shutdown(credits=1)])
        self.assertEqual(self.hidden(sid)['activity'], 'exited')

    def test_an_ended_run_stores_its_outcome_once(self):
        row = self.launch(harness='copilot', model=MODEL)
        sid = row['session_id']
        write_record(self.copilot_home, row['copilot_session_id'],
                     [start(), usage(1), error('rate_limit', 'Rate limited.'), shutdown()])
        self.tmux.dead = True
        self.assertEqual(self.hub.show(sid)['failure']['category'], 'quota')
        self.assertEqual(self.hub.get(sid)['copilot_outcome']['session_id'], row['copilot_session_id'])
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

    def test_a_pane_seen_dead_stores_an_unfinished_record(self):
        row = self.launch(harness='copilot', model=MODEL)
        sid = row['session_id']
        write_record(self.copilot_home, row['copilot_session_id'], [start(), usage(1)])
        self.tmux.dead = True
        self.assert_failed(self.hub.show(sid), 'failed', 'transport', 'did not shut down')
        self.assertEqual(self.hub.get(sid)['copilot_outcome']['outcome']['kind'], 'incomplete')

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
                expected = ('failed', 'quota') if label == 'nesting' else ('exited', None)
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
        shown = self.ended([start(cap=30), usage(28), said('Done.'), shutdown(credits=28)], report='Done', max_credits=30)
        self.assertEqual(shown['activity'], 'finished')

    def test_below_ninety_percent_the_cap_never_engaged(self):
        shown = self.ended([start(cap=30), usage(26.9), said('Done.'), shutdown(credits=26.9)], max_credits=30)
        self.assertEqual(shown['activity'], 'exited')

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


if __name__ == '__main__':
    unittest.main()
