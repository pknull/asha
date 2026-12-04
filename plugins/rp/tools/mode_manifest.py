#!/usr/bin/env python3
"""Where a project's mode manifests (<mode>.yaml) live.

The project names the directory with "mode_manifest_dir" in its local
.asha/config.json, relative to the project root; without the key it is modes/.
A manifest found only in .claude/modes/ is still used, for one release, with a
notice; a project without a manifest is ordinary. A configured location that is
absolute, leaves the project or is not a directory is refused, never followed,
and so is a directory that cannot be searched or a manifest that cannot be read.
Standard library only.

    python3 mode_manifest.py <mode> [--project-dir .]

prints {"mode", "path", "source", "notice"} as JSON: source is configured,
default, fallback or none (path null). The fallback's notice also goes to
stderr. Exit 2 when refused.
"""
from __future__ import annotations

import argparse
import json
import re
import stat
import sys
from pathlib import Path

CONFIG_FILE = ".asha/config.json"
CONFIG_KEY = "mode_manifest_dir"
DEFAULT_DIR = "modes"
FALLBACK_DIR = ".claude/modes"  # one release: read, with a notice
MODE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")


class ModeManifestError(ValueError):
    """The mode name, the configured directory, the configuration naming it or the manifest is refused."""


def _is_file(path: Path) -> bool:
    """Whether a file is there. A directory that cannot be searched is refused, not read as empty."""
    try:
        return stat.S_ISREG(path.stat().st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError as exc:
        raise ModeManifestError(f"cannot look for {path}: {exc.strerror}") from None


def read(path: Path) -> str:
    """A manifest's text, "" where there is no such file; one that cannot be read is refused."""
    if not _is_file(path):
        return ""
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise ModeManifestError(f"cannot read {path}: {exc.strerror}") from None


def _leaves(path: Path, root: Path) -> bool:
    """True when path, links resolved, is not at or under the project root."""
    try:
        resolved, root = path.resolve(), root.resolve()
    except (OSError, RuntimeError) as exc:  # a link loop
        raise ModeManifestError(f"cannot resolve {path}: {exc}") from None
    return resolved != root and root not in resolved.parents


def configured_dir(project: Path) -> str | None:
    """The directory the project's configuration names, relative to its root; None without the key."""
    try:
        data = json.loads((project / CONFIG_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:  # it may name the directory: never guess past it
        raise ModeManifestError(f"cannot read {CONFIG_FILE}: {exc}") from None
    if not isinstance(data, dict):
        raise ModeManifestError(f"{CONFIG_FILE} is not a JSON object")
    if CONFIG_KEY not in data:
        return None
    value = data[CONFIG_KEY]

    def refused(why: str) -> ModeManifestError:
        return ModeManifestError(f'"{CONFIG_KEY}" in {CONFIG_FILE} is {json.dumps(value)}: {why}')

    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise refused("it must name a directory relative to the project root")
    relative = Path(value)
    if relative.is_absolute():
        raise refused("it must be relative to the project root, not absolute")
    if ".." in relative.parts:
        raise refused('it must stay inside the project, without ".."')
    if _leaves(project / relative, project):
        raise refused("it resolves outside the project")
    try:
        found = (project / relative).is_dir()
    except OSError as exc:
        raise refused(f"it cannot be read ({exc.strerror})") from None
    if not found:
        raise refused("it is not a directory")
    return relative.as_posix()


def resolve(project, mode: str) -> dict:
    """{"mode", "path", "source", "notice"} for one mode: the configured directory (else modes/), then
    .claude/modes/. path is a Path, or None when neither holds the manifest."""
    project = Path(project)
    if not MODE_NAME.fullmatch(mode):
        raise ModeManifestError(f"{mode!r} is not a mode name (letters, digits, '.', '_' and '-')")
    configured = configured_dir(project)
    wanted = (Path(configured or DEFAULT_DIR) / f"{mode}.yaml").as_posix()
    fallback = f"{FALLBACK_DIR}/{mode}.yaml"
    found = {"mode": mode, "path": None, "source": "none", "notice": None}
    if _is_file(project / wanted):
        if _leaves(project / wanted, project):
            raise ModeManifestError(f"{wanted} resolves outside the project; it is not followed")
        read(project / wanted)  # one that cannot be read is refused here, before a command writes anything
        found.update(path=project / wanted, source="default" if configured is None else "configured")
    elif _is_file(project / fallback):
        read(project / fallback)
        found.update(path=project / fallback, source="fallback", notice=(
            f"reading the {mode} mode manifest from {fallback}, a fallback kept for one release. Move it to "
            f'{wanted}, or set "{CONFIG_KEY}" in {CONFIG_FILE} to another directory, relative to the project '
            "root, and move it there."))
    return found


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="mode_manifest.py", description=__doc__.splitlines()[0])
    parser.add_argument("mode", help="the mode name, e.g. rp")
    parser.add_argument("--project-dir", default=".")
    args = parser.parse_args(argv)
    try:
        found = resolve(Path(args.project_dir).absolute(), args.mode)
    except ModeManifestError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if found["notice"]:
        print(f"NOTICE: {found['notice']}", file=sys.stderr)
    path = found["path"]
    print(json.dumps({**found, "path": str(path) if path else None}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
