#!/usr/bin/env python3
"""Move one inactive campaign's day logs to scene parts. Dry run by default."""

import argparse
import copy
import json
import re
import sys
from pathlib import Path

import rp_gate as gate
import rp_scene as storage


ARCHIVE = "-day-archive"
MANIFEST = "migration.json"
PROPOSAL = "campaign-state.proposed.md"
BEAT_REF = re.compile(r"\bB(\d+[A-Za-z]?)\b", re.I)


def _raw_layout(raw):
    lines = gate._lines(gate._decoded(raw))
    return lines, [line.rstrip("\r\n") for line in lines]


def _beats(raw):
    lines, plain = _raw_layout(raw)
    stop = gate._footer_start(plain)
    return {unit["beat"].casefold(): gate._encode("".join(lines[unit["heading"] - 1:unit["end"]]))
            for unit in gate._beat_units(plain, gate._body_start(plain), stop)}


def _unique_beats(logs):
    combined = {}
    for raw in logs:
        _, plain = _raw_layout(raw)
        units = gate._beat_units(plain, gate._body_start(plain), gate._footer_start(plain))
        beats = _beats(raw)
        if len(beats) != len(units) or combined.keys() & beats.keys():
            raise ValueError("duplicate beat labels in the campaign's logs")
        combined.update(beats)
    return combined


def _proposed_value(value, beats):
    if value is None:
        return value
    if not isinstance(value, str):
        return "REVIEW REQUIRED: supply the current condition and its last changed beat."
    text = " ".join(value.split())
    if len(BEAT_REF.findall(text)) == 1 and not gate._state_entry_problems({"run.body.part": text}):
        return text
    refs = [m for m in BEAT_REF.finditer(text) if m[1].casefold() in beats]
    if refs:
        last = refs[-1]
        before = text[refs[-2].end():last.start()] if len(refs) > 1 else text[:last.start()]
        # Keep the last complete clause around the last known citation. A
        # proposed clause needs review even when it fits the mechanical cap.
        clauses = re.split(r"\s+[—–]\s+|;\s+|(?<=[.!?])\s+", before.strip(" )([,:;—–."))
        condition = clauses[-1].strip(" )([,:;—–.")
        if condition:
            candidate = f"{condition} (B{last[1]})"
            if not gate._state_entry_problems({"run.body.part": candidate}):
                return candidate
    return "REVIEW REQUIRED: supply the current condition and its last changed beat."


def _proposal(state_raw, beats):
    state = gate._decoded(state_raw)
    head, rest = gate._split_log(state)
    data = gate.parse_yaml("".join(head[1:-1]))
    root = copy.deepcopy(data)
    paths = []
    for path in (("scene", "power_method"), *(("run", "body", key) for key in
                 (root.get("run") or {}).get("body", {}))):
        value = gate._value_at(root)(path)
        if value is gate.MISSING:
            continue
        target = root
        for part in path[:-1]:
            target = target[part]
        target[path[-1]] = _proposed_value(value, beats)
        paths.append(path)
    draft = "".join(gate._set_paths(head, root, paths)) + rest
    return gate._encode(draft), len(gate._state_header_problems(draft))


def _plan(project, log_dir, originals):
    bodies, previous_rel, previous_stamp = {}, None, (None, None, None)
    scene_id, part, current_day, head_bytes = 0, 0, None, 0
    current = None
    inferred = 0
    last_raw = None
    for source, raw in originals.items():
        data = gate.read_frontmatter(source)
        day = int(source.stem.removeprefix("day-"))
        if gate._log_day(data) not in (None, day):
            raise ValueError(f"{source.name} disagrees with its log_day")
        if gate._log_dir(project, data)[0] not in (None, gate._relative(project, log_dir)):
            raise ValueError(f"{source.name} names a different campaign log_dir")
        lines, plain = _raw_layout(raw)
        if gate.provisional_keys(plain):
            raise ValueError(f"{source.name} still holds a provisional beat")
        start, stop = gate._body_start(plain), gate._footer_start(plain)
        units = gate._beat_units(plain, start, stop)
        # Preserve the day plan and other body records with their next beat.
        # In a beatless file any plan or struck record still gets its own part.
        if not units:
            units = [{"cut": start, "heading": stop + 1, "end": stop, "beat": None}]
        opened = data.get("opened")
        for index, unit in enumerate(units):
            fields = gate._scene_anchor(plain, unit)
            if fields and storage.place_key(fields.get("place")) is None:
                inferred += 1
            stamp = (gate._turn_day({}, fields.get("scene"), day), storage.logged_place(fields),
                     storage.clock_minutes(fields.get("scene")))
            cut = start if index == 0 else unit["cut"]
            end = units[index + 1]["cut"] if index + 1 < len(units) else stop
            earlier_struck = [line for a, b in gate.struck_spans(plain) if b <= start for line in lines[a:b]] if index == 0 else []
            chunk = gate._encode("".join(earlier_struck + lines[cut:end]))
            changed = current is None or (unit["beat"] is not None and storage.new_scene(previous_stamp, stamp))
            if changed or day != current_day or len(bodies[current]) + len(chunk) > storage.PART_BYTES - 1024:
                scene_id, part = (scene_id + 1, 1) if changed else (scene_id, part + 1)
                target = log_dir / storage.scene_name(day, scene_id, part)
                rel = gate._relative(project, target)
                if current is not None:
                    # The separator is outside the source's last beat bytes.
                    bodies[current] += gate._encode(gate._footer_text(rel, day, opened or "migration"))
                metadata = {"log_dir": gate._relative(project, log_dir), "log_day": day, "scene_id": scene_id,
                            "scene_part": part, "continues": previous_rel, "opened": opened}
                bodies[target] = gate._encode(gate._scene_document(metadata))
                current, previous_rel, current_day = target, rel, day
            bodies[current] += chunk
            if len(bodies[current]) > storage.PART_BYTES - 1024:
                raise ValueError(f"{source.name} has a beat or attached record too large for a single scene part")
            if unit["beat"] is not None:
                previous_stamp = stamp
        last_raw = raw
    head, _ = gate._split_log(gate._decoded(last_raw))
    lines, plain = _raw_layout(last_raw)
    header_before = len(gate._encode("".join(lines[:min(gate._body_start(plain), gate._footer_start(plain))])))
    standing = gate._inherited_header(lines, len(head))
    head = gate._upsert_frontmatter(head, {"log_day": None, "continues": None, "opened": None, "status": None,
                                           "log_dir": gate._relative(project, log_dir), "active_scene": previous_rel})
    header = gate._encode("".join(head + standing))
    return bodies, header, {"scenes": scene_id, "parts": len(bodies), "legacy_places_inferred": inferred,
                            "header_before": header_before,
                            "header_after": len(header), "largest_file": max(map(len, bodies.values()))}


def _verify(originals, parts):
    before, after = _unique_beats(originals), _unique_beats(parts)
    if not before or before != after or list(before) != list(after):
        raise ValueError("the scene layout failed its byte-for-byte, ordered beat verification")
    return {"beats_in": len(before), "beats_out": len(after), "byte_identical": True}


def migrate(project, log_dir, apply):
    project = project.resolve()
    log_dir = (project / log_dir).resolve()
    session_dir = (project / gate.SESSION_DIR).resolve()
    if session_dir not in log_dir.parents or not log_dir.is_dir():
        raise ValueError("--log-dir must be a campaign log directory under Work/rp")
    archive = log_dir.with_name(log_dir.name + ARCHIVE)
    manifest = archive / MANIFEST
    proposal = log_dir.parent / PROPOSAL
    state = log_dir / storage.STATE_NAME
    common = {"archive": gate._relative(project, archive), "state": gate._relative(project, state),
              "proposal": gate._relative(project, proposal)}
    with storage.locked(session_dir, required=True):
        if (project / gate.MARKER).exists():
            raise ValueError("roleplay is active in this project; finish the session before migration")
        if (session_dir / storage.JOURNAL).exists():
            if not apply:
                raise ValueError("a scene publication is pending; use --apply to resume it")
            storage.recover(project, session_dir, gate._write_atomic)
            if (project / gate.MARKER).exists():
                raise ValueError("recovery reopened an RP session; finish it before migration")
        sources = sorted(log_dir.glob(gate.DAY_FILE_GLOB))
        if manifest.exists():
            if sources or not state.is_file():
                raise ValueError("the migration manifest exists beside an incomplete or mixed layout")
            record = json.loads(manifest.read_bytes())
            originals = [(archive / name).read_bytes() for name in record["originals"]]
            prefixes = [(log_dir / name).read_bytes()[:size] for name, size in record["parts"]]
            return {**record["metrics"], **_verify(originals, prefixes), **common, "action": "already_migrated"}
        if not sources:
            raise ValueError("the log directory has no day files to migrate")
        if archive.exists() or proposal.exists() or state.exists() or any(log_dir.glob(storage.SCENE_GLOB)):
            raise ValueError("scene output, proposal or archive already exists; nothing was overwritten")
        if any((project / meta["session"]).resolve().parent == log_dir for meta in gate._pending_metas(project)):
            raise ValueError("this campaign has a pending review; settle it before migration")
        originals = {path: path.read_bytes() for path in sources}
        parts, header, metrics = _plan(project, log_dir, originals)
        metrics.update(_verify(originals.values(), parts.values()))
        draft, problems = _proposal(header, _unique_beats(originals.values()))
        metrics.update(proposal_bytes=len(draft), proposal_validation_findings=problems)
        if apply:
            record = {"originals": [p.name for p in sources], "parts": [[p.name, len(raw)] for p, raw in parts.items()],
                      "metrics": metrics}
            writes = {**parts, state: header, proposal: draft, manifest: json.dumps(record).encode()}
            gate._scene_publish(project, writes, moves=[(p, archive / p.name) for p in sources])
            _verify(((archive / p.name).read_bytes() for p in sources), (p.read_bytes() for p in parts))
        return {**metrics, **common, "action": "applied" if apply else "dry_run"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-dir", default=".", type=Path)
    parser.add_argument("--log-dir", required=True, type=Path, help="campaign log directory, relative to the project")
    parser.add_argument("--apply", action="store_true", help="publish the verified scene files and archive the day files")
    args = parser.parse_args()
    try:
        print(json.dumps(migrate(args.project_dir, args.log_dir, args.apply), indent=2))
    except (ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
