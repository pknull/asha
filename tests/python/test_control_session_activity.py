import unittest
import uuid
import time
from unittest import mock

from lib.control.store import StoreError
from tests.python import test_control_managed_sessions as fixtures


class SessionActivityTests(unittest.TestCase):
    def setUp(self):
        fixtures.SessionTests.setUp(self)

    def test_capacity_projection_agrees_with_native_wait_admission(self):
        occupied = []
        for _ in range(2):
            sid = self.store.create(cwd=self.tmp.name, prompt='Busy')['session_id']
            generation = self.store.claim_owner(sid)['generation']
            occupied.append((sid, self.store.claim_turn(sid, generation)['turn_id']))
        for kind, state, free in (('native-permission', 'pending', True),
                                  ('native-clarification', 'pending', True),
                                  ('clarification', 'pending', False),
                                  ('native-permission', 'answered', False),
                                  ('native-clarification', 'answered', False),
                                  (None, None, False)):
            with self.subTest(kind=kind, state=state):
                with self.store.db.transaction(write=True) as c:
                    c.execute('DELETE FROM session_requests')
                    if kind:
                        c.execute('INSERT INTO session_requests VALUES(?,?,?,?,?,?,?,?,?,?)',
                                  (str(uuid.uuid4()), occupied[0][0], occupied[0][1], kind,
                                   'Review this step?', 'digest', state, None, 1, None))
                for family in ('sessions', 'deliveries'):
                    row = next(r for r in self.store.current_work(kind=family)['rows']
                               if r['session_id'] == self.sid)
                    self.assertEqual(row['waiting_on'], 'owner' if free else 'capacity')
                    if not free:
                        self.assertIn('2 managed turns', row['reason'])
                claimed = self.store.claim_turn(self.sid, self.generation)
                self.assertEqual(claimed is not None, free)
                if claimed:
                    extra = self.store.create(cwd=self.tmp.name, prompt='Another job')['session_id']
                    extra_owner = self.store.claim_owner(extra)
                    extra_row = next(r for r in self.store.current_work()['rows'] if r['session_id'] == extra)
                    self.assertEqual(extra_row['waiting_on'], 'capacity')
                    self.assertIsNone(self.store.claim_turn(extra, extra_owner['generation']))
                    self.store.finish(self.sid, self.generation, claimed['turn_id'], success=True)
                    self.store.enqueue(self.sid, 'Next', key=kind)

    def running_job(self, waiting=False):
        from lib.control.native_requests import NativeRequests
        sid = self.store.create(cwd=self.tmp.name, prompt='Review notes')['session_id']
        generation = self.store.claim_owner(sid)['generation']
        turn = self.store.claim_turn(sid, generation)
        self.assertIsNotNone(turn)
        self.store.observe(sid, generation, turn['turn_id'], 'initialized', {'native_id': 'native-review'})
        request = None
        if waiting:
            request = NativeRequests(self.store).open(sid, generation, turn['turn_id'], 'review',
                {'subtype': 'can_use_tool', 'tool_name': 'Bash', 'input': {'command': 'inspect notes'}})
        return sid, generation, turn['turn_id'], request

    def assert_capacity(self, full):
        for family in ('sessions', 'deliveries'):
            row = next(r for r in self.store.current_work(kind=family)['rows'] if r['session_id'] == self.sid)
            self.assertEqual(row['waiting_on'], 'capacity' if full else 'owner')

    def test_live_cap_admits_sixth_but_refuses_seventh_with_five_waits(self):
        from lib.control.native_requests import NativeRequests
        for _ in range(4):
            self.running_job(waiting=True)
        fifth = self.running_job()
        self.assert_capacity(False)
        sixth = self.running_job()
        NativeRequests(self.store).open(fifth[0], fifth[1], fifth[2], 'review',
            {'subtype': 'can_use_tool', 'tool_name': 'Bash', 'input': {'command': 'inspect notes'}})
        self.assert_capacity(True)
        self.assertIsNone(self.store.claim_turn(self.sid, self.generation))
        with self.store.db.transaction() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM session_turns WHERE state='running'").fetchone()[0], 6)

    def test_twelve_waiting_sessions_stop_at_six_and_decisions_deliver(self):
        from lib.control.native_requests import NativeRequests
        native, waiting = NativeRequests(self.store), []
        for index in range(12):
            sid = self.store.create(cwd=self.tmp.name, prompt='Review notes')['session_id']
            generation = self.store.claim_owner(sid)['generation']
            self.assert_capacity(index >= 6)
            turn = self.store.claim_turn(sid, generation)
            if index >= 6:
                self.assertIsNone(turn)
                continue
            self.assertIsNotNone(turn)
            self.store.observe(sid, generation, turn['turn_id'], 'initialized', {'native_id': 'native-review'})
            request = native.open(sid, generation, turn['turn_id'], 'review',
                {'subtype': 'can_use_tool', 'tool_name': 'Bash', 'input': {'command': 'inspect notes'}})
            waiting.append((sid, generation, turn['turn_id'], request))
        self.assertEqual(len(waiting), 6)
        for sid, generation, turn, request in waiting:
            native.decide(request['request_id'], 'allow', expected_digest=request['digest'],
                          profile='chair', harness='claude', basis='own', reason='Reviewed notes')
            replies = native.claim_responses(sid, generation, turn)
            self.assertEqual(len(replies), 1)
            self.assertEqual(replies[0]['request_id'], request['request_id'])
            self.assertEqual(replies[0]['frame']['response']['response']['behavior'], 'allow')
        self.assert_capacity(True)
        self.assertIsNone(self.store.claim_turn(self.sid, self.generation))

    def test_old_pending_request_does_not_release_current_turn_slot(self):
        sid, generation, old, _ = self.running_job()
        self.store.finish(sid, generation, old, success=True)
        self.store.enqueue(sid, 'Next notes', key='next')
        self.assertIsNotNone(self.store.claim_turn(sid, generation))
        with self.store.db.transaction(write=True) as c:
            c.execute('INSERT INTO session_requests VALUES(?,?,?,?,?,?,?,?,?,?)',
                      (str(uuid.uuid4()), sid, old, 'native-permission', 'Old question',
                       'digest', 'pending', None, 1, None))
        self.running_job()
        self.assert_capacity(True)
        self.assertIsNone(self.store.claim_turn(self.sid, self.generation))

    def decision_requests(self):
        from lib.control.native_requests import NativeRequests
        turn = self.store.claim_turn(self.sid, self.generation)['turn_id']
        self.store.observe(self.sid, self.generation, turn, 'initialized', {'native_id': 'native-review'})
        native, expected = NativeRequests(self.store), []
        for index, (basis, decision) in enumerate(((None, 'allow'), ('own', 'allow'),
                                                   ('own', 'deny'), ('keeper', 'allow'))):
            request = native.open(self.sid, self.generation, turn, str(index), {
                'subtype': 'can_use_tool', 'tool_name': 'Bash', 'input': {'command': 'x' * 300}})
            # Seed request custody independently of decide; events are not authority.
            who = 'session:chair:claude:review:' + basis if basis else 'operator:uid:1'
            payload = dict(request_id=request['request_id'], decision=decision, basis=basis,
                           decided_by=who, reason='Reviewed step', digest=request['digest'])
            with self.store.db.transaction(write=True) as c:
                c.execute("UPDATE session_requests SET state='answered',answer=?,resolved_at=? WHERE request_id=?",
                          (decision, (10, 30, 20, 20)[index], request['request_id']))
                c.execute("UPDATE session_native_requests SET response_state='queued',decided_by=?,decision_reason=? WHERE request_id=?",
                          (who, 'Reviewed step', request['request_id']))
            if basis:
                expected.insert(0, dict(session_id=self.sid, request_id=request['request_id'],
                    decision=decision, basis=basis, decided_by=who, reason='Reviewed step',
                    at=float((10, 30, 20, 20)[index]), question=request['question'][:160]))
        return sorted(expected, key=lambda row: (row['at'], row['request_id']), reverse=True)

    def test_decisions_are_newest_first_session_only_and_clipped(self):
        expected = self.decision_requests()
        page = self.store.current_work(kind='decisions')
        self.assertEqual(page['rows'], expected)
        self.assertTrue(page['complete'])
        self.assertEqual(page['count_kind'], 'exact')
        self.assertEqual(len(page['rows'][0]['question']), 160)

    def test_numeric_cursors_reject_sqlite_overflow_in_every_family(self):
        import json
        from lib.control.session_activity import CONTRACT
        for kind in ('decisions', 'sessions', 'requests', 'deliveries'):
            for number in (10**30, -(10**30), 2**63, float(2**63),
                           float('inf'), float('-inf'), float('nan')):
                position = {'decisions': [number, self.sid],
                            'sessions': ['queued', number, self.sid],
                            'requests': ['pending', number, self.sid],
                            'deliveries': ['queued', self.sid, number]}[kind]
                cursor = json.dumps(dict(contract=CONTRACT, kind=kind, position=position))
                with self.subTest(kind=kind, number=number):
                    with self.assertRaisesRegex(StoreError, 'invalid current-work cursor'):
                        self.store.current_work(kind=kind, after=cursor)
            position = {'decisions': [2**63 - 1, self.sid],
                        'sessions': ['queued', 2**63 - 1, self.sid],
                        'requests': ['pending', 2**63 - 1, self.sid],
                        'deliveries': ['queued', self.sid, 2**63 - 1]}[kind]
            cursor = json.dumps(dict(contract=CONTRACT, kind=kind, position=position))
            self.assertEqual(self.store.current_work(kind=kind, after=cursor)['kind'], kind)

    def test_completed_decision_page_survives_deadline_after_scan(self):
        from lib.control.database import Transaction
        from lib.control.session_activity import page
        expected = self.decision_requests()
        execute = Transaction.execute
        finished = False
        def tracked(c, sql, args=()):
            nonlocal finished
            rows = execute(c, sql, args)
            if 'ORDER BY r.resolved_at' in sql:
                rows = list(rows)
                finished = True
            return rows
        with mock.patch.object(Transaction, 'execute', tracked), \
                mock.patch('lib.control.session_activity.time', mock.Mock(
                    monotonic=lambda: 2 if finished else 0, **{'time.return_value': 10})):
            result = page(self.store, kind='decisions', deadline=1)
        self.assertTrue(finished)
        self.assertEqual(result['rows'], expected)
        self.assertTrue(result['complete'])

    def test_decisions_page_resumes_after_reopen_and_rejects_bad_cursors(self):
        import json
        from lib.control.session_store import SessionStore
        expected = self.decision_requests()
        first = self.store.current_work(kind='decisions', limit=1)
        self.assertEqual(first['rows'], expected[:1])
        self.assertFalse(first['complete'])
        self.assertEqual(first['count_kind'], 'lower-bound')
        seen, after = first['rows'], first['next_cursor']
        with SessionStore(self.config) as reopened:
            for _ in range(8):
                page = reopened.current_work(kind='decisions', limit=1, after=after)
                self.assertLessEqual(len(page['rows']), 1)
                seen += page['rows']
                self.assertNotEqual(page['next_cursor'], after)
                after = page['next_cursor']
                if page['complete']:
                    break
            else:
                self.fail('decision pagination exceeded 8 pages')
        self.assertEqual(seen, expected)
        self.assertEqual(self.store.current_work(kind='decisions', after=after)['rows'], [])
        for kind in ('sessions', 'requests', 'deliveries'):
            with self.assertRaises(StoreError):
                self.store.current_work(kind=kind, after=after)
        cursor = json.loads(after)
        for position in ([], [True, str(uuid.uuid4())], [float('inf'), str(uuid.uuid4())],
                         [-1, str(uuid.uuid4())], [10, True], [10, -1], [10, 'bad-id']):
            with self.subTest(position=position), self.assertRaises(StoreError):
                self.store.current_work(kind='decisions', after=json.dumps(dict(cursor, position=position)))

    def test_decisions_read_requests_without_event_log_and_isolate_sessions(self):
        expected = self.decision_requests()
        from lib.control.native_requests import NativeRequests
        other, generation, turn, _ = self.running_job()
        native = NativeRequests(self.store)
        request = native.open(other, generation, turn, 'other',
            {'subtype': 'can_use_tool', 'tool_name': 'Bash', 'input': {'command': 'inspect other'}})
        native.decide(request['request_id'], 'deny', expected_digest=request['digest'],
                      profile='chair', harness='claude', basis='keeper', reason='Other decision')
        with self.store.db.transaction(write=True) as c:
            # Poisoned event JSON must be irrelevant to both reads and retries.
            c.execute("UPDATE session_events SET payload='not-json' WHERE kind='native-permission-decided'")
        native.decide(request['request_id'], 'deny', expected_digest=request['digest'],
                      profile='chair', harness='claude', basis='keeper', reason='Other decision')
        statements = []
        self.store.db._live().set_trace_callback(statements.append)
        try:
            rows = self.store.current_work(kind='decisions')['rows']
        finally:
            self.store.db._live().set_trace_callback(None)
        self.assertEqual([r for r in rows if r['session_id'] == self.sid], expected)
        other_rows = [r for r in rows if r['session_id'] == other]
        self.assertEqual(len(other_rows), 1)
        self.assertEqual(other_rows[0]['request_id'], request['request_id'])
        self.assertEqual(other_rows[0]['reason'], 'Other decision')
        self.assertFalse(any('session_events' in sql for sql in statements))

    def test_decision_deadline_interrupts_scan_and_never_repeats_empty_cursor(self):
        from lib.control.session_activity import page
        expected = self.decision_requests()
        first = self.store.current_work(kind='decisions', limit=1)
        # More answered requests force work before LIMIT can finish its sort.
        with self.store.db.transaction(write=True) as c:
            turn = c.execute('SELECT turn_id FROM session_turns WHERE session_id=?', (self.sid,)).fetchone()[0]
            for index in range(400):
                rid = str(uuid.uuid4())
                c.execute('INSERT INTO session_requests VALUES(?,?,?,?,?,?,?,?,?,?)',
                          (rid, self.sid, turn, 'native-permission', 'Review notes', 'digest', 'answered', 'allow', 1, 1))
                c.execute('INSERT INTO session_native_requests(request_id,turn_id,generation,provider_request_id,payload,response_state,decided_by,decision_reason) VALUES(?,?,?,?,?,?,?,?)',
                          (rid, turn, self.generation, 'bulk-' + str(index), '{}', 'queued',
                           'session:chair:claude:review:own', 'Reviewed notes'))
        for after in (None, first['next_cursor']):
            with self.subTest(after=after):
                from lib.control.database import Transaction
                calls, scanning = [], False
                execute = Transaction.execute
                def tracked(c, sql, args=()):
                    nonlocal scanning
                    scanning = 'ORDER BY r.resolved_at' in sql
                    try:
                        return execute(c, sql, args)
                    finally:
                        scanning = False
                def clock():
                    calls.append(scanning)
                    return 0 if len(calls) == 1 else 2
                with mock.patch('lib.control.session_activity.time', mock.Mock(monotonic=clock, **{'time.return_value': 10})), \
                        mock.patch.object(Transaction, 'execute', tracked):
                    with self.assertRaisesRegex(StoreError, 'deadline'):
                        page(self.store, kind='decisions', limit=1, after=after, deadline=1)
                self.assertGreaterEqual(len(calls), 2)
                self.assertTrue(any(calls), "deadline was only checked after the SQL scan")
        # The interrupt handler must be removed before any subsequent read.
        self.assertEqual(self.store.current_work(kind='decisions', limit=1)['rows'], expected[:1])

    def test_decisions_empty_cli_is_read_only_for_session_callers(self):
        import io
        import json
        from contextlib import redirect_stdout, redirect_stderr
        from lib.control.sessions import main, parser
        before = self.store.snapshot(self.sid)
        for extra in ({}, {'ASHA_SESSION_PROFILE': 'worker'}, {'ASHA_MANAGED_SESSION_ID': self.sid}):
            with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()):
                self.assertEqual(main(['current', '--kind', 'decisions', '--json'], env=dict(self.env, **extra)), 0)
            result = json.loads(out.getvalue())
            self.assertEqual(result['rows'], [])
            self.assertTrue(result['complete'])
            self.assertIsNone(result['next_cursor'])
        self.assertEqual(self.store.snapshot(self.sid), before)
        from lib.control.session_activity import page
        with mock.patch('lib.control.session_activity.time', mock.Mock(**{'monotonic.return_value': 2, 'time.return_value': 10})):
            with self.assertRaisesRegex(StoreError, 'deadline'):
                page(self.store, kind='decisions', deadline=1)
        with redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit):
            parser().parse_args(['current', '--help'])
        self.assertIn('decisions', out.getvalue())

    def test_stopped_history_cannot_hide_current_work_or_read_output(self):
        for _ in range(12):
            sid = self.store.create(cwd=self.tmp.name, prompt="history")["session_id"]
            self.store.stop(sid)
        with self.store.db.transaction(write=True) as c:
            c.execute("UPDATE managed_sessions SET created_at=0 WHERE state='stopped'")
        statements = []
        self.store.db._live().set_trace_callback(statements.append)
        page = self.store.current_work(limit=1)
        self.assertEqual([r["session_id"] for r in page["rows"]], [self.sid])
        self.assertTrue(page["complete"])
        self.assertFalse(any("session_events" in sql or "session-output" in sql for sql in statements))

    def test_keyset_pages_are_disjoint_and_explicitly_live(self):
        for _ in range(4):
            self.store.create(cwd=self.tmp.name, prompt="new")
        seen, after = [], None
        for _ in range(5):
            value = self.store.current_work(limit=2, after=after)
            seen.extend(r["session_id"] for r in value["rows"])
            after = value["next_cursor"]
            if value["complete"]:
                break
        self.assertEqual(len(seen), 5)
        self.assertEqual(len(set(seen)), 5)
        self.assertIn("mutable", value["snapshot"])
        with self.assertRaises(StoreError):
            self.store.current_work(kind="requests", after=after)

    def test_question_is_independent_of_session_page_and_keeps_exact_identity(self):
        turn = self.store.claim_turn(self.sid, self.generation)
        request = self.store.request(self.sid, turn["turn_id"], "Which chapter?", request_id=str(uuid.uuid4()))
        value = self.store.current_work(kind="requests", limit=1)
        row = value["rows"][0]
        self.assertEqual(row["request_id"], request["request_id"])
        self.assertEqual(row["digest"], request["digest"])
        self.assertEqual(row["waiting_on"], "keeper")
        self.assertEqual(row["next_action"], "answer")
        self.store.answer(row["request_id"], "Two", expected_digest=row["digest"])
        self.assertEqual(self.store.current_work(kind="requests")["rows"], [])

    def test_read_does_not_change_custody_or_authorize_dispatch(self):
        from lib.control.runtime import set_admission
        set_admission(self.config, "paused")
        before = self.store.snapshot(self.sid)
        value = self.store.current_work(kind="deliveries")
        row = value["rows"][0]
        self.assertEqual(row["state"], "queued")
        self.assertEqual(row["waiting_on"], "operator")
        self.assertEqual(row["next_action"], "inspect-runtime")
        self.assertEqual(before, self.store.snapshot(self.sid))

    def test_native_permission_wait_is_visible_on_session_and_queued_delivery(self):
        from lib.control.native_requests import NativeRequests
        from lib.control.session_activity import summary
        turn = self.store.claim_turn(self.sid, self.generation)
        requests = NativeRequests(self.store)
        self.store.observe(self.sid, self.generation, turn['turn_id'], 'initialized', {'native_id': 'native-test'})
        request = requests.open(self.sid, self.generation, turn['turn_id'], 'provider-wait', {
            'subtype': 'can_use_tool', 'tool_name': 'Bash',
            'input': {'command': 'git status'}, 'tool_use_id': 'tool-wait',
        })
        self.store.enqueue(self.sid, 'Follow up', key='permission-follow-up')
        before = self.store.snapshot(self.sid)
        for kind in ('sessions', 'deliveries'):
            row = self.store.current_work(kind=kind)['rows'][0]
            self.assertEqual(row['waiting_on'], 'keeper')
            self.assertEqual(row['next_action'], 'inspect-requests')
        self.assertEqual(summary(self.store)['pages']['sessions']['rows'][0]['waiting_on'], 'keeper')
        self.assertEqual(self.store.snapshot(self.sid), before)
        requests.decide(request['request_id'], 'allow', expected_digest=request['digest'])
        self.assertEqual(self.store.current_work()['rows'][0]['waiting_on'], 'agent')

    def test_pending_native_request_does_not_hide_recovery_or_stop(self):
        from lib.control.native_requests import NativeRequests
        turn = self.store.claim_turn(self.sid, self.generation)
        self.store.observe(self.sid, self.generation, turn['turn_id'], 'initialized', {'native_id': 'native-test'})
        NativeRequests(self.store).open(self.sid, self.generation, turn['turn_id'], 'provider-wait', {
            'subtype': 'can_use_tool', 'tool_name': 'Bash',
            'input': {'command': 'git status'}, 'tool_use_id': 'tool-wait',
        })
        with self.store.db.transaction(write=True) as c:
            c.execute("UPDATE managed_sessions SET state='uncertain' WHERE session_id=?", (self.sid,))
        self.assertEqual(self.store.current_work()['rows'][0]['next_action'], 'inspect-recovery')
        with self.store.db.transaction(write=True) as c:
            c.execute('UPDATE managed_sessions SET stop_requested=1 WHERE session_id=?', (self.sid,))
        self.assertEqual(self.store.current_work()['rows'][0]['next_action'], 'inspect-session')

    def test_invalid_cursors_and_limits_fail_cleanly(self):
        for cursor in ("bad", "[]", '{"kind":"sessions","position":[true,0,"x"]}'):
            with self.assertRaises(StoreError):
                self.store.current_work(after=cursor)
        for limit in (True, 0, 1001):
            with self.assertRaises(StoreError):
                self.store.current_work(limit=limit)

    def test_summary_reports_lower_bounds_when_capped_and_matches_overview(self):
        from lib.control.session_activity import summary
        from lib.control.sessions import overview
        self.store.create(cwd=self.tmp.name, prompt="second")
        bounded = summary(self.store, limit=1)
        self.assertFalse(bounded["complete"])
        self.assertEqual(bounded["count_kind"], "lower-bound")
        self.assertIn("at least", bounded["summary"])
        self.assertEqual(summary(self.store)["summary"], overview(self.config)["summary"])

    def test_summary_never_needs_history_projection(self):
        from lib.control.sessions import overview
        with mock.patch.object(type(self.store), "snapshot", side_effect=AssertionError("history read")):
            self.assertEqual(overview(self.config)["queued"], 1)

    def test_cli_current_uses_current_projection(self):
        import io
        import json
        from contextlib import redirect_stdout
        from lib.control.sessions import main
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(["current", "--json"], env=self.env), 0)
        self.assertEqual(json.loads(output.getvalue())["rows"][0]["session_id"], self.sid)

    def test_current_queries_use_state_indexes(self):
        turn = self.store.claim_turn(self.sid, self.generation)
        self.store.request(self.sid, turn["turn_id"], "fixture", request_id=str(uuid.uuid4()))
        self.store.enqueue(self.sid, "next", key="index-fixture")
        statements = []
        self.store.db._live().set_trace_callback(statements.append)
        for kind in ("sessions", "requests", "deliveries"):
            value = self.store.current_work(kind=kind, limit=1)
            if value["next_cursor"]:
                self.store.current_work(kind=kind, limit=1, after=value["next_cursor"])
        with self.store.db.transaction() as c:
            for sql in statements[:]:
                if sql.startswith("SELECT") and any(clause in sql for clause in (
                        "WHERE state", "WHERE session_id=", "WHERE t.state=")):
                    plan = " ".join(r[3] for r in c.execute("EXPLAIN QUERY PLAN " + sql))
                    self.assertIn("INDEX", plan)
                    self.assertNotIn("SCAN ", plan)
                    self.assertNotIn("TEMP B-TREE", plan)

    def test_delivery_waits_on_recovery_and_idle_with_input_waits_on_its_owner(self):
        with self.store.db.transaction(write=True) as c:
            c.execute("UPDATE managed_sessions SET state='failed' WHERE session_id=?", (self.sid,))
        self.assertEqual(self.store.current_work(kind="deliveries")["rows"][0]["next_action"], "inspect-recovery")
        with self.store.db.transaction(write=True) as c:
            c.execute("UPDATE managed_sessions SET state='idle' WHERE session_id=?", (self.sid,))
        row = self.store.current_work()["rows"][0]
        self.assertEqual(row["waiting_on"], "owner")
        self.assertIn("`session show` restarts a missing one", row["reason"])

    def test_capacity_wait_is_visible_and_clears_without_spending_a_turn(self):
        occupied = []
        for _ in range(2):
            sid = self.store.create(cwd=self.tmp.name, prompt="Busy")['session_id']
            generation = self.store.claim_owner(sid)['generation']
            occupied.append((sid, generation, self.store.claim_turn(sid, generation)))
        before = self.store.snapshot(self.sid)
        self.assertIsNone(self.store.claim_turn(self.sid, self.generation))
        for kind in ('sessions', 'deliveries'):
            row = next(r for r in self.store.current_work(kind=kind)['rows']
                       if r['session_id'] == self.sid)
            self.assertEqual(row['waiting_on'], 'capacity')
            self.assertIn('2 managed turns', row['reason'])
        self.assertEqual(self.store.snapshot(self.sid), before)
        from lib.control.session_activity import summary
        self.assertIn('1 waiting for managed turn capacity (limit 2)', summary(self.store)['summary'])
        busy_sid = occupied[0][0]
        self.store.enqueue(busy_sid, 'Follow up', key='follow-up')
        row = next(r for r in self.store.current_work(kind='deliveries')['rows']
                   if r['session_id'] == busy_sid)
        self.assertEqual(row['waiting_on'], 'agent')
        from lib.control.runtime import set_admission
        set_admission(self.config, 'paused')
        row = next(r for r in self.store.current_work()['rows'] if r['session_id'] == self.sid)
        self.assertEqual(row['next_action'], 'inspect-runtime')
        set_admission(self.config, 'running')
        sid, generation, turn = occupied[0]
        self.store.finish(sid, generation, turn['turn_id'], success=True)
        row = next(r for r in self.store.current_work()['rows'] if r['session_id'] == self.sid)
        self.assertEqual(row['waiting_on'], 'owner')
        self.assertIsNotNone(self.store.claim_turn(self.sid, self.generation))

    def test_request_and_delivery_pages_resume_after_reopen(self):
        from lib.control.session_store import SessionStore
        turn = self.store.claim_turn(self.sid, self.generation)
        for index in range(4):
            self.store.request(self.sid, turn["turn_id"], f"Question {index}", request_id=str(uuid.uuid4()))
            self.store.enqueue(self.sid, f"Message {index}", key=f"fixture-{index}")
        for kind, key, expected in (("requests", "request_id", 4), ("deliveries", "message_id", 4)):
            with self.subTest(kind=kind):
                first = self.store.current_work(kind=kind, limit=2)
                seen = [r[key] for r in first["rows"]]
                after = first["next_cursor"]
                with SessionStore(self.config) as reopened:
                    for _ in range(8):
                        value = reopened.current_work(kind=kind, limit=2, after=after)
                        seen.extend(r[key] for r in value["rows"])
                        after = value["next_cursor"]
                        if value["complete"]:
                            break
                    else:
                        self.fail("pagination exceeded 8 pages")
                self.assertEqual(len(seen), expected)
                self.assertEqual(len(set(seen)), expected)

    def test_operational_priority_does_not_drop_later_states_from_pages(self):
        expected = {self.sid}
        for state in ("waiting-input", "failed", "idle", "running", "uncertain"):
            sid = self.store.create(cwd=self.tmp.name, prompt=state)["session_id"]
            expected.add(sid)
            with self.store.db.transaction(write=True) as c:
                c.execute("UPDATE managed_sessions SET state=? WHERE session_id=?", (state, sid))
        seen, after = [], None
        for _ in range(16):
            value = self.store.current_work(limit=1, after=after)
            seen.extend(r["session_id"] for r in value["rows"])
            after = value["next_cursor"]
            if value["complete"]:
                break
        else:
            self.fail("pagination exceeded 16 pages")
        self.assertEqual(set(seen), expected)
        self.assertEqual(len(seen), len(expected))
        self.assertEqual(self.store.current_work(limit=1)["rows"][0]["state"], "waiting-input")

    def test_queued_delivery_precedes_consumed_and_export_columns_are_explicit(self):
        with self.store.db.transaction(write=True) as c:
            c.execute("UPDATE session_messages SET state='consumed' WHERE session_id=?", (self.sid,))
        queued = self.store.enqueue(self.sid, "next", key="next")
        first = self.store.current_work(kind="deliveries", limit=1)
        self.assertEqual(first["rows"][0]["message_id"], queued["message_id"])
        self.assertTrue(first["complete"])
        row = self.store.current_work()["rows"][0]
        self.assertEqual(set(row), {"session_id", "initiative_id", "harness", "cwd", "state", "generation",
            "stop_requested", "turns", "max_turns", "created_at", "updated_at", "session_state",
            "has_queued_input", "active_turn", "waiting_on", "next_action", "reason", "age_seconds"})

    def test_expired_observation_deadline_reports_unknown_counts(self):
        from lib.control.session_activity import summary
        value = summary(self.store, deadline=time.monotonic() - 1)
        self.assertFalse(value["complete"])
        self.assertEqual(value["count_kind"], "lower-bound")
        for page in value["pages"].values():
            self.assertTrue(page["deadline_exceeded"])
            self.assertEqual(page["rows"], [])

    def test_finished_turn_receipt_is_history_and_active_receipt_stays_visible(self):
        turn = self.store.claim_turn(self.sid, self.generation)
        current = self.store.current_work()["rows"][0]
        self.assertEqual(current["active_turn"]["message_id"], turn["message_id"])
        self.assertEqual(current["active_turn"]["delivery_state"], "submitted")
        self.store.finish(self.sid, self.generation, turn["turn_id"], success=True)
        self.assertEqual(self.store.current_work(kind="deliveries")["rows"], [])
        self.assertIsNone(self.store.current_work()["rows"][0]["active_turn"])
        self.assertEqual(self.store.snapshot(self.sid)["messages"][0]["state"], "submitted")

    def test_unknown_state_is_not_reported_as_exact_empty_current_work(self):
        with self.store.db.transaction(write=True) as c:
            c.execute("UPDATE managed_sessions SET state='new-unhandled-state' WHERE session_id=?", (self.sid,))
        with self.assertRaisesRegex(StoreError, "unknown current-work state"):
            self.store.current_work()
