"""Freehand 0.1.6 native hook adapter. No Freehand imports or provider calls.

The installed hook command uses ``exec`` so this process's parent is Freehand.
Startup errors on a persona launch terminate that parent before prompt loading;
Freehand's observational startup hook would otherwise silently ignore them.
The launcher restores terminal settings and prints the retained startup error.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shlex
import signal
import stat
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent.parent
TAG = "asha:freehand-v1"
EVENTS = ("on_session_start", "pre_bash", "post_bash", "post_turn")
BEGIN = "\n<!-- asha:freehand-context:start -->\n"
END = "\n<!-- asha:freehand-context:end -->\n"
MAX_CONTEXT = 128 * 1024


def object_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate configuration key")
        result[key] = value
    return result


def read_json(path):
    try:
        value = json.loads(path.read_text(), object_pairs_hook=object_pairs)
    except FileNotFoundError:
        if path.is_symlink():
            raise ValueError("dangling configuration symlink") from None
        return {}
    if not isinstance(value, dict):
        raise ValueError("configuration must be an object")
    return value


def atomic_write(path, text):
    # Follow a dotfiles symlink, preserving its target mode, not its bytes.
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o600
    name = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            name = Path(stream.name)
            os.fchmod(stream.fileno(), mode)
            stream.write(text.encode())
            stream.flush()
            os.fsync(stream.fileno())
        name.replace(path)
    finally:
        if name is not None:
            name.unlink(missing_ok=True)


def hook_specs(home):
    command = "exec " + shlex.quote(str(home / "hooks/asha.sh"))
    return {event: {"command": command, "timeout_s": 60, "source": TAG} for event in EVENTS}


def entries(value):
    if isinstance(value, (str, dict)):
        return [value]
    if isinstance(value, list):
        return list(value)
    raise ValueError("hook event must be a command, object or list")


def settings(action, home, custody, *, dry_run=False, force=False):
    path = home / "config.json"
    config, receipt = read_json(path), read_json(custody)
    hooks = config.get("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError("hooks must be an object")
    hooks = dict(hooks)
    expected = hook_specs(home)
    recorded = receipt.get("entries", {}) if receipt.get("config") == str(path.resolve()) else {}
    if not isinstance(recorded, dict):
        raise ValueError("invalid Freehand hook receipt")
    if action == "check":
        for event, spec in expected.items():
            tagged = [item for item in entries(hooks.get(event, []))
                      if isinstance(item, dict) and item.get("source") == TAG]
            if tagged != [spec] or recorded.get(event) != spec:
                raise ValueError(f"Freehand hook missing, modified or unowned: {event}")
        return
    for event, spec in expected.items():
        current = entries(hooks.get(event, []))
        kept = []
        for item in current:
            if isinstance(item, dict) and item.get("source") == TAG:
                if item != recorded.get(event) and not (action == "install" and (force or item == spec)):
                    raise ValueError(f"modified Freehand hook preserved: {event}; inspect before reinstall/uninstall")
            else:
                kept.append(item)
        if action == "install":
            kept.append(spec)
        if kept:
            hooks[event] = kept
        else:
            hooks.pop(event, None)
    if dry_run:
        return
    if action == "install":
        atomic_write(custody, json.dumps({"config": str(path.resolve()), "entries": expected}, indent=2) + "\n")
    if hooks:
        config["hooks"] = hooks
    else:
        config.pop("hooks", None)
    if config != read_json(path):
        atomic_write(path, json.dumps(config, indent=2) + "\n")
    if action == "uninstall":
        custody.unlink(missing_ok=True)


def stripped(prompt):
    if BEGIN not in prompt and END not in prompt:
        return prompt
    if prompt.count(BEGIN) != 1 or prompt.count(END) != 1:
        raise ValueError("ambiguous owned prompt block; repair the session prompt manually")
    before, rest = prompt.split(BEGIN)
    _, after = rest.split(END)
    return before + after


def run_handler(name, payload, *, args=(), timeout=15):
    env = dict(os.environ, ASHA_HARNESS="freehand")
    result = subprocess.run(
        ["bash", str(ROOT / "plugins/session/hooks/handlers" / name), *args],
        input=json.dumps(payload), capture_output=True, text=True, env=env,
        timeout=timeout,
    )
    return result


def observation(event, payload):
    if os.environ.get("ASHA_HUB_SESSION_ID"):
        try:
            native_event = {"session-start": "SessionStart", "tool-started": "PreToolUse",
                            "tool-completed": "PostToolUse", "turn-stopped": "Stop"}[event]
            run_handler("control-event.sh", payload, args=(native_event,), timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            pass


def startup(payload):
    home = Path(os.environ.get("FREEHAND_HOME") or Path.home() / ".freehand")
    sid = payload.get("session")
    if not isinstance(sid, str) or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,199}", sid) is None:
        raise ValueError("invalid native session ID")
    directory = home / "sessions" / sid
    prompt_file = directory / "prompt.md"
    before = prompt_file.read_text()
    prompt = stripped(before)
    launch = os.environ.get("ASHA_FREEHAND_LAUNCH_DIR")
    inherited = os.environ.get("FREEHAND_SESSION")
    # A plain Freehand started by Bash inherits the caller's environment, not
    # its launch authorization. Its own session path is different.
    nested = bool(inherited and Path(inherited).resolve() != directory.resolve())
    worker = os.environ.get("ASHA_SESSION_PROFILE") == "worker"
    wrapped = os.environ.get("ASHA_HARNESS") == "freehand" and not nested
    if launch and wrapped and not worker:
        context = (Path(launch) / "context.md").read_text()
        if not context or len(context.encode()) > MAX_CONTEXT or BEGIN in context or END in context:
            raise ValueError("invalid launch context")
        native = dict(payload, session_id=sid, source="startup")
        try:
            memory = run_handler("session-start.sh", native).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            memory = "Published Memory unavailable; verify current state before relying on it."
        if memory and memory != "{}":
            context += "\n\n" + memory
        if len(context.encode()) > MAX_CONTEXT:
            raise ValueError("combined launch context exceeds the startup budget")
        prompt += BEGIN + context + END
    if prompt != before:
        atomic_write(prompt_file, prompt)
    if wrapped:
        observation("session-start", dict(payload, session_id=sid, source="startup"))


def hook(payload):
    event = payload.get("event")
    if event == "on_session_start":
        startup(payload)
        return 0
    native = dict(payload, session_id=payload.get("session"), tool_name="Bash",
                  tool_input={"command": payload.get("command", "")})
    # Never let a nested plain process report on the launcher conversation.
    inherited = os.environ.get("FREEHAND_SESSION")
    nested = bool(inherited and Path(inherited).name != payload.get("session"))
    if event == "pre_bash":
        # Secret guard expects file paths. These are lexical words, not shell
        # evaluation: expansion, indirection and paths beyond the cap remain
        # outside this soft guard. Never execute a shell to discover paths.
        try:
            lexer = shlex.shlex(str(payload.get("command", "")), posix=True, punctuation_chars=True)
            lexer.whitespace_split = True
            words = []
            for word in lexer:
                if len(words) >= 64:
                    break
                if word not in words:
                    words.append(word)
        except ValueError:
            words = []
        checks = [("policy-guard.sh", native, ())]
        if words:
            checks.append(("block-secrets.sh", dict(native, tool_input={"file_paths": words}), ("--paths",)))
        deadline = time.monotonic() + 5
        for handler, tool_payload, handler_args in checks:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                result = run_handler(handler, tool_payload, args=handler_args, timeout=remaining)
                if result.returncode == 2:
                    print(result.stderr.strip() or "Blocked by Asha policy", file=sys.stderr)
                    return 2
            except (OSError, subprocess.TimeoutExpired):
                # Same fail-open guard contract as the other harness adapters.
                pass
        if not nested:
            observation("tool-started", native)
    elif event == "post_bash" and not nested:
        try:
            run_handler("post-tool-use.sh", native)
        except (OSError, subprocess.TimeoutExpired):
            pass
        observation("tool-completed", native)
    elif event == "post_turn" and not nested:
        # Observational only: never a blocking Stop or semantic save.
        observation("turn-stopped", dict(native, stop_hook_active=True))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "uninstall", "check", "hook"))
    parser.add_argument("--home", type=Path)
    parser.add_argument("--custody", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    payload = {}
    try:
        if args.action == "hook":
            payload = json.loads(sys.stdin.read(256 * 1024), object_pairs_hook=object_pairs)
            if not isinstance(payload, dict):
                raise ValueError("invalid hook payload")
            return hook(payload)
        if args.home is None or args.custody is None:
            parser.error("settings actions require --home and --custody")
        settings(args.action, args.home, args.custody, dry_run=args.dry_run, force=args.force)
        return 0
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        message = "Freehand Asha bridge: " + ("invalid JSON configuration" if isinstance(exc, json.JSONDecodeError)
                                             else str(exc))
        print(message, file=sys.stderr)
        launch = os.environ.get("ASHA_FREEHAND_LAUNCH_DIR")
        if args.action == "hook" and payload.get("event") == "on_session_start" and launch:
            # This hook is exec'd directly by Freehand before Agent.start().
            # Its native nonblocking error contract must not silently discard
            # identity failure on a wrapped launch. No process discovery or
            # unrelated session is involved: terminate only this hook's parent.
            try:
                atomic_write(Path(launch) / "startup-error", message + "\n")
            finally:
                os.kill(os.getppid(), signal.SIGTERM)
        return 1


if __name__ == "__main__":
    sys.exit(main())
