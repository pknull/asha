#!/usr/bin/env python3
"""Fail when a plugin primitive names a bundled file that will not resolve once installed.

Installed topology (CLAUDE.md, plugin rule 8):
- A skill directory is linked whole, so a relative path in any Markdown file under
  skills/<name>/ must resolve from that file's directory or from the skill root.
- Agents and commands are installed as single files, so they may name plugin files
  only as `$ASHA_ROOT/plugins/...`, or name another skill by its name.
- A path written as another skill's ("`rpg-dice`'s `scripts/roll.py`", "the
  `rpg-dice` skill's ...") must exist inside that skill.
- Every `$ASHA_ROOT/plugins/...` path must exist in the repository.

Prints file:line: path for each failure; exit 1 if any.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

FOLDERS = r"(?:modules|tools|recipes|templates|references|scripts|skills|agents|hooks|assets)"
RELATIVE = re.compile(rf"(?<![\w$./-])((?:\.\./)*{FOLDERS}/[A-Za-z0-9_./-]*[A-Za-z0-9_-]\.[A-Za-z0-9]+)")
ROOTED = re.compile(r"\$\{?ASHA_ROOT\}?/(plugins/[A-Za-z0-9_./-]*[A-Za-z0-9_-])")
SKILL_NAME = re.compile(r"`([a-z0-9]+(?:-[a-z0-9]+)+)`")

# Illustrative paths that name no real file. Keep each entry justified.
ALLOWED = {
    # skill-creator explains bundled-resource folders with invented examples.
    ("plugins/session/skills/skill-creator/SKILL.md", "scripts/rotate_pdf.py"),
    ("plugins/session/skills/skill-creator/SKILL.md", "references/finance.md"),
    ("plugins/session/skills/skill-creator/SKILL.md", "references/mnda.md"),
    ("plugins/session/skills/skill-creator/SKILL.md", "references/policies.md"),
    ("plugins/session/skills/skill-creator/SKILL.md", "references/api_docs.md"),
    ("plugins/session/skills/skill-creator/SKILL.md", "references/schema.md"),
    ("plugins/session/skills/skill-creator/SKILL.md", "assets/logo.png"),
    ("plugins/session/skills/skill-creator/SKILL.md", "assets/slides.pptx"),
    ("plugins/session/skills/skill-creator/SKILL.md", "assets/font.ttf"),
    # Runs inside the Corkboard checkout after `cd "$CORKBOARD_HOME"`.
    ("plugins/admin/skills/corkboard-create/SKILL.md", "tools/dev_provider.py"),
}


def skill_names(root: Path) -> dict[str, Path]:
    names = {}
    for skill_md in root.glob("plugins/*/skills/*/SKILL.md"):
        match = re.search(r"^name:\s*['\"]?([^'\"\n]+)", skill_md.read_text(encoding="utf-8"), re.M)
        if match:
            names[match.group(1).strip()] = skill_md.parent
    return names


def check(root: Path) -> list[str]:
    names = skill_names(root)
    failures = []
    files = sorted(
        [*root.glob("plugins/*/agents/*.md"), *root.glob("plugins/*/commands/*.md"),
         *root.glob("plugins/*/skills/*/**/*.md")]
    )
    for path in files:
        rel = path.relative_to(root).as_posix()
        parts = path.relative_to(root).parts
        skill_root = root.joinpath(*parts[:4]) if parts[2] == "skills" else None
        lines = path.read_text(encoding="utf-8").splitlines()
        for number, line in enumerate(lines, 1):
            for match in ROOTED.finditer(line):
                if not (root / match.group(1)).exists():
                    failures.append(f"{rel}:{number}: $ASHA_ROOT/{match.group(1)}")
            start = number - 1
            while start > 0 and lines[start - 1].strip():
                start -= 1
            context = " ".join(lines[start:number])  # the paragraph so far
            for match in RELATIVE.finditer(line):
                target = match.group(1)
                if (rel, target) in ALLOWED:
                    continue
                if skill_root and ((path.parent / target).exists() or (skill_root / target).exists()):
                    continue
                owners = [names[n] for n in SKILL_NAME.findall(context) if n in names]
                if any((owner / target).exists() for owner in owners):
                    continue
                failures.append(f"{rel}:{number}: {target}")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    failures = check(parser.parse_args(argv).root.resolve())
    for failure in failures:
        print(failure)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
