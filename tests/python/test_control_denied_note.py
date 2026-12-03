"""A denied call is a note on a structured Claude turn, not a failure (#4, owner's ruling 2026-12-02).

The turn's outcome is what it would be with no denials. The terminal event
carries ``denied`` (the count and up to eight distinct tool names, never an
input), and the row shows it for the latest turn only.
"""
import json
import unittest

from lib.control.session_harness import decode_claude
from lib.control.session_store import SessionStore
from tests.python import test_control_session_hub_helpers as hub_helpers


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


if __name__ == '__main__':
    unittest.main()
