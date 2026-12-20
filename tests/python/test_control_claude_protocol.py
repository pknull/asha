import json
import unittest

from lib.control.claude_protocol import ClaudeProtocol
from lib.control.store import StoreError


class ClaudeProtocolTests(unittest.TestCase):
    def protocol(self, **kwargs):
        result = ClaudeProtocol("Assignment", message_id="message-1", **kwargs)
        while result.outbound:
            result.advance(len(result.chunk()))
        result.feed({"type": "control_response", "response": {"request_id": result.initialize_id, "subtype": "success"}})
        return result

    def test_initialize_precedes_user_input_and_ack_is_not_consumption(self):
        protocol = ClaudeProtocol("Assignment", message_id="message-1")
        self.assertEqual(json.loads(protocol.outbound[0]["raw"])["request"]["subtype"], "initialize")
        with self.assertRaises(StoreError):
            protocol.feed({"type": "result", "subtype": "success"})
        protocol = self.protocol()
        self.assertEqual(json.loads(protocol.outbound[0]["raw"])["message"]["content"], "Assignment")
        events = protocol.feed({"type": "user", "uuid": "message-1"})
        self.assertEqual(events[0][0], "progress")

    def test_startup_hook_events_do_not_release_the_assignment(self):
        protocol = ClaudeProtocol("Assignment")
        for subtype in ("hook_started", "hook_progress", "hook_response"):
            self.assertEqual(protocol.feed({"type": "system", "subtype": subtype})[0][0], "progress")
        self.assertFalse(protocol.initialized)
        self.assertEqual(len(protocol.outbound), 1)
        self.assertEqual(json.loads(protocol.outbound[0]["raw"])["type"], "control_request")
        with self.assertRaises(StoreError):
            protocol.feed({"type": "assistant", "message": {"content": []}})

    def test_interface_frames_are_ignored_in_every_phase(self):
        # Claude 2.1.346 with a plugin loaded sends these before the handshake ends.
        frames = [{"type": "system", "subtype": "ui_invalidate", "event": "x", "instances": []},
                  {"type": "system", "subtype": "ui_log", "plugin": "p", "text": "loaded"}]
        protocol = ClaudeProtocol("Assignment", message_id="message-1")
        for frame in frames:
            self.assertEqual(protocol.feed(frame), [])
        self.assertFalse(protocol.initialized)
        self.assertEqual(len(protocol.outbound), 1)
        protocol = self.protocol()
        for frame in frames:
            self.assertEqual(protocol.feed(frame), [])
        protocol.feed({"type": "result", "subtype": "success"})
        for frame in frames:
            self.assertEqual(protocol.feed(frame), [])
        with self.assertRaises(StoreError):
            ClaudeProtocol("Assignment").feed({"type": "system", "subtype": "init"})

    # Invented names: the next Claude Code release may send any of these shapes.
    UNKNOWN_STATUS = ({"type": "system", "subtype": "invented_status", "detail": {"n": 1}},
                      {"type": "invented_notice", "text": "x"})
    # Each of these carries, starts or asks about model work.
    WORK = ({"type": "assistant", "message": {"content": []}},
            {"type": "user", "uuid": "message-1"},
            {"type": "result", "subtype": "success"},
            {"type": "stream_event", "event": {}},
            {"type": "tool_progress", "tool_use_id": "t"},
            {"type": "control_request", "request_id": "n", "request": {"subtype": "can_use_tool"}},
            {"type": "control_cancel_request", "request_id": "n"},
            {"type": "control_invented", "request_id": "n"},
            {"type": "system", "subtype": "init", "session_id": "s"},
            {"type": "system", "subtype": "task_started", "task_type": "local_agent", "task_id": "c"},
            {"type": "system", "subtype": "task_invented", "task_id": "c"},
            {"type": "system"}, {"type": "system", "subtype": []}, {"type": None}, {"type": []}, {})

    def test_unknown_status_before_the_handshake_is_ignored_and_releases_nothing(self):
        protocol = ClaudeProtocol("Assignment", message_id="message-1")
        for frame in self.UNKNOWN_STATUS:
            with self.subTest(frame=frame):
                self.assertEqual(protocol.feed(frame), [])
        self.assertFalse(protocol.initialized)
        self.assertEqual(len(protocol.outbound), 1)
        self.assertEqual(json.loads(protocol.outbound[0]["raw"])["type"], "control_request")
        protocol.feed({"type": "control_response",
                       "response": {"request_id": protocol.initialize_id, "subtype": "success"}})
        self.assertTrue(protocol.initialized)
        self.assertEqual(json.loads(protocol.outbound[-1]["raw"])["message"]["content"], "Assignment")

    def test_unknown_status_after_the_result_is_ignored_and_keeps_the_outcome(self):
        protocol = self.protocol()
        self.assertEqual(protocol.feed({"type": "result", "subtype": "success"})[-1][0], "completed")
        for frame in self.UNKNOWN_STATUS:
            with self.subTest(frame=frame):
                self.assertEqual(protocol.feed(frame), [])
        self.assertTrue(protocol.terminal)

    def test_work_outside_the_turn_still_fails_it(self):
        for frame in self.WORK:
            with self.subTest(phase="before", frame=frame), self.assertRaisesRegex(StoreError, "before initialization"):
                ClaudeProtocol("Assignment", open_request=lambda *_: None).feed(frame)
            protocol = self.protocol(open_request=lambda *_: None)
            protocol.feed({"type": "result", "subtype": "success"})
            with self.subTest(phase="after", frame=frame), self.assertRaisesRegex(StoreError, "after its terminal"):
                protocol.feed(frame)

    def test_duplicate_permission_does_not_create_two_requests(self):
        calls = []
        protocol = self.protocol(open_request=lambda *args: calls.append(args))
        frame = {"type": "control_request", "request_id": "native-1", "request": {"subtype": "can_use_tool", "tool_name": "Bash", "input": {}}}
        protocol.feed(frame)
        protocol.feed(frame)
        self.assertEqual(len(calls), 1)
        with self.assertRaises(StoreError):
            protocol.feed({**frame, "request": {**frame["request"], "input": {"changed": True}}})

    def test_cancel_withdraws_unsent_response_and_keeps_partial_frame_intact(self):
        for partial in (False, True):
            sent, cancelled = [], []
            frame = {"type": "control_response", "response": {"request_id": "native-1", "subtype": "success", "response": {"behavior": "deny"}}}
            queued = [{"request_id": "local-1", "frame": frame}]
            protocol = self.protocol(open_request=lambda *_: None, cancel_request=cancelled.append,
                poll_responses=lambda: [queued.pop()] if queued else [], submitted=sent.append)
            while protocol.outbound:
                protocol.advance(len(protocol.chunk()))
            protocol.feed({"type": "control_request", "request_id": "native-1", "request": {"subtype": "can_use_tool"}})
            protocol.poll()
            if partial:
                protocol.advance(1)
            protocol.feed({"type": "control_cancel_request", "request_id": "native-1"})
            self.assertEqual(cancelled, ["native-1"])
            self.assertEqual(bool(protocol.outbound), partial)
            while protocol.outbound:
                protocol.advance(len(protocol.chunk()))
            self.assertEqual(sent, ["local-1"] if partial else [])

    def test_native_terminal_waits_for_background_work(self):
        protocol = self.protocol()
        protocol.feed({"type": "system", "subtype": "task_started", "task_type": "local_agent", "task_id": "child-1"})
        result = {"type": "result", "subtype": "success"}
        self.assertEqual(protocol.feed(result)[0][0], "progress")
        self.assertFalse(protocol.terminal)
        protocol.feed({"type": "system", "subtype": "task_notification", "task_id": "child-1", "status": "completed"})
        self.assertEqual(protocol.feed(result)[0][0], "completed")
        self.assertTrue(protocol.terminal)
        self.assertEqual(protocol.feed({"type": "system", "subtype": "session_state_changed"}), [])
        self.assertEqual(protocol.feed({"type": "command_lifecycle"}), [])
        for subtype in ("hook_started", "hook_progress", "hook_response"):
            self.assertEqual(protocol.feed({"type": "system", "subtype": subtype}), [])
        with self.assertRaises(StoreError):
            protocol.feed({"type": "assistant", "message": {"content": []}})

    def test_terminal_with_pending_permission_is_not_success(self):
        protocol = self.protocol(open_request=lambda *_: None)
        protocol.feed({"type": "control_request", "request_id": "native-1", "request": {"subtype": "can_use_tool"}})
        with self.assertRaisesRegex(StoreError, "unanswered"):
            protocol.feed({"type": "result", "subtype": "success"})

    def test_malformed_control_metadata_has_a_transport_error(self):
        frames = [
            {"type": "control_cancel_request", "request_id": []},
            {"type": "system", "subtype": "task_started", "task_type": [], "task_id": "child"},
            {"type": "system", "subtype": "task_notification", "status": [], "task_id": "child"},
            {"type": "system", "subtype": "task_notification", "status": "completed", "task_id": []},
            {"type": "control_request", "request_id": "n", "request": {"subtype": "can_use_tool", "input": {"bad": float("nan")}}},
        ]
        for frame in frames:
            with self.subTest(frame=frame), self.assertRaises(StoreError):
                self.protocol(open_request=lambda *_: None).feed(frame)
