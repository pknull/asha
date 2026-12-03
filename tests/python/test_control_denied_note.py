"""A denied call is a note on a structured Claude turn, not a failure (#4, owner's ruling 2026-12-02).

The turn's outcome is what it would be with no denials. The terminal event
carries ``denied`` (the count and up to eight distinct tool names, never an
input), and the row shows it for the latest turn only.
"""
import json
import os
import sys
import unittest
from pathlib import Path

from lib.control.session_harness import ClaudeTransport, decode_claude
from lib.control.session_store import SessionStore
from lib.control.sessions import run_turn
from tests.python import test_control_session_hub_helpers as hub_helpers

ROOT = Path(__file__).resolve().parents[2]


def denial(tool, **tool_input):
    """One ``permission_denials`` entry as Claude's result frame lists it."""
    return {'tool_name': tool, 'tool_use_id': 'toolu_' + tool, 'tool_input': tool_input}


def result(*denials, **fields):
    frame = {'type': 'result', 'subtype': 'success', 'result': 'Task done.', 'session_id': 'conv-1', **fields}
    if denials:
        frame['permission_denials'] = list(denials)
    return frame


class DecodeTests(unittest.TestCase):
    def terminal(self, frame):
        return list(decode_claude(frame))[-1]

    def test_a_successful_result_with_denials_completes_and_carries_the_note(self):
        kind, payload = self.terminal(result(denial('Bash', command='rm -rf /zzq/private')))
        self.assertEqual((kind, payload['reason']), ('completed', 'success'))
        self.assertEqual(payload['denied'], {'count': 1, 'tools': ['Bash']})
        self.assertNotIn('zzq', json.dumps(payload))

    def test_a_result_that_fails_for_its_own_reason_still_does_and_carries_the_note(self):
        for fields in ({'subtype': 'error_during_execution', 'is_error': True},
                       {'subtype': 'error_during_execution'},
                       {'is_error': True},
                       {'subtype': 'error_max_turns'},
                       {'is_error': True, 'api_error_status': 429}):
            with self.subTest(fields=fields):
                plain = list(decode_claude(result(**fields)))
                noted = list(decode_claude(result(denial('Bash'), **fields)))
                kind, payload = noted[-1]
                self.assertEqual((kind, payload['reason']), ('failed', fields.get('subtype', 'success')))
                self.assertEqual(payload.pop('denied'), {'count': 1, 'tools': ['Bash']})
                self.assertEqual(noted, plain)  # otherwise exactly the result with no denials

    def test_the_note_counts_every_call_and_names_at_most_eight_distinct_tools(self):
        names = ['Bash', 'Bash', 'mcp__notes__add'] + [f'Tool{n}' for n in range(10)]
        entries = [denial(name, command='cat /zzq/private') for name in names]
        entries += [{'tool_name': '/zzq/private'}, {'tool_name': 'cat zzq'}, {'tool_name': 'z' * 129},
                    {'tool_name': 7}, {'tool_input': {'command': 'zzq'}}, 'zzq']
        _, payload = self.terminal(result(*entries))
        self.assertEqual(payload['denied'], {'count': len(entries),
                                             'tools': ['Bash', 'mcp__notes__add'] + [f'Tool{n}' for n in range(6)]})
        self.assertNotIn('zzq', json.dumps(payload))

    def test_a_result_with_no_denials_carries_no_note(self):
        for frame in (result(), result(permission_denials=[]), result(permission_denials=None)):
            with self.subTest(frame=frame):
                kind, payload = self.terminal(frame)
                self.assertEqual(kind, 'completed')
                self.assertNotIn('denied', payload)


class RowTests(unittest.TestCase):
    setUp = hub_helpers.HubHelperTests.setUp

    def worker(self):
        return self.hub.launch(project=str(self.project), prompt='Review notes', name='Notes',
                               harness='claude', transport='structured')['session_id']

    def turn(self, sid, frame=None):
        """Run the next queued turn as the session owner does; without a frame the transport is lost."""
        with SessionStore(self.config) as sessions:
            generation = sessions.claim_owner(sid)['generation']
            claimed = sessions.claim_turn(sid, generation)
            success, reason = False, 'provider transport lost'
            for kind, payload in decode_claude(frame) if frame else ():
                sessions.observe(sid, generation, claimed['turn_id'], kind, payload)
                if kind in {'completed', 'failed'}:
                    success, reason = kind == 'completed', payload.get('reason')
            sessions.finish(sid, generation, claimed['turn_id'], success=success, reason=reason)
            self.disown(sessions, sid)
        return claimed

    def disown(self, sessions, sid):
        with sessions.db.transaction(write=True) as c:
            c.execute('UPDATE managed_sessions SET owner_pid=NULL,owner_identity=NULL WHERE session_id=?', (sid,))

    def listed(self, sid):
        return next(r for r in self.hub.list(include_closed=True)['rows'] if r['session_id'] == sid)

    def test_a_finished_turn_with_denials_reads_finished_and_notes_them(self):
        sid = self.worker()
        self.turn(sid, result(denial('Bash'), denial('Write')))
        row = self.hub.show(sid)
        self.assertEqual((row['activity'], row['recovery']), ('finished', None))
        self.assertEqual(row['denied'], {'count': 2, 'tools': ['Bash', 'Write']})
        self.assertEqual(row['next_step'], 'Finished, unsaved, 2 calls denied')
        self.assertEqual(self.listed(sid)['denied'], row['denied'])

    def test_a_follow_up_after_a_denied_turn_is_delivered_and_a_clean_turn_clears_the_note(self):
        sid = self.worker()
        self.turn(sid, result(denial('Bash')))
        self.hub.send(sid, 'And the second part', key='follow-up')
        with SessionStore(self.config) as sessions:
            generation = sessions.claim_owner(sid)['generation']
            claimed = sessions.claim_turn(sid, generation)
            self.assertIn('And the second part', claimed['body'])
            running = self.hub.show(sid)
            self.assertNotIn('denied', running)  # the note belongs to the latest turn
            self.assertNotIn('denied', running['next_step'])
            for kind, payload in decode_claude(result()):
                sessions.observe(sid, generation, claimed['turn_id'], kind, payload)
            sessions.finish(sid, generation, claimed['turn_id'], success=True, reason='success')
            self.disown(sessions, sid)
        row = self.hub.show(sid)
        self.assertEqual((row['activity'], row['next_step']), ('finished', 'Finished, unsaved'))
        self.assertNotIn('denied', row)

    def test_a_later_turn_lost_without_a_result_shows_no_note(self):
        sid = self.worker()
        self.turn(sid, result(denial('Bash')))
        self.hub.send(sid, 'And the second part', key='follow-up')
        self.turn(sid)
        row = self.hub.show(sid)
        self.assertEqual((row['activity'], row['next_step']), ('failed', 'Failed: check work'))
        self.assertNotIn('denied', row)

    def test_a_failed_turn_keeps_its_own_failure_and_notes_the_denial(self):
        sid = self.worker()
        self.turn(sid, result(denial('Bash'), subtype='error_during_execution', is_error=True))
        row = self.hub.show(sid)
        self.assertEqual((row['activity'], row['recovery']['category'], row['recovery']['reason']),
                         ('failed', 'provider', 'error_during_execution'))
        self.assertEqual(row['next_step'], 'Failed: check work, 1 call denied')
        self.assertEqual(row['denied'], {'count': 1, 'tools': ['Bash']})


# A Claude stand-in: completes the SDK handshake, then emits the frames from a file.
PROVIDER = '''import json,sys
def send(value): print(json.dumps(value),flush=True)
initialize=json.loads(sys.stdin.readline())
send({'type':'control_response','response':{'subtype':'success','request_id':initialize['request_id']}})
json.loads(sys.stdin.readline())
for frame in json.load(open(sys.argv[1])): send(frame)
sys.stdin.read()
'''
STARTED = {'type': 'system', 'subtype': 'task_started', 'task_type': 'local_agent', 'task_id': 'child-1'}
FINISHED = {'type': 'system', 'subtype': 'task_notification', 'status': 'completed', 'task_id': 'child-1'}


class BackgroundWorkTests(unittest.TestCase):
    """The turn as the hub runs it: provider process, Claude protocol, session store.

    While Claude's own background tasks are pending, a result is intermediate.
    Its denials belong to the turn's note all the same.
    """
    setUp = hub_helpers.HubHelperTests.setUp
    worker = RowTests.worker
    disown = RowTests.disown
    listed = RowTests.listed

    def run_frames(self, *frames):
        sid = self.worker()
        stream = Path(self.proc, 'frames.json')
        stream.write_text(json.dumps(list(frames)))

        def factory(_argv, *, timeout, **kwargs):
            return ClaudeTransport([sys.executable, '-c', PROVIDER, str(stream)],
                                   structured=True, timeout=10, **kwargs)
        with SessionStore(self.config) as sessions:
            generation = sessions.claim_owner(sid)['generation']
            claimed = sessions.claim_turn(sid, generation)
            run_turn(sessions, sessions.get(sid), claimed, env={**os.environ, **self.env}, root=ROOT,
                     transport_factory=factory)
            self.disown(sessions, sid)
            events = sessions.events(sid)['events']
        return sid, events

    def test_a_call_denied_before_an_intermediate_result_is_noted_on_the_completed_turn(self):
        sid, events = self.run_frames(
            STARTED, result(denial('Write', file_path='/zzq/private', content='zzq')), FINISHED, result())
        row = self.hub.show(sid)
        self.assertEqual((row['activity'], row['recovery']), ('finished', None))
        self.assertEqual(row.get('denied'), {'count': 1, 'tools': ['Write']})
        self.assertEqual(row['next_step'], 'Finished, unsaved, 1 call denied')
        self.assertEqual(self.listed(sid)['denied'], row['denied'])
        # The intermediate result itself is still only progress: one terminal event, nothing failed.
        self.assertEqual([e['payload'] for e in events
                          if e['kind'] == 'progress' and e['payload'].get('subtype') == 'intermediate-result'],
                         [{'subtype': 'intermediate-result', 'pending_tasks': 1}])
        self.assertEqual([e['kind'] for e in events if e['kind'] in {'completed', 'failed'}], ['completed'])
        self.assertNotIn('zzq', json.dumps(events))

    def test_a_call_listed_again_by_a_later_result_is_counted_once(self):
        first, second = denial('Write'), denial('Bash', command='zzq')
        third = dict(denial('Write'), tool_use_id='toolu_Write_again')
        for label, final, count in (('final repeats all', (first, second, third), 3),
                                    ('final repeats one and adds one', (second, third), 3),
                                    ('final lists none', (), 2)):
            with self.subTest(label):
                intermediate = [result(first), result(first, second)]
                sid, events = self.run_frames(STARTED, *intermediate, FINISHED, result(*final))
                row = self.hub.show(sid)
                self.assertEqual(row.get('denied'), {'count': count, 'tools': ['Write', 'Bash']})
                self.assertNotIn('zzq', json.dumps(events))
                self.hub.stop(sid)

    def test_calls_without_an_id_count_as_the_most_any_one_result_lists(self):
        nameless = [{'tool_name': 'Write'}, {'tool_name': 'Write'}, 'zzq']
        sid, _ = self.run_frames(STARTED, result(*nameless, denial('Bash')), result({'tool_name': 'Edit'}),
                                 FINISHED, result(*nameless, denial('Bash')))
        self.assertEqual(self.hub.show(sid).get('denied'), {'count': 4, 'tools': ['Write', 'Bash', 'Edit']})

    def test_a_malformed_intermediate_denial_list_neither_crashes_nor_unbounds_the_note(self):
        for label, value in (('text', 'zzq'), ('object', {'zzq': 'zzq'}), ('number', 7), ('true', True),
                             ('null', None), ('empty', [])):
            with self.subTest(label):
                sid, events = self.run_frames(STARTED, result(permission_denials=value), FINISHED, result())
                row = self.hub.show(sid)
                self.assertEqual(row['activity'], 'finished')
                self.assertNotIn('denied', row)
                self.hub.stop(sid)
        odd = [7, 'zzq', None, [], {'tool_name': [], 'tool_use_id': []}, {'tool_name': {}, 'tool_use_id': {'zzq': 1}},
               {'tool_name': '/zzq/private', 'tool_use_id': ''}, {'tool_use_id': 'z' * 5000}]
        many = [{'tool_name': f'Tool{n % 20}', 'tool_use_id': f'toolu_{n}', 'tool_input': {}} for n in range(9000)]
        more = [dict(entry, tool_use_id='more_' + entry['tool_use_id']) for entry in many]
        sid, events = self.run_frames(STARTED, result(*odd), result(*many), result(*more), FINISHED, result())
        row = self.hub.show(sid)
        self.assertEqual(row['activity'], 'finished')
        self.assertEqual(row.get('denied'), {'count': len(odd) + len(many) + len(more),
                                             'tools': [f'Tool{n}' for n in range(8)]})
        self.assertNotIn('zzq', json.dumps(events))

    def test_the_ids_a_turn_keeps_are_capped_and_the_count_stops_there(self):
        frames = [result(*({'tool_name': 'Bash', 'tool_use_id': f'toolu_{batch}_{n}'} for n in range(9000)))
                  for batch in range(8)]
        sid, _ = self.run_frames(STARTED, *frames, FINISHED, result())
        self.assertEqual(self.hub.show(sid).get('denied'), {'count': 65536, 'tools': ['Bash']})


if __name__ == '__main__':
    unittest.main()
