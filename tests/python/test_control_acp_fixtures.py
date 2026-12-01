"""Recorded pi-acp 0.0.35 conversations (STAGE0, scrubbed) replayed through the ACP codec."""
import json
import unittest

from tests.python.acp_replay import load, replay

PLACEHOLDER = "[pi-acp startup information removed]"


class ReplayProfile:
    """Core-only profile: drops the recorded startup text, verifies nothing."""
    name = harness = "pi"

    def check_agent(self, result):
        pass

    def session_ready(self, result):
        return {}

    def startup_text(self, text):
        return text == PLACEHOLDER

    def config_update(self, update):
        pass

    def tool_output(self, update):
        return None

    def tool_detail(self, update, known):
        return {}

    def before_prompt(self, protocol):
        pass

    def verify_turn(self, protocol):
        return [], None


def codec(native_id=None, profile=None):
    from lib.control.acp_protocol import AcpProtocol
    opened, cancelled, replies = [], [], []
    protocol = AcpProtocol("Do the recorded task", profile=profile or ReplayProfile(), cwd="/work/t1",
                           native_id=native_id, message_id="m-1",
                           open_request=lambda key, payload: opened.append((key, payload)),
                           cancel_request=lambda key, **e: cancelled.append(key),
                           poll_responses=lambda: [replies.pop(0)] if replies else [],
                           submitted=lambda _id: None)
    return protocol, opened, cancelled, replies


def kinds(events):
    return [kind for kind, _ in events]


class FixtureReplayTests(unittest.TestCase):
    def test_first_turn_with_tools_completes_without_the_startup_text(self):
        protocol, *_ = codec()
        events, sent = replay(protocol, load("first-turn-tools.jsonl"))
        self.assertEqual([f["method"] for f in sent if "method" in f], ["initialize", "session/new", "session/prompt"])
        self.assertEqual(kinds(events)[:3], ["progress", "initialized", "progress"])
        self.assertNotIn(PLACEHOLDER, json.dumps(events))
        tools = [payload for kind, payload in events if kind == "tool"]
        self.assertEqual({t.get("name") for t in tools}, {"execute", "edit"})
        self.assertEqual(tools[-1]["status"], "completed")
        self.assertEqual(events[-1][0], "completed")
        self.assertEqual(events[-1][1]["summary"], "".join(p["text"] for k, p in events if k == "text"))

    def test_load_replay_is_suppressed_and_the_follow_up_answers(self):
        protocol, *_ = codec(native_id="01a22f90-31e3-73a4-b2c1-d89f3a8b1b37")
        events, sent = replay(protocol, load("load-follow-up.jsonl"))
        self.assertEqual(sent[1]["method"], "session/load")
        before = kinds(events)[:kinds(events).index("initialized")]
        self.assertEqual(before, ["progress"])  # agent-info only; no replayed text or tools
        self.assertGreater(protocol.replay_bytes, 1000)
        self.assertEqual(events[-1][0], "completed")
        self.assertIn("heron-42", events[-1][1]["summary"])

    def test_recorded_guard_deny_fails_the_turn_naming_the_rule_and_keeps_the_answer(self):
        # Keeper, 2026-12-01: the recorded end_turn over a guard deny is a failed turn.
        protocol, *_ = codec()
        events, _ = replay(protocol, load("guard-deny.jsonl"))
        denied = [p for k, p in events if k == "tool" and p.get("guard_denied")]
        self.assertEqual(denied[0]["guard_denied"], "memory-protection")
        self.assertEqual(events[-1][0], "failed")
        self.assertEqual(events[-1][1]["reason"], "BLOCKED by Asha policy [memory-protection]: Blocked direct edit to "
                         "published Memory. Use the explicit save publisher or set ASHA_ALLOW_MEMORY_EDIT=1 for "
                         "reviewed migration. (override: ASHA_ALLOW_MEMORY_EDIT=1)")
        self.assertEqual(events[-1][1]["guard_denials"], ["memory-protection"])
        answer = "".join(p["text"] for k, p in events if k == "text")
        self.assertIn("memory-protection", answer)  # the model read the block and reported it
        self.assertEqual(events[-1][1]["summary"], answer)

    def test_extension_dialogs_open_id_zero_and_the_select_as_a_question(self):
        # Keeper, 2026-12-01: the recorded select reaches the chair; its answer
        # is the choice Stage 0 made by hand ("block-like", choice-1).
        from lib.control.acp_native import describe
        protocol, opened, _, replies = codec()
        kinds_opened = []

        def answer():
            while opened:
                key, payload = opened.pop(0)
                kind, _question = describe(payload)
                kinds_opened.append(kind)
                option = "yes" if kind == "native-permission" else "choice-1"
                replies.append({"request_id": "durable-" + key, "frame": {"jsonrpc": "2.0", "id": payload["rpc_id"],
                                "result": {"outcome": {"outcome": "selected", "optionId": option}}}})
        events, sent = replay(protocol, load("dialogs-429.jsonl"), after_feed=answer)
        self.assertEqual(kinds_opened, ["native-permission", "native-clarification"])
        replies_sent = [f for f in sent if "result" in f]
        self.assertEqual(replies_sent[0], {"jsonrpc": "2.0", "id": 0,
                                           "result": {"outcome": {"outcome": "selected", "optionId": "yes"}}})
        self.assertEqual(replies_sent[1], {"jsonrpc": "2.0", "id": 1,
                                           "result": {"outcome": {"outcome": "selected", "optionId": "choice-1"}}})
        self.assertNotIn("acp-permission-unanswerable", json.dumps(events))
        # The frames alone read success: the retry text claims a resumption (R12).
        self.assertIn("Retry finished, resuming.", events[-1][1]["summary"])
        self.assertEqual(events[-1][0], "completed")

    def test_cancel_during_a_tool_settles_on_the_cancelled_response(self):
        protocol, *_ = codec()
        marks = []

        def cancel_where_recorded(record):
            if record["frame"].get("method") == "session/cancel":
                marks.append(protocol.begin_cancel())
        events, sent = replay(protocol, load("cancel-sleep.jsonl"), before=cancel_where_recorded)
        self.assertEqual(marks, [True])
        self.assertEqual(sent[-1], {"jsonrpc": "2.0", "method": "session/cancel",
                                    "params": {"sessionId": "01a22f92-abf8-7446-96df-c69bf0efa38a"}})
        self.assertTrue(protocol.cancel_settled)
        self.assertNotIn("completed", kinds(events))
        self.assertNotIn("failed", kinds(events))
        self.assertEqual([p["status"] for k, p in events if k == "tool"][-1], "failed")

if __name__ == "__main__":
    unittest.main()
