"""Read search records using the RP and OKF source formats."""

from __future__ import annotations

import sys
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

PLUGIN_DIR = Path(__file__).resolve().parents[2]
for source in ("rp", "okf"):
    sys.path.insert(0, str(PLUGIN_DIR / source / "tools"))

import rp_gate
import rp_scene
from okf_io import is_excluded, read_scalars, split_frontmatter
from okf_links import Resolver, decode_target, wikilinks
from okf_common import extract_links, is_external, path_part


class IncompleteRecord(ValueError):
    """Bytes do not describe a complete indexable record."""


def scene_numbers(name):
    if not fnmatchcase(name, rp_scene.SCENE_GLOB):
        return None
    try:
        _, raw_day, _, raw_scene, _, raw_part = name[:-3].split("-")
        day = None if raw_day == "none" else int(raw_day)
        scene, part = int(raw_scene), int(raw_part)
    except ValueError:
        return None
    if rp_scene.scene_name(day, scene, part) == name:
        return day, scene, part
    return None


def rp_file(path, root):
    return path.parent == root and (path.name == rp_scene.STATE_NAME or scene_numbers(path.name) is not None)


def live_lines(text):
    lines = text.splitlines()
    struck = {line for start, end in rp_gate.struck_spans(lines) for line in range(start, end)}
    return [line for i, line in enumerate(lines) if i not in struck]


def scene_units(text):
    """Return live lines and RP beat units, with struck drafts removed first."""
    live = live_lines(text)
    return live, rp_gate._beat_units(live, rp_gate._body_start(live), rp_gate._footer_start(live))


def anchor(fields):
    return {"place": fields.get("place"), "time": fields["scene"], "location": fields["location"]}


def rp_record(path, text):
    frontmatter, body = split_frontmatter(text)
    data = rp_gate.parse_yaml(frontmatter) if frontmatter else {}
    if path.name == rp_scene.STATE_NAME:
        if not frontmatter or not text.endswith("\n"):
            raise IncompleteRecord("incomplete campaign state")
        metadata = {"day": None, "scene": None, "part": None, "beat_range": None,
                    "first_anchor": None, "last_anchor": None, "frontmatter": data}
        return metadata, "\n".join(live_lines(body)), "", "", frontmatter, []

    day, scene, part = scene_numbers(path.name)
    if not text.endswith("\n") or text.startswith("---") and frontmatter is None:
        raise IncompleteRecord("incomplete scene part")
    lines, units = scene_units(text)
    metadata = {"day": day, "scene": scene, "part": part, "beat_range": None,
                "first_anchor": None, "last_anchor": None, "frontmatter": data}
    if not units:
        # The gate can create an empty continuation, move a correction into it,
        # or strike its sole beat. The matching scene header identifies the part.
        if not isinstance(data, dict) or (data.get("log_day"), data.get("scene_id"),
                                          data.get("scene_part")) != (day, scene, part):
            raise IncompleteRecord("scene part without a beat or matching header")
    else:
        fields = [rp_gate._scene_anchor(lines, unit) for unit in units]
        if any(not all(entry.get(key) for key in ("scene", "location", "present")) for entry in fields):
            raise IncompleteRecord("beat missing its closing anchor")
        metadata.update(beat_range=[units[0]["beat"], units[-1]["beat"]],
                        first_anchor=anchor(fields[0]), last_anchor=anchor(fields[-1]))
    beats = [(int(unit["beat"]), "\n".join(lines[unit["start"] - 1:unit["end"]])) for unit in units]
    if any(number >= 2**63 for number, _ in beats):
        raise IncompleteRecord("beat number outside SQLite integer range")
    body = "\n".join(live_lines(body) if frontmatter is not None else lines)
    return metadata, body, "", "", "", beats


def canon_links(root, resolver, path, body):
    resolved, unresolved = set(), set()
    for name, target, problem in resolver.link_entries(path, body):
        if target is not None and target in resolver.admitted:
            resolved.add(target.relative_to(root).as_posix())
        elif target is not None:
            unresolved.add((name, "excluded"))
        elif problem:
            unresolved.add((name, problem.kind))
    return {"resolved": sorted(resolved),
            "unresolved": [{"target": name, "kind": kind} for name, kind in sorted(unresolved)]}


def link_keys(body, grammar):
    """Conservative dependency keys, including missing and ambiguous targets."""
    for raw in extract_links(body):
        if not is_external(raw) and not raw.startswith("#"):
            target = decode_target(path_part(raw))
            if target.endswith(".md"):
                yield PurePosixPath(target).stem.lower()
    if grammar == "obsidian":
        for raw, _ in wikilinks(body):
            name = raw.strip().rstrip("\\")
            if name.lower().endswith(".md"):
                name = name[:-3]
            yield PurePosixPath(name).name.lower()


def canon_status(path, root, pending):
    return "pending" if is_excluded(path.relative_to(root).as_posix(), pending) else "canon"


def canon_record(path, text, rules, resolver: Resolver):
    frontmatter, body = split_frontmatter(text)
    if not frontmatter:
        raise IncompleteRecord("incomplete OKF frontmatter")
    fields = read_scalars(text)
    metadata = {key: fields.get(key) for key in ("title", "description", "type")}
    if any(not isinstance(value, str) or not value.strip() for value in metadata.values()):
        raise IncompleteRecord("OKF concept missing title, description or type")
    aliases = fields.get("aliases")
    if aliases is None and any(line.startswith("aliases:") for line in frontmatter.splitlines()):
        # OKF's dependency-free scalar reader omits block and flow lists.
        parsed = rp_gate.parse_yaml(frontmatter)
        aliases = parsed.get("aliases") if isinstance(parsed, dict) else None
    if isinstance(aliases, str):
        aliases = [aliases]
    aliases = [value for value in aliases if isinstance(value, str) and value.strip()] if isinstance(aliases, list) else []
    names = dict.fromkeys(" ".join(value.split()) for value in (metadata["title"], *aliases, path.stem))
    metadata.update(bundle=rules.root.name, status=canon_status(path, rules.root.path, rules.root.pending),
                    links=canon_links(rules.root.path, resolver, path, body))
    return metadata, body, "\n".join(names), metadata["description"]
