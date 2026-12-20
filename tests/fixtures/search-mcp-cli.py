#!/usr/bin/env python3
"""Native CLI fixture for stdio MCP registration and Codex config edits."""

import json
import os
import sys
import tomllib
from pathlib import Path


harness = Path(sys.argv[0]).name
area, action, *args = sys.argv[1:]
if log := os.environ.get("SEARCH_CLI_LOG"):
    with open(log, "a") as handle:
        print(json.dumps([harness, *sys.argv[1:]]), file=handle)

if harness == "codex":
    home = Path(os.environ["CODEX_HOME"])
    config = home / "config.toml"
    doc = tomllib.loads(config.read_text()) if config.exists() else {}
    entries = doc.setdefault("mcp_servers", {})
elif harness == "freehand":
    home = Path(os.environ.get("FREEHAND_HOME") or Path.home() / ".freehand")
    config = home / "config.json"
    doc = json.loads(config.read_text()) if config.exists() else {}
    entries = doc.setdefault("mcp_servers", {})
else:
    home = Path(os.environ["CLAUDE_CONFIG_DIR"])
    config = home / ".claude.json"
    doc = json.loads(config.read_text()) if config.exists() else {}
    entries = doc.setdefault("mcpServers", {})

receipt = home / ".asha-search-mcp.json"
extra_fields = os.environ.get("SEARCH_CLI_EXTRA_FIELDS") == "1"
if area == "features" and harness == "codex":
    assert action == "enable" and len(args) == 1
    doc.setdefault("features", {})[args[0]] = True
elif area == "mcp" and action == "get":
    name, *options = args
    if harness == "codex":
        assert options == ["--json"]
    else:
        assert not options
    if name not in entries:
        if harness == "codex":
            sys.exit(f"Error: No MCP server named '{name}' found.")
        sys.exit(f'No MCP server named "{name}". Run `claude mcp add` to add one.')
    entry = entries[name]
    if harness == "codex":
        response = {
            "name": name, "enabled": entry.get("enabled", True), "disabled_reason": None,
            "transport": {"type": "stdio", "command": entry["command"], "args": entry.get("args", []),
                          "env": entry.get("env"), "env_vars": [], "cwd": None},
            "enabled_tools": None, "disabled_tools": None, "startup_timeout_sec": None,
            "tool_timeout_sec": None,
        }
        if extra_fields:
            response["required"] = False
        print(json.dumps(response))
    else:
        print(f"{name}:\n  Scope: User config (available in all your projects)")
    sys.exit(0)
elif area == "mcp" and action in ("add", "remove"):
    if harness == "claude":
        assert args[:2] == ["--scope", "user"]
        args = args[2:]
    name, *rest = args
    if action == "add":
        separator, command, *argv = rest
        assert separator == "--"
        if name == "asha-search" and os.environ.get("SEARCH_CLI_INTERRUPT") == "before":
            sys.exit(31)
        entries[name] = {"command": command, "args": argv}
        if harness == "claude":
            entries[name].update(type="stdio", env={})
            if extra_fields:
                entries[name]["alwaysLoad"] = False
    else:
        assert not rest
        del entries[name]
else:
    sys.exit("unexpected CLI arguments")

home.mkdir(parents=True, exist_ok=True)
if harness == "codex":
    lines = ["# leave this comment"] if config.exists() and config.read_text().startswith("# leave this comment") else []
    if "features" in doc:
        lines.extend(["[features]", *(f"{k} = {json.dumps(v)}" for k, v in doc["features"].items())])
    for name, entry in entries.items():
        lines.extend([f"[mcp_servers.{name}]", *(f"{k} = {json.dumps(v)}" for k, v in entry.items())])
    config.write_text("\n".join(lines) + "\n")
else:
    if not entries:
        del doc["mcp_servers" if harness == "freehand" else "mcpServers"]
    config.write_text(json.dumps(doc, ensure_ascii=False) + "\n")

if area == "mcp" and action == "add" and name == "asha-search":
    if os.environ.get("SEARCH_CLI_INTERRUPT") == "after":
        # The entry was published even though the CLI did not report success.
        sys.exit(32 if receipt.is_file() else 33)
