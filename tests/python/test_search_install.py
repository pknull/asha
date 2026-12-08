"""Install, inspect and remove the search MCP registration under isolated homes."""

from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import tomllib
import unittest


ROOT = Path(__file__).resolve().parents[2]
KEY = "asha-search"


class SearchInstallTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        self.claude = home / ".claude/.claude.json"
        self.codex = home / ".codex/config.toml"
        self.codex.parent.mkdir()
        settings = home / ".claude/settings.json"
        settings.parent.mkdir()
        settings.write_text("{}")
        self.claude.write_text('{"projects":{"example":{"trusted":true}},"note":"café"}\n')
        self.codex.write_text('# leave this comment\n[features]\nhooks = false\n')
        self.bin = home / "bin"
        self.bin.mkdir()
        for harness in ("claude", "codex"):
            executable = self.bin / harness
            shutil.copyfile(ROOT / "tests/fixtures/search-mcp-cli.py", executable)
            executable.chmod(0o700)
        self.log = home / "native-calls.jsonl"
        self.env = {
            "PATH": f"{self.bin}:{os.environ['PATH']}", "HOME": str(home), "LANG": "C.UTF-8",
            "ASHA_HOME": str(home / "asha"), "ASHA_CONFIG": str(home / "asha/config.json"),
            "ASHA_ROOT": str(home / "root"), "XDG_CONFIG_HOME": str(home / "config"),
            "XDG_CACHE_HOME": str(home / "cache"), "CODEX_HOME": str(self.codex.parent),
            "CLAUDE_CONFIG_DIR": str(self.claude.parent), "SEARCH_CLI_LOG": str(self.log),
            "PYTHONDONTWRITEBYTECODE": "1",
        }

    def asha(self, *args, check=True, cwd=ROOT):
        return subprocess.run([str(ROOT / "bin/asha"), *args], cwd=cwd, env=self.env,
                              text=True, capture_output=True, check=check, timeout=100)

    def cli(self, harness, *args):
        return subprocess.run([str(self.bin / harness), *args], cwd=ROOT, env=self.env,
                              text=True, capture_output=True, check=True, timeout=5)

    def registration(self, action, harness, *, check=True):
        config = self.claude if harness == "claude" else self.codex
        receipt = config.with_name(".asha-search-mcp.json")
        return subprocess.run(
            ["python3", "-B", str(ROOT / "lib/search_mcp_registration.py"), action, harness,
             config, receipt, ROOT / "plugins/search/tools/search_mcp.py",
             Path(self.env["ASHA_HOME"]) / "search.json", Path(self.env["XDG_CACHE_HOME"]) / "asha/search/index.sqlite3"],
            cwd=ROOT, env=self.env, text=True, capture_output=True, check=check, timeout=10,
        )

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def native(self, harness):
        if harness == "claude":
            return json.loads(self.claude.read_text()).get("mcpServers", {})
        return tomllib.loads(self.codex.read_text()).get("mcp_servers", {})

    def test_round_trip_idempotence_dry_run_and_source_entrypoint(self):
        self.asha("install", "both", "--only", "rp", "--dry-run")
        self.assertFalse(self.native("claude"))
        self.assertFalse(self.native("codex"))
        self.asha("install", "both", "--only", "rp")
        for harness in ("claude", "codex"):
            entry = self.native(harness)[KEY]
            self.assertEqual(entry["command"], "python3")
            self.assertEqual(entry["args"][1], str(ROOT / "plugins/search/tools/search_mcp.py"))
            wire = '{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n'
            reply = subprocess.run([entry["command"], *entry["args"]], env=self.env, text=True,
                                   input=wire, capture_output=True, check=True, timeout=5)
            self.assertEqual(len(json.loads(reply.stdout)["result"]["tools"]), 3)
        registered = self.claude.read_bytes(), self.codex.read_bytes()
        self.asha("install", "both", "--only", "rp")
        self.assertEqual((self.claude.read_bytes(), self.codex.read_bytes()), registered)
        self.asha("uninstall", "both", "--dry-run")
        self.assertEqual((self.claude.read_bytes(), self.codex.read_bytes()), registered)
        self.asha("uninstall", "both")
        self.assertFalse(self.native("claude"))
        self.assertFalse(self.native("codex"))
        # JSON text keeps false/0 and 1/1.0 apart, which == does not.
        typed = lambda doc: json.dumps(doc, sort_keys=True, default=repr)
        self.assertEqual(typed(json.loads(self.claude.read_text())), typed({
            "projects": {"example": {"trusted": True}}, "note": "café",
        }))
        # Codex owns the layout and comments of config.toml: hold values, not bytes.
        self.assertEqual(typed(tomllib.loads(self.codex.read_text())), typed({"features": {"hooks": False}}))

    def test_foreign_same_name_survives_force_and_uninstall(self):
        self.claude.write_text('{"mcpServers":{"asha-search":{"type":"http","url":"https://example.invalid"}}}\n')
        self.codex.write_text('mcp_servers = { "asha-search" = { command = "foreign" } }\n')
        foreign = self.claude.read_bytes(), self.codex.read_bytes()
        self.asha("install", "both", "--only", "rp", "--force")
        self.assertEqual((self.claude.read_bytes(), self.codex.read_bytes()), foreign)
        self.asha("uninstall", "both")
        self.assertEqual((self.claude.read_bytes(), self.codex.read_bytes()), foreign)

    def test_edited_entry_survives_uninstall(self):
        self.asha("install", "both", "--only", "rp")
        data = json.loads(self.claude.read_text())
        self.assertIn(KEY, data.get("mcpServers", {}))
        data["mcpServers"][KEY]["command"] = "foreign"
        self.claude.write_text(json.dumps(data))
        self.codex.write_text(self.codex.read_text().replace('command = "python3"', 'command = "foreign"'))
        drifted = self.claude.read_bytes(), self.codex.read_bytes()
        self.asha("uninstall", "both")
        self.assertEqual((self.claude.read_bytes(), self.codex.read_bytes()), drifted)

    def test_changed_arguments_are_user_managed(self):
        for harness, config in (("claude", self.claude), ("codex", self.codex)):
            with self.subTest(harness=harness):
                self.registration("install", harness)
                config.write_text(config.read_text().replace('"--index"', '"--other"'))
                drifted = config.read_bytes()
                result = self.registration("check", harness, check=False)
                self.assertEqual(result.returncode, 1)
                self.assertIn("registration changed or user-managed", result.stderr)
                for action in ("install", "uninstall"):
                    result = self.registration(action, harness)
                    self.assertIn("user-managed search MCP entry preserved", result.stdout)
                    self.assertEqual(config.read_bytes(), drifted)

    def test_existing_registration_matches_with_extra_native_fields(self):
        for harness in ("claude", "codex"):
            self.registration("install", harness)
        self.env["SEARCH_CLI_EXTRA_FIELDS"] = "1"
        data = json.loads(self.claude.read_text())
        data["mcpServers"][KEY]["alwaysLoad"] = False
        self.claude.write_text(json.dumps(data))

        for harness, config in (("claude", self.claude), ("codex", self.codex)):
            with self.subTest(harness=harness):
                receipt = config.with_name(".asha-search-mcp.json")
                before = config.read_bytes(), receipt.read_bytes()
                for action in ("check", "install"):
                    self.assertIn("registration matches", self.registration(action, harness).stdout)
                self.assertEqual((config.read_bytes(), receipt.read_bytes()), before)
                self.assertIn("removed search MCP registration", self.registration("uninstall", harness).stdout)
                self.assertNotIn(KEY, self.native(harness))
                self.assertFalse(receipt.exists())

    def test_fresh_install_accepts_extra_native_fields(self):
        self.env["SEARCH_CLI_EXTRA_FIELDS"] = "1"
        for harness in ("claude", "codex"):
            with self.subTest(harness=harness):
                self.assertIn("registered search MCP", self.registration("install", harness).stdout)
                self.assertIn("registration matches", self.registration("check", harness).stdout)

    def test_legacy_codex_receipt_still_owns_the_entry(self):
        self.registration("install", "codex")
        receipt = self.codex.with_name(".asha-search-mcp.json")
        data = json.loads(receipt.read_text())
        data["entry"] = self.native("codex")[KEY]
        receipt.write_text(json.dumps(data))
        self.env["SEARCH_CLI_EXTRA_FIELDS"] = "1"
        for action in ("check", "install"):
            self.assertIn("registration matches", self.registration(action, "codex").stdout)
        self.assertIn("removed search MCP registration", self.registration("uninstall", "codex").stdout)
        self.assertNotIn(KEY, self.native("codex"))
        self.assertFalse(receipt.exists())

    def test_codex_owns_entry_after_native_config_edits(self):
        self.asha("install", "codex", "--only", "search")
        self.cli("codex", "features", "enable", "hooks")
        self.cli("codex", "mcp", "add", "other", "--", "/bin/echo", "hi")
        doctor = self.asha("doctor", "codex", check=False)
        search_checks = [line for line in doctor.stdout.splitlines() if "[codex] search MCP" in line]
        self.assertIn("PASS  [codex] search MCP registration matches", search_checks)
        self.asha("uninstall", "codex")
        self.assertEqual(self.native("codex"), {"other": {"command": "/bin/echo", "args": ["hi"]}})
        self.asha("install", "codex", "--only", "search")
        self.assertIn("registration matches", self.registration("check", "codex").stdout)
        self.assertTrue(tomllib.loads(self.codex.read_text())["features"]["hooks"])
        self.assertIn(["codex", "mcp", "get", KEY, "--json"], self.calls())
        self.assertIn(["codex", "mcp", "remove", KEY], self.calls())
        self.assertTrue(any(call[:5] == ["codex", "mcp", "add", KEY, "--"] for call in self.calls()))

    def test_claude_uses_user_scope_cli(self):
        self.registration("install", "claude")
        self.assertIn("registration matches", self.registration("check", "claude").stdout)
        self.registration("uninstall", "claude")
        self.assertIn("café", self.claude.read_text())
        self.assertIn(["claude", "mcp", "get", KEY], self.calls())
        self.assertIn(["claude", "mcp", "remove", "--scope", "user", KEY], self.calls())
        self.assertTrue(any(call[:7] == ["claude", "mcp", "add", "--scope", "user", KEY, "--"]
                            for call in self.calls()))

    def test_receipt_covers_cli_interruption_before_and_after_publication(self):
        for harness, config in (("codex", self.codex), ("claude", self.claude)):
            receipt = config.with_name(".asha-search-mcp.json")
            for when in ("before", "after"):
                with self.subTest(harness=harness, when=when):
                    self.env["SEARCH_CLI_INTERRUPT"] = when
                    result = self.registration("install", harness, check=False)
                    self.assertNotEqual(result.returncode, 0, (result.stdout, result.stderr))
                    self.assertTrue(receipt.is_file(), "native CLI ran before Asha published the receipt")
                    self.assertTrue(json.loads(receipt.read_text())["entry"])
                    self.assertEqual(KEY in self.native(harness), when == "after")
                    self.env.pop("SEARCH_CLI_INTERRUPT")
                    report = self.registration("check", harness, check=False)
                    self.assertIn("registration matches" if when == "after" else "not registered",
                                  report.stdout + report.stderr)
                    self.registration("install", harness)
                    self.assertIn("registration matches", self.registration("check", harness).stdout)
                    self.registration("uninstall", harness)
                    self.assertFalse(receipt.exists())

    def test_doctor_reports_intentionally_absent_search_at_info_level(self):
        self.asha("install", "both", "--only", "code")
        for harness in ("claude", "codex"):
            with self.subTest(harness=harness):
                doctor = self.asha("doctor", harness, check=False)
                search_checks = [line for line in doctor.stdout.splitlines() if f"[{harness}] search MCP" in line]
                self.assertEqual(search_checks, [f"INFO  [{harness}] search MCP not registered"])

    def test_doctor_checks_search_schema_once_and_reports_restart(self):
        def assert_status(expected, *, target="copilot", returncode=0):
            doctor = self.asha("doctor", target, check=False, cwd=self.env["HOME"])
            checks = [line for line in doctor.stdout.splitlines() if "  search index " in line]
            self.assertEqual(checks, [expected], doctor.stdout + doctor.stderr)
            self.assertEqual(doctor.returncode, returncode, doctor.stdout + doctor.stderr)

        config = Path(self.env["ASHA_HOME"]) / "search.json"
        config.parent.mkdir()
        for name in ("soul", "voice", "keeper"):
            (config.parent / f"{name}.md").write_text(f"# {name.title()} fixture\n")
        assert_status("INFO  search index not configured (no search.json)")
        root = Path(self.env["HOME"]) / "notes"
        root.mkdir()
        config.write_text(json.dumps({"roots": [{"name": "notes", "kind": "canon", "path": str(root)}]}))
        assert_status("INFO  search index absent")

        rebuilt = subprocess.run(["python3", str(ROOT / "plugins/search/tools/search.py"), "rebuild"],
                                 env=self.env, text=True, capture_output=True, check=True, timeout=10)
        current = json.loads(rebuilt.stdout)["schema_version"]
        assert_status(f"PASS  search index schema version {current} matches")

        index = Path(self.env["XDG_CACHE_HOME"]) / "asha/search/index.sqlite3"
        stale = current - 1
        with closing(sqlite3.connect(index)) as db:
            db.execute(f"PRAGMA user_version = {stale}")
        mismatch = (f"FAIL  search index schema mismatch (index {stale}, expected {current}) — "
                    "restart the writer: systemctl --user restart asha-search")
        assert_status(mismatch, returncode=1)
        assert_status(mismatch, target="all", returncode=1)

        with closing(sqlite3.connect(index)) as db:
            db.execute("PRAGMA application_id = 0")
        assert_status("WARN  search index status failed (database is not an Asha search index)")

    def test_absent_native_cli_leaves_native_config_and_receipt_alone(self):
        self.env["PATH"] = str(self.bin)
        (self.bin / "python3").symlink_to(shutil.which("python3"))
        for harness, config in (("claude", self.claude), ("codex", self.codex)):
            with self.subTest(harness=harness):
                (self.bin / harness).unlink()
                before = config.read_bytes()
                for action in ("install", "check", "uninstall"):
                    result = self.registration(action, harness)
                    self.assertEqual(result.stdout.strip(), f"[{harness}] search MCP not registered (native CLI unavailable)")
                self.assertEqual(config.read_bytes(), before)
                self.assertFalse(config.with_name(".asha-search-mcp.json").exists())

    def test_absent_native_cli_fails_check_and_uninstall_with_receipt(self):
        path = self.env["PATH"]
        (self.bin / "python3").symlink_to(shutil.which("python3"))
        for harness, config in (("claude", self.claude), ("codex", self.codex)):
            with self.subTest(harness=harness):
                self.registration("install", harness)
                receipt = config.with_name(".asha-search-mcp.json")
                before = config.read_bytes(), receipt.read_bytes()
                (self.bin / harness).unlink()
                self.env["PATH"] = str(self.bin)
                install = self.registration("install", harness)
                self.assertIn("search MCP not registered (native CLI unavailable)", install.stdout)
                message = f"[{harness}] search MCP: registered by Asha; native CLI unavailable"
                for action, detail in (("check", " to verify"), ("uninstall", ", entry left in place")):
                    result = self.registration(action, harness, check=False)
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stderr.strip(), message + detail)
                self.assertEqual((config.read_bytes(), receipt.read_bytes()), before)

                self.env["PATH"] = path
                self.env[f"ASHA_{harness.upper()}_CMD"] = str(self.bin / harness)
                doctor = self.asha("doctor", harness, check=False)
                self.assertEqual(doctor.returncode, 1)
                self.assertIn(f"FAIL  {message} to verify", doctor.stdout.splitlines())
