"""Pi through pi-acp: the launch profile for the shared ACP client."""
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from lib.control.store import StoreError
from tests.python.acp_replay import load, replay


def options(model):
    return [{"type": "select", "id": "model", "category": "model", "currentValue": model,
             "options": [{"value": model, "name": model}]},
            {"type": "select", "id": "thought_level", "category": "thought_level", "currentValue": "medium",
             "options": []}]


class LaunchTests(unittest.TestCase):
    def test_launch_resolves_absolute_executables_and_offline_switches(self):
        from lib.control.acp_pi import launch
        with tempfile.TemporaryDirectory() as directory:
            for name in ("pi-acp", "pi"):
                path = Path(directory) / name
                path.write_text("#!/bin/sh\n")
                path.chmod(path.stat().st_mode | stat.S_IXUSR)
            argv, env = launch({"PATH": directory})
            self.assertEqual(argv, [str(Path(directory) / "pi-acp")])
            self.assertEqual(env, {"PI_ACP_PI_COMMAND": str(Path(directory) / "pi"), "PI_OFFLINE": "1",
                                   "PI_SKIP_VERSION_CHECK": "1", "npm_config_offline": "true"})
            self.assertNotIn("npx", " ".join(argv))

    def test_missing_executables_refuse_the_launch(self):
        from lib.control.acp_pi import launch
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(StoreError, "pi-acp"):
                launch({"PATH": directory})


class AttestationTests(unittest.TestCase):
    def profile(self):
        from lib.control.acp_pi import PiProfile
        return PiProfile(cwd="/work", env={"HOME": "/nonexistent"})

    def test_only_pi_acp_is_accepted(self):
        profile = self.profile()
        profile.check_agent({"agentInfo": {"name": "pi-acp", "version": "0.0.35"}})
        with self.assertRaisesRegex(StoreError, "pi-acp"):
            profile.check_agent({"agentInfo": {"name": "other", "version": "1"}})

    def test_the_local_ollama_model_is_attested_and_reported(self):
        profile = self.profile()
        result = {"sessionId": "s", "configOptions": options("ollama/gemma4:12b-opencode-128k")}
        self.assertEqual(profile.session_ready(result), {"model": "ollama/gemma4:12b-opencode-128k"})

    def test_a_hosted_or_unreported_model_is_refused(self):
        for result in ({"configOptions": options("google/gemini-2.5-pro")}, {"configOptions": []}, {}):
            with self.assertRaisesRegex(StoreError, "local Ollama"):
                self.profile().session_ready(result)

    def test_a_mid_turn_switch_away_from_the_local_model_fails(self):
        profile = self.profile()
        profile.config_update({"sessionUpdate": "config_option_update", "configOptions": options("ollama/x")})
        with self.assertRaisesRegex(StoreError, "local Ollama"):
            profile.config_update({"sessionUpdate": "config_option_update",
                                   "configOptions": options("google/gemini-2.5-pro")})

    def test_startup_text_is_the_text_the_session_response_announced(self):
        profile = self.profile()
        profile.session_ready({"configOptions": options("ollama/x"), "_meta": {"piAcp": {"startupInfo": "pi v1"}}})
        self.assertTrue(profile.startup_text("pi v1"))
        self.assertFalse(profile.startup_text("an answer"))
        empty = self.profile()
        empty.session_ready({"configOptions": options("ollama/x"), "_meta": {"piAcp": {"startupInfo": ""}}})
        self.assertFalse(empty.startup_text(""))


class ToolDetailTests(unittest.TestCase):
    def test_execute_output_and_exit_come_from_terminal_meta(self):
        from lib.control.acp_pi import PiProfile
        profile = PiProfile(cwd="/work", env={})
        known = {"kind": "execute", "title": "bash ls"}
        self.assertEqual(profile.tool_detail({"toolCallId": "c", "status": "in_progress", "_meta": {
            "terminal_output": {"terminal_id": "c", "data": "line one\n"}}}, known), {})
        detail = profile.tool_detail({"toolCallId": "c", "status": "completed", "_meta": {
            "terminal_output": {"terminal_id": "c", "data": "line two\n"},
            "terminal_exit": {"terminal_id": "c", "exit_code": 3, "signal": None}}}, known)
        self.assertEqual(detail, {"exit_code": 3, "output": "line one\nline two\n", "output_truncated": False})

    def test_edits_report_absolute_locations_not_relative_raw_input(self):
        from lib.control.acp_pi import PiProfile
        detail = PiProfile(cwd="/work", env={}).tool_detail(
            {"toolCallId": "e", "kind": "edit", "locations": [{"path": "/work/notes.txt"}],
             "rawInput": {"path": "notes.txt", "content": "x"}}, {"kind": "edit"})
        self.assertEqual(detail, {"paths": ["/work/notes.txt"]})


class PiReplayTests(unittest.TestCase):
    def codec(self, native_id=None):
        from lib.control.acp_pi import PiProfile
        from lib.control.acp_protocol import AcpProtocol
        return AcpProtocol("Recorded task", profile=PiProfile(cwd="/work/t1", env={"HOME": "/nonexistent"}),
                           cwd="/work/t1", native_id=native_id, message_id="m", open_request=lambda *a: None,
                           cancel_request=lambda *a, **k: None, poll_responses=lambda: [], submitted=lambda _: None)

    def test_first_turn_reports_the_local_model_and_the_shell_result(self):
        protocol = self.codec()
        events, _ = replay(protocol, load("first-turn-tools.jsonl"))
        self.assertIn(("initialized", {"native_id": "01a22f90-31e3-73a4-b2c1-d89f3a8b1b37",
                                       "model": "ollama/gemma4:12b-opencode-128k"}), events)
        self.assertNotIn("startup information", json.dumps([p for k, p in events if k == "text"]))
        shell = [p for k, p in events if k == "tool" and p.get("name") == "execute" and p.get("status") == "completed"]
        self.assertEqual(shell[0]["exit_code"], 0)
        self.assertIn("envprobe label=T1", shell[0]["output"])
        edit = [p for k, p in events if k == "tool" and p.get("name") == "edit"]
        self.assertEqual(edit[0]["paths"], ["/work/t1/notes.txt"])

    def test_the_stub_provider_session_is_refused_before_the_prompt(self):
        protocol = self.codec()
        with self.assertRaisesRegex(StoreError, "local Ollama"):
            replay(protocol, load("dialogs-429.jsonl"))
        self.assertTrue(protocol.input_not_submitted)


if __name__ == "__main__":
    unittest.main()
