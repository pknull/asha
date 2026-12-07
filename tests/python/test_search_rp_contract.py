"""Check the installed source instructions at the RP delegation seam."""

from pathlib import Path
import unittest


RP = Path(__file__).resolve().parents[2] / "plugins/rp"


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
