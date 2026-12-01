"""Pi turn outcomes read from Pi's own session file: pi-acp reports failures as end_turn (R12)."""
import json
import tempfile
import unittest
from pathlib import Path

from lib.control.store import StoreError
from tests.python.acp_replay import FIXTURES

SID = "01a22f93-158a-7702-8ced-590082f9cb6c"
CWD = "/work/m"


def entry(role, **fields):
    return {"type": "message", "id": "x", "message": {"role": role, **fields}}


class Sessions:
    """A scratch HOME holding Pi's default session directory for CWD."""
    def __init__(self, test):
        self.tmp = tempfile.TemporaryDirectory()
        test.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.dir = self.home / ".pi" / "agent" / "sessions" / "--work-m--"
        self.path = self.dir / f"2026-12-01T03-08-18-186Z_{SID}.jsonl"

    def write(self, records, mode="w"):
        self.dir.mkdir(parents=True, exist_ok=True)
        with self.path.open(mode) as fh:
            for record in records:
                fh.write(json.dumps(record) + "\n")

    def profile(self):
        from lib.control.acp_pi import PiProfile
        return PiProfile(cwd=CWD, env={"HOME": str(self.home)})


class Turn:
    session_id = SID


def verify(sessions, before=(), after=()):
    """Write ``before``, take the prompt-time offset, append ``after``, verify."""
    profile = sessions.profile()
    if before:
        sessions.write(before)
    profile.before_prompt(Turn())
    if after:
        sessions.write(after, mode="a")
    return profile.verify_turn(Turn())


class OutcomeTests(unittest.TestCase):
    def test_recorded_429_fails_the_turn_as_a_rate_limit(self):
        sessions = Sessions(self)
        records = [json.loads(line) for line in (FIXTURES / "session-429.jsonl").read_text().splitlines()]
        statuses, failure = verify(sessions, after=records)
        self.assertIn("429", failure)
        self.assertEqual(statuses, [{"contract": "asha.provider-status.v1", "provider": "pi", "source": "session_record",
                                     "status": "rejected", "reason": "rate_limit", "reset_at": None, "window": None}])

    def test_a_successful_follow_up_after_earlier_turns_completes(self):
        sessions = Sessions(self)
        records = [json.loads(line) for line in (FIXTURES / "session-success.jsonl").read_text().splitlines()]
        last_user = max(i for i, r in enumerate(records) if r.get("message", {}).get("role") == "user")
        self.assertEqual(verify(sessions, before=records[:last_user], after=records[last_user:]), ([], None))

    def test_only_entries_written_during_this_turn_count(self):
        sessions = Sessions(self)
        earlier = [entry("user", content="one"), entry("assistant", stopReason="error", errorMessage="429: x")]
        later = [entry("user", content="two"), entry("assistant", stopReason="stop")]
        self.assertEqual(verify(sessions, before=earlier, after=later), ([], None))
        sessions = Sessions(self)
        statuses, failure = verify(sessions, before=[entry("user", content="one"), entry("assistant", stopReason="stop")])
        self.assertIn("no input", failure)

    def test_a_retry_that_succeeded_completes(self):
        sessions = Sessions(self)
        turn = [entry("user", content="go"), entry("assistant", stopReason="error", errorMessage="503: busy"),
                {"type": "context_edit"}, entry("assistant", stopReason="stop")]
        self.assertEqual(verify(sessions, after=turn), ([], None))

    def test_aborted_reads_cancelled(self):
        sessions = Sessions(self)
        statuses, failure = verify(sessions, after=[entry("user", content="go"), entry("assistant", stopReason="aborted")])
        self.assertEqual(failure, "cancelled")
        self.assertEqual(statuses[0]["reason"], "cancelled")

    def test_missing_rewritten_or_unfinished_records_are_unverified_failures(self):
        sessions = Sessions(self)
        self.assertIn("no session file", verify(sessions)[1])
        sessions = Sessions(self)
        profile = sessions.profile()
        sessions.write([entry("user", content="a" * 500), entry("assistant", stopReason="stop")])
        profile.before_prompt(Turn())
        sessions.write([entry("user", content="b")])
        self.assertIn("rewritten", profile.verify_turn(Turn())[1])
        for tail in ([entry("assistant", stopReason="toolUse")],
                     [entry("assistant", stopReason="stop"), entry("toolResult", content="x")], []):
            sessions = Sessions(self)
            failure = verify(sessions, after=[entry("user", content="go"), *tail])[1]
            self.assertIn("unverified", failure)

    def test_a_malformed_record_is_unverified(self):
        sessions = Sessions(self)
        profile = sessions.profile()
        profile.before_prompt(Turn())
        sessions.dir.mkdir(parents=True)
        sessions.path.write_text('{"type":"message","message":{"role":"user"}}\n{not json\n')
        self.assertIn("unverified", profile.verify_turn(Turn())[1])


class CodecOutcomeTests(unittest.TestCase):
    def test_end_turn_over_a_recorded_429_is_a_failed_turn_with_its_observation(self):
        from lib.control.acp_protocol import AcpProtocol
        from tests.python.acp_replay import written
        sessions = Sessions(self)
        protocol = AcpProtocol("Say hello", profile=sessions.profile(), cwd=CWD, message_id="m")
        written(protocol)
        protocol.feed({"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": 1, "agentInfo": {"name": "pi-acp"}}})
        written(protocol)
        protocol.feed({"jsonrpc": "2.0", "id": 2, "result": {"sessionId": SID, "configOptions": [
            {"id": "model", "currentValue": "ollama/gemma4:12b-opencode-128k"}]}})
        written(protocol)
        sessions.write([json.loads(line) for line in (FIXTURES / "session-429.jsonl").read_text().splitlines()])
        protocol.feed({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": SID, "update": {
            "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "Retry finished, resuming."}}}})
        events = protocol.feed({"jsonrpc": "2.0", "id": 3, "result": {"stopReason": "end_turn"}})
        self.assertEqual([kind for kind, _ in events], ["provider-status", "failed"])
        self.assertEqual(events[0][1]["reason"], "rate_limit")
        self.assertEqual(events[1][1]["reason"], "Pi recorded a provider error (HTTP 429)")
        self.assertEqual(events[1][1]["summary"], "Retry finished, resuming.")


class StatusTests(unittest.TestCase):
    def status(self, message, timestamp=None):
        from lib.control.acp_pi import provider_status
        return provider_status({"role": "assistant", "stopReason": "error", "errorMessage": message,
                                "timestamp": timestamp})

    def test_http_status_maps_to_existing_reasons(self):
        for message, reason in (("429: {}", "rate_limit"), ("Google (429): body", "rate_limit"),
                                ("401: no key", "authentication_failed"), ("402: pay", "billing_error"),
                                ("503: busy", "server_error"), ("400: bad", "invalid_request"),
                                ("socket hang up", "unknown"), ("4290: odd", "unknown")):
            self.assertEqual(self.status(message)["reason"], reason, message)

    def test_a_stated_retry_delay_becomes_the_reset_time(self):
        body = {"error": {"code": 429, "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo",
                                                    "retryDelay": "30s"}]}}
        status = self.status("429: " + json.dumps(body), timestamp=1796094502064)
        self.assertEqual(status["reset_at"], 1796094502.064 + 30)
        self.assertIsNone(self.status("429: " + json.dumps(body))["reset_at"])
        self.assertIsNone(self.status('429: {"retryDelay": "30s"}', timestamp=1)["reset_at"])

    def test_pi_observations_are_valid_provider_status(self):
        from lib.control.provider_recovery import validate_status
        validate_status(self.status("429: x"))


class SessionDirectoryTests(unittest.TestCase):
    def test_a_configured_session_directory_is_refused_before_the_prompt(self):
        from lib.control.acp_pi import PiProfile
        with tempfile.TemporaryDirectory() as directory:
            agent = Path(directory) / ".pi" / "agent"
            agent.mkdir(parents=True)
            (agent / "settings.json").write_text(json.dumps({"sessionDir": "/elsewhere"}))
            profile = PiProfile(cwd=CWD, env={"HOME": directory})
            options = [{"id": "model", "currentValue": "ollama/x"}]
            with self.assertRaisesRegex(StoreError, "default session directory"):
                profile.session_ready({"configOptions": options})
            profile = PiProfile(cwd=CWD, env={"HOME": directory, "PI_CODING_AGENT_DIR": directory})
            self.assertEqual(profile.session_ready({"configOptions": options}), {"model": "ollama/x"})


if __name__ == "__main__":
    unittest.main()
