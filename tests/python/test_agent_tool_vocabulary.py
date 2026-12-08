"""validate-plugins Test 2c accepts well-formed MCP tool names and nothing looser."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


REPO_ROOT = Path(__file__).resolve().parents[2]

ACCEPTED = (
    "Read",
    "ToolSearch",
    "mcp__asha-search__*",
    "mcp__asha-search__search",
    "mcp__claude_ai_Docs__create_page",
    "mcp___server__search",
    "mcp___server__tool",
    "mcp__my__server__search",
    "mcp__server___tool",
    "mcp__server__tool__extra",
)

REJECTED = (
    "Bogus",
    "mcp__bad",
    "mcp____x",
    "mcp__",
    "mcp__server__",
    "mcp__*",
    "mcp__*__tool",
    "mcp__server__tool*",
    "mcp__server__**",
    "mcp__ser ver__tool",
    "xmcp__server__tool",
    "mcp__server__tool\n",
)


def _agent(name: str, tools: str) -> str:
    return f"---\nname: {name}\ndescription: Probe agent.\ntools: {tools}\n---\n\nProbe.\n"


class AgentToolVocabularyTest(unittest.TestCase):
    def test_test_2c_rejects_each_malformed_name_and_accepts_well_formed_ones(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for relative in ("tests/validate-plugins.sh", "harnesses/capabilities.json",
                             "namespaces.json"):
                (root / relative).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(REPO_ROOT / relative, root / relative)
            agents = root / "plugins/probe/agents"
            agents.mkdir(parents=True)
            (agents / "good.md").write_text(_agent("good", ", ".join(ACCEPTED)))
            for number, tool in enumerate(REJECTED):
                name = f"bad-{number}"
                (agents / f"{name}.md").write_text(_agent(name, json.dumps([tool])))

            # The scratch tree is not a whole repository, so later checks fail;
            # only the Test 2c section is under test.
            run = subprocess.run(
                ["bash", str(root / "tests/validate-plugins.sh")],
                capture_output=True, text=True, timeout=120,
            )

        self.assertIn("Test 2c:", run.stdout, run.stdout + run.stderr)
        self.assertIn("Test 2d:", run.stdout, run.stdout + run.stderr)
        section = run.stdout.split("Test 2c:", 1)[1].split("Test 2d:", 1)[0]
        for number, tool in enumerate(REJECTED):
            with self.subTest(rejected=tool):
                self.assertIn(f"plugins/probe/agents/bad-{number}.md: unknown tool(s): ", section)
        self.assertNotIn("good.md", section)


if __name__ == "__main__":
    unittest.main()
