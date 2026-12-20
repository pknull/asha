"""Own one native MCP registration and leave unrelated harness configuration intact."""

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

NAME = "asha-search"
NOT_REGISTERED = "search MCP not registered"


def json_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate key in configuration")
        value[key] = item
    return value


def json_data(raw):
    doc = json.loads(raw, object_pairs_hook=json_object)
    if not isinstance(doc, dict):
        raise ValueError("expected a JSON object")
    return doc


def read(path):
    try:
        mode = path.stat().st_mode
    except FileNotFoundError:
        if path.is_symlink():
            raise ValueError("configuration is a dangling symlink")
        return None
    if not stat.S_ISREG(mode):
        raise ValueError("configuration is not a regular file")
    return path.read_bytes()


def write_receipt(path, before, receipt):
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".asha-search-", delete=False) as file:
        temp = Path(file.name)
        try:
            file.write((json.dumps(receipt, indent=2) + "\n").encode())
            file.flush()
            os.fsync(file.fileno())
            file.close()
            if read(path) != before:
                raise ValueError("search MCP receipt changed during registration")
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def codex_entry(command, args):
    # Preserve the existing Codex receipt format.
    return {
        "name": NAME, "enabled": True, "disabled_reason": None,
        "transport": {"type": "stdio", "command": command, "args": args,
                      "env": None, "env_vars": [], "cwd": None},
        "enabled_tools": None, "disabled_tools": None,
        "startup_timeout_sec": None, "tool_timeout_sec": None,
    }


def json_entry(config, key="mcpServers"):
    # Claude's get prints argv joined with spaces and Pi has no get. Compare
    # the user-scope config entry for exact argument boundaries.
    raw = read(config)
    entries = json_data(raw).get(key, {}) if raw is not None else {}
    if not isinstance(entries, dict):
        raise ValueError("native MCP registry is not a mapping")
    entry = entries.get(NAME)
    if NAME in entries and not isinstance(entry, dict):
        raise ValueError("invalid native search MCP entry")
    return entry


def cli_call(executable, cwd, action, *args):
    try:
        return subprocess.run(
            [executable, "mcp", action, *args], cwd=cwd, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=30,
        )
    except subprocess.TimeoutExpired:
        raise ValueError(f"native MCP {action} timed out") from None


def cli_success(result, action):
    if result.returncode:
        raise ValueError(f"native MCP {action} failed (exit {result.returncode})")


def native_entry(harness, executable, cwd, config):
    if harness in ("claude", "pi", "freehand"):
        return json_entry(config, "mcp_servers" if harness == "freehand" else "mcpServers")
    result = cli_call(executable, cwd, "get", NAME, "--json")
    if result.returncode == 1 and f"Error: No MCP server named '{NAME}' found." in result.stderr.splitlines():
        return None
    cli_success(result, "get")
    entry = json_data(result.stdout)
    if entry.get("name") != NAME or not isinstance(entry.get("transport"), dict):
        raise ValueError("unexpected Codex MCP get response")
    return entry


def receipt_entry(harness, receipt):
    entry = receipt.get("entry")
    if harness == "codex" and isinstance(entry, dict) and entry.keys() == {"command", "args"}:
        return codex_entry(entry["command"], entry["args"])
    return entry


def registration_fields(harness, entry):
    if not isinstance(entry, dict):
        return None
    if harness == "claude":
        return entry.get("type"), entry.get("command"), entry.get("args")
    if harness == "freehand":
        return (entry.get("command"), entry.get("args"), entry.get("env", {}), entry.get("enabled", True),
                entry.get("url"), entry.get("headers"), entry.get("persistent", False))
    if harness == "pi":
        # A disabled or hidden server is the owner's change, so it differs here.
        return entry.get("command"), entry.get("args"), entry.get("exposure"), entry.get("enabled", True)
    transport = entry.get("transport")
    if not isinstance(transport, dict):
        return None
    return entry.get("enabled"), transport.get("type"), transport.get("command"), transport.get("args")


def manage(action, harness, config, custody, server, search_config, index, dry_run, executable, cwd):
    exe = shutil.which(executable or harness)
    if exe is None:
        if action != "install" and custody.exists():
            if action == "check":
                raise ValueError("registered by Asha; native CLI unavailable to verify")
            raise ValueError("registered by Asha; native CLI unavailable, entry left in place")
        return f"{NOT_REGISTERED} (native CLI unavailable)"
    executable = str(Path(exe).absolute())
    receipt_raw = read(custody)
    if action == "uninstall" and receipt_raw is None:
        return ""
    receipt = json_data(receipt_raw) if receipt_raw is not None else {}
    command = "python3"
    args = ["-B", str(server), "--config", str(search_config), "--index", str(index)]
    entry = {"claude": {"type": "stdio", "command": command, "args": args, "env": {}},
             "pi": {"command": command, "args": args, "exposure": "direct"},
             "freehand": {"command": command, "args": args},
             "codex": codex_entry(command, args)}[harness]
    same_file = receipt.get("config") == str(config.resolve())
    scope = ["--scope", "user"] if harness == "claude" else []
    # Without this Pi keeps the tools out of the list the model sees.
    exposure = ["--exposure", "direct"] if harness == "pi" else []
    native = native_entry(harness, executable, cwd, config)
    native_fields = registration_fields(harness, native)
    expected_fields = registration_fields(harness, entry)
    recorded_fields = registration_fields(harness, receipt_entry(harness, receipt))
    owned = native_fields is not None and same_file and recorded_fields == native_fields
    matches = native_fields == expected_fields
    if action == "check":
        if native is None:
            if receipt_raw is not None:
                raise ValueError(f"{NOT_REGISTERED}; rerun the installer")
            return NOT_REGISTERED
        if not matches or not owned:
            raise ValueError("registration changed or user-managed; inspect native MCP settings")
        if not server.is_file():
            raise ValueError("registered search MCP entry point is missing")
        if harness == "claude":
            result = cli_call(executable, cwd, "get", NAME)
            cli_success(result, "get")
            if "  Scope: User config (available in all your projects)" not in result.stdout.splitlines():
                raise ValueError("Claude MCP get did not resolve the user-scope entry")
        return "search MCP registration matches"

    if native is not None and not owned:
        return "user-managed search MCP entry preserved"
    if action == "install":
        if not server.is_file():
            raise ValueError("search MCP entry point is missing")
        if owned and matches:
            return "search MCP registration matches"
    if dry_run:
        if action == "install":
            return "would register search MCP"
        return "would remove search MCP registration" if owned else ""

    if owned and (action == "uninstall" or not matches):
        # Keep custody of the old entry until its removal succeeds. An
        # interruption after the removal leaves an absent entry to reinstall.
        cli_success(cli_call(executable, cwd, "remove", *scope, NAME), "remove")
        if native_entry(harness, executable, cwd, config) is not None:
            raise ValueError("native MCP entry is still present after removal")
    if action == "uninstall":
        custody.unlink()
        return "removed search MCP registration" if owned else ""

    if not same_file or recorded_fields != expected_fields:
        intended_receipt = {"config": str(config.resolve()), "entry": entry}
        write_receipt(custody, receipt_raw, intended_receipt)
    if not matches:
        cli_success(cli_call(executable, cwd, "add", *scope, *exposure, NAME, "--", command, *args), "add")
        published = native_entry(harness, executable, cwd, config)
        if registration_fields(harness, published) != expected_fields:
            raise ValueError("native MCP entry did not match the receipt after registration")
    return "registered search MCP"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "uninstall", "check"))
    parser.add_argument("harness", choices=("claude", "codex", "pi", "freehand"))
    for name in ("config", "custody", "server", "search_config", "index"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--executable")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        # Inspect the global/user registry from outside the invoking project
        # and its MCP overrides and Claude project trust.
        with tempfile.TemporaryDirectory(prefix="asha-search-mcp-") as cwd:
            result = manage(**vars(args), cwd=cwd)
    except (OSError, ValueError) as exc:
        # Native parse failures can include user config values. Avoid echoing
        # configuration text or credentials to installer or doctor output.
        message = "invalid native MCP configuration" if type(exc).__name__ in (
            "JSONDecodeError", "UnicodeDecodeError"
        ) else str(exc)
        print(f"[{args.harness}] search MCP: {message}", file=sys.stderr)
        return 1
    if result:
        print(f"[{args.harness}] {result}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
