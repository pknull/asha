"""Check the installed source instructions at the RP delegation seam."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

from tests.python.test_search_daemon import note


ROOT = Path(__file__).resolve().parents[2]
RP = ROOT / "plugins/rp"
sys.path.insert(0, str(RP / "tools"))

import rp_gate
from search_index import load_roots
from search_mcp import SearchTools
from search_watch import run_writer


class SearchRpContractTest(unittest.TestCase):
    def test_lookup_agents_keep_haiku_and_only_return_bounded_sourced_digests(self):
        for name in ("world-lookup", "timeline-search"):
            with self.subTest(agent=name):
                source = (RP / f"agents/{name}.md").read_text()
                self.assertIn("model: haiku", source)
                self.assertIn("mcp__asha-search__*", source)
                self.assertIn("3,200 UTF-8 bytes", source)
                self.assertIn("one hop", source)
                self.assertIn("verbatim", source)
                self.assertIn("fallback", source.lower())
        self.assertIn("recent", (RP / "agents/timeline-search.md").read_text())
        self.assertIn("DAY SUMMARY", (RP / "agents/timeline-search.md").read_text())

    def test_turn_batches_delegates_and_keeps_direct_brief_notes_and_quote_gate(self):
        gm = (RP / "agents/roleplay-gm.md").read_text()
        self.assertIn("\ntools: Task, Read\n", gm)
        self.assertNotIn("every Read and Grep", gm)
        turn = (RP / "commands/turn.md").read_text()
        drafting = turn.split("# 3a. Spawn", 1)[1].split("# 3b. Lint", 1)[0]
        for contract in ("world-lookup", "timeline-search", "parallel", "directly",
                         "verbatim", "priced stake"):
            self.assertIn(contract, drafting)
        self.assertNotIn("one Grep per file", drafting)
        self.assertIn("DAY SUMMARY", turn)

    def test_gm_batches_and_waits_for_every_spawn_before_drafting(self):
        gm = (RP / "agents/roleplay-gm.md").read_text()
        self.assertIn("## Collecting Agent Results", gm)
        collection = gm.split("## Collecting Agent Results", 1)[1].split("# Synthesis Protocol", 1)[0]
        self.assertIn("lookups included", collection)
        self.assertIn("Draft nothing until every result or digest has returned or failed", collection)
        self.assertIn("lookups and character spawns in one message", gm)
        handback = gm.split("**Your one report.**", 1)[1].split("\n\n", 1)[0]
        self.assertIn("after every agent result or digest has returned or failed", handback)
        turn = (RP / "commands/turn.md").read_text()
        self.assertIn("lookups and character spawns in one message", turn)
        self.assertIn("Draft nothing until every result or digest has returned or failed", turn)

    def test_lookup_digest_uses_absolute_nested_bundle_hit_verified_by_quote_gate(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp)
            bundle = project / "Canon"
            source = bundle / "places" / "gate.md"
            source.parent.mkdir(parents=True)
            wording = "Crossing the tollgate costs three copper."
            source.write_text(note("Tollgate", wording))
            config = project / "search.json"
            config.write_text(json.dumps({"roots": [{"name": "lore", "kind": "canon", "path": str(bundle)}]}))
            index = project / "cache/index.sqlite3"
            run_writer(load_roots(config), index, rebuild=True)
            hit, = SearchTools(config, index).search(text="tollgate", kind="canon", project=str(project))["hits"]
            self.assertEqual(hit["path"], "places/gate.md")
            self.assertEqual(hit["file"], str(source))
            for field, verified in (("file", 1), ("path", 0)):
                entry = {"claim": "price of crossing", "file": hit[field], "quote": wording}
                report = rp_gate.source_quotes({}, project, entries=[entry])
                self.assertEqual(report["verified"], verified, report)
        for agent in ("world-lookup", "timeline-search"):
            with self.subTest(agent=agent):
                instructions = (RP / f"agents/{agent}.md").read_text()
                sources = instructions.split("- **Sources**.", 1)[1].split("- **Quotes**.", 1)[0]
                self.assertIn("Copy each hit's absolute `file` value verbatim", sources)
                self.assertNotIn("Prefer project-relative", sources)

    def test_release_notes_and_native_config_documentation(self):
        changelog = (ROOT / "CHANGELOG.md").read_text()
        for version in ("search 0.2.0", "rp 0.9.0"):
            with self.subTest(version=version):
                self.assertIn(f"## Unreleased — {version}", changelog.splitlines())
        search = (ROOT / "plugins/search/README.md").read_text()
        self.assertIn("never writes the database", search)
        self.assertIn("empty WAL sidecars", search)
        enforcement = (ROOT / "docs/harness-enforcement.md").read_text()
        self.assertIn("`codex mcp add`", enforcement)
        self.assertIn("`codex mcp remove`", enforcement)
        claude = (ROOT / "CLAUDE.md").read_text()
        self.assertIn("native MCP commands", claude)
