"""Tests for the image-headshot skill (plugins/image/skills/headshot).

These tests guard the skill text: the route rule, the style-file contract,
the slots, and that no particular person is written into the skill.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import yaml

SKILL = Path(__file__).parents[2] / "plugins" / "image" / "skills" / "headshot"
STYLES = SKILL / "references"

STYLE_SECTIONS = [
    "Goal",
    "Composition and camera",
    "Lighting",
    "Background",
    "Expression",
    "Wardrobe",
    "Grade",
    "Constraints",
    "Output",
    "Checks",
]

# A subject is a slot filled per job, never a person written into the skill.
GENDERED = re.compile(r"\b(he|him|his|himself|she|her|hers|herself|man|woman|men|women)\b", re.I)
SLOT = re.compile(r"\{([a-z_]+)\}")


class SkillTextTests(unittest.TestCase):
    MACHINE_SPECIFIC = ("/home/", "/Users/", "C:\\", "~/Code", "127.0.0.1")

    def setUp(self):
        text = (SKILL / "SKILL.md").read_text()
        _, front, self.body = text.split("---", 2)
        self.front = yaml.safe_load(front)

    def test_frontmatter_has_only_name_and_description(self):
        self.assertEqual(set(self.front), {"name", "description"})
        self.assertEqual(self.front["name"], "image-headshot")
        self.assertRegex(self.front["description"], r"(?:^|[.;!?]\s+)Use when\b")
        self.assertLessEqual(len(self.front["description"]), 1024)

    def test_routes_to_an_edit_model_never_to_local_text_to_image(self):
        self.assertIn("`image-fal`", self.body)
        self.assertRegex(self.body, r"\*\*Not `image-generation`\.\*\*")
        self.assertIn("Text-only generation cannot keep a face", self.body)

    def test_every_style_is_named_in_skill_md(self):
        styles = sorted(STYLES.glob("*.md"))
        self.assertTrue(styles, "no style file")
        for path in styles:
            self.assertIn(f"references/{path.name}", self.body, path.name)

    def test_every_style_has_the_section_contract(self):
        for path in sorted(STYLES.glob("*.md")):
            heads = re.findall(r"^## (.+)$", path.read_text(), re.M)
            self.assertEqual(heads, STYLE_SECTIONS, path.name)

    def test_every_slot_is_defined_in_skill_md(self):
        defined = set(re.findall(r"^\s*\| `\{([a-z_]+)\}` \|", self.body, re.M))
        self.assertEqual(defined, {"subject", "keep", "expression", "wardrobe"})
        for path in sorted(SKILL.rglob("*.md")):
            for slot in SLOT.findall(path.read_text()):
                self.assertIn(slot, defined, f"{path.relative_to(SKILL)} uses undefined {{{slot}}}")

    def test_no_person_is_written_into_the_skill(self):
        for path in sorted(SKILL.rglob("*.md")):
            found = GENDERED.findall(path.read_text())
            self.assertEqual(found, [], f"{path.relative_to(SKILL)} names a gendered subject")

    def test_no_machine_specifics(self):
        for path in sorted(SKILL.rglob("*.md")):
            text = path.read_text()
            for needle in self.MACHINE_SPECIFIC:
                self.assertNotIn(needle, text, f"{path.relative_to(SKILL)} mentions {needle!r}")

    def test_relative_links_resolve(self):
        for path in sorted(SKILL.rglob("*.md")):
            for file in re.findall(r"\]\(([^)#\s]+\.md)(?:#[^)]+)?\)", path.read_text()):
                self.assertTrue((path.parent / file).resolve().is_file(), f"{path.name} links to missing {file}")


if __name__ == "__main__":
    unittest.main()
