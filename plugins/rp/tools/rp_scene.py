"""Scene log naming, boundary rules and recoverable multi-file writes."""

import base64
import hashlib
import json
import os
import re
from contextlib import contextmanager
from pathlib import Path

try:
    import fcntl
except ImportError:
    fcntl = None

STATE_NAME = "campaign-state.md"
SCENE_GLOB = "day-*-scene-*-part-*.md"
SCENE_NAME = "day-{}-scene-{:06d}-part-{:03d}.md"
STATE_BYTES = 16_384
ENTRY_BYTES = 512
REVIEW_REQUIRED = "REVIEW REQUIRED"
PART_BYTES = 96 * 1024
JUMP_MINUTES = 30
JOURNAL = ".scene-publication.json"


def scene_name(day, scene, part):
    return SCENE_NAME.format(f"{day:04d}" if day is not None else "none", scene, part)


def place_key(value):
    parts = value.split(",") if isinstance(value, str) else []
    if len(parts) != 2 or not all(part.strip() for part in parts) or len(value.encode()) > 160:
        return None
    if any(not ch.isprintable() or ch in "|:" for ch in value):
        return None
    return tuple(" ".join(part.casefold().split()) for part in parts)


def logged_place(fields):
    """Use a fixed anchor when present, or estimate it for older beat text."""
    place = place_key(fields.get("place"))
    if place:
        return place
    location = fields.get("location", "").strip()
    if not location:
        return None
    chunks = location.split(",")
    return place_key(",".join(chunks[:2]) if len(chunks) > 1 else location + ", unspecified")


def clock_minutes(scene):
    """Use the final clock in a span. A vague time carries no numeric jump."""
    clocks = re.findall(r"\b(\d{1,2}):(\d{2})(?:\s*([ap])\.?m\b\.?|\b)",
                        str(scene or "").split(";", 1)[0], re.I)
    if not clocks:
        return None
    hours, minutes, meridiem = clocks[-1]
    hour, minute = int(hours), int(minutes)
    if meridiem:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if meridiem.lower() == "p" else 0)
    return hour * 60 + minute if hour < 24 and minute < 60 else None


def new_scene(previous, current):
    old_day, old_place, old_minute = previous
    day, place, minute = current
    if place is not None and old_place is not None and place != old_place:
        return True
    if old_day is not None and day is not None and day != old_day:
        if minute is None or old_minute is None:
            return day > old_day
        return (day - old_day) * 1440 + minute - old_minute >= JUMP_MINUTES
    return minute is not None and old_minute is not None and minute - old_minute >= JUMP_MINUTES


def file_bytes(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def _sync_dir(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def locked(root, *, required=False):
    """Lock the session directory itself. A dry run creates no lock file."""
    if fcntl is None:
        if required or (root / JOURNAL).exists():
            raise ValueError("scene storage needs POSIX file locking")
        yield
        return
    try:
        fd = os.open(root, os.O_RDONLY)
    except FileNotFoundError:
        yield
        return
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def publish(project, root, writes, write_atomic, *, moves=()):
    """Record intended writes first. The same lock must cover planning and replay.

    A move keeps the original inode in the archive. Every replay accepts either
    the recorded preimage or postimage, so it cannot trample intervening edits.
    """
    journal = root / JOURNAL
    if fcntl is None:
        raise ValueError("scene storage needs POSIX file locking")
    if journal.exists():
        raise ValueError("a scene publication is already pending")
    entries = []
    for path, data in writes.items():
        entries.append({"path": str(path.relative_to(project)), "before": _digest(file_bytes(path)),
                        "after": None if data is None else base64.b64encode(data).decode("ascii")})
    renames = []
    for source, target in moves:
        if target.exists() or not source.is_file():
            raise ValueError(f"cannot archive {source.name} to {target}")
        renames.append({"source": str(source.relative_to(project)), "target": str(target.relative_to(project)),
                        "digest": _digest(source.read_bytes())})
    write_atomic(journal, json.dumps({"writes": entries, "moves": renames}).encode())
    _sync_dir(root)
    recover(project, root, write_atomic)


def _recovery_plan(project, record):
    writes, moves = [], []
    for entry in record["writes"]:
        path = project / entry["path"]
        data = None if entry["after"] is None else base64.b64decode(entry["after"])
        current = _digest(file_bytes(path))
        if current not in (entry["before"], _digest(data)):
            raise ValueError(f"scene publication cannot recover over an intervening edit to {path}")
        if current != _digest(data):
            writes.append((path, data))
    for entry in record["moves"]:
        source, target = project / entry["source"], project / entry["target"]
        current = _digest(file_bytes(source)), _digest(file_bytes(target))
        if current == (entry["digest"], None):
            moves.append((source, target))
        elif current != (None, entry["digest"]):
            raise ValueError(f"scene publication cannot recover archive move for {source}")
    return writes, moves


def recover(project, root, write_atomic):
    journal = root / JOURNAL
    if not journal.is_file():
        return
    try:
        writes, moves = _recovery_plan(project, json.loads(journal.read_bytes()))
    except (KeyError, TypeError) as exc:
        raise ValueError("the scene publication journal has an invalid structure") from exc
    for path, data in writes:
        if data is None:
            path.unlink()
        else:
            if not path.parent.exists():
                path.parent.mkdir(parents=True)
                _sync_dir(path.parent.parent)
            write_atomic(path, data)
        _sync_dir(path.parent)
    for source, target in moves:
        if not target.parent.exists():
            target.parent.mkdir()
            _sync_dir(target.parent.parent)
        source.rename(target)
        _sync_dir(source.parent)
        _sync_dir(target.parent)
    journal.unlink()
    _sync_dir(root)
