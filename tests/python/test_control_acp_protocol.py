"""ACP v1 client codec contracts, driven frame by frame with a minimal profile."""
import json
import unittest

from lib.control.store import StoreError


class Profile:
    """The smallest agent profile: no attestation, no post-turn check."""
    name = harness = "fake"
    startup = None

    def __init__(self, failure=None, statuses=()):
        self.failure, self.statuses = failure, list(statuses)
        self.prompted = 0

    def check_agent(self, result):
        if (result.get("agentInfo") or {}).get("name") != "fake-agent":
            raise StoreError("wrong agent")

    def session_ready(self, result):
        return {"model": "local/model"}

    def startup_text(self, text):
        return text == self.startup

    def config_update(self, update):
        if update.get("refuse"):
            raise StoreError("refused config")

    def tool_output(self, update):
        return None

    def tool_detail(self, update, known):
        return {}

    def before_prompt(self, protocol):
        self.prompted += 1

    def verify_turn(self, protocol):
        return self.statuses, self.failure


def drain(protocol):
    """Write every queued frame, as the transport would, and return them parsed."""
    written = []
    while protocol.outbound:
        raw = b""
        while protocol.outbound and not raw.endswith(b"\n"):
            piece = protocol.chunk()
            protocol.advance(len(piece))
            raw += piece
        written.append(json.loads(raw))
    return written


def update(sid, which, **fields):
    return {"jsonrpc": "2.0", "method": "session/update",
            "params": {"sessionId": sid, "update": {"sessionUpdate": which, **fields}}}


AGENT = {"protocolVersion": 1, "agentInfo": {"name": "fake-agent", "version": "1.0"},
         "agentCapabilities": {"loadSession": True}}


class Harness:
    def __init__(self, native_id=None, profile=None):
        from lib.control.acp_protocol import AcpProtocol
        self.opened, self.cancelled, self.submitted, self.replies = [], [], [], []
        self.profile = profile or Profile()
        self.protocol = AcpProtocol(
            "/allow-all please do the work", profile=self.profile, cwd="/work", native_id=native_id,
            message_id="message-1", open_request=lambda key, payload: self.opened.append((key, payload)),
            cancel_request=lambda key, **evidence: self.cancelled.append((key, evidence)),
            poll_responses=lambda: [self.replies.pop(0)] if self.replies else [],
            submitted=self.submitted.append)

    def feed(self, frame):
        return self.protocol.feed(frame)

    def establish(self, sid="s-1"):
        init = drain(self.protocol)
        self.feed({"jsonrpc": "2.0", "id": init[0]["id"], "result": AGENT})
        session = drain(self.protocol)
        events = self.feed({"jsonrpc": "2.0", "id": session[0]["id"], "result": {"sessionId": sid}})
        prompt = drain(self.protocol)
        return init, session, events, prompt


class HandshakeTests(unittest.TestCase):
    def test_new_session_handshake_attests_and_prefixes_the_prompt(self):
        h = Harness()
        init, session, events, prompt = h.establish()
        self.assertEqual(init[0]["method"], "initialize")
        self.assertEqual(init[0]["params"]["protocolVersion"], 1)
        self.assertEqual(init[0]["params"]["clientCapabilities"],
                         {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False})
        self.assertEqual(session[0]["method"], "session/new")
        self.assertEqual(session[0]["params"], {"cwd": "/work", "mcpServers": []})
        self.assertIn(("initialized", {"native_id": "s-1", "model": "local/model"}), events)
        text = prompt[0]["params"]["prompt"][0]["text"]
        self.assertEqual(prompt[0]["method"], "session/prompt")
        # K10: a fixed first line; the assignment never starts the prompt.
        self.assertFalse(text.startswith("/"))
        self.assertTrue(text.endswith("/allow-all please do the work"))
        self.assertFalse(h.protocol.input_not_submitted)
        self.assertEqual(h.profile.prompted, 1)

    def test_input_is_not_submitted_until_a_prompt_byte_is_written(self):
        h = Harness()
        drain(h.protocol)
        h.feed({"jsonrpc": "2.0", "id": 1, "result": AGENT})
        drain(h.protocol)
        h.feed({"jsonrpc": "2.0", "id": 2, "result": {"sessionId": "s-1"}})
        self.assertTrue(h.protocol.input_not_submitted)
        drain(h.protocol)
        self.assertFalse(h.protocol.input_not_submitted)

    def test_unsupported_protocol_version_or_agent_is_refused(self):
        for result in ({**AGENT, "protocolVersion": 2}, {**AGENT, "agentInfo": {"name": "other"}}):
            h = Harness()
            drain(h.protocol)
            with self.assertRaises(StoreError):
                h.feed({"jsonrpc": "2.0", "id": 1, "result": result})

    def test_session_error_fails_before_input(self):
        h = Harness()
        drain(h.protocol)
        h.feed({"jsonrpc": "2.0", "id": 1, "result": AGENT})
        drain(h.protocol)
        with self.assertRaisesRegex(StoreError, "-32000"):
            h.feed({"jsonrpc": "2.0", "id": 2, "error": {"code": -32000, "message": "auth_required"}})
        self.assertTrue(h.protocol.input_not_submitted)

    def test_load_replays_are_suppressed_and_bounded(self):
        h = Harness(native_id="s-1")
        drain(h.protocol)
        h.feed({"jsonrpc": "2.0", "id": 1, "result": AGENT})
        load = drain(h.protocol)
        self.assertEqual(load[0]["method"], "session/load")
        self.assertEqual(load[0]["params"], {"sessionId": "s-1", "cwd": "/work", "mcpServers": []})
        for kind in ("user_message_chunk", "tool_call", "agent_message_chunk"):
            self.assertEqual(h.feed(update("s-1", kind, toolCallId="t", content={"type": "text", "text": "old"})), [])
        events = h.feed({"jsonrpc": "2.0", "id": 2, "result": {}})
        self.assertIn(("initialized", {"native_id": "s-1", "model": "local/model"}), events)
        big = Harness(native_id="s-1")
        drain(big.protocol)
        big.feed({"jsonrpc": "2.0", "id": 1, "result": AGENT})
        drain(big.protocol)
        with self.assertRaisesRegex(StoreError, "replay"):
            for _ in range(100):
                big.feed(update("s-1", "agent_message_chunk", content={"type": "text", "text": "x" * 65536}))

    def test_load_requires_the_agent_capability(self):
        h = Harness(native_id="s-1")
        drain(h.protocol)
        with self.assertRaisesRegex(StoreError, "load"):
            h.feed({"jsonrpc": "2.0", "id": 1, "result": {**AGENT, "agentCapabilities": {}}})


class OrderingTests(unittest.TestCase):
    def test_metadata_before_the_session_response_is_held_and_checked(self):
        h = Harness()
        drain(h.protocol)
        h.feed({"jsonrpc": "2.0", "id": 1, "result": AGENT})
        drain(h.protocol)
        self.assertEqual(h.feed(update("s-1", "available_commands_update", availableCommands=[])), [])
        with self.assertRaisesRegex(StoreError, "another session"):
            h.feed({"jsonrpc": "2.0", "id": 2, "result": {"sessionId": "s-2"}})

    def test_work_before_the_session_response_fails_closed(self):
        h = Harness()
        drain(h.protocol)
        h.feed({"jsonrpc": "2.0", "id": 1, "result": AGENT})
        drain(h.protocol)
        with self.assertRaisesRegex(StoreError, "before"):
            h.feed(update("s-1", "tool_call", toolCallId="t"))

    def test_text_before_the_prompt_fails_closed_unless_it_is_the_startup_text(self):
        h = Harness()
        drain(h.protocol)
        h.feed({"jsonrpc": "2.0", "id": 1, "result": AGENT})
        drain(h.protocol)
        h.feed({"jsonrpc": "2.0", "id": 2, "result": {"sessionId": "s-1"}})
        chunk = update("s-1", "agent_message_chunk", content={"type": "text", "text": "pi 1.7.0 startup"})
        with self.assertRaisesRegex(StoreError, "before the prompt"):
            h.feed(chunk)
        lenient = Profile()
        lenient.startup = "pi 1.7.0 startup"
        h = Harness(profile=lenient)
        drain(h.protocol)
        h.feed({"jsonrpc": "2.0", "id": 1, "result": AGENT})
        drain(h.protocol)
        h.feed({"jsonrpc": "2.0", "id": 2, "result": {"sessionId": "s-1"}})
        self.assertEqual(h.feed(chunk), [])
        self.assertEqual(h.feed(update("s-1", "usage_update", used=1, size=2)), [])

    def test_startup_text_after_the_prompt_is_written_is_still_not_an_answer(self):
        # The transport writes the prompt as soon as the session answers;
        # pi-acp's startup chunk follows its response by 0.3 ms (STAGE0 0h).
        lenient = Profile()
        lenient.startup = "pi 1.7.0 startup"
        h = Harness(profile=lenient)
        h.establish()
        self.assertTrue(h.protocol.input_written)
        self.assertEqual(h.feed(update("s-1", "agent_message_chunk",
                                       content={"type": "text", "text": "pi 1.7.0 startup"})), [])
        events = h.feed(update("s-1", "agent_message_chunk", content={"type": "text", "text": "Answer"}))
        self.assertEqual(events[-1], ("text", {"text": "Answer"}))
        terminal = h.feed({"jsonrpc": "2.0", "id": 3, "result": {"stopReason": "end_turn"}})
        self.assertEqual(terminal[-1][1]["summary"], "Answer")

    def test_frames_for_another_session_fail_closed(self):
        h = Harness()
        h.establish()
        with self.assertRaisesRegex(StoreError, "another session"):
            h.feed(update("s-2", "agent_message_chunk", content={"type": "text", "text": "x"}))

    def test_turn_text_is_acknowledged_once_and_completes_with_a_summary(self):
        h = Harness()
        h.establish()
        events = h.feed(update("s-1", "agent_thought_chunk", content={"type": "text", "text": "hmm"}))
        self.assertEqual(events, [("progress", {"subtype": "native-input-acknowledged", "message_id": "message-1"})])
        events = h.feed(update("s-1", "agent_message_chunk", content={"type": "text", "text": "Done."}))
        self.assertEqual(events, [("text", {"text": "Done."})])
        terminal = h.feed({"jsonrpc": "2.0", "id": 3, "result": {"stopReason": "end_turn"}})
        self.assertEqual(terminal[-1][0], "completed")
        self.assertEqual(terminal[-1][1]["summary"], "Done.")
        self.assertEqual(terminal[-1][1]["native_id"], "s-1")
        self.assertTrue(h.protocol.terminal)

    def test_metadata_after_the_prompt_is_not_an_acknowledgement(self):
        h = Harness()
        h.establish()
        self.assertEqual(h.feed(update("s-1", "available_commands_update", availableCommands=[])), [])
        terminal = h.feed({"jsonrpc": "2.0", "id": 3, "result": {"stopReason": "end_turn"}})
        self.assertEqual([k for k, _ in terminal], ["progress", "completed"])

    def test_verification_failure_turns_end_turn_into_a_failure(self):
        status = {"contract": "asha.provider-status.v1", "provider": "fake"}
        h = Harness(profile=Profile(failure="provider error", statuses=[status]))
        h.establish()
        events = h.feed({"jsonrpc": "2.0", "id": 3, "result": {"stopReason": "end_turn"}})
        self.assertEqual([k for k, _ in events[-2:]], ["provider-status", "failed"])
        self.assertEqual(events[-1][1]["reason"], "provider error")

    def test_stop_reasons_other_than_end_turn_fail(self):
        for stop in ("cancelled", "refusal", "max_turn_requests", "surprise"):
            h = Harness()
            h.establish()
            events = h.feed({"jsonrpc": "2.0", "id": 3, "result": {"stopReason": stop}})
            self.assertEqual(events[-1][0], "failed", stop)

    def test_prompt_error_is_a_terminal_failure(self):
        h = Harness()
        h.establish()
        events = h.feed({"jsonrpc": "2.0", "id": 3, "error": {"code": -32603, "message": "Internal error"}})
        self.assertEqual(events[-1][0], "failed")
        self.assertIn("-32603", events[-1][1]["reason"])

    def test_config_update_is_reattested(self):
        h = Harness()
        h.establish()
        with self.assertRaisesRegex(StoreError, "refused config"):
            h.feed(update("s-1", "config_option_update", refuse=True))

    def test_late_updates_after_the_terminal_result_are_ignored(self):
        h = Harness()
        h.establish()
        h.feed({"jsonrpc": "2.0", "id": 3, "result": {"stopReason": "end_turn"}})
        self.assertEqual(h.feed(update("s-1", "usage_update", used=1, size=2)), [])


PERMISSION = {"toolCall": {"toolCallId": "pi-ui-1", "title": "Confirm", "kind": "other", "status": "pending",
                           "rawInput": {"method": "confirm", "title": "Confirm", "message": "Proceed?"}},
              "options": [{"optionId": "yes", "name": "Yes", "kind": "allow_once"},
                          {"optionId": "no", "name": "No", "kind": "reject_once"}]}


# pi-acp 0.0.35's extension select (index.js handleExtensionSelect, extensionUiToolCall), as recorded in Stage 0.
SELECT = {"toolCall": {"toolCallId": "pi-ui-2", "title": "Pick a tone", "kind": "other", "status": "pending",
                       "rawInput": {"method": "select", "title": "Pick a tone", "options": ["allow-like", "block-like"]}},
          "options": [{"optionId": "choice-0", "name": "allow-like", "kind": "allow_once"},
                      {"optionId": "choice-1", "name": "block-like", "kind": "allow_once"}]}


def select_with(labels):
    """SELECT offering ``labels`` in order."""
    return {**SELECT, "toolCall": {**SELECT["toolCall"], "rawInput": {**SELECT["toolCall"]["rawInput"], "options": labels}},
            "options": [{"optionId": f"choice-{index}", "name": label, "kind": "allow_once"}
                        for index, label in enumerate(labels)]}


class PiNamed(Profile):
    """Select dialogs are pi-acp's convention, recognised for the pi profile."""
    name = harness = "pi"


def permission(rid, sid="s-1", params=PERMISSION):
    return {"jsonrpc": "2.0", "id": rid, "method": "session/request_permission",
            "params": {"sessionId": sid, **params}}


def chosen(rid, option):
    return {"jsonrpc": "2.0", "id": rid, "result": {"outcome": {"outcome": "selected", "optionId": option}}}


class RequestTests(unittest.TestCase):
    def test_request_id_zero_is_a_real_id(self):
        h = Harness()
        h.establish()
        h.feed(permission(0))
        self.assertEqual(h.opened[0][0], "acp:0")
        self.assertEqual(h.opened[0][1]["rpc_id"], 0)
        h.replies.append({"request_id": "durable-1", "frame": {
            "jsonrpc": "2.0", "id": 0, "result": {"outcome": {"outcome": "selected", "optionId": "yes"}}}})
        h.protocol.poll()
        reply = drain(h.protocol)
        self.assertEqual(reply[0]["id"], 0)
        self.assertEqual(h.submitted, ["durable-1"])
        self.assertEqual(h.protocol.requests, {})

    def test_a_reply_must_choose_the_exact_option_for_allow_or_deny(self):
        h = Harness()
        h.establish()
        h.feed(permission(4))
        h.replies.append({"request_id": "d", "frame": {
            "jsonrpc": "2.0", "id": 4, "result": {"outcome": {"outcome": "selected", "optionId": "always"}}}})
        with self.assertRaises(StoreError):
            h.protocol.poll()

    def test_allow_never_selects_allow_always(self):
        from lib.control.acp_protocol import options_by_kind
        copilot_like = {"options": [{"optionId": "allow_always", "kind": "allow_always"},
                                    {"optionId": "allow_once", "kind": "allow_once"},
                                    {"optionId": "reject_once", "kind": "reject_once"}]}
        self.assertEqual(options_by_kind(copilot_like), ("allow_once", "reject_once"))
        only_always = {"options": [{"optionId": "a", "kind": "allow_always"}, {"optionId": "r", "kind": "reject_once"}]}
        self.assertIsNone(options_by_kind(only_always))

    def test_reissued_request_is_idempotent_but_a_changed_one_fails(self):
        h = Harness()
        h.establish()
        h.feed(permission(4))
        self.assertEqual(h.feed(permission(4)), [])
        changed = {**PERMISSION, "toolCall": {**PERMISSION["toolCall"], "title": "Other"}}
        with self.assertRaisesRegex(StoreError, "reused or changed"):
            h.feed(permission(4, params=changed))

    def test_prompt_response_withdraws_pending_requests_before_the_terminal_event(self):
        h = Harness()
        h.establish()
        h.feed(permission(0))
        events = h.feed({"jsonrpc": "2.0", "id": 3, "result": {"stopReason": "end_turn"}})
        self.assertEqual(h.cancelled, [("acp:0", {"response_not_submitted": True})])
        self.assertEqual(events[-1][0], "completed")
        # A chair answer that arrives later is never written.
        h.replies.append({"request_id": "late", "frame": {"jsonrpc": "2.0", "id": 0, "result": {}}})
        h.protocol.poll()
        self.assertEqual(drain(h.protocol), [])

    def test_a_select_dialog_opens_a_durable_question_and_sends_nothing(self):
        # Keeper, 2026-12-01: a Pi select reaches the chair as a question, not cancelled.
        h = Harness(profile=PiNamed())
        h.establish()
        events = h.feed(permission(1, params=SELECT))
        self.assertEqual(h.opened, [("acp:1", {"protocol": "acp-v1", "profile": "pi", "rpc_id": 1,
                                               "params": {"sessionId": "s-1", **SELECT}})])
        self.assertNotIn("unanswerable", json.dumps(events))
        self.assertEqual(drain(h.protocol), [])
        self.assertIn("acp:1", h.protocol.requests)

    def test_a_select_reply_must_choose_one_offered_choice(self):
        for option in ("yes", "no", "choice-2", "allow-like"):
            with self.subTest(option=option):
                h = Harness(profile=PiNamed())
                h.establish()
                h.feed(permission(1, params=SELECT))
                h.replies.append({"request_id": "d", "frame": chosen(1, option)})
                with self.assertRaisesRegex(StoreError, "exact"):
                    h.protocol.poll()
                self.assertEqual(drain(h.protocol), [])
        h = Harness(profile=PiNamed())
        h.establish()
        h.feed(permission(1, params=SELECT))
        h.replies.append({"request_id": "d", "frame": chosen(1, "choice-1")})
        h.protocol.poll()
        self.assertEqual(drain(h.protocol), [chosen(1, "choice-1")])
        self.assertEqual(h.submitted, ["d"])
        self.assertEqual(h.protocol.requests, {})

    def test_a_dialog_that_is_neither_a_permission_nor_a_select_is_answered_cancelled_and_says_why(self):
        options = SELECT["options"]
        neither = {
            "another agent's select": (Profile(), SELECT),
            "no select method": (PiNamed(), {**SELECT, "toolCall": {**SELECT["toolCall"], "rawInput": {"method": "ui"}}}),
            "choices out of order": (PiNamed(), {**SELECT, "options": options[::-1]}),
            "choices marked reject": (PiNamed(), {**SELECT, "options": [{**option, "kind": "reject_once"}
                                                                      for option in options]}),
            "an empty label": (PiNamed(), {**SELECT, "options": [options[0], {**options[1], "name": ""}]}),
        }
        for name, (profile, params) in neither.items():
            with self.subTest(name):
                h = Harness(profile=profile)
                h.establish()
                events = h.feed(permission(1, params=params))
                self.assertEqual(h.opened, [])
                unanswerable = [p for k, p in events if k == "progress" and p["subtype"] == "acp-permission-unanswerable"]
                self.assertEqual(unanswerable[0]["title"], "Pick a tone")
                self.assertIn("neither a permission", unanswerable[0]["reason"])
                self.assertIn("answered cancelled", unanswerable[0]["reason"])
                self.assertEqual(drain(h.protocol), [{"jsonrpc": "2.0", "id": 1,
                                                      "result": {"outcome": {"outcome": "cancelled"}}}])

    def test_a_select_the_dashboard_cannot_answer_exactly_is_answered_cancelled_and_says_why(self):
        # Review finding 5: the answer prompt shows labels through its display normalisation,
        # takes one line and at most 4,000 characters; such a select is not offered.
        cases = {
            "a tab, shown as the space of another label": (["Keep\tlocal", "Keep local"], "control character"),
            "a newline": (["Keep\nlocal", "Drop"], "control character"),
            "an escape": (["\x1b[31mred", "Drop"], "control character"),
            "longer than the answer prompt": (["x" * 4001, "Drop"], "4000-character"),
            "the same label twice": (["Keep", "Keep"], "not distinct"),
            "distinct only before display": (["Keep\u00a0local", "Keep?local"], "not distinct"),
        }
        for name, (labels, why) in cases.items():
            with self.subTest(name):
                h = Harness(profile=PiNamed())
                h.establish()
                events = h.feed(permission(1, params=select_with(labels)))
                self.assertEqual(h.opened, [])
                unanswerable = [p for k, p in events if k == "progress" and p["subtype"] == "acp-permission-unanswerable"]
                self.assertIn(why, unanswerable[0]["reason"])
                self.assertIn("answered cancelled", unanswerable[0]["reason"])
                self.assertEqual(drain(h.protocol), [{"jsonrpc": "2.0", "id": 1,
                                                      "result": {"outcome": {"outcome": "cancelled"}}}])
        h = Harness(profile=PiNamed())
        h.establish()
        h.feed(permission(1, params=select_with(["x" * 4000, "Keep local", "Keep?local"])))
        self.assertEqual(len(h.opened), 1)

    def test_a_retained_request_whose_kind_no_longer_matches_is_never_answered(self):
        from lib.control.acp_native import frame
        payload = {"protocol": "acp-v1", "profile": "pi", "rpc_id": 1, "params": {"sessionId": "s-1", **SELECT}}
        with self.assertRaisesRegex(StoreError, "changed kind"):
            frame({"kind": "native-permission", "answer": "allow", "payload": {"request": payload}})
        answer = json.dumps({"answers": {"pi-ui-2": {"answers": ["block-like"]}}})
        self.assertEqual(frame({"kind": "native-clarification", "answer": answer, "payload": {"request": payload}}),
                         chosen(1, "choice-1"))

    def test_prompt_response_withdraws_a_pending_select_and_never_writes_a_late_answer(self):
        h = Harness(profile=PiNamed())
        h.establish()
        h.feed(permission(1, params=SELECT))
        h.feed({"jsonrpc": "2.0", "id": 3, "result": {"stopReason": "end_turn"}})
        self.assertEqual(h.cancelled, [("acp:1", {"response_not_submitted": True})])
        h.replies.append({"request_id": "late", "frame": chosen(1, "choice-0")})
        h.protocol.poll()
        self.assertEqual(drain(h.protocol), [])

    def test_unknown_agent_request_is_refused_then_fails_the_turn(self):
        h = Harness()
        h.establish()
        events = h.feed({"jsonrpc": "2.0", "id": 0, "method": "fs/read_text_file", "params": {"sessionId": "s-1"}})
        self.assertEqual(events[-1][0], "failed")
        self.assertIn("fs/read_text_file", events[-1][1]["reason"])
        self.assertEqual(drain(h.protocol), [{"jsonrpc": "2.0", "id": 0,
                                              "error": {"code": -32601, "message": "Method not found"}}])
        self.assertTrue(h.protocol.terminal)

    def test_permission_for_another_session_fails_closed(self):
        h = Harness()
        h.establish()
        with self.assertRaises(StoreError):
            h.feed(permission(0, sid="s-2"))


class CancelTests(unittest.TestCase):
    def test_cancel_sends_session_cancel_then_answers_pending_requests_cancelled(self):
        h = Harness()
        h.establish()
        h.feed(permission(0))
        self.assertTrue(h.protocol.begin_cancel())
        frames = drain(h.protocol)
        self.assertEqual(frames[0], {"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": "s-1"}})
        self.assertEqual(frames[1], {"jsonrpc": "2.0", "id": 0, "result": {"outcome": {"outcome": "cancelled"}}})
        self.assertEqual(h.cancelled, [("acp:0", {"response_not_submitted": True})])
        self.assertFalse(h.protocol.cancel_settled)
        # The cancelled prompt response settles the cancel and emits no outcome:
        # the transport reports the stop itself.
        self.assertEqual(h.feed({"jsonrpc": "2.0", "id": 3, "result": {"stopReason": "cancelled"}}), [])
        self.assertTrue(h.protocol.cancel_settled)
        self.assertTrue(h.protocol.terminal)

    def test_a_reply_already_queued_is_kept_rather_than_corrupted(self):
        h = Harness()
        h.establish()
        h.feed(permission(0))
        h.replies.append({"request_id": "d", "frame": {
            "jsonrpc": "2.0", "id": 0, "result": {"outcome": {"outcome": "selected", "optionId": "no"}}}})
        h.protocol.poll()
        piece = h.protocol.chunk()
        h.protocol.advance(5)  # partially written
        h.protocol.begin_cancel()
        rest = b"".join(iter(lambda: _take(h.protocol), b""))
        frames = [json.loads(line) for line in (piece[:5] + rest).splitlines()]
        self.assertEqual(frames[0]["result"]["outcome"]["optionId"], "no")
        self.assertEqual(frames[1]["method"], "session/cancel")
        self.assertEqual(h.cancelled, [])

    def test_a_queued_reply_with_no_byte_written_is_withdrawn_on_cancel(self):
        # Review R2: no approval reaches the wire after stop intent unless its bytes had started.
        h = Harness()
        h.establish()
        h.feed(permission(0))
        h.replies.append({"request_id": "d", "frame": {
            "jsonrpc": "2.0", "id": 0, "result": {"outcome": {"outcome": "selected", "optionId": "yes"}}}})
        h.protocol.poll()
        self.assertTrue(h.protocol.begin_cancel())
        frames = drain(h.protocol)
        self.assertEqual(frames, [{"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": "s-1"}},
                                  {"jsonrpc": "2.0", "id": 0, "result": {"outcome": {"outcome": "cancelled"}}}])
        self.assertEqual(h.cancelled, [("acp:0", {"response_not_submitted": True})])
        self.assertEqual(h.submitted, [])

    def test_cancel_answers_a_pending_select_cancelled(self):
        h = Harness(profile=PiNamed())
        h.establish()
        h.feed(permission(1, params=SELECT))
        self.assertTrue(h.protocol.begin_cancel())
        self.assertEqual(drain(h.protocol), [{"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": "s-1"}},
                                             {"jsonrpc": "2.0", "id": 1, "result": {"outcome": {"outcome": "cancelled"}}}])
        self.assertEqual(h.cancelled, [("acp:1", {"response_not_submitted": True})])

    def test_a_queued_select_answer_with_no_byte_written_is_withdrawn_on_cancel(self):
        # Review R2 for questions: nothing unwritten reaches the wire after stop intent.
        h = Harness(profile=PiNamed())
        h.establish()
        h.feed(permission(1, params=SELECT))
        h.replies.append({"request_id": "d", "frame": chosen(1, "choice-1")})
        h.protocol.poll()
        self.assertTrue(h.protocol.begin_cancel())
        self.assertEqual(drain(h.protocol), [{"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": "s-1"}},
                                             {"jsonrpc": "2.0", "id": 1, "result": {"outcome": {"outcome": "cancelled"}}}])
        self.assertEqual(h.submitted, [])

    def test_cancel_before_the_session_is_established_sends_nothing(self):
        h = Harness()
        drain(h.protocol)
        self.assertFalse(h.protocol.begin_cancel())
        self.assertTrue(h.protocol.cancel_settled)
        self.assertEqual(drain(h.protocol), [])

    def test_cancel_after_session_but_before_the_prompt_is_written_drops_the_prompt(self):
        h = Harness()
        drain(h.protocol)
        h.feed({"jsonrpc": "2.0", "id": 1, "result": AGENT})
        drain(h.protocol)
        h.feed({"jsonrpc": "2.0", "id": 2, "result": {"sessionId": "s-1"}})
        self.assertFalse(h.protocol.begin_cancel())
        self.assertEqual(drain(h.protocol), [])
        self.assertTrue(h.protocol.input_not_submitted)


def _take(protocol):
    if not protocol.outbound:
        return b""
    piece = protocol.chunk()
    protocol.advance(len(piece))
    return piece


class ToolTests(unittest.TestCase):
    def test_tool_updates_keep_identity_kind_and_status(self):
        h = Harness()
        h.establish()
        h.feed(update("s-1", "tool_call", toolCallId="c1", title="bash ls", kind="execute", status="pending"))
        events = h.feed(update("s-1", "tool_call_update", toolCallId="c1", status="completed"))
        self.assertEqual(events, [("tool", {"tool_id": "c1", "name": "execute", "title": "bash ls", "status": "completed"})])

    def failed_tool(self, h, text, tool_id="c2", status="failed"):
        h.feed(update("s-1", "tool_call", toolCallId=tool_id, title="write", kind="edit", status="pending"))
        return h.feed(update("s-1", "tool_call_update", toolCallId=tool_id, status=status,
                             content=[{"type": "content", "content": {"type": "text", "text": text}}]))

    def end(self, h, stop="end_turn"):
        return h.feed({"jsonrpc": "2.0", "id": 3, "result": {"stopReason": stop}})

    def test_asha_guard_deny_fails_the_turn_keeping_its_work_and_text(self):
        # Keeper, 2026-12-01: a guard deny fails a structured Pi turn, as a denied
        # native permission fails a structured Claude turn.
        h = Harness()
        h.establish()
        text = "BLOCKED by Asha policy [memory-protection]: Blocked direct edit to published Memory."
        events = self.failed_tool(h, text)
        self.assertEqual(events[0][1]["guard_denied"], "memory-protection")
        h.feed(update("s-1", "agent_message_chunk", content={"type": "text", "text": "The write was blocked."}))
        terminal = self.end(h)
        self.assertEqual(terminal[-1][0], "failed")
        self.assertEqual(terminal[-1][1]["reason"], text)
        self.assertEqual(terminal[-1][1]["summary"], "The write was blocked.")
        self.assertEqual(terminal[-1][1]["guard_denials"], ["memory-protection"])
        self.assertEqual(terminal[-1][1]["native_id"], "s-1")

    def test_warning_lines_before_the_deny_still_deny_naming_the_denying_rule(self):
        # policy-guard prints each warn rule and goes on; a later rule may deny.
        h = Harness()
        h.establish()
        self.failed_tool(h, "WARNING by Asha policy [vault-structure]: Check the layout.\n"
                            "BLOCKED by Asha policy [no-broad-home-scans]: Scope the search.")
        terminal = self.end(h)
        self.assertEqual(terminal[-1][0], "failed")
        self.assertEqual(terminal[-1][1]["reason"], "BLOCKED by Asha policy [no-broad-home-scans]: Scope the search.")
        self.assertEqual(terminal[-1][1]["guard_denials"], ["no-broad-home-scans"])

    def test_the_first_denial_names_the_reason_and_every_denial_is_listed(self):
        h = Harness()
        h.establish()
        self.failed_tool(h, "BLOCKED by Asha policy [memory-protection]: no.", tool_id="c2")
        self.failed_tool(h, "BLOCKED by Asha policy [no-broad-home-scans]: no.", tool_id="c3")
        terminal = self.end(h)
        self.assertEqual(terminal[-1][1]["reason"], "BLOCKED by Asha policy [memory-protection]: no.")
        self.assertEqual(terminal[-1][1]["guard_denials"], ["memory-protection", "no-broad-home-scans"])

    def test_the_secrets_guard_and_the_extension_fallback_deny_without_a_rule(self):
        # block-secrets.sh names no rule; the Pi extension's own text when the guard printed nothing.
        for text, reason in (("BLOCKED: Secrets file access denied: /home/u/.asha/secrets.env\n"
                              "Pattern matched: secrets\\.env$\n\nTo override for this session:\n",
                              "BLOCKED: Secrets file access denied: /home/u/.asha/secrets.env"),
                             ("Blocked by Asha policy", "Blocked by Asha policy")):
            with self.subTest(reason=reason):
                h = Harness()
                h.establish()
                events = self.failed_tool(h, text)
                self.assertNotIn("guard_denied", events[0][1])
                terminal = self.end(h)
                self.assertEqual(terminal[-1][0], "failed")
                self.assertEqual(terminal[-1][1]["reason"], reason)
                self.assertNotIn("guard_denials", terminal[-1][1])

    def test_a_deny_line_counts_wherever_it_falls_in_a_failed_tool(self):
        # Review finding 3: text the guard handlers produce, which the first matcher missed.
        # A missed denial is worse than a false one, so a deny line counts wherever it falls.
        rule_200 = "r" * 200
        for text, line, rule in (
                ("WARNING by Asha policy [w]: first\nsecond\nBLOCKED by Asha policy [rule]: no",
                 "BLOCKED by Asha policy [rule]: no", "rule"),
                ("BLOCKED by Asha policy [custom/rule]: no", "BLOCKED by Asha policy [custom/rule]: no", "custom/rule"),
                ("BLOCKED by Asha policy [a rule]: first\nsecond", "BLOCKED by Asha policy [a rule]: first", "a rule"),
                ("BLOCKED by Asha policy []: blocked by policy", "BLOCKED by Asha policy []: blocked by policy", None),
                ("BLOCKED by Asha policy [" + rule_200 + "x]: long", "BLOCKED by Asha policy [" + rule_200 + "x]: long",
                 rule_200),
                ("WARNING by Asha policy [w]: first\nsecond\nBLOCKED: Secrets file access denied: /p/.env\n"
                 "Pattern matched: \\.env$", "BLOCKED: Secrets file access denied: /p/.env", None),
                ("grep -rh found:\nBLOCKED by Asha policy [memory-protection]: quoted",
                 "BLOCKED by Asha policy [memory-protection]: quoted", "memory-protection"),
                ("out\r\nBLOCKED by Asha policy [r]: crlf\r\nmore", "BLOCKED by Asha policy [r]: crlf", "r"),
                ("progress 10%\rBLOCKED by Asha policy [r]: cr", "BLOCKED by Asha policy [r]: cr", "r"),
                ("BLOCKED by Asha policy [r]: " + "z" * 5000, ("BLOCKED by Asha policy [r]: " + "z" * 5000)[:1000], "r")):
            with self.subTest(text=text[:60]):
                h = Harness()
                h.establish()
                events = self.failed_tool(h, text)
                self.assertEqual(events[0][1].get("guard_denied"), rule)
                terminal = self.end(h)
                self.assertEqual(terminal[-1][0], "failed")
                self.assertEqual(terminal[-1][1]["reason"], line)
                self.assertEqual(terminal[-1][1].get("guard_denials"), [rule] if rule else None)

    def test_a_deny_after_long_text_in_a_failed_tool_is_found(self):
        # Review finding 2: a tool's content was cut at 4,096 characters before it was checked.
        warning = "WARNING by Asha policy [w]: " + "r" * 971 + "\n"
        self.assertEqual(len(warning), 1000)
        for text in (warning * 5 + "BLOCKED by Asha policy [rule]: no",
                     "x" * 20000 + "\nBLOCKED by Asha policy [rule]: no"):
            with self.subTest(length=len(text)):
                h = Harness()
                h.establish()
                self.assertEqual(self.failed_tool(h, text)[0][1].get("guard_denied"), "rule")
                terminal = self.end(h)
                self.assertEqual(terminal[-1][0], "failed")
                self.assertEqual(terminal[-1][1]["reason"], "BLOCKED by Asha policy [rule]: no")

    def test_a_guard_warning_alone_does_not_fail_the_turn(self):
        for status in ("failed", "completed"):
            with self.subTest(status=status):
                h = Harness()
                h.establish()
                events = self.failed_tool(h, "WARNING by Asha policy [vault-structure]: Check the layout.",
                                          status=status)
                self.assertNotIn("guard_denied", events[0][1])
                terminal = self.end(h)
                self.assertEqual(terminal[-1][0], "completed")
                self.assertNotIn("guard_denials", terminal[-1][1])

    def test_a_tool_that_failed_for_another_reason_is_not_a_denial(self):
        for status, text in (("failed", "Could not find the exact text in notes.md."),
                             # A marker inside a line is not a deny line; a completed tool is not denied.
                             ("failed", "notes.md:3:BLOCKED by Asha policy [memory-protection]: quoted"),
                             ("failed", "Blocked by Asha policy, said the log"),
                             ("completed", "BLOCKED by Asha policy [memory-protection]: quoted")):
            with self.subTest(status=status, text=text):
                h = Harness()
                h.establish()
                events = self.failed_tool(h, text, status=status)
                self.assertNotIn("guard_denied", events[0][1])
                terminal = self.end(h)
                self.assertEqual(terminal[-1][0], "completed")
                self.assertNotIn("guard_denials", terminal[-1][1])

    def test_a_failed_verification_another_stop_or_a_rejected_prompt_outranks_a_denial(self):
        deny = "BLOCKED by Asha policy [memory-protection]: no."
        status = {"contract": "asha.provider-status.v1", "provider": "fake"}
        h = Harness(profile=Profile(failure="Pi recorded a provider error (HTTP 429)", statuses=[status]))
        h.establish()
        self.failed_tool(h, deny)
        terminal = self.end(h)
        self.assertEqual([k for k, _ in terminal[-2:]], ["provider-status", "failed"])
        self.assertEqual(terminal[-1][1]["reason"], "Pi recorded a provider error (HTTP 429)")
        for stop in ("cancelled", "refusal"):
            with self.subTest(stop=stop):
                h = Harness()
                h.establish()
                self.failed_tool(h, deny)
                self.assertEqual(self.end(h, stop)[-1][1]["reason"], stop)
        h = Harness()
        h.establish()
        self.failed_tool(h, deny)
        events = h.feed({"jsonrpc": "2.0", "id": 3, "error": {"code": -32603, "message": "Internal error"}})
        self.assertEqual(events[-1][1]["reason"], "agent rejected the prompt (-32603)")

    def test_a_cancel_or_deadline_outranks_a_denial(self):
        # The transport reports its own stop; the codec reports no outcome of its own.
        h = Harness()
        h.establish()
        self.failed_tool(h, "BLOCKED by Asha policy [memory-protection]: no.")
        self.assertTrue(h.protocol.begin_cancel())
        self.assertEqual(self.end(h, "cancelled"), [])
        self.assertTrue(h.protocol.cancel_settled)


if __name__ == "__main__":
    unittest.main()
