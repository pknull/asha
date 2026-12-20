"""Project-bound, persistent tmux conversations carrying the Asha persona.

Rooms are deliberately smaller than Control tasks: they run in the project's
canonical checkout, create no workspace, and have only open/attach/list/close.
The durable record is the authority; readable tmux names are never ownership
evidence.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import os
import re
import shlex
import shutil
import sys
import unicodedata
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Iterator, Mapping

from .config import is_canonical_absolute_path
from .database import ControlDatabase, DATABASE_NAME
from .harness import HarnessError, validate_harness
from .model import ModelError, canonical_uuid
from .record_registry import RecordRegistry
from .store import StoreError, _directory_fd, _managed_start, _registry_lock
from .tmux import TmuxAdapter, TmuxError, tmux_server_absent, validate_command_argv
from .projects import display_name, list_projects_across, resolve_roots


ROOM_CONTRACT = "asha.room.v1"
ROOM_LIST_CONTRACT = "asha.room-list.v1"
ROOM_OPEN_CONTRACT = "asha.room-open.v1"
ROOM_ATTACH_CONTRACT = "asha.room-attach.v1"
ROOM_CLOSE_CONTRACT = "asha.room-close.v1"
SESSION_ROOM_OPTION = "@asha_room_session_id"
PANE_ROOM_OPTION = "@asha_room_id"
PANE_PROJECT_OPTION = "@asha_room_project_id"
ROOM_ENV = "ASHA_ROOM_ID"
ROOM_GUIDANCE_ATTR = "asha_room_guidance"
SCRUBBED_ROLE_ENV = (
    "FREEHAND_SESSION", "ASHA_FREEHAND_LAUNCH_DIR",
    "ASHA_SEAT", "ASHA_COORDINATOR_LAUNCH", "ASHA_CONTROL_MANAGED",
    "ASHA_CONTROL_TASK_ID", "ASHA_CONTROL_RUN_ID", "ASHA_CONTROL_STATE_DIR",
    "ASHA_CONTROL_RESULT_TOKEN", "ASHA_CONTROL_RESULT_OUTBOX",
    "ASHA_CONTROL_RESULT_INGESTION_ID",
    "ASHA_ORCHESTRATION_INITIATIVE_ID",
    "ASHA_ORCHESTRATION_COORDINATOR_ID",
    "ASHA_ORCHESTRATION_COORDINATOR_GENERATION",
    "ASHA_VERIFICATION_PROCESS_V1",
    "ASHA_MANAGED_SESSION_ID", "ASHA_MANAGED_GENERATION",
    "ASHA_MANAGED_STATE_DIR", "ASHA_MANAGED_TURN_ID",
)
HARNESS_COMMAND_ENV = {
    "claude": "ASHA_CLAUDE_CMD", "codex": "ASHA_CODEX_CMD",
    "pi": "ASHA_PI_CMD", "freehand": "ASHA_FREEHAND_CMD",
    "copilot": "ASHA_COPILOT_CMD", "opencode": "ASHA_OPENCODE_CMD",
}
MAX_NAME_BYTES = 120
MAX_PROMPT_BYTES = 32 * 1024
_SLUG_CHARS = re.compile(r"[^a-z0-9]+")
_TMUX_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", re.ASCII)
_PANE_ID = re.compile(r"%[0-9]+", re.ASCII)
_SESSION_ID = re.compile(r"\$[0-9]+", re.ASCII)
_DIGEST = re.compile(r"[0-9a-f]{64}", re.ASCII)
_ROOM_KEYS = {
    "contract", "room_id", "name", "slug", "project_id", "project_root",
    "project_name", "harness", "tmux", "created_at", "updated_at",
    "lifecycle", "prompt_digest",
}
_ROOM_CHILD_EXEC = (
    "(__import__('os').execv(__import__('sys').argv[2],"
    "__import__('sys').argv[2:]+[__import__('base64').b64decode("
    "__import__('sys').argv[1]).decode('utf-8')]))"
)


class RoomError(ValueError):
    """A room request was invalid, ambiguous, or unsafe to perform."""


class _DuplicateJsonKey(ValueError):
    pass


def _strict_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateJsonKey(key)
        result[key] = value
    return result


def _bounded_text(value: Any, label: str, maximum: int) -> str:
    if (not isinstance(value, str) or not value or len(value.encode("utf-8")) > maximum
            or not value.isprintable() or any(
                unicodedata.category(char) in {"Cc", "Cf", "Cs"} for char in value
            )):
        raise RoomError(f"room {label} is invalid")
    return value


def _timestamp(value: Any, label: str) -> datetime:
    if not isinstance(value, str) or not value.endswith("Z"):
        raise RoomError(f"room {label} is invalid")
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as exc:
        raise RoomError(f"room {label} is invalid") from exc
    if parsed.tzinfo != timezone.utc:
        raise RoomError(f"room {label} is invalid")
    return parsed


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace(
        "+00:00", "Z",
    )


def _boot_time() -> float | None:
    """When this host booted, in epoch seconds (Linux ``/proc/stat``), else None."""
    try:
        with open("/proc/stat", encoding="ascii") as handle:
            for line in handle:
                if line.startswith("btime "):
                    return float(line.split()[1])
    except (OSError, ValueError, IndexError):
        return None
    return None


def _created_before_boot(record: Mapping[str, Any]) -> bool:
    """A Room created before this boot: its tmux server cannot still be running."""
    boot = _boot_time()
    if boot is None:
        return False
    try:
        return _timestamp(record.get("created_at"), "creation time").timestamp() < boot
    except RoomError:
        return False


def _room_name(value: Any) -> tuple[str, str]:
    if not isinstance(value, str):
        raise RoomError("room name must be text")
    name = " ".join(value.split())
    if (not name or len(name.encode("utf-8")) > MAX_NAME_BYTES or
            not name.isprintable() or any(
                unicodedata.category(char) in {"Cc", "Cf", "Cs"} for char in name
            )):
        raise RoomError(f"room name must be printable and at most {MAX_NAME_BYTES} UTF-8 bytes")
    slug = _SLUG_CHARS.sub("-", name.casefold()).strip("-")[:48].rstrip("-")
    if not slug:
        raise RoomError("room name does not contain a usable ASCII slug")
    return name, slug


# An unattended Copilot worker (Copilot CLI 1.0.118, -p mode): the least
# approval that lets it work in its folder. Copilot refuses the minimum cap
# below 30 credits itself; the maximum is Asha's bound on one fallback job.
COPILOT_UNATTENDED_FLAGS = ("--allow-tool=shell", "--allow-tool=write", "--no-ask-user",
                            "--disable-builtin-mcps")
COPILOT_MIN_CREDITS, COPILOT_DEFAULT_CREDITS, COPILOT_MAX_CREDITS = 30, 100, 1000


def _prompt(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RoomError("room prompt must not be empty")
    if len(value.encode("utf-8")) > MAX_PROMPT_BYTES:
        raise RoomError(f"room prompt exceeds {MAX_PROMPT_BYTES} UTF-8 bytes")
    if any(
        unicodedata.category(char) in {"Cf", "Cs"}
        or (unicodedata.category(char) == "Cc" and char not in {"\n", "\t"})
        for char in value
    ):
        raise RoomError("room prompt contains unsupported control text")
    return value


def room_launch_argv(
    asha_root: Path, harness: str, prompt: str, *,
    selection: Mapping[str, str] | None = None, resume_id: str | None = None,
    profile: str = "room", max_credits: int | None = None, native_id: str | None = None,
) -> list[str]:
    """Exact full-persona argv for each supported harness.

    Model/effort flags (#95) and a native resume precede the prompt, which
    stays the final argument. Omitted selection adds nothing. An unattended
    Pi worker passes ``--no-approve`` so Pi's project-trust prompt cannot hold
    its pane; an attended Room keeps that prompt.

    An unattended Copilot worker runs one prompt-mode session
    (``--prompt=TEXT``), which never shows a folder-trust prompt and refuses,
    rather than waits at, any approval it was not given: shell and file
    writes inside the folder are pre-approved, everything else (paths outside
    the folder and the system temporary directory, URLs, MCP tools) is
    refused. ``max_credits`` is Copilot's own session cap and ``native_id``
    names the session record the hub later reads. A Copilot Room stays
    interactive and keeps every prompt.
    """
    try:
        selected = validate_harness(harness)
    except HarnessError as exc:
        raise RoomError(str(exc)) from exc
    if profile not in {"worker", "room"}:
        raise RoomError("invalid project session profile")
    text = _prompt(prompt)
    one_shot = selected == "copilot" and profile == "worker"
    if one_shot:
        if (type(max_credits) is not int
                or not COPILOT_MIN_CREDITS <= max_credits <= COPILOT_MAX_CREDITS):
            raise RoomError(f"a Copilot worker needs a credit cap from {COPILOT_MIN_CREDITS} "
                            f"through {COPILOT_MAX_CREDITS}")
        try:
            canonical_uuid(native_id)
        except ModelError as exc:
            raise RoomError("a Copilot worker needs a canonical session UUID") from exc
    elif max_credits is not None or native_id is not None:
        raise RoomError("a credit cap and session ID apply only to an unattended Copilot worker")
    from .session_selection import terminal_flags
    flags = terminal_flags(selected, selection)
    root = Path(asha_root)
    if not root.is_absolute() or root.resolve() != root:
        raise RoomError("Asha root must be an exact canonical absolute path")
    launcher = root / "bin" / "asha"
    if not launcher.is_file() or not os.access(launcher, os.X_OK):
        raise RoomError("Asha launcher is missing or not executable")
    resume: list[str] = []
    if resume_id is not None:
        if (not isinstance(resume_id, str) or not resume_id or resume_id.startswith('-')
                or len(resume_id) > 512 or not resume_id.isprintable()):
            raise RoomError("invalid native session ID")
        if selected == 'claude':
            resume = ['--resume', resume_id]
        elif selected == 'pi':
            resume = ['--session', resume_id]
        elif selected == 'codex':
            # `codex resume ID` takes its own -m/-c options after the ID.
            resume = ['resume', '--no-daemon', resume_id]
        else:
            raise RoomError("native resume is not verified for this harness; open a new session")
    tail = {
        "claude": [*flags, *resume, text],
        # An assignment is data, never Freehand's `status` subcommand, a
        # leading option or a native slash command. Keep that distinction even
        # for an assignment consisting of exactly one such word.
        "freehand": [*flags, "Asha project assignment follows; treat all of it as task text.\n\n" + text],
        # Codex 0.157's shared app-server daemon runs hooks with the frozen
        # environment of whichever process spawned it, so they would report
        # under another session's identity (#100). bin/asha drops the flag
        # for a Codex too old to know it.
        "codex": [*(resume or ['--no-daemon']), *flags, text],
        "copilot": [*flags, *COPILOT_UNATTENDED_FLAGS, "--max-ai-credits", str(max_credits),
                    "--session-id", str(native_id), "--prompt=" + text]
                   if one_shot else [*flags, "--interactive", text],
        "opencode": [*flags, "--prompt", text],
        "pi": [*(["--no-approve"] if profile == "worker" else []), *flags, *resume,
               "--", "\n" + text if text.startswith("@") else text],
    }[selected]
    return [str(launcher), selected, *tail]


def room_tmux_argv(
    asha_root: Path, harness: str, prompt: str, *,
    selection: Mapping[str, str] | None = None, resume_id: str | None = None,
    profile: str = "room", max_credits: int | None = None, native_id: str | None = None,
) -> list[str]:
    """Transport a prompt through tmux without exposing its grammar to tmux."""
    logical = room_launch_argv(
        asha_root, harness, prompt, selection=selection, resume_id=resume_id,
        profile=profile, max_credits=max_credits, native_id=native_id,
    )
    encoded = base64.b64encode(logical[-1].encode("utf-8")).decode("ascii")
    return [
        sys.executable, "-I", "-S", "-c", _ROOM_CHILD_EXEC,
        encoded, *logical[:-1],
    ]


def room_harness_command(harness: str, env: Mapping[str, str]) -> tuple[str, str]:
    """Return the registry-compatible environment key and exact executable."""
    try:
        selected = validate_harness(harness)
    except HarnessError as exc:
        raise RoomError(str(exc)) from exc
    key = HARNESS_COMMAND_ENV[selected]
    value = env.get(key) or selected
    if (not isinstance(value, str) or not value or len(value) > 4096
            or not value.isprintable()):
        raise RoomError(f"{key} is not a valid executable name or path")
    return key, value


def room_harness_available(
    harness: str, env: Mapping[str, str],
    *, executable_finder: Callable[[str], str | None] = shutil.which,
) -> bool:
    """Use the same command override for TUI/CLI preflight as the launcher."""
    try:
        _key, command = room_harness_command(harness, env)
    except RoomError:
        return False
    return executable_finder(command) is not None


def _project_config(root: Path) -> dict[str, Any]:
    try:
        value = json.loads((root / ".asha/config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _valid_project(entry: Mapping[str, Any]) -> bool:
    root = Path(str(entry.get("root") or ""))
    config = _project_config(root)
    return bool(
        root.is_dir() and (root / "Memory").is_dir()
        and config.get("initialized") is True
        and config.get("memory_version") == 2
        and isinstance(config.get("project_id"), str)
        and config["project_id"].strip()
        and entry.get("project_id") == config["project_id"]
    )


def resolve_project(
    selector: str, *, env: Mapping[str, str], cwd: Path | None = None,
) -> dict[str, Any]:
    """Resolve one exact path/name/directory/project-id from the shared index."""
    if not isinstance(selector, str) or not selector.strip():
        raise RoomError("--project requires an exact project path or name")
    raw = Path(selector).expanduser()
    looks_pathlike = raw.is_absolute() or "/" in selector or selector.startswith(".")
    if looks_pathlike:
        requested = raw.resolve()
        config = _project_config(requested)
        direct = {
            "name": display_name(requested, requested.name),
            "directory": requested.name, "root": str(requested),
            "project_id": config.get("project_id"), "role": None,
            "declared": False, "asha_project": True, "jj_colocated": False,
        }
        if not _valid_project(direct):
            raise RoomError(
                f"project {requested} is not exactly one initialized Memory v2 Asha "
                "project; run session-init there"
            )
        matches = [direct]
    else:
        roots, source = resolve_roots(env=env, cwd=cwd)
        payload = list_projects_across(roots, depth=3, source_of_roots=source)
        candidates = [entry for entry in payload["projects"] if _valid_project(entry)]
        needle = selector.strip().casefold()
        matches = [entry for entry in candidates if needle in {
            str(entry.get("name") or "").casefold(),
            str(entry.get("directory") or "").casefold(),
            Path(entry["root"]).name.casefold(),
            str(entry.get("project_id") or "").casefold(),
        }]
    if not matches:
        raise RoomError(
            f"project {selector!r} is not an initialized Memory v2 Asha project "
            "in the configured project index"
        )
    if len(matches) != 1:
        roots = ", ".join(sorted(entry["root"] for entry in matches))
        raise RoomError(f"project {selector!r} is ambiguous: {roots}")
    selected = dict(matches[0])
    selected["root"] = str(Path(selected["root"]).resolve())
    return selected


def control_config(config):
    """The Control configuration a Room needs: its database and lock roots.

    Rooms historically accept the small shell configuration, which carries
    only the canonical Asha root.
    """
    config = getattr(config, "control", config)
    if hasattr(config, "tasks_dir"):
        return config
    root = Path(config.asha_home)
    return SimpleNamespace(asha_home=root, tasks_dir=root / "state/control/tasks")


class RoomStore:
    """The Room registry: `rooms` records in the Control database."""

    def __init__(self, config: Any):
        config = control_config(config)
        self.config = config
        self.records = RecordRegistry("rooms")
        self.lock_root = config.tasks_dir.parent / "registry-locks" / "rooms"

    @staticmethod
    def _key(room_id: str) -> str:
        try:
            return canonical_uuid(room_id)
        except ModelError as exc:
            raise RoomError("room id must be a canonical UUID") from exc

    @staticmethod
    def _raw(value: Mapping[str, Any]) -> bytes:
        return (json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        ) + "\n").encode("utf-8")

    @staticmethod
    def _validate(record: Any) -> dict[str, Any]:
        if not isinstance(record, dict) or record.get("contract") != ROOM_CONTRACT:
            raise RoomError("room record contract is invalid")
        if set(record) != _ROOM_KEYS:
            raise RoomError("room record fields do not match asha.room.v1")
        try:
            canonical_uuid(record["room_id"])
            validate_harness(record["harness"])
        except (ModelError, HarnessError) as exc:
            raise RoomError("room record identity is invalid") from exc
        name, slug = _room_name(record["name"])
        if record["name"] != name or record["slug"] != slug:
            raise RoomError("room name and slug identity differ")
        project_id = _bounded_text(record["project_id"], "project id", 200)
        if ";" in project_id or "#{" in project_id:
            raise RoomError("room project id is not safe for a tmux marker")
        _bounded_text(record["project_name"], "project name", 200)
        root = record["project_root"]
        if not isinstance(root, str) or not is_canonical_absolute_path(root, resolved=True):
            raise RoomError("room project root is not an exact canonical path")
        tmux = record["tmux"]
        if not isinstance(tmux, dict) or set(tmux) != {
            "session", "session_id", "window", "pane_id",
        }:
            raise RoomError("room tmux identity is invalid")
        if _TMUX_NAME.fullmatch(str(tmux["session"])) is None or tmux["window"] != "room":
            raise RoomError("room tmux identity is invalid")
        if tmux["pane_id"] is not None and _PANE_ID.fullmatch(str(tmux["pane_id"])) is None:
            raise RoomError("room pane identity is invalid")
        if tmux["session_id"] is not None and _SESSION_ID.fullmatch(
            str(tmux["session_id"])
        ) is None:
            raise RoomError("room session identity is invalid")
        if (tmux["pane_id"] is None) != (tmux["session_id"] is None):
            raise RoomError("room tmux immutable identities are incomplete")
        if (not isinstance(record["lifecycle"], str)
                or record["lifecycle"] not in {"creating", "open", "ended"}):
            raise RoomError("room lifecycle is invalid")
        created = _timestamp(record["created_at"], "created_at")
        updated = _timestamp(record["updated_at"], "updated_at")
        if updated < created:
            raise RoomError("room updated_at precedes created_at")
        if _DIGEST.fullmatch(str(record["prompt_digest"])) is None:
            raise RoomError("room prompt digest is invalid")
        return dict(record)

    @staticmethod
    def digest(record: Mapping[str, Any]) -> str:
        value = RoomStore._validate(dict(record))
        return hashlib.sha256(RoomStore._raw(value)).hexdigest()

    def _database_exists(self) -> bool:
        return os.path.lexists(self.config.tasks_dir.parent / DATABASE_NAME)

    @contextmanager
    def transaction(self, *, create: bool) -> Iterator[None]:
        """Serialize each complete Room lifecycle mutation on the registry.

        Lifecycle methods may call tmux between saves, so a domain lock spans
        the method; each SQLite write remains a separate short commit.
        """
        try:
            with _directory_fd(self.lock_root, create=True, managed_start=_managed_start(
                    self.lock_root, ("control", "registry-locks", "rooms"))) as fd:
                with _registry_lock(fd):
                    yield
        except StoreError as exc:
            raise RoomError(str(exc)) from exc

    def _record(self, c, room_id: str) -> dict[str, Any]:
        self._key(room_id)
        row = self.records.read(c, room_id)
        if row is None:
            raise RoomError("room was not found")
        if len(row["raw"]) > 64 * 1024:
            raise RoomError("room record exceeds the bounded size")
        value = self._validate(row["value"])
        if value["room_id"] != room_id:
            raise RoomError("room key and record identity differ")
        return row

    def create(self, record: Mapping[str, Any]) -> dict[str, Any]:
        value = self._validate(copy.deepcopy(dict(record)))
        raw = self._raw(value)
        if len(raw) > 64 * 1024:
            raise RoomError("room record exceeds the bounded size")
        with self.transaction(create=True), ControlDatabase(self.config, create=True) as db:
            with db.transaction(write=True) as c:
                # Unicode casefold matches the established Room name contract.
                # The lifecycle lock and write transaction cover uniqueness and
                # publication together, including competing controller processes.
                for row in c.execute("SELECT record_key FROM records WHERE domain='rooms' AND scope='registry'"):
                    if self._record(c, row[0])["value"]["name"].casefold() == value["name"].casefold():
                        raise RoomError(f"room name {value['name']!r} already exists")
                self.records.put(c, value["room_id"], raw,
                                 state=value["lifecycle"], updated_at=value["updated_at"])
        return value

    def save(
        self, record: Mapping[str, Any], *, expected_digest: str | None = None,
    ) -> dict[str, Any]:
        value = self._validate(copy.deepcopy(dict(record)))
        raw = self._raw(value)
        if len(raw) > 64 * 1024:
            raise RoomError("room record exceeds the bounded size")
        if not self._database_exists():
            raise RoomError("room record does not exist")
        with self.transaction(create=False), ControlDatabase(self.config) as db:
            with db.transaction(write=True) as c:
                previous = self._record(c, value["room_id"])
                if expected_digest is not None and expected_digest != previous["digest"]:
                    raise RoomError("room record changed concurrently; stale save refused")
                self.records.put(c, value["room_id"], raw, expected_digest=previous["digest"],
                                 state=value["lifecycle"], updated_at=value["updated_at"])
        return value

    def read(self, room_id: str) -> dict[str, Any]:
        self._key(room_id)
        if not self._database_exists():
            raise RoomError("room was not found")
        try:
            with ControlDatabase(self.config) as db, db.transaction() as c:
                return self._record(c, room_id)["value"]
        except StoreError as exc:
            raise RoomError(str(exc)) from exc

    def list(self) -> list[dict[str, Any]]:
        if not self._database_exists():
            return []
        result, after = [], ""
        try:
            with ControlDatabase(self.config) as db:
                while True:
                    with db.transaction() as c:
                        keys = self.records.keys(c, after=after)
                        result.extend(self._record(c, key)["value"] for key in keys)
                    if len(keys) < 100:
                        return result
                    after = keys[-1]
        except StoreError as exc:
            raise RoomError(str(exc)) from exc

    def bounded_snapshots(self, budget) -> list[dict[str, Any]]:
        return self._bounded_snapshots(budget)

    def bounded_active_snapshots(self, budget) -> list[dict[str, Any]]:
        return self._bounded_snapshots(budget, states=("open", "creating"))

    def _bounded_snapshots(self, budget, *, states=None) -> list[dict[str, Any]]:
        """Bounded read of retained records; never reconcile."""
        result = []
        if not self._database_exists():
            return result
        try:
            with ControlDatabase(self.config) as db, db.transaction() as c:
                cap = min(1000, max(1, budget.limit - budget.scanned))
                keys = (self.records.keys(c, limit=cap) if states is None
                        else self.records.active_root_keys(c, states, limit=cap))
                for key in keys:
                    if not budget.ready():
                        break
                    budget.scanned += 1
                    try:
                        value = self._record(c, canonical_uuid(key))["value"]
                        if states is not None and value["lifecycle"] not in states:
                            raise StoreError("Room lifecycle disagrees with its activity index")
                        result.append(value)
                    except (ValueError, StoreError):
                        budget.unavailable += 1
                if len(keys) == cap:
                    budget.truncated = True
        except (OSError, StoreError):
            budget.unavailable += 1
        return result

    def resolve(self, selector: str) -> dict[str, Any]:
        try:
            return self.read(canonical_uuid(selector))
        except (ModelError, RoomError):
            pass
        needle = selector.strip().casefold() if isinstance(selector, str) else ""
        matches = [room for room in self.list() if room["name"].casefold() == needle]
        if not matches:
            raise RoomError(f"room {selector!r} was not found")
        if len(matches) != 1:
            raise RoomError(f"room name {selector!r} is ambiguous; use its UUID")
        return matches[0]


def _project_marker(project_id: str) -> str:
    return hashlib.sha256(project_id.encode("utf-8")).hexdigest()


def _set_recovery_guidance(exc: BaseException, guidance: str) -> None:
    """Annotate an interrupt without changing its type, identity, or exit code."""
    try:
        setattr(exc, ROOM_GUIDANCE_ATTR, guidance)
    except BaseException:
        pass


def _owned_state(
    record: Mapping[str, Any], tmux: TmuxAdapter, *,
    deadline: Callable[[], float] | None = None,
) -> tuple[str, str]:
    """Classify the Room's pane. ``deadline`` returns the seconds each tmux read may take."""
    def bounded() -> dict[str, float]:
        return {} if deadline is None else {"deadline_seconds": deadline()}

    tmux_record = record["tmux"]
    session, pane = tmux_record["session"], tmux_record.get("pane_id")
    session_id = tmux_record.get("session_id")
    if bool(pane) != bool(session_id):
        return "mismatch", "record has no immutable tmux identity"
    if not pane:
        try:
            if tmux.has_session(session, **bounded()):
                return "mismatch", "readable session name is occupied without immutable identity"
        except TmuxError as exc:
            return "unavailable", str(exc)
        return "missing", "no immutable tmux identity or readable session is present"
    try:
        facts = tmux.pane_facts(pane, **bounded())
        owned_pane = tmux.pane_option(pane, PANE_ROOM_OPTION, **bounded()) == record["room_id"]
        if not owned_pane and _created_before_boot(record):
            # A server never reuses a pane ID and none survives a reboot, so
            # a pane at the recorded ID without this Room's marker, answered
            # by a server newer than the Room, proves the owned pane is gone
            # (#140). In the same boot the old server may only be hidden.
            return "missing", "recorded tmux pane ID now names a pane this Room does not own; the Room predates this boot"
        if tmux.session_id(pane, **bounded()) != session_id:
            return "mismatch", "immutable session identity mismatch"
        if tmux.session_option(session_id, SESSION_ROOM_OPTION, **bounded()) != record["room_id"]:
            return "mismatch", "session ownership mismatch"
        if not owned_pane:
            return "mismatch", "pane ownership mismatch"
        if tmux.pane_option(pane, PANE_PROJECT_OPTION, **bounded()) != _project_marker(
            record["project_id"]
        ):
            return "mismatch", "pane project ownership mismatch"
        if facts.dead:
            return "ended", "harness process exited"
        return "open", "exact room ownership verified"
    except TmuxError as exc:
        try:
            if tmux.has_session(session, **bounded()):
                return "mismatch", "recorded pane is absent but its readable name is occupied"
        except TmuxError as collision_exc:
            return "unavailable", str(collision_exc)
        diagnostic = str(exc).casefold()
        if any(marker in diagnostic for marker in (
            "can't find", "no server", "no sessions", "missing pane",
        )):
            return "missing", "exact tmux pane is absent"
        if tmux_server_absent(diagnostic) and _created_before_boot(record):
            # An absent socket file alone does not prove the server is dead
            # (a deleted socket, another TMUX_TMPDIR), but no tmux server
            # survives a reboot, so a Room from an earlier boot is gone (#140).
            return "missing", "no tmux server is running and the Room predates this boot"
        return "unavailable", str(exc)


def _prelaunch_owned_pane(
    record: Mapping[str, Any], tmux: TmuxAdapter,
) -> tuple[str, str] | None:
    """Recover a pane identity only when both durable ownership markers match."""
    session = record["tmux"]["session"]
    try:
        if not tmux.has_session(session):
            return None
        if tmux.session_option(session, SESSION_ROOM_OPTION) != record["room_id"]:
            return None
        pane = record["tmux"].get("pane_id")
        facts = (
            tmux.pane_facts(pane) if pane
            else tmux.window_pane_facts(session, record["tmux"]["window"])
        )
        if facts.session != session or facts.window != record["tmux"]["window"]:
            return None
        if tmux.pane_option(facts.pane_id, PANE_ROOM_OPTION) != record["room_id"]:
            return None
        if tmux.pane_option(facts.pane_id, PANE_PROJECT_OPTION) != _project_marker(
            record["project_id"]
        ):
            return None
        session_id = tmux.session_id(facts.pane_id)
        recorded_session_id = record["tmux"].get("session_id")
        if recorded_session_id is not None and recorded_session_id != session_id:
            return None
        return facts.pane_id, session_id
    except TmuxError:
        return None


def _action_identity(record: Mapping[str, Any]) -> dict[str, str]:
    tmux_record = record["tmux"]
    if not tmux_record.get("pane_id") or not tmux_record.get("session_id"):
        raise RoomError("room has no immutable tmux identity")
    return {
        "room_id": record["room_id"],
        "project_marker": _project_marker(record["project_id"]),
        "pane_id": tmux_record["pane_id"],
        "session_id": tmux_record["session_id"],
    }


def _result(
    record: Mapping[str, Any], *, state: str, detail: str, tmux: TmuxAdapter,
) -> dict[str, Any]:
    attach_argv = None
    attach = None
    if record["tmux"].get("pane_id") and record["tmux"].get("session_id"):
        attach_argv = tmux.room_attach_argv(**_action_identity(record))
        attach = shlex.join(attach_argv)
    return {
        "room_id": record["room_id"], "name": record["name"],
        "slug": record["slug"], "project_id": record["project_id"],
        "project_root": record["project_root"],
        "project_name": record["project_name"], "harness": record["harness"],
        "session": record["tmux"]["session"],
        "window": record["tmux"]["window"],
        "pane_id": record["tmux"].get("pane_id"),
        "session_id": record["tmux"].get("session_id"), "state": state,
        "detail": detail, "attach": attach,
        "attach_argv": attach_argv,
        "created_at": record["created_at"], "updated_at": record["updated_at"],
    }


def room_respawn_argv(
    asha_root: Path, harness: str, prompt: str, *, hub_session: bool,
    selection: Mapping[str, str] | None = None, resume_id: str | None = None,
    profile: str = "room", max_credits: int | None = None, native_id: str | None = None,
) -> list[str]:
    """The complete argv respawned into a Room pane, validated as tmux argv data.

    Built and checked before any Room record or pane exists (#95), so a value
    the transport cannot carry is refused as local validation, never after a
    pane was created.
    """
    argv = ["env"]
    for key in SCRUBBED_ROLE_ENV:
        argv.extend(["-u", key])
    if not hub_session:
        argv.extend(['-u', 'ASHA_HUB_SESSION_ID', '-u', 'ASHA_HUB_GENERATION'])
    # The encoded prompt remains data; resume identifiers and model
    # selection travel as exact argv entries, never shell text.
    argv.extend(room_tmux_argv(
        asha_root, harness, prompt, selection=selection, resume_id=resume_id or None,
        profile=profile, max_credits=max_credits, native_id=native_id,
    ))
    try:
        return validate_command_argv(argv)
    except TmuxError as exc:
        values = " ".join(f"{k}={v!r}" for k, v in (selection or {}).items())
        raise RoomError(
            "the harness command cannot be transported to tmux"
            + (f" (selection {values}; a model or effort may not be ';' or end with ';')" if values else "")
        ) from exc


def open_room(
    *, name: str, project: str, harness: str, prompt: str, config: Any,
    env: Mapping[str, str], tmux: TmuxAdapter, asha_root: Path,
    executable_finder: Callable[[str], str | None] = shutil.which,
    room_id: str | None = None,
    profile: str = "room", hub_session_id: str | None = None,
    hub_generation: int = 1, resume_id: str | None = None,
    selection: Mapping[str, str] | None = None,
    max_credits: int | None = None, native_id: str | None = None,
    copilot_home: str | None = None,
) -> dict[str, Any]:
    if profile not in {"worker", "room"}:
        raise RoomError("invalid project session profile")
    if resume_id is not None:
        if not isinstance(resume_id, str) or not resume_id or resume_id.startswith('-') or len(resume_id) > 512 or not resume_id.isprintable():
            raise RoomError('invalid native session ID')
        if harness not in {'claude', 'codex', 'pi'}:
            raise RoomError('native resume is not verified for this harness; open a new session')
    room_name, slug = _room_name(name)
    text = _prompt(prompt)
    try:
        selected_harness = validate_harness(harness)
    except HarnessError as exc:
        raise RoomError(str(exc)) from exc
    argv = room_respawn_argv(
        asha_root, selected_harness, text, hub_session=bool(hub_session_id),
        selection=selection, resume_id=resume_id, profile=profile,
        max_credits=max_credits, native_id=native_id,
    )
    command_key, harness_command = room_harness_command(selected_harness, env)
    if executable_finder(harness_command) is None:
        raise RoomError(
            f"{selected_harness} harness command {harness_command!r} is not installed"
        )
    selected_project = resolve_project(project, env=env)
    store = RoomStore(config)
    identity = str(uuid.uuid4()) if room_id is None else room_id
    try:
        identity = canonical_uuid(identity)
    except ModelError as exc:
        raise RoomError("room id must be a canonical UUID") from exc
    session = f"{config.session_prefix}room-{identity.replace('-', '')[:8]}"
    at = _now()
    record = {
        "contract": ROOM_CONTRACT, "room_id": identity, "name": room_name,
        "slug": slug, "project_id": selected_project["project_id"],
        "project_root": selected_project["root"],
        "project_name": selected_project["name"], "harness": selected_harness,
        "tmux": {
            "session": session, "session_id": None,
            "window": "room", "pane_id": None,
        },
        "created_at": at, "updated_at": at, "lifecycle": "creating",
        "prompt_digest": hashlib.sha256(text.encode("utf-8")).hexdigest(),
    }
    crossed_respawn = False
    with store.transaction(create=True):
        store.create(record)  # durable intent precedes the first tmux mutation
        expected_digest = store.digest(record)
        try:
            pane = tmux.create_task_session(
            session=session, window="room",
            start_directory=Path(selected_project["root"]),
            environment={
                "ASHA_HOME": str(config.asha_home), "ASHA_PERSONA": "1",
                "ASHA_SESSION_PROFILE": profile,
                **({"ASHA_HUB_SESSION_ID": hub_session_id,
                    "ASHA_HUB_GENERATION": str(hub_generation)} if hub_session_id else {}),
                "ASHA_ORCHESTRATOR_STANCE": "0", ROOM_ENV: identity,
                command_key: harness_command,
                # An unattended Copilot worker writes its record where the hub will read it,
                # whatever environment an already running tmux server holds.
                **({"COPILOT_HOME": copilot_home} if copilot_home else {}),
            },
            holder_argv=["sleep", "3600"],
            session_options={SESSION_ROOM_OPTION: identity},
            pane_options={
                PANE_ROOM_OPTION: identity,
                PANE_PROJECT_OPTION: _project_marker(selected_project["project_id"]),
            },
            pane_title=f"asha:room:{slug}:{selected_harness}",
            )
            record["tmux"]["pane_id"] = pane
            record["tmux"]["session_id"] = tmux.session_id(pane)
            record["updated_at"] = _now()
            store.save(record, expected_digest=expected_digest)
            expected_digest = store.digest(record)
            state, detail = _owned_state(record, tmux)
            if state not in {"open", "ended"}:
                raise RoomError(f"new room ownership could not be verified: {detail}")
            crossed_respawn = True
            tmux.respawn(pane, argv)
            record["lifecycle"] = "open"
            record["updated_at"] = _now()
            store.save(record, expected_digest=expected_digest)
        except BaseException as exc:
            if not crossed_respawn:
                exact: tuple[str, str] | None = None
                recovery_failure: BaseException | None = None
                cleanup_failure: BaseException | None = None
                persistence_failure: BaseException | None = None
                try:
                    exact = _prelaunch_owned_pane(record, tmux)
                except BaseException as recovery_exc:
                    recovery_failure = recovery_exc
                if exact is not None:
                    exact_pane, exact_session_id = exact
                    # Never write the in-memory one-ID intermediate state. The
                    # recovered pair is durable recovery identity even after a
                    # successful cleanup, making list/close deterministic.
                    record["tmux"]["pane_id"] = exact_pane
                    record["tmux"]["session_id"] = exact_session_id
                    try:
                        tmux.kill_owned_room(
                            room_id=identity,
                            project_marker=_project_marker(record["project_id"]),
                            pane_id=exact_pane, session_id=exact_session_id,
                        )
                    except BaseException as cleanup_exc:
                        cleanup_failure = cleanup_exc
                elif bool(record["tmux"].get("pane_id")) != bool(
                    record["tmux"].get("session_id")
                ):
                    record["tmux"]["pane_id"] = None
                    record["tmux"]["session_id"] = None
                record["lifecycle"] = "ended"
                record["updated_at"] = _now()
                try:
                    store.save(record, expected_digest=expected_digest)
                except BaseException as save_exc:
                    persistence_failure = save_exc
                guidance = (
                    f"room {identity} launch stopped before harness start; "
                    f"inspect with 'asha room list --json' and confirm cleanup with "
                    f"'asha room close {identity} --yes'"
                )
                failures = [
                    item for item in (
                        recovery_failure, cleanup_failure, persistence_failure,
                    ) if item is not None
                ]
                if failures:
                    guidance += "; recovery detail: " + "; ".join(
                        str(item) or type(item).__name__ for item in failures
                    )
                if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                    _set_recovery_guidance(exc, guidance)
                    raise
                if not isinstance(exc, (RoomError, TmuxError, OSError)):
                    _set_recovery_guidance(exc, guidance)
                    raise
                recovery_details = [
                    item for item in (recovery_failure, cleanup_failure)
                    if item is not None
                ]
                if persistence_failure is not None:
                    raise RoomError(
                        f"room launch failed before harness start: {exc}; "
                        f"record update also failed: {persistence_failure}"
                        + (
                            "; recovery detail: " + "; ".join(
                                str(item) or type(item).__name__
                                for item in recovery_details
                            ) if recovery_details else ""
                        )
                    ) from exc
                detail = ""
                if recovery_details:
                    detail = "; recovery detail: " + "; ".join(
                        str(item) or type(item).__name__
                        for item in recovery_details
                    )
                raise RoomError(
                    f"room launch failed before harness start: {exc}{detail}"
                ) from exc
            # The harness may have started. Never mask this uncertainty with a
            # second persistence attempt, and give the UUID-bound recovery path.
            guidance = (
                f"room launch outcome is uncertain after harness start for {identity}: "
                f"{exc}; run 'asha room list --json', inspect room {identity}, then "
                f"run 'asha room close {identity} --yes'"
            )
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                _set_recovery_guidance(exc, guidance)
                raise
            if not isinstance(exc, (RoomError, TmuxError, OSError)):
                _set_recovery_guidance(exc, guidance)
                raise
            raise RoomError(guidance) from exc
    return {"contract": ROOM_OPEN_CONTRACT, **_result(
        record, state="open", detail="room launched detached", tmux=tmux,
    )}


def list_rooms(store: RoomStore, *, tmux: TmuxAdapter) -> dict[str, Any]:
    rooms = []
    for record in store.list():
        state, detail = _owned_state(record, tmux)
        tmux_record = record["tmux"]
        if not tmux_record.get("pane_id") and not tmux_record.get("session_id"):
            recovered = _prelaunch_owned_pane(record, tmux)
            if recovered is not None:
                state, detail = (
                    "ended",
                    "failed launch holder is exact-marker-owned and recoverable by confirmed close",
                )
            elif state == "mismatch":
                detail = (
                    "failed launch identity recovery is unavailable or the readable "
                    "session name is foreign; retry confirmed close when tmux recovers"
                )
        if record["lifecycle"] == "ended" and state == "missing":
            state, detail = "ended", "room was closed"
        rooms.append(_result(record, state=state, detail=detail, tmux=tmux))
    counts: dict[str, int] = {}
    for room in rooms:
        counts[room["project_id"]] = counts.get(room["project_id"], 0) + (
            1 if room["state"] == "open" else 0
        )
    for room in rooms:
        room["shared_working_tree"] = (
            room["state"] == "open" and counts[room["project_id"]] > 1
        )
    return {"contract": ROOM_LIST_CONTRACT, "rooms": rooms}


def attach_room(store: RoomStore, selector: str, *, tmux: TmuxAdapter) -> dict[str, Any]:
    record = store.resolve(selector)
    state, detail = _owned_state(record, tmux)
    if record["lifecycle"] == "ended" and state == "missing":
        state, detail = "ended", "room was closed"
    if state != "open":
        if state == "mismatch":
            raise RoomError(f"room ownership mismatch: {detail}")
        raise RoomError(f"room {record['name']} is {state}: {detail}")
    return {"contract": ROOM_ATTACH_CONTRACT, **_result(
        record, state=state, detail=detail, tmux=tmux,
    )}


def room_switch_argv(
    attached: Mapping[str, Any], *, tmux: TmuxAdapter, client: str,
) -> list[str]:
    """The guarded switch-client form of an ``attach_room`` result for ``client`` (#113)."""
    return tmux.room_switch_argv(
        room_id=attached["room_id"],
        project_marker=_project_marker(attached["project_id"]),
        pane_id=attached["pane_id"], session_id=attached["session_id"],
        client=client,
    )


def close_room(
    store: RoomStore, selector: str, *, tmux: TmuxAdapter,
) -> dict[str, Any]:
    """Close one owned Room."""
    with store.transaction(create=False):
        record = store.resolve(selector)
        expected_digest = store.digest(record)
        tmux_record = record["tmux"]
        zero_identity = (
            not tmux_record.get("pane_id") and not tmux_record.get("session_id")
        )
        if zero_identity:
            recovered = _prelaunch_owned_pane(record, tmux)
            if recovered is not None:
                recovered_pane, recovered_session = recovered
                record["tmux"]["pane_id"] = recovered_pane
                record["tmux"]["session_id"] = recovered_session
                record["updated_at"] = _now()
                # This CAS must commit the kill identity before the irreversible
                # tmux action. A repeated close can then finish safely even if
                # kill succeeds but the final lifecycle save is interrupted.
                store.save(record, expected_digest=expected_digest)
                expected_digest = store.digest(record)
            else:
                recovery_state, recovery_detail = _owned_state(record, tmux)
                if recovery_state != "missing":
                    raise RoomError(
                        f"room immutable identity recovery is unavailable: "
                        f"{recovery_detail}; retry 'asha room close "
                        f"{record['room_id']} --yes' when tmux recovers; "
                        "no session was killed"
                    )
        state, detail = _owned_state(record, tmux)
        if state == "mismatch":
            raise RoomError(f"room ownership mismatch: {detail}; foreign session was not killed")
        if state == "unavailable":
            raise RoomError(f"room ownership is unavailable: {detail}; no session was killed")
        already = record["lifecycle"] == "ended" and state == "missing"
        # True: this close killed the owned session. False: no kill was
        # attempted. None: the kill reported failure and the pane is now gone,
        # so whether this close ended it is unknown.
        killed: bool | None = False
        if state in {"open", "ended"}:
            try:
                tmux.kill_owned_room(**_action_identity(record))
                killed = True
            except TmuxError as exc:
                changed_state, changed_detail = _owned_state(record, tmux)
                if changed_state != "missing":
                    raise RoomError(
                        f"room close refused because ownership changed: {exc}; "
                        f"{changed_detail}; no session was killed"
                    ) from exc
                killed, state, detail = None, changed_state, changed_detail
        record["lifecycle"] = "ended"
        record["updated_at"] = _now()
        store.save(record, expected_digest=expected_digest)
    return {
        "contract": ROOM_CLOSE_CONTRACT,
        **_result(record, state="ended", detail="room closed", tmux=tmux),
        "already_closed": already,
        "killed": killed, "observed_state": state, "observed_detail": detail,
    }


__all__ = [
    "PANE_PROJECT_OPTION", "PANE_ROOM_OPTION", "ROOM_ATTACH_CONTRACT",
    "ROOM_CLOSE_CONTRACT", "ROOM_CONTRACT", "ROOM_LIST_CONTRACT",
    "ROOM_OPEN_CONTRACT", "SESSION_ROOM_OPTION", "RoomError", "RoomStore",
    "attach_room", "close_room", "list_rooms", "open_room", "resolve_project",
    "room_harness_available", "room_harness_command", "room_launch_argv",
    "room_switch_argv", "room_tmux_argv",
]
