"""Pi turn outcomes read from Pi's own session file: pi-acp reports failures as end_turn (R12)."""
import json
import os
import re
import subprocess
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


def recorded_429():
    """Pi's record of a 429 turn. It was recorded against a stub provider named "stub";
    structured Pi accepts only the ollama provider (review R1), so it is read as the
    Stage 2 live run served it, where the ollama provider was the stub."""
    records = [json.loads(line) for line in (FIXTURES / "session-429.jsonl").read_text().splitlines()]
    for record in records:
        for item in (record, record.get("message") if isinstance(record.get("message"), dict) else {}):
            if item.get("provider") == "stub":
                item["provider"] = "ollama"
    return records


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
        records = recorded_429()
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

    def test_a_non_local_model_recorded_during_the_turn_fails_it(self):
        # Review R1: a model set inside Pi (an extension's setModel) sends no ACP config update.
        hosted = {"type": "model_change", "id": "m", "provider": "google", "modelId": "gemini-2.5-pro"}
        local = {"type": "model_change", "id": "l", "provider": "ollama", "modelId": "gemma4"}
        cases = {"model change": [entry("user", content="go"), hosted,
                                  entry("assistant", stopReason="stop", provider="ollama", model="gemma4")],
                 "assistant record": [entry("user", content="go"),
                                      entry("assistant", stopReason="stop", provider="google", model="gemini-2.5-pro")]}
        for name, turn in cases.items():
            with self.subTest(name):
                statuses, failure = verify(Sessions(self), after=turn)
                self.assertEqual(statuses, [])
                self.assertIn("non-local model ran", failure)
                self.assertIn("google/gemini-2.5-pro", failure)
        # Entries from earlier turns do not count; the local model completes.
        turn = [entry("user", content="go"), local, entry("assistant", stopReason="stop", provider="ollama", model="gemma4")]
        self.assertEqual(verify(Sessions(self), before=[hosted], after=turn), ([], None))

    def test_the_anchor_and_final_record_are_read_past_any_volume_of_tool_output(self):
        # Review R6: more tool output in one turn than the old 16 MiB tail.
        import tracemalloc
        sessions = Sessions(self)
        profile = sessions.profile()
        sessions.write([entry("user", content="earlier"), entry("assistant", stopReason="stop")])
        profile.before_prompt(Turn())
        output = entry("toolResult", content="x" * (1024 * 1024))
        sessions.write([entry("user", content="go"), *[output] * 17,
                        entry("assistant", stopReason="error", errorMessage="429: {}")], mode="a")
        tracemalloc.start()
        try:
            statuses, failure = profile.verify_turn(Turn())
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertEqual(failure, "Pi recorded a provider error (HTTP 429)")
        self.assertEqual(statuses[0]["reason"], "rate_limit")
        self.assertLess(peak, 8 * 1024 * 1024, "the record was not streamed")

    def test_a_record_over_the_size_bound_is_unverified(self):
        from unittest import mock
        from lib.control import acp_pi
        sessions = Sessions(self)
        with mock.patch.object(acp_pi, "MAX_RECORD", 1024):
            failure = verify(sessions, after=[entry("user", content="go"), entry("toolResult", content="x" * 2048),
                                              entry("assistant", stopReason="stop")])[1]
        self.assertIn("unverified", failure)
        self.assertIn("size bound", failure)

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
        sessions.write(recorded_429())
        protocol.feed({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": SID, "update": {
            "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "Retry finished, resuming."}}}})
        events = protocol.feed({"jsonrpc": "2.0", "id": 3, "result": {"stopReason": "end_turn"}})
        self.assertEqual([kind for kind, _ in events], ["provider-status", "failed"])
        self.assertEqual(events[0][1]["reason"], "rate_limit")
        self.assertEqual(events[1][1]["reason"], "Pi recorded a provider error (HTTP 429)")
        self.assertEqual(events[1][1]["summary"], "Retry finished, resuming.")


DENY = "BLOCKED by Asha policy [no-broad-home-scans]: Scope the search. (override: ASHA_ALLOW_HOME_SCAN=1)"
ROOT = Path(__file__).resolve().parents[2]
# The Pi extension's own text when the guard printed nothing (read from its source, so the two cannot drift).
FALLBACK = re.search(r"result\.stderr\.trim\(\) \|\| '([^']+)'", (ROOT / "harnesses/pi-extension.ts").read_text()).group(1)


def guard_text(test, rules, tool, tool_input):
    """The text Pi's tool result carries when the real policy adapter blocks a call: the adapter's
    stderr trimmed, or the extension's fallback (harnesses/pi-extension.ts tool_call)."""
    home = tempfile.TemporaryDirectory()
    test.addCleanup(home.cleanup)
    Path(home.name, "policies.json").write_text(json.dumps({"rules": rules}))
    result = subprocess.run([str(ROOT / "plugins/session/hooks/handlers/pi-policy-adapter.sh")],
                            input=json.dumps({"tool_name": tool, "tool_input": tool_input, "cwd": home.name,
                                              "session_id": "fixture"}),
                            env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": home.name,
                                 "ASHA_HOME": home.name, "LANG": "C.UTF-8"},
                            capture_output=True, text=True, timeout=60)
    test.assertEqual(result.returncode, 2, result.stderr)
    return result.stderr.strip() or FALLBACK


class GuardDenyOutcomeTests(unittest.TestCase):
    """A guard deny fails the turn (Keeper, 2026-12-01) unless a stronger outcome stands."""
    def prompt(self, sessions):
        from lib.control.acp_protocol import AcpProtocol
        from tests.python.acp_replay import written
        protocol = AcpProtocol("List my home", profile=sessions.profile(), cwd=CWD, message_id="m")
        written(protocol)
        protocol.feed({"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": 1, "agentInfo": {"name": "pi-acp"}}})
        written(protocol)
        protocol.feed({"jsonrpc": "2.0", "id": 2, "result": {"sessionId": SID, "configOptions": [
            {"id": "model", "currentValue": "ollama/gemma4:12b-opencode-128k"}]}})
        written(protocol)
        return protocol

    def update(self, protocol, **fields):
        return protocol.feed({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": SID,
                                                                                    "update": fields}})

    def blocked_bash(self, protocol, text=DENY):
        """pi-acp's frames for a bash call Pi's tool_call hook blocked (index.js emitBashToolCall,
        emitBashOutputUpdate): the reason reaches the client only as terminal output."""
        self.update(protocol, sessionUpdate="tool_call", toolCallId="b1", title="ls -R ~", kind="execute",
                    status="in_progress", content=[{"type": "terminal", "terminalId": "b1"}],
                    _meta={"terminal_info": {"terminal_id": "b1", "cwd": CWD}})
        return self.update(protocol, sessionUpdate="tool_call_update", toolCallId="b1", status="failed", _meta={
            "terminal_output": {"terminal_id": "b1", "data": text},
            "terminal_exit": {"terminal_id": "b1", "exit_code": 1, "signal": None}})

    def bash_output(self, protocol, pieces, status="failed"):
        """A bash call whose terminal output arrives in ``pieces``, the last with its exit."""
        self.update(protocol, sessionUpdate="tool_call", toolCallId="b1", title="make", kind="execute",
                    status="in_progress", content=[{"type": "terminal", "terminalId": "b1"}],
                    _meta={"terminal_info": {"terminal_id": "b1", "cwd": CWD}})
        for piece in pieces[:-1]:
            self.update(protocol, sessionUpdate="tool_call_update", toolCallId="b1", status="in_progress",
                        _meta={"terminal_output": {"terminal_id": "b1", "data": piece}})
        return self.update(protocol, sessionUpdate="tool_call_update", toolCallId="b1", status=status, _meta={
            "terminal_output": {"terminal_id": "b1", "data": pieces[-1]},
            "terminal_exit": {"terminal_id": "b1", "exit_code": 1, "signal": None}})

    def blocked_tool(self, protocol, text):
        """pi-acp's frames for any other tool Pi's hook blocked: the reason is the failed update's content."""
        self.update(protocol, sessionUpdate="tool_call", toolCallId="r1", title="read", kind="read",
                    status="in_progress")
        return self.update(protocol, sessionUpdate="tool_call_update", toolCallId="r1", status="failed",
                           content=[{"type": "content", "content": {"type": "text", "text": text}}])

    def end(self, protocol, sessions, records):
        sessions.write(records)
        self.update(protocol, sessionUpdate="agent_message_chunk",
                    content={"type": "text", "text": "The listing was blocked."})
        return protocol.feed({"jsonrpc": "2.0", "id": 3, "result": {"stopReason": "end_turn"}})

    def test_a_blocked_bash_call_reaches_the_client_as_terminal_output_and_fails_the_turn(self):
        sessions = Sessions(self)
        protocol = self.prompt(sessions)
        tool = self.blocked_bash(protocol)
        self.assertEqual(tool[-1][1]["guard_denied"], "no-broad-home-scans")
        events = self.end(protocol, sessions, [entry("user", content="go"), entry("assistant", stopReason="stop")])
        self.assertEqual([kind for kind, _ in events], ["failed"])
        self.assertEqual(events[0][1]["reason"], DENY)
        self.assertEqual(events[0][1]["summary"], "The listing was blocked.")

    def test_a_denial_is_found_in_terminal_output_as_received_however_long(self):
        # Review finding 2: output the profile keeps cut was skipped, and the cut drops the head.
        deny = "BLOCKED by Asha policy [rule]: no"
        for name, pieces, reason in (
                ("deny then 16,000 characters", [deny + "z" * 16000], (deny + "z" * 16000)[:1000]),
                ("deny last after 20,000 characters", ["x" * 20000 + "\n" + deny], deny),
                ("deny first, then 20,000 characters", [deny + "\n" + "y" * 20000], deny),
                ("deny split across pieces", ["x" * 20000 + "\nBLOCKED by As", "ha policy [rule]: no", "\n" + "y" * 20000],
                 deny),
                ("deny line split, last piece unended", ["x" * 20000 + "\n", "BLOCKED by Asha", " policy [rule]: no"], deny)):
            with self.subTest(name):
                sessions = Sessions(self)
                protocol = self.prompt(sessions)
                tool = self.bash_output(protocol, pieces)
                self.assertEqual(tool[-1][1].get("guard_denied"), "rule")
                self.assertTrue(tool[-1][1]["output_truncated"])  # what is kept for display stays cut
                events = self.end(protocol, sessions, [entry("user", content="go"), entry("assistant", stopReason="stop")])
                self.assertEqual(events[-1][0], "failed")
                self.assertEqual(events[-1][1]["reason"], reason)
                self.assertEqual(events[-1][1]["guard_denials"], ["rule"])

    def test_every_wording_the_guard_handlers_emit_fails_the_turn(self):
        # Review finding 3: run the real Pi adapter (policy-guard, then block-secrets) and feed what Pi's
        # extension makes of its answer as a failed tool's content and as a bash call's terminal output.
        probe = {"command": "echo zzq-guard-probe"}
        deny = {"tool": "Bash", "command_regex": "zzq-guard-probe", "action": "deny"}
        warn = {"id": "warn/one", "tool": "Bash|Read", "command_regex": "zzq-guard-probe",
                "file_path_regex": "zzq-dir", "action": "warn", "reason": "first\nsecond"}
        cases = {
            "deny, any rule id, a reason over two lines, an override": (
                [{**deny, "id": "custom/rule", "reason": "first\nsecond", "override_env": "ZZQ_GUARD_OK"}], "bash", probe,
                "BLOCKED by Asha policy [custom/rule]: first", "custom/rule"),
            "warnings over two lines, then a deny": (
                [warn, {**deny, "id": "no-scan", "reason": "no"}], "bash", probe,
                "BLOCKED by Asha policy [no-scan]: no", "no-scan"),
            "an ask, which Pi degrades to a deny": (
                [{**deny, "id": "ask rule", "action": "ask", "reason": "check"}], "bash", probe,
                "BLOCKED by Asha policy [ask rule]: check", "ask rule"),
            "an empty rule id and the default reason": (
                [{**deny, "id": ""}], "bash", probe, "BLOCKED by Asha policy []: blocked by policy", None),
            "no rule id": ([deny], "bash", probe, "BLOCKED by Asha policy [rule]: blocked by policy", "rule"),
            "warnings, then block-secrets": (
                [warn], "read", {"path": "/zzq-dir/.env"}, "BLOCKED: Secrets file access denied: /zzq-dir/.env", None),
        }
        for name, (rules, tool, tool_input, line, rule) in cases.items():
            text = guard_text(self, rules, tool, tool_input)
            for route in ("content", "terminal"):
                with self.subTest(name, route=route):
                    sessions = Sessions(self)
                    protocol = self.prompt(sessions)
                    events = (self.blocked_tool if route == "content" else self.blocked_bash)(protocol, text)
                    self.assertEqual(events[-1][1].get("guard_denied"), rule)
                    events = self.end(protocol, sessions, [entry("user", content="go"),
                                                           entry("assistant", stopReason="stop")])
                    self.assertEqual(events[-1][0], "failed")
                    self.assertEqual(events[-1][1]["reason"], line)
        for route in ("content", "terminal"):
            with self.subTest("the extension's fallback", route=route):
                sessions = Sessions(self)
                protocol = self.prompt(sessions)
                (self.blocked_tool if route == "content" else self.blocked_bash)(protocol, FALLBACK)
                events = self.end(protocol, sessions, [entry("user", content="go"), entry("assistant", stopReason="stop")])
                self.assertEqual((events[-1][0], events[-1][1]["reason"]), ("failed", "Blocked by Asha policy"))

    def test_bash_output_that_ran_is_not_a_denial(self):
        # Output is kept from its tail: a cut that happens to start at the marker is not a denial.
        cut = "x" * 100 + (DENY + "y" * 16000)[:16000]
        self.assertTrue(cut[-16000:].startswith(DENY))
        for text in ("ls: cannot open directory '/root': Permission denied", "notes.md:3:" + DENY, cut):
            with self.subTest(text=text[:40]):
                sessions = Sessions(self)
                protocol = self.prompt(sessions)
                tool = self.blocked_bash(protocol, text)
                self.assertNotIn("guard_denied", tool[-1][1])
                events = self.end(protocol, sessions, [entry("user", content="go"),
                                                       entry("assistant", stopReason="stop")])
                self.assertEqual(events[-1][0], "completed")

    def test_pi_records_outrank_a_denial(self):
        hosted = entry("assistant", stopReason="stop", provider="google", model="gemini-2.5-pro")
        for name, records, reason in (
                ("429", recorded_429(), "Pi recorded a provider error (HTTP 429)"),
                ("non-local model", [entry("user", content="go"), hosted], "non-local model ran"),
                ("aborted", [entry("user", content="go"), entry("assistant", stopReason="aborted")], "cancelled"),
                ("unverified", [entry("user", content="go")], "outcome unverified")):
            with self.subTest(name):
                sessions = Sessions(self)
                protocol = self.prompt(sessions)
                tool = self.blocked_bash(protocol)
                # Review finding 6: the denial was detected, so the verdict below outranks it, not misses it.
                self.assertEqual(tool[-1][1].get("guard_denied"), "no-broad-home-scans")
                self.assertEqual(protocol.guard_deny, DENY)
                events = self.end(protocol, sessions, records)
                self.assertEqual(events[-1][1]["guard_denials"], ["no-broad-home-scans"])
                self.assertEqual(events[-1][0], "failed")
                self.assertIn(reason, events[-1][1]["reason"])
                self.assertNotIn("BLOCKED", events[-1][1]["reason"])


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

    def test_malformed_retry_metadata_is_ignored_and_the_status_still_classifies(self):
        # Review R7: optional retry metadata never decides whether a 429 is classified.
        for body in ('{"error":{"details":[null]}}', '{"error":{"details":[1, "x", []]}}',
                     '{"error":{"details":{"a":1}}}', '{"error":[]}', '[null]'):
            status = self.status("429: " + body, timestamp=1796094502064)
            self.assertEqual((status["reason"], status["reset_at"]), ("rate_limit", None), body)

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

    def test_a_session_directory_set_by_environment_or_project_settings_is_refused_naming_which(self):
        # Review R4: each moves Pi's session file away from where Control looks.
        from lib.control.acp_pi import PiProfile
        options = [{"id": "model", "currentValue": "ollama/x"}]
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory) / "project"
            project.mkdir()
            env = {"HOME": directory, "PI_CODING_AGENT_SESSION_DIR": "/elsewhere"}
            with self.assertRaisesRegex(StoreError, "PI_CODING_AGENT_SESSION_DIR"):
                PiProfile(cwd=str(project), env=env).session_ready({"configOptions": options})
            (project / ".pi").mkdir()
            (project / ".pi" / "settings.json").write_text(json.dumps({"sessionDir": "sessions"}))
            with self.assertRaisesRegex(StoreError, r"project's \.pi/settings\.json"):
                PiProfile(cwd=str(project), env={"HOME": directory}).session_ready({"configOptions": options})

    def test_a_relative_agent_directory_resolves_against_the_session_cwd(self):
        # Review R4: Pi resolves PI_CODING_AGENT_DIR in its own working directory, the session's.
        import re
        from lib.control.acp_pi import PiProfile
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory).resolve() / "project"
            agent = project / "agent"
            sessions = agent / "sessions" / ("--" + re.sub(r"[/\\:]", "-", str(project).lstrip("/")) + "--")
            sessions.mkdir(parents=True)
            path = sessions / f"2026-12-01T00-00-00-000Z_{SID}.jsonl"
            path.write_text("")
            profile = PiProfile(cwd=str(project), env={"HOME": directory, "PI_CODING_AGENT_DIR": "agent"})
            profile.before_prompt(Turn())
            path.write_text("".join(json.dumps(e) + "\n" for e in (entry("user", content="go"),
                                                                     entry("assistant", stopReason="stop"))))
            self.assertEqual(profile.verify_turn(Turn()), ([], None))
            (agent / "settings.json").write_text(json.dumps({"sessionDir": "/elsewhere"}))
            with self.assertRaisesRegex(StoreError, "Pi's settings"):
                profile.session_ready({"configOptions": [{"id": "model", "currentValue": "ollama/x"}]})


if __name__ == "__main__":
    unittest.main()
