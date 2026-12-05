"""Installed Codex 0.153.4 app-server wire contract; no model calls."""
import json
import unittest
from unittest import mock
from pathlib import Path

from lib.control.store import StoreError


class CodexProtocolTests(unittest.TestCase):
    def test_native_tool_boundaries_report_start_and_completion(self):
        command = 'asha control session handoff --outcome no-durable-update --detail Reviewed --json'
        p = self.protocol()
        self.ready(p)
        item = dict(id='native-tool', type='commandExecution', command=command)
        start = self.notify(p, 'item/started', item=item)
        end = self.notify(p, 'item/completed', item=dict(item, exitCode=0))
        self.assertEqual(start[0][0], 'tool')
        self.assertEqual(start[0][1]['tool_id'], end[0][1]['tool_id'])
        self.assertNotIn('completion_kind', start[0][1])
        self.assertEqual(start[0][1]['status'], 'inProgress')
        self.assertEqual(end[0][1]['status'], 'completed')

    def test_utility_inherits_native_approval_and_sandbox_settings(self):
        p = self.protocol(native_settings=True)
        start, turn = self.ready(p)
        for key in ('approvalPolicy', 'approvalsReviewer', 'sandbox', 'sandboxPolicy'):
            self.assertNotIn(key, start['params'])
            self.assertNotIn(key, turn['params'])

    def actor_request(self, p, **params):
        return p.feed({'id': 42, 'method': 'item/tool/call', 'params': {
            'threadId': 'thread-1', 'turnId': 'turn-1', 'callId': 'call-1',
            'tool': 'asha_control', 'arguments': {'operation': 'ask', 'question': 'Q'}, **params}})

    def test_hosted_tool_handshake_and_response_without_permission_requests(self):
        actor = mock.Mock()
        actor.poll.return_value = []
        p = self.protocol(actor=actor)
        start, _ = self.ready(p)
        self.assertEqual(start['params']['dynamicTools'][0]['name'], 'asha_control')
        self.actor_request(p)
        self.actor_request(p)
        actor.submit.assert_called_once()
        reply = {'success': True, 'contentItems': [{'type': 'inputText', 'text': 'retained'}]}
        actor.poll.return_value = [('codex:42', reply)]
        p.poll()
        self.assertIn('codex:42', p.actor_requests)
        self.assertEqual(self.drain(p), [{'id': 42, 'result': reply}])
        self.assertFalse(p.actor_requests)
        p.feed({'method': 'serverRequest/resolved', 'params': {'threadId': 'thread-1', 'requestId': 42}})

    def test_hosted_tool_scope_and_terminal_pending_are_refused(self):
        for params in ({'threadId': 'foreign'}, {'turnId': 'foreign'}, {'tool': 'shell'},
                       {'namespace': 'foreign'}, {'callId': ''}):
            p = self.protocol(actor=mock.Mock()); self.ready(p)
            with self.assertRaises(StoreError):
                self.actor_request(p, **params)
            p.actor.submit.assert_not_called()
        p = self.protocol(actor=mock.Mock()); self.ready(p)
        self.actor_request(p)
        with self.assertRaisesRegex(StoreError, 'pending'):
            self.notify(p, 'turn/completed', turn={'id': 'turn-1', 'status': 'completed'})
        with self.assertRaisesRegex(StoreError, 'changed'):
            self.actor_request(p, arguments={'operation': 'inspect'})

    def test_hosted_tools_resume_uses_retained_native_definitions(self):
        p = self.protocol(actor=mock.Mock(), native_id='thread-1')
        start, _ = self.ready(p)
        self.assertNotIn('dynamicTools', start['params'])
        self.actor_request(p)
        p.actor.submit.assert_called_once()

    def test_hosted_tool_capacity_refusal_does_not_kill_turn(self):
        actor = mock.Mock()
        actor.submit.return_value = False
        p = self.protocol(actor=actor); self.ready(p)
        self.actor_request(p)
        frame = self.drain(p)[0]
        self.assertFalse(frame['result']['success'])
        self.assertIn('not executed', frame['result']['contentItems'][0]['text'])
        self.assertFalse(p.terminal)
        self.assertFalse(p.actor_requests)

    def protocol(self, **kwargs):
        from lib.control.codex_protocol import CodexProtocol
        return CodexProtocol("Assignment", cwd="/tmp", message_id="asha-message", **kwargs)

    def drain(self, protocol):
        data = bytearray()
        while protocol.outbound:
            chunk = protocol.chunk()
            data.extend(chunk)
            protocol.advance(len(chunk))
        return [json.loads(line) for line in data.splitlines()]

    def ready(self, protocol):
        init = self.drain(protocol)[0]
        protocol.feed({"id": init["id"], "result": {"userAgent": "fixture"}})
        frames = self.drain(protocol)
        self.assertEqual(frames[0]["method"], "initialized")
        request = frames[1]
        events = protocol.feed({"id": request["id"], "result": {"thread": {"id": "thread-1"},
            "cwd": "/tmp", "approvalPolicy": "untrusted", "approvalsReviewer": "user",
            "sandbox": {"type": "workspaceWrite", "networkAccess": False, "writableRoots": []}}})
        self.assertEqual(events, [("initialized", {"native_id": "thread-1"})])
        turn = self.drain(protocol)[0]
        protocol.feed({"id": turn["id"], "result": {"turn": {"id": "turn-1", "status": "inProgress", "items": []}}})
        return request, turn

    def notify(self, protocol, method, **params):
        return protocol.feed({"method": method, "params": {"threadId": "thread-1", "turnId": "turn-1", **params}})

    def test_handshake_does_not_release_input_before_thread_identity(self):
        p = self.protocol()
        self.assertEqual(p.feed({"method": "remoteControl/status/changed", "params": {"status": "disabled"}}), [])
        self.assertTrue(p.input_not_submitted)
        start, turn = self.ready(p)
        self.assertEqual(start["method"], "thread/start")
        self.assertEqual(start["params"]["approvalPolicy"], "untrusted")
        self.assertEqual(start["params"]["sandbox"], "workspace-write")
        self.assertEqual(turn["params"]["clientUserMessageId"], "asha-message")
        self.assertFalse(p.input_not_submitted)

    def test_every_0_172_notification_is_classified_and_none_ends_the_turn(self):
        from lib.control.codex_protocol import METADATA_METHODS
        contract = json.loads((Path(__file__).parents[1] / "fixtures/codex-app-server-methods-0.172.0.json").read_text())
        explicit = {"serverRequest/resolved", "thread/goal/cleared", "model/rerouted", "turn/started",
            "turn/completed", "item/agentMessage/delta", "item/started", "item/completed", "error",
            "item/fileChange/patchUpdated"}  # #6: validated, since it replaces the changes a review shows
        self.assertEqual(len(contract["server_notifications"]), 87)
        tolerated = 0
        for method, fields in contract["server_notifications"].items():
            if method in explicit:
                continue
            with self.subTest(method=method):
                p = self.protocol(); self.ready(p)
                params = {}
                if fields["threadId"]:
                    params["threadId"] = p.native_id
                if fields["turnId"]:
                    params["turnId"] = p.turn_id
                if method in {"thread/closed", "thread/deleted", "thread/archived", "thread/reverted"}:
                    with self.assertRaisesRegex(StoreError, "Codex thread/.* before the turn ended"):
                        p.feed({"method": method, "params": params})
                    continue
                events = p.feed({"method": method, "params": params})
                self.assertIsInstance(events, list)
                self.assertFalse(any(kind in {"completed", "failed"} for kind, _ in events))
                self.assertFalse(p.terminal)
                if method not in METADATA_METHODS and not method.startswith(("item/", "turn/")):
                    self.assertEqual(events, [])
                    tolerated += 1
        self.assertEqual(tolerated, 44)  # 87 schema notifications; four lost-thread failures.

    def test_server_request_methods_match_schema(self):
        from lib.control.codex_protocol import SERVER_REQUEST_METHODS
        contract = json.loads((Path(__file__).parents[1] / 'fixtures/codex-app-server-methods-0.172.0.json').read_text())
        self.assertEqual(SERVER_REQUEST_METHODS, set(contract['server_requests']))

    def test_idless_server_requests_are_refused(self):
        contract = json.loads((Path(__file__).parents[1] / 'fixtures/codex-app-server-methods-0.172.0.json').read_text())
        for method in contract['server_requests']:
            with self.subTest(method=method):
                p = self.protocol(); self.ready(p)
                message = 'Codex request arrived without an id'
                with self.assertRaisesRegex(StoreError, message):
                    p.feed({'method': method, 'params': {'threadId': p.native_id, 'turnId': p.turn_id}})

    def test_future_request_named_notifications_are_ignored(self):
        p = self.protocol(); self.ready(p)
        for method in ('future/pullRequest/opened', 'future/thingRequested'):
            self.assertEqual(p.feed({'method': method, 'params': {'threadId': p.native_id}}), [])

    def test_lost_thread_notifications_fail_only_during_open_turn(self):
        for method in ('thread/closed', 'thread/deleted', 'thread/archived', 'thread/reverted'):
            with self.subTest(method=method):
                p = self.protocol(native_id='thread-1')
                self.assertEqual(p.feed({'method': method, 'params': {'threadId': p.native_id}}), [])
                p.initialized = True
                self.assertIsNone(p.turn_id)
                self.assertEqual(p.feed({'method': method, 'params': {'threadId': p.native_id}}), [])
                p.initialized = False
                self.ready(p)
                self.assertEqual(p.feed({'method': method, 'params': {}}), [])
                with self.assertRaisesRegex(StoreError, 'Codex ' + method + ' before the turn ended'):
                    p.feed({'method': method, 'params': {'threadId': p.native_id}})
                self.complete(p)
                self.assertEqual(p.feed({'method': method, 'params': {'threadId': p.native_id}}), [])

    def test_tolerated_notification_null_thread_is_unscoped(self):
        p = self.protocol(); self.ready(p)
        try:
            events = p.feed({'method': 'future/thing', 'params': {'threadId': None}})
        except StoreError as exc:
            self.fail(f'null threadId must be unscoped: {exc}')
        self.assertEqual(events, [])
        self.assertFalse(p.terminal)
        with self.assertRaisesRegex(StoreError, 'another thread'):
            p.feed({'method': 'future/thing', 'params': {'threadId': 'foreign'}})

    def test_unknown_item_and_turn_notification_families_remain_strict(self):
        p = self.protocol(); self.ready(p)
        with self.assertRaisesRegex(StoreError, 'unsupported Codex notification'):
            self.notify(p, 'item/future/requestThing')
        self.complete(p)
        with self.assertRaisesRegex(StoreError, 'after completion'):
            self.notify(p, 'turn/future/thing')

    def test_own_thread_closed_during_an_open_turn_fails_fast(self):
        p = self.protocol(); self.ready(p)
        with self.assertRaisesRegex(StoreError, "Codex thread/.* before the turn ended"):
            p.feed({"method": "thread/closed", "params": {"threadId": p.native_id}})

    def test_thread_closed_outside_an_open_turn_or_without_thread_id_is_ignored(self):
        p = self.protocol(native_id="thread-1")
        self.assertEqual(p.feed({"method": "thread/closed", "params": {"threadId": p.native_id}}), [])
        self.ready(p)
        self.assertEqual(p.feed({"method": "thread/closed", "params": {}}), [])
        self.complete(p)
        self.assertEqual(p.feed({"method": "thread/closed", "params": {"threadId": p.native_id}}), [])

    def test_unknown_future_notification_is_ignored(self):
        for initialized in (False, True):
            with self.subTest(initialized=initialized):
                p = self.protocol(native_id="thread-1")
                if initialized:
                    self.ready(p)
                for params in ({}, {"threadId": p.native_id}):
                    self.assertEqual(p.feed({"method": "future/thing", "params": params}), [])

    def test_unknown_notification_after_the_terminal_event_is_ignored(self):
        p = self.protocol(); self.ready(p)
        self.assertEqual(self.complete(p)[-1][0], "completed")
        self.assertTrue(p.terminal)
        self.assertEqual(p.feed({"method": "thread/closed", "params": {"threadId": p.native_id}}), [])
        with self.assertRaisesRegex(StoreError, "after completion"):
            self.notify(p, "item/agentMessage/delta", itemId="item-1", delta="late")

    def test_unknown_notification_naming_a_foreign_thread_is_refused(self):
        p = self.protocol(); self.ready(p)
        with self.assertRaisesRegex(StoreError, "another thread"):
            p.feed({"method": "thread/closed", "params": {"threadId": "foreign"}})

    def test_unknown_notification_params_are_not_retained(self):
        p = self.protocol(); self.ready(p)
        payload = "x" * (1024 * 1024)
        self.assertEqual(p.feed({"method": "future/thing", "params": {"payload": payload}}), [])
        for key, value in p.__dict__.items():
            self.assertLess(len(repr(value)), len(payload), key)

    def test_unknown_server_requests_still_fail_closed(self):
        from lib.control.codex_protocol import REQUEST_METHODS
        contract = json.loads((Path(__file__).parents[1] / "fixtures/codex-app-server-methods-0.172.0.json").read_text())
        unknown = [method for method in contract["server_requests"]
            if method not in REQUEST_METHODS and method != "item/tool/call"]
        self.assertEqual(len(unknown), 5)
        for method in unknown:
            with self.subTest(method=method):
                p = self.protocol(open_request=lambda *args: None); self.ready(p)
                with self.assertRaisesRegex(StoreError, "unsupported Codex native request"):
                    p.feed({"id": 1, "method": method, "params": {"threadId": p.native_id, "turnId": p.turn_id}})

    def test_completed_command_retains_native_failure_and_bounded_diagnostics(self):
        p = self.protocol(); self.ready(p)
        diagnostic = 'session request transport unavailable: Operation not permitted\n'
        events = self.notify(p, 'item/completed', item={
            'id': 'command-1', 'type': 'commandExecution', 'status': 'failed',
            'exitCode': 2, 'aggregatedOutput': diagnostic})
        detail = events[0][1]
        self.assertEqual(detail['status'], 'failed')
        self.assertEqual(detail['exit_code'], 2)
        self.assertEqual(detail['output'], diagnostic)
        self.assertFalse(detail['output_truncated'])
        self.assertFalse(p.terminal)
        events = self.notify(p, 'item/completed', item={
            'id': 'command-2', 'type': 'commandExecution', 'status': 'completed',
            'exitCode': 0, 'aggregatedOutput': '界' * 20000 + 'terminal diagnosis'})
        detail = events[0][1]
        self.assertTrue(detail['output_truncated'])
        self.assertTrue(detail['output'].endswith('terminal diagnosis'))
        self.assertEqual(detail['output_section'], 'tail')
        self.assertLessEqual(len(json.dumps(detail, ensure_ascii=True).encode()), 128 * 1024)

    def test_malformed_optional_diagnostics_do_not_hide_the_tool_status(self):
        p = self.protocol(); self.ready(p)
        event = self.notify(p, 'item/completed', item={
            'id': 'command-1', 'type': 'commandExecution', 'status': 'failed',
            'exitCode': '2', 'aggregatedOutput': {'unexpected': 'shape'}})[0][1]
        self.assertEqual(event['status'], 'failed')
        self.assertTrue(event['exit_code_unavailable'])
        self.assertTrue(event['output_unavailable'])
        self.assertFalse(p.terminal)

    def test_resume_reapplies_context_and_refuses_identity_change(self):
        p = self.protocol(native_id="thread-1")
        start, _ = self.ready(p)
        self.assertEqual(start["method"], "thread/resume")
        self.assertEqual(start["params"]["cwd"], "/tmp")
        self.assertEqual(start["params"]["threadId"], "thread-1")
        with self.assertRaises(StoreError):
            p.feed({"method": "item/started", "params": {"threadId": "foreign", "turnId": "turn-1", "item": {"type": "userMessage", "id": "x"}}})

    def test_resumed_thread_goal_clear_before_turn_response_is_metadata(self):
        contract = json.loads((Path(__file__).parents[1] / "fixtures/codex-app-server-contract-0.153.4.json").read_text())
        schema = contract["definitions"]["ThreadGoalClearedNotification"]
        self.assertEqual(schema["required"], ["threadId"])
        self.assertNotIn("turnId", schema["properties"])
        p = self.protocol(native_id="thread-1")
        init = self.drain(p)[0]
        p.feed({"id": init["id"], "result": {}})
        resume = self.drain(p)[1]
        p.feed({"id": resume["id"], "result": {"thread": {"id": "thread-1"},
            "cwd": "/tmp", "approvalPolicy": "untrusted", "approvalsReviewer": "user",
            "sandbox": {"type": "workspaceWrite"}}})
        self.drain(p)
        # Captured from Codex0.153.4 after thread/resume, before the turn/start
        # response. Its generated schema requires threadId, not turnId.
        self.assertIsNone(p.turn_id)
        self.assertEqual(p.feed({"method": "thread/goal/cleared", "params": {"threadId": "thread-1"}}), [])
        self.assertFalse(p.terminal)
        for params in ({}, {"threadId": "foreign"}):
            with self.assertRaisesRegex(StoreError, "another thread"):
                p.feed({"method": "thread/goal/cleared", "params": params})

    def test_sandbox_wire_defaults_are_pinned_and_broader_echo_is_refused(self):
        contract = json.loads((Path(__file__).parents[1] / "fixtures/codex-app-server-contract-0.153.4.json").read_text())
        variants = contract["definitions"]["SandboxPolicy"]["oneOf"]
        policy = next(v for v in variants if v["properties"]["type"]["enum"] == ["workspaceWrite"])
        self.assertEqual(policy["required"], ["type"])
        self.assertIs(policy["properties"]["networkAccess"]["default"], False)
        self.assertEqual(policy["properties"]["writableRoots"]["default"], [])
        for extra, accepted in (({}, True), ({"networkAccess": True}, False),
                                ({"networkAccess": 0}, False), ({"writableRoots": ["/elsewhere"]}, False)):
            p = self.protocol()
            init = self.drain(p)[0]
            p.feed({"id": init["id"], "result": {}})
            start = self.drain(p)[1]
            reply = {"id": start["id"], "result": {"thread": {"id": "thread-1"}, "cwd": "/tmp",
                "approvalPolicy": "untrusted", "approvalsReviewer": "user",
                "sandbox": {"type": "workspaceWrite", **extra}}}
            if accepted:
                self.assertEqual(p.feed(reply)[0][0], "initialized")
            else:
                with self.assertRaisesRegex(StoreError, "execution policy"):
                    p.feed(reply)
                self.assertTrue(p.input_not_submitted)

    def test_progress_and_completion_are_distinct_and_scoped(self):
        p = self.protocol(); self.ready(p)
        events = self.notify(p, "item/agentMessage/delta", itemId="item-1", delta="Hello")
        self.assertEqual(events, [("text", {"text": "Hello"})])
        self.assertFalse(p.terminal)
        events = p.feed({"method": "turn/completed", "params": {"threadId": "thread-1", "turn": {"id": "turn-1", "status": "completed", "items": []}}})
        self.assertEqual(events[-1][0], "completed")
        self.assertTrue(p.terminal)
        with self.assertRaises(StoreError):
            self.notify(p, "item/agentMessage/delta", itemId="item-1", delta="late")

    def complete(self, p):
        return p.feed({"method": "turn/completed", "params": {"threadId": "thread-1",
            "turn": {"id": "turn-1", "status": "completed", "items": []}}})

    def test_completion_summary_is_the_final_answer_not_its_last_delta(self):
        # #120: text events are per-token deltas, so without a summary the
        # session result was the last token (".") instead of the answer.
        p = self.protocol(); self.ready(p)
        self.notify(p, "item/agentMessage/delta", itemId="m1", delta="Checking")
        self.notify(p, "item/completed", item={"id": "m1", "type": "agentMessage",
                                                "text": "Checking", "phase": "commentary"})
        for delta in ("Step 4 published", "."):
            self.notify(p, "item/agentMessage/delta", itemId="m2", delta=delta)
        self.notify(p, "item/completed", item={"id": "m2", "type": "agentMessage",
                                                "text": "Step 4 published.", "phase": "final_answer"})
        self.notify(p, "item/completed", item={"id": "m3", "type": "agentMessage",
                                                "text": "Trailing aside", "phase": "commentary"})
        self.assertEqual(self.complete(p)[-1], ("completed", {
            "reason": "completed", "native_id": "thread-1",
            "summary": "Step 4 published.", "summary_truncated": False}))

    def test_completion_summary_without_phase_is_bounded(self):
        p = self.protocol(); self.ready(p)
        self.notify(p, "item/completed", item={"id": "m1", "type": "agentMessage", "text": "x" * 16001})
        payload = self.complete(p)[-1][1]
        self.assertEqual(payload["summary"], "x" * 16000)
        self.assertTrue(payload["summary_truncated"])

    def test_completion_without_an_agent_message_has_no_summary(self):
        p = self.protocol(); self.ready(p)
        self.assertNotIn("summary", self.complete(p)[-1][1])

    def test_command_approval_is_bound_to_exact_rpc_id_and_written_before_receipt(self):
        opened, submitted, replies = [], [], []
        p = self.protocol(open_request=lambda key, payload: opened.append((key, payload)),
                          poll_responses=lambda: list(replies), submitted=submitted.append)
        self.ready(p)
        frame = {"id": 7, "method": "item/commandExecution/requestApproval", "params": {
            "threadId": "thread-1", "turnId": "turn-1", "itemId": "command-1", "startedAtMs": 0,
            "command": "printf hello", "cwd": "/tmp"}}
        p.feed(frame); p.feed(frame)
        self.assertEqual(len(opened), 1)
        key, payload = opened[0]
        self.assertEqual(payload["params"]["command"], "printf hello")
        replies.append({"request_id": "local-1", "frame": {"id": 7, "result": {"decision": "accept"}}})
        p.poll(); replies.clear()
        self.assertEqual(submitted, [])
        self.assertEqual(self.drain(p), [{"id": 7, "result": {"decision": "accept"}}])
        self.assertEqual(submitted, ["local-1"])
        self.assertNotIn(key, p.requests)
        with self.assertRaises(StoreError):
            p.feed(frame)

    def test_changed_request_or_cross_turn_permission_is_refused(self):
        p = self.protocol(open_request=lambda *args: None); self.ready(p)
        params = {"threadId": "thread-1", "turnId": "turn-1", "itemId": "x", "startedAtMs": 0, "command": "true", "cwd": "/tmp"}
        p.feed({"id": "request", "method": "item/commandExecution/requestApproval", "params": params})
        for change in ({"command": "changed"}, {"turnId": "foreign"}):
            with self.assertRaises(StoreError):
                p.feed({"id": "request", "method": "item/commandExecution/requestApproval", "params": {**params, **change}})

    def test_completion_with_unanswered_request_cannot_succeed(self):
        p = self.protocol(open_request=lambda *args: None); self.ready(p)
        p.feed({"id": 2, "method": "item/tool/requestUserInput", "params": {
            "threadId": "thread-1", "turnId": "turn-1", "itemId": "ask", "isBlocking": True,
            "questions": [{"id": "chapter", "header": "Chapter", "question": "Which?", "options": None}]}})
        with self.assertRaises(StoreError):
            p.feed({"method": "turn/completed", "params": {"threadId": "thread-1", "turn": {"id": "turn-1", "status": "completed", "items": []}}})

    def test_nonblocking_native_questions_have_an_explicit_unsupported_disposition(self):
        opened = []
        p = self.protocol(open_request=lambda *args: opened.append(args)); self.ready(p)
        with self.assertRaisesRegex(StoreError, "nonblocking"):
            p.feed({"id": 2, "method": "item/tool/requestUserInput", "params": {
                "threadId": "thread-1", "turnId": "turn-1", "itemId": "ask", "isBlocking": False,
                "questions": [{"id": "chapter", "header": "Chapter", "question": "Which?"}]}})
        self.assertEqual(opened, [])

    def test_resolution_withdraws_unsent_response_but_partial_write_is_uncertain(self):
        for partial in (False, True):
            cancelled, replies = [], []
            p = self.protocol(open_request=lambda *args: None, cancel_request=lambda key, **evidence: cancelled.append((key, evidence)),
                              poll_responses=lambda: replies, submitted=lambda _: None)
            self.ready(p)
            p.feed({"id": 1, "method": "item/commandExecution/requestApproval", "params": {
                "threadId": "thread-1", "turnId": "turn-1", "itemId": "x", "startedAtMs": 0,
                "command": "true", "cwd": "/tmp"}})
            replies.append({"request_id": "local", "frame": {"id": 1, "result": {"decision": "decline"}}})
            p.poll()
            if partial:
                p.advance(1)
            resolved = {"method": "serverRequest/resolved", "params": {"threadId": "thread-1", "requestId": 1}}
            if partial:
                with self.assertRaisesRegex(StoreError, "during response transmission"):
                    p.feed(resolved)
            else:
                p.feed(resolved)
                self.assertFalse(p.outbound)
                self.assertEqual(p.bytes_queued, 0)
                self.assertFalse(p.requests)
            self.assertEqual(cancelled, [("codex:1", {"response_not_submitted": not partial})])

    def test_file_permission_requires_retained_exact_diff(self):
        opened = []
        p = self.protocol(open_request=lambda *args: opened.append(args)); self.ready(p)
        approval = {"id": 1, "method": "item/fileChange/requestApproval", "params": {
            "threadId": "thread-1", "turnId": "turn-1", "itemId": "file-1", "startedAtMs": 0}}
        with self.assertRaisesRegex(StoreError, "lacks exact"):
            p.feed(approval)
        change = {"id": "file-1", "type": "fileChange", "status": "inProgress", "changes": [
            {"path": "/tmp/chapter.md", "kind": {"type": "add"}, "diff": "Quiet."}]}
        self.notify(p, "item/started", item=change)
        p.feed(approval)
        self.assertEqual(opened[0][1]["item"], change)
        self.assertIs(opened[0][1]["file_changes_complete"], True)
        self.notify(p, "item/completed", item={**change, "status": "completed"})
        p.feed(approval)
        self.assertEqual(len(opened), 1)
        with self.assertRaisesRegex(StoreError, "session-wide"):
            p.feed({**approval, "id": 2, "params": {**approval["params"], "grantRoot": "/tmp"}})

    def test_typed_error_notifications_are_scoped_and_retry_does_not_park(self):
        p = self.protocol(); self.ready(p)
        error = {"codexErrorInfo": "usageLimitExceeded", "message": "diagnostic"}
        retry = self.notify(p, "error", error=error, willRetry=True)
        self.assertEqual([kind for kind, _ in retry], ["progress"])
        stopped = self.notify(p, "error", error=error, willRetry=False)
        self.assertEqual(stopped[-1][0], "provider-status")
        self.assertEqual(stopped[-1][1]["source"], "turn_error")
        self.assertEqual(stopped[-1][1]["reason"], "rate_limit")
        with self.assertRaisesRegex(StoreError, "another turn"):
            p.feed({"method": "error", "params": {"threadId": "thread-1", "error": error, "willRetry": False}})

    def test_large_file_work_retains_tool_progress_and_bounded_review_cache(self):
        from lib.control.codex_protocol import MAX_REVIEW_BYTES, MAX_ITEM_CACHE_BYTES
        opened = []
        p = self.protocol(open_request=lambda *args: opened.append(args)); self.ready(p)
        def item(i, length):
            return {"id": str(i), "type": "fileChange", "changes": [
                {"path": "/tmp/chapter.md", "kind": {"type": "add"}, "diff": "x" * length}]}
        # A normal 50KiB patch is reviewable, well above the old 32KiB cap.
        self.notify(p, "item/started", item=item(1, 50000))
        p.feed({"id": 1, "method": "item/fileChange/requestApproval", "params": {
            "threadId": "thread-1", "turnId": "turn-1", "itemId": "1", "startedAtMs": 0}})
        self.assertEqual(len(opened[0][1]["item"]["changes"][0]["diff"]), 50000)
        events = self.notify(p, "item/started", item=item(2, MAX_REVIEW_BYTES + 1))
        self.assertEqual(events[0][0], "tool")
        self.assertNotIn("2", p.items)
        for index in range(3, 20):
            self.notify(p, "item/started", item=item(index, 200000))
        self.assertLessEqual(sum(len(json.dumps(v, ensure_ascii=True).encode()) for v in p.items.values()), MAX_ITEM_CACHE_BYTES)
        self.assertNotIn("1", p.items)
        p.feed({"id": 1, "method": "item/fileChange/requestApproval", "params": {
            "threadId": "thread-1", "turnId": "turn-1", "itemId": "1", "startedAtMs": 0}})
        self.assertEqual(len(opened), 1)
        self.assertEqual(p.item_bytes, sum(p.item_sizes.values()))
        self.assertEqual(p.item_bytes, sum(len(json.dumps(v, ensure_ascii=True).encode()) for v in p.items.values()))

    def test_native_request_aggregate_is_bounded_before_new_review_is_opened(self):
        from lib.control.codex_protocol import MAX_REVIEW_TURN_BYTES
        opened = []
        p = self.protocol(open_request=lambda *args: opened.append(args)); self.ready(p)
        for index in range(32):
            item = {"id": str(index), "type": "fileChange", "changes": [
                {"path": "/tmp/chapter.md", "kind": {"type": "add"}, "diff": "x" * 200000}]}
            self.notify(p, "item/started", item=item)
            approval = {"id": index, "method": "item/fileChange/requestApproval", "params": {
                "threadId": "thread-1", "turnId": "turn-1", "itemId": str(index), "startedAtMs": 0}}
            if p.seen_bytes + 201000 > MAX_REVIEW_TURN_BYTES:
                before = len(opened)
                with self.assertRaisesRegex(StoreError, "per-turn review"):
                    p.feed(approval)
                self.assertEqual(len(opened), before)
                break
            p.feed(approval)
        else:
            self.fail("aggregate review cap was not enforced")
        self.assertLessEqual(p.seen_bytes, MAX_REVIEW_TURN_BYTES)

    def test_interrupted_turn_closes_pending_request_and_preserves_typed_quota(self):
        cancelled = []
        p = self.protocol(open_request=lambda *args: None,
                          cancel_request=lambda key, **evidence: cancelled.append((key, evidence)))
        self.ready(p)
        p.feed({"id": 1, "method": "item/commandExecution/requestApproval", "params": {
            "threadId": "thread-1", "turnId": "turn-1", "itemId": "x", "startedAtMs": 0,
            "command": "true", "cwd": "/tmp"}})
        events = p.feed({"method": "turn/completed", "params": {"threadId": "thread-1", "turn": {
            "id": "turn-1", "status": "interrupted", "error": {"codexErrorInfo": "usageLimitExceeded"}}}})
        self.assertEqual(events[0][1]["reason"], "rate_limit")
        self.assertEqual(events[-1][0], "failed")
        self.assertEqual(cancelled, [("codex:1", {"response_not_submitted": True})])
        self.assertFalse(p.requests)

    def test_terminal_error_is_typed_but_diagnostic_text_cannot_set_quota(self):
        p = self.protocol(); self.ready(p)
        events = p.feed({"method": "turn/completed", "params": {"threadId": "thread-1", "turn": {
            "id": "turn-1", "status": "failed", "items": [], "error": {"message": "try later", "codexErrorInfo": "usageLimitExceeded"}}}})
        self.assertEqual(events[0][0], "provider-status")
        self.assertEqual(events[0][1]["reason"], "rate_limit")
        self.assertEqual(events[-1][0], "failed")

    def test_early_rejection_has_no_input_submission(self):
        p = self.protocol(); init = self.drain(p)[0]
        with self.assertRaises(StoreError):
            p.feed({"id": init["id"], "error": {"code": -32600, "message": "rejected"}})
        self.assertTrue(p.input_not_submitted)

    # #6: a structured utility keeps the user's native subagent tools. The
    # shapes are the installed 0.172.0 schema's (Thread.parentThreadId,
    # SubAgentActivity, CollabAgentToolCall); a live turn failed with "Codex
    # frame belongs to another thread" when its first subagent frame arrived.
    def child_frames(self, p, child='child-1'):
        frames = (
            ('thread/status/changed', {'threadId': child, 'status': {'type': 'active', 'activeFlags': []}}),
            ('turn/started', {'threadId': child, 'turn': {'id': 'child-turn', 'status': 'inProgress', 'items': []}}),
            ('item/started', {'threadId': child, 'turnId': 'child-turn',
                              'item': {'id': 'c1', 'type': 'commandExecution', 'command': 'ls'}}),
            ('item/commandExecution/outputDelta', {'threadId': child, 'turnId': 'child-turn', 'itemId': 'c1', 'delta': 'x'}),
            ('item/agentMessage/delta', {'threadId': child, 'turnId': 'child-turn', 'itemId': 'm1', 'delta': 'Child'}),
            ('item/completed', {'threadId': child, 'turnId': 'child-turn',
                                'item': {'id': 'm1', 'type': 'agentMessage', 'text': 'Child answer'}}),
            ('thread/tokenUsage/updated', {'threadId': child, 'turnId': 'child-turn', 'tokenUsage': {}}),
            ('model/rerouted', {'threadId': child, 'turnId': 'child-turn', 'fromModel': 'a', 'toModel': 'b'}),
            ('error', {'threadId': child, 'turnId': 'child-turn', 'willRetry': False,
                       'error': {'codexErrorInfo': 'usageLimitExceeded'}}),
            ('turn/completed', {'threadId': child, 'turn': {'id': 'child-turn', 'status': 'completed', 'items': []}}),
            ('thread/closed', {'threadId': child}),
        )
        events = []
        for method, params in frames:
            events += p.feed({'method': method, 'params': params})
        return events

    def spawn(self, p, child='child-1', parent='thread-1'):
        return p.feed({'method': 'thread/started', 'params': {'thread': {
            'id': child, 'parentThreadId': parent, 'agentNickname': 'Scout', 'agentRole': 'explorer',
            'cwd': '/tmp', 'ephemeral': False, 'preview': '', 'turns': [],
            'source': {'subAgent': {'thread_spawn': {'parent_thread_id': parent, 'depth': 1}}}}}})

    def test_subagent_thread_frames_neither_fail_nor_answer_the_turn(self):
        p = self.protocol(native_settings=True); self.ready(p)
        self.assertEqual(self.spawn(p), [('progress', {'subtype': 'subagent', 'activity': 'thread-started',
                                                       'thread_id': 'child-1'})])
        events = self.child_frames(p)
        self.assertFalse(p.terminal)
        self.assertFalse(any(kind in {'completed', 'failed', 'text', 'provider-status', 'initialized'}
                             for kind, _ in events), events)
        self.assertIn(('progress', {'subtype': 'subagent', 'activity': 'turn-completed',
                                    'thread_id': 'child-1', 'status': 'completed'}), events)
        self.notify(p, 'item/completed', item={'id': 'answer', 'type': 'agentMessage', 'text': 'Parent answer'})
        done = self.complete(p)
        self.assertEqual(done[-1][0], 'completed')
        self.assertEqual(done[-1][1]['summary'], 'Parent answer')

    def test_subagent_threads_are_learned_from_parent_activity_items(self):
        p = self.protocol(native_settings=True); self.ready(p)
        events = self.notify(p, 'item/started', item={'id': 'sa-1', 'type': 'subAgentActivity', 'kind': 'started',
                                                      'agentThreadId': 'child-1', 'agentPath': '/root/scout'})
        self.assertEqual(events, [('progress', {'subtype': 'subagent', 'activity': 'started', 'thread_id': 'child-1'})])
        self.child_frames(p)
        # A subagent's own subagent (depth 2) is learned from its spawn as well.
        self.assertEqual(self.spawn(p, 'grandchild', parent='child-1')[0][1]['thread_id'], 'grandchild')
        self.child_frames(p, 'grandchild')
        self.assertEqual(self.complete(p)[-1][0], 'completed')

    def test_collab_tool_call_is_reported_activity_and_names_its_receivers(self):
        p = self.protocol(native_settings=True); self.ready(p)
        call = {'id': 'spawn-1', 'type': 'collabAgentToolCall', 'tool': 'spawnAgent', 'status': 'inProgress',
                'senderThreadId': 'thread-1', 'receiverThreadIds': [], 'agentsStates': {}, 'prompt': 'Look'}
        started = self.notify(p, 'item/started', item=call)
        self.assertEqual(started, [('tool', {'tool_id': 'spawn-1', 'name': 'collabAgentToolCall',
                                             'agent_tool': 'spawnAgent', 'status': 'inProgress'})])
        done = self.notify(p, 'item/completed', item=dict(call, status='completed', receiverThreadIds=['child-1'],
                                                          agentsStates={'child-1': {'status': 'running'}}))
        self.assertEqual(done[0], ('tool', {'tool_id': 'spawn-1', 'name': 'collabAgentToolCall',
                                            'agent_tool': 'spawnAgent', 'status': 'completed'}))
        self.child_frames(p)
        self.assertEqual(self.complete(p)[-1][0], 'completed')

    def test_legacy_tracked_launches_still_refuse_native_delegation(self):
        p = self.protocol(); self.ready(p)
        with self.assertRaisesRegex(StoreError, 'native Codex agent delegation is unsupported'):
            self.notify(p, 'item/started', item={'id': 'spawn-1', 'type': 'collabAgentToolCall', 'tool': 'spawnAgent',
                                                 'status': 'inProgress', 'senderThreadId': 'thread-1',
                                                 'receiverThreadIds': [], 'agentsStates': {}})
        p = self.protocol(); self.ready(p)
        self.spawn(p)
        with self.assertRaisesRegex(StoreError, 'another thread'):
            self.child_frames(p)

    def test_unrelated_threads_still_fail_closed(self):
        p = self.protocol(native_settings=True); self.ready(p)
        self.assertEqual(self.spawn(p, 'orphan', parent='stranger'), [])
        for child in ('stranger', 'orphan'):
            with self.subTest(child=child), self.assertRaisesRegex(StoreError, 'another thread'):
                p.feed({'method': 'thread/status/changed', 'params': {'threadId': child, 'status': {'type': 'idle'}}})
        with self.assertRaisesRegex(StoreError, 'another thread'):
            p.feed({'id': 3, 'method': 'item/commandExecution/requestApproval', 'params': {
                'threadId': 'stranger', 'turnId': 'x', 'itemId': 'c', 'startedAtMs': 0, 'command': 'ls', 'cwd': '/tmp'}})

    def test_subagent_count_is_bounded_and_named(self):
        from lib.control.codex_protocol import MAX_SUBAGENT_THREADS
        p = self.protocol(native_settings=True); self.ready(p)
        for index in range(MAX_SUBAGENT_THREADS):
            self.spawn(p, f'child-{index}')
        self.assertEqual(self.spawn(p, 'child-0'), [])  # repeated, not counted twice
        with self.assertRaisesRegex(StoreError, f'more than {MAX_SUBAGENT_THREADS} subagent threads'):
            self.spawn(p, 'one-too-many')

    def subagent_request(self, rpc_id, item='c2'):
        return {'id': rpc_id, 'method': 'item/commandExecution/requestApproval', 'params': {
            'threadId': 'child-1', 'turnId': 'child-turn', 'itemId': item, 'startedAtMs': 0,
            'command': 'make check', 'cwd': '/tmp'}}

    def child_turn(self, p, status='inProgress', *, thread='child-1', turn='child-turn'):
        return p.feed({'method': 'turn/started' if status == 'inProgress' else 'turn/completed',
                       'params': {'threadId': thread, 'turn': {'id': turn, 'status': status}}})

    def test_child_turn_end_withdraws_only_its_own_requests(self):
        cancelled, replies = [], []
        p = self.protocol(native_settings=True, open_request=mock.Mock(),
                          cancel_request=lambda key, **evidence: cancelled.append((key, evidence)),
                          poll_responses=lambda: list(replies), submitted=mock.Mock())
        self.ready(p)
        self.spawn(p)
        self.spawn(p, 'child-2')
        self.child_turn(p)
        self.child_turn(p, thread='child-2')
        for rpc_id, thread, turn in ((1, 'thread-1', 'turn-1'), (2, 'child-1', 'child-turn'),
                                     (3, 'child-2', 'child-turn'), (4, 'child-1', 'child-turn')):
            frame = self.subagent_request(rpc_id)
            frame['params'].update(threadId=thread, turnId=turn)
            p.feed(frame)
        replies.append({'request_id': 'local-2', 'frame': {'id': 2, 'result': {'decision': 'accept'}}})
        p.poll()
        self.child_turn(p, 'completed', turn='unrelated-turn')
        self.assertFalse(cancelled)
        self.child_turn(p, 'completed')
        self.assertEqual(cancelled, [('codex:2', {'response_not_submitted': True}),
                                     ('codex:4', {'response_not_submitted': True})])
        self.assertEqual(set(p.requests), {'codex:1', 'codex:3'})
        self.assertEqual(self.drain(p), [])
        self.assertFalse(p.terminal)

    def test_child_requests_require_a_matching_active_turn(self):
        opened = mock.Mock()
        p = self.protocol(native_settings=True, open_request=opened)
        self.ready(p)
        self.spawn(p)
        with self.assertRaisesRegex(StoreError, 'active Codex subagent turn'):
            p.feed(self.subagent_request(1))
        self.child_turn(p)
        self.child_turn(p, 'completed')
        self.child_turn(p)  # The duplicate start cannot reopen the completed turn.
        with self.assertRaisesRegex(StoreError, 'active Codex subagent turn'):
            p.feed(self.subagent_request(2))
        self.child_turn(p, turn='next-turn')
        request = self.subagent_request(3)
        with self.assertRaisesRegex(StoreError, 'active Codex subagent turn'):
            p.feed(request)
        opened.assert_not_called()
        request['params']['turnId'] = 'next-turn'
        p.feed(request)
        opened.assert_called_once()

    def test_child_turn_end_during_partial_reply_records_uncertainty(self):
        cancel = mock.Mock()
        p = self.protocol(native_settings=True, open_request=mock.Mock(), cancel_request=cancel,
                          poll_responses=lambda: [{'request_id': 'local-1', 'frame': {
                              'id': 1, 'result': {'decision': 'accept'}}}])
        self.ready(p)
        self.spawn(p)
        self.child_turn(p)
        p.feed(self.subagent_request(1))
        p.poll()
        p.advance(1)
        with self.assertRaisesRegex(StoreError, 'subagent turn ended during response transmission'):
            self.child_turn(p, 'interrupted')
        cancel.assert_called_once_with('codex:1', response_not_submitted=False)
        self.assertFalse(p.requests)

    def test_child_file_review_does_not_reuse_another_turns_item(self):
        opened = mock.Mock()
        p = self.protocol(native_settings=True, open_request=opened)
        self.ready(p)
        self.spawn(p)
        self.child_turn(p)
        self.notify(p, 'item/started', threadId='child-1', turnId='child-turn', item=self.file_item())
        self.child_turn(p, 'completed')
        self.child_turn(p, turn='next-turn')
        request = self.file_approval()
        request['params'].update(threadId='child-1', turnId='next-turn')
        with self.assertRaisesRegex(StoreError, 'lacks exact retained changes'):
            p.feed(request)
        opened.assert_not_called()

    def test_subagent_request_is_reviewed_and_answered_like_the_sessions_own(self):
        opened, replies, submitted = [], [], []
        p = self.protocol(native_settings=True, open_request=lambda key, payload: opened.append((key, payload)),
                          poll_responses=lambda: list(replies), submitted=submitted.append)
        self.ready(p); self.spawn(p)
        self.child_turn(p)
        p.feed(self.subagent_request(9))
        key, payload = opened[0]
        self.assertEqual(key, 'codex:9')
        self.assertEqual(payload['subagent_thread'], 'child-1')
        self.assertEqual(payload['params']['threadId'], 'child-1')
        replies.append({'request_id': 'local-9', 'frame': {'id': 9, 'result': {'decision': 'accept'}}})
        p.poll(); replies.clear()
        self.assertEqual(self.drain(p), [{'id': 9, 'result': {'decision': 'accept'}}])
        self.assertEqual(submitted, ['local-9'])
        self.assertEqual(p.feed({'method': 'serverRequest/resolved', 'params': {'threadId': 'child-1', 'requestId': 9}}), [])
        self.assertEqual(self.complete(p)[-1][0], 'completed')

    def test_parent_end_withdraws_subagent_requests_and_ignores_late_subagent_work(self):
        cancelled = []
        p = self.protocol(native_settings=True, open_request=lambda *args: None,
                          cancel_request=lambda key, **evidence: cancelled.append((key, evidence)))
        self.ready(p); self.spawn(p)
        self.child_turn(p)
        p.feed(self.subagent_request(10))
        self.assertEqual(self.complete(p)[-1][0], 'completed')
        self.assertEqual(cancelled, [('codex:10', {'response_not_submitted': True})])
        self.assertEqual(self.child_frames(p), [])
        self.assertEqual(p.feed(self.subagent_request(11, item='c3')), [])
        self.assertEqual(self.spawn(p, 'late-child', parent='child-1'), [])

    def file_item(self, path='/tmp/a.md', diff='One.'):
        return {'id': 'file-1', 'type': 'fileChange', 'status': 'inProgress',
                'changes': [{'path': path, 'kind': {'type': 'add'}, 'diff': diff}]}

    def file_approval(self, rpc_id=1):
        return {'id': rpc_id, 'method': 'item/fileChange/requestApproval', 'params': {
            'threadId': 'thread-1', 'turnId': 'turn-1', 'itemId': 'file-1', 'startedAtMs': 0, 'grantRoot': None}}

    def test_patch_update_cannot_restore_complete_scope_after_eviction(self):
        opened = mock.Mock()
        p = self.protocol(open_request=opened)
        self.ready(p)
        original = self.file_item('/tmp/first.md')
        self.notify(p, 'item/started', item=original)
        for index in range(128):
            self.notify(p, 'item/started', item=dict(self.file_item(), id=f'other-{index}'))
        self.assertNotIn('file-1', p.items)
        latest = self.file_item()['changes']
        self.notify(p, 'item/fileChange/patchUpdated', itemId='file-1', changes=latest)
        with self.assertRaisesRegex(StoreError, 'lacks exact retained changes'):
            p.feed(self.file_approval())
        opened.assert_not_called()

    def test_changed_full_file_item_withdraws_pending_approval(self):
        opened, cancel = mock.Mock(), mock.Mock()
        p = self.protocol(open_request=opened, cancel_request=cancel)
        self.ready(p)
        self.notify(p, 'item/started', item=self.file_item())
        p.feed(self.file_approval())
        with self.assertRaisesRegex(StoreError, 'changed file changes under review'):
            self.notify(p, 'item/completed', item=self.file_item(diff='New draft.'))
        cancel.assert_called_once_with('codex:1', response_not_submitted=True)
        self.assertFalse(p.requests)

    def test_patch_update_before_review_requires_a_fresh_full_item(self):
        a_more = {'path': '/tmp/a.md', 'kind': {'type': 'add'}, 'diff': 'One more.'}
        b = {'path': '/tmp/b.md', 'kind': {'type': 'add'}, 'diff': 'Two.'}
        for started in (True, False):
            with self.subTest(item_started=started):
                opened = []
                p = self.protocol(open_request=lambda *args: opened.append(args)); self.ready(p)
                if started:
                    self.notify(p, 'item/started', item=self.file_item())
                self.assertEqual(self.notify(p, 'item/fileChange/patchUpdated', itemId='file-1', changes=[a_more]),
                                 [('progress', {'subtype': 'item/fileChange/patchUpdated'})])
                self.notify(p, 'item/fileChange/patchUpdated', itemId='file-1', changes=[b])
                with self.assertRaisesRegex(StoreError, 'lacks exact retained changes'):
                    p.feed(self.file_approval())
                self.assertEqual(opened, [])
                self.notify(p, 'item/started', item=dict(self.file_item(), changes=[a_more, b]))
                p.feed(self.file_approval())
                self.assertEqual(opened[0][1]['item']['changes'], [a_more, b])
                self.assertIs(opened[0][1]['file_changes_complete'], True)
        p = self.protocol(open_request=lambda *args: None); self.ready(p)
        for bad in ([{'kind': {'type': 'add'}, 'diff': ''}], ['a.md'], {'path': '/tmp/a.md'}):
            with self.subTest(bad=bad), self.assertRaisesRegex(StoreError, 'invalid Codex patch update'):
                self.notify(p, 'item/fileChange/patchUpdated', itemId='file-1', changes=bad)

    def test_patch_changed_under_review_fails_closed(self):
        for changed in (self.file_item('/tmp/a.md', 'Other.')['changes'],
                        self.file_item('/elsewhere/b.md', 'Two.')['changes'],
                        self.file_item()['changes'] + self.file_item('/tmp/c.md')['changes'], []):
            with self.subTest(changed=changed):
                p = self.protocol(open_request=lambda *args: None, cancel_request=mock.Mock()); self.ready(p)
                self.notify(p, 'item/started', item=self.file_item())
                p.feed(self.file_approval())
                self.assertEqual(self.notify(p, 'item/fileChange/patchUpdated', itemId='file-1',
                                             changes=self.file_item()['changes']),
                                 [('progress', {'subtype': 'item/fileChange/patchUpdated'})])
                with self.assertRaisesRegex(StoreError, 'changed file changes under review'):
                    self.notify(p, 'item/fileChange/patchUpdated', itemId='file-1', changes=changed)
                p.cancel_request.assert_called_once_with('codex:1', response_not_submitted=True)
