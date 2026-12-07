#!/usr/bin/env python3
"""Stand-in for `codex mcp get|add` that rewrites config.toml as codex-cli 0.172.0 does.

Observed on scratch homes: line ends become LF; every mcp_servers table is
written afresh behind one blank line, which drops the comments above, inside and
beside it; the new table follows the last of them; other tables and their
comments stay; the file ends up mode 0600. Handles flat `[table]` fixtures only.
"""

import json
import os
import re
import sys
from pathlib import Path

tomllib = __import__("tomllib" if sys.version_info >= (3, 11) else "tomli")

config = Path(os.environ.get("CODEX_HOME") or Path(os.environ["HOME"]) / ".codex") / "config.toml"
text = config.read_bytes().decode().replace("\r\n", "\n")

if sys.argv[1:3] == ["mcp", "get"] and sys.argv[4:] == ["--json"]:
    name = sys.argv[3]
    entry = tomllib.loads(text).get("mcp_servers", {}).get(name)
    if entry is None:
        sys.exit(f"Error: No MCP server named '{name}' found.")
    print(json.dumps({
        "name": name, "enabled": True, "disabled_reason": None,
        "transport": {"type": "stdio", "command": entry["command"], "args": entry.get("args", []),
                      "env": None, "env_vars": [], "cwd": None},
        "enabled_tools": None, "disabled_tools": None,
        "startup_timeout_sec": None, "tool_timeout_sec": None,
    }))
    sys.exit(0)

if sys.argv[1:3] != ["mcp", "add"] or sys.argv[4:5] != ["--"]:
    sys.exit("unexpected CLI arguments")
name, command, *args = sys.argv[3], *sys.argv[5:]

# Each table is [lines before its header, header, body]; the first has no header.
tables = [[[], None, []]]
pending = []
for line in text.split("\n"):
    if not line.strip() or line.lstrip().startswith("#"):
        pending.append(line)
    elif line.startswith("["):
        tables.append([pending, line, []])
        pending = []
    else:
        tables[-1][2] += [*pending, line]
        pending = []

out, place = [], None
for before, header, body in tables:
    if header and header.startswith("[mcp_servers."):
        keys = (re.sub(r"\s+#[^\"']*$", "", line) for line in body
                if line.strip() and not line.lstrip().startswith("#"))
        out += ["", header, *keys]
        place = len(out)
    else:
        out += [*before, *([header] if header else []), *body]
place = len(out) if place is None else place
out[place:place] = ["", f"[mcp_servers.{name}]", f"command = {json.dumps(command)}",
                    f"args = {json.dumps(args)}"]
config.write_bytes("\n".join(out + pending).encode())
config.chmod(0o600)
