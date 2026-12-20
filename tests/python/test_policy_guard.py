"""PreToolUse guards: same decisions, without a process per command word."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
HANDLERS = ROOT / "plugins/session/hooks/handlers"


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name).resolve()
        self.calls = self.home / "calls"
        self.calls.write_text("")
        shims = self.home / "bin"
        shims.mkdir()
        for tool in ("jq", "bash"):
            shim = shims / tool
            shim.write_text(f'#!/bin/sh\necho {tool} >> "{self.calls}"\nexec {shutil.which(tool)} "$@"\n')
            shim.chmod(0o700)
        self.env = {"HOME": str(self.home), "ASHA_HOME": str(self.home / ".asha"), "LANG": "C.UTF-8",
                    "PATH": f"{shims}:/usr/local/bin:/usr/bin:/bin", "ASHA_HARNESS": "claude"}

    def count(self, tool):
        return self.calls.read_text().split().count(tool)

    def policies(self, *rules):
        (self.home / ".asha").mkdir(exist_ok=True)
        (self.home / ".asha/policies.json").write_text(json.dumps({"rules": list(rules)}))

    def guard(self, command=None, *, payload=None, **env):
        self.calls.write_text("")
        if payload is None:
            payload = {"tool_name": "Bash", "tool_input": {"command": command}}
        return subprocess.run([str(HANDLERS / "policy-guard.sh")], input=json.dumps(payload), text=True,
                              capture_output=True, env={**self.env, **env}, timeout=30)

    def secrets(self, payload, *args, **env):
        self.calls.write_text("")
        return subprocess.run([str(HANDLERS / "block-secrets.sh"), *args], input=json.dumps(payload), text=True,
                              capture_output=True, env={**self.env, **env}, timeout=30)

    def freehand(self, command, **env):
        self.calls.write_text("")
        return subprocess.run([sys.executable, str(ROOT / "lib/freehand_bridge.py"), "hook"], text=True,
                              input=json.dumps({"event": "pre_bash", "session": "s1", "command": command}),
                              capture_output=True, env={**self.env, **env}, timeout=30)

    # -- policy-guard.sh --

    def test_rule_text_survives_unchanged(self):
        # Fields travel in one stream, so nothing inside one may end it or shift the next.
        reason = 'line one\nline two\ttab "quoted" \\back $HOME `x` caf\u00e9'
        self.policies({"id": "odd id\nwith lines", "tool": "Bash", "command_regex": "needle", "reason": reason,
                       "action": "deny"})
        done = self.guard("a needle b")
        self.assertEqual(2, done.returncode)
        self.assertEqual(f"BLOCKED by Asha policy [odd id\nwith lines]: {reason}\n", done.stderr)

    def test_missing_fields_keep_their_defaults(self):
        self.policies({"id": "no-tool", "command_regex": "needle"}, {"tool": "Bash", "command_regex": "needle"})
        done = self.guard("needle")
        self.assertEqual((2, "BLOCKED by Asha policy [rule]: blocked by policy\n"), (done.returncode, done.stderr))
        # An entry that is not a rule disables the merge, so the guard allows: it fails open.
        self.policies({"tool": "Bash", "command_regex": "needle"}, "not a rule")
        done = self.guard("needle")
        self.assertEqual((0, ""), (done.returncode, done.stderr))

    def test_first_match_wins_and_an_override_keeps_its_place(self):
        self.policies({"id": "later", "tool": "Bash", "command_regex": "reset", "reason": "later rule"},
                      {"id": "destructive-git", "tool": "Bash", "command_regex": "reset", "reason": "mine",
                       "action": "ask"})
        done = self.guard("git reset --hard")
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual("ask", json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"])
        self.assertEqual("mine", json.loads(done.stdout)["hookSpecificOutput"]["permissionDecisionReason"])
        for harness in ("codex", "opencode", "pi", "freehand"):
            done = self.guard("git reset --hard", ASHA_HARNESS=harness)
            self.assertEqual((2, "BLOCKED by Asha policy [destructive-git]: mine\n"), (done.returncode, done.stderr))

    def test_warnings_continue_to_a_later_denial(self):
        self.policies({"id": "w1", "tool": "Bash", "command_regex": "needle", "action": "warn", "reason": "one"},
                      {"id": "w2", "tool": "Bash", "command_regex": "needle", "action": "log", "reason": "two"},
                      {"id": "d", "tool": "Bash", "command_regex": "needle", "reason": "three"})
        done = self.guard("needle")
        self.assertEqual((2, "WARNING by Asha policy [w1]: one\nWARNING by Asha policy [w2]: two\n"
                             "BLOCKED by Asha policy [d]: three\n"), (done.returncode, done.stderr))

    def test_required_environment_and_exclusions_gate_a_rule(self):
        self.policies({"id": "r", "tool": "Bash", "command_regex": "needle", "exclude_regex": "spare",
                       "require_env": "ASHA_TEST_GATE", "reason": "x"})
        self.assertEqual(0, self.guard("needle").returncode)
        self.assertEqual(0, self.guard("needle", ASHA_TEST_GATE="").returncode)
        self.assertEqual(2, self.guard("needle", ASHA_TEST_GATE="1").returncode)
        self.assertEqual(0, self.guard("needle spare", ASHA_TEST_GATE="1").returncode)

    def test_an_argument_list_is_still_matched_line_by_line(self):
        # jq prints a non-string command over several lines, and the rules match those lines.
        self.policies({"id": "r", "tool": "Bash", "command_regex": '^ *"needle"', "reason": "x"})
        done = self.guard(payload={"tool_name": "Bash", "tool_input": {"command": ["bash", "needle"]}})
        self.assertEqual(2, done.returncode)

    # -- block-secrets.sh and the Freehand bridge --

    def test_a_native_payload_is_one_path_whatever_else_it_carries(self):
        blocked = self.secrets({"tool_name": "Read", "tool_input": {"file_path": "/x/.env"}})
        self.assertEqual(2, blocked.returncode)
        self.assertTrue(blocked.stderr.startswith("BLOCKED: Secrets file access denied: /x/.env\n"))
        other = self.secrets({"tool_name": "Read", "tool_input": {"file_path": "/x/a.md", "file_paths": ["/x/.env"]}})
        self.assertEqual((0, ""), (other.returncode, other.stderr))

    def test_freehand_guard_starts_do_not_grow_with_the_number_of_words(self):
        # A handler per word must fail this.
        self.assertEqual(0, self.freehand("echo one two").returncode)
        few = (self.count("bash"), self.count("jq"))
        self.assertEqual(0, self.freehand("echo " + " ".join(f"w{n}" for n in range(40))).returncode)
        self.assertEqual(few, (self.count("bash"), self.count("jq")))

    def test_freehand_reports_the_first_protected_word(self):
        for command, word, pattern in (
                ("cat notes.md /x/.env id_rsa", "/x/.env", r"\.env$"),
                ("cat 'my keys/server.pem' b", "my keys/server.pem", r"\.pem$"),
                ("cat 'a\nb.key'", "a\nb.key", r"\.key$"),
                ("cat 'x.env\n\n'", "x.env", r"\.env$"),
                ("cat -n -- -e id_rsa", "id_rsa", "id_rsa"),
                ("cat '\\tid_rsa'", "\\tid_rsa", "id_rsa")):
            with self.subTest(command):
                done = self.freehand(command)
                self.assertEqual(2, done.returncode, done.stderr)
                self.assertTrue(done.stderr.startswith(
                    f"BLOCKED: Secrets file access denied: {word}\nPattern matched: {pattern}\n"), done.stderr)

    def test_a_costly_word_never_costs_another_word_its_denial(self):
        # The bridge allows on a timeout, so work on one word must not delay the verdict on another.
        costly = "'" + "\n" * 20000 + "'"
        for command in (f"cat .env {costly}", f"cat {costly} .env"):
            with self.subTest(command[:9]):
                done = self.freehand(command)
                self.assertEqual((2, "BLOCKED: Secrets file access denied: .env"),
                                 (done.returncode, done.stderr.split("\n")[0]))

    def test_freehand_allows_what_it_allowed(self):
        for command in ("", "true", "cat 'unterminated .env", "echo env .environment", "ls '' ''",
                        " ".join(f"w{n}" for n in range(64)) + " id_rsa"):
            with self.subTest(command[:30]):
                done = self.freehand(command)
                self.assertEqual((0, ""), (done.returncode, done.stderr))
        self.assertEqual(0, self.freehand("cat id_rsa", CLAUDE_ALLOW_SECRETS="1").returncode)

    def test_freehand_policy_comes_before_the_secret_check(self):
        done = self.freehand("git reset --hard id_rsa")
        self.assertEqual(2, done.returncode)
        self.assertIn("[destructive-git]", done.stderr)
        self.assertNotIn("Secrets file", done.stderr)


if __name__ == "__main__":
    unittest.main()
