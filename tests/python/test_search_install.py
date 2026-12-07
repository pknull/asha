"""Install, inspect and remove the search MCP registration under isolated homes."""

import json
import os
from pathlib import Path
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
        self.claude = home / ".claude.json"
        self.codex = home / ".codex/config.toml"
        self.codex.parent.mkdir()
        settings = home / ".claude/settings.json"
        settings.parent.mkdir()
        settings.write_text("{}")
        self.claude.write_text('{"projects":{"example":{"trusted":true}}}\n')
        self.codex.write_text('# leave this comment\n[features]\nhooks = false\n')
        self.env = {
            "PATH": os.environ["PATH"], "HOME": str(home), "LANG": "C.UTF-8",
            "ASHA_HOME": str(home / "asha"), "ASHA_CONFIG": str(home / "asha/config.json"),
            "ASHA_ROOT": str(home / "root"), "XDG_CONFIG_HOME": str(home / "config"),
            "XDG_CACHE_HOME": str(home / "cache"), "CODEX_HOME": str(self.codex.parent),
            "PYTHONDONTWRITEBYTECODE": "1",
        }

    def asha(self, *args):
        return subprocess.run([str(ROOT / "bin/asha"), *args], cwd=ROOT, env=self.env,
                              text=True, capture_output=True, check=True, timeout=100)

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
        self.assertEqual(json.loads(self.claude.read_text()), {"projects": {"example": {"trusted": True}}})
        self.assertEqual(self.codex.read_text(), '# leave this comment\n[features]\nhooks = false\n')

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
