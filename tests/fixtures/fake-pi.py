#!/usr/bin/env python3
"""Pi CLI fixture: version, chair packages and MCP entries; anything else echoes its arguments."""

import json
import os
import sys
from pathlib import Path


def edit(path, change):
    doc = json.loads(path.read_text()) if path.exists() else {}
    change(doc)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2) + "\n")


args = sys.argv[1:]
if log := os.environ.get("FAKE_PI_LOG"):
    with open(log, "a") as handle:
        print(json.dumps({"cwd": os.getcwd(), "args": args}), file=handle)
if args == ["--version"]:
    print("1.6.1")
elif args[:1] in (["install"], ["remove"]):
    action, scope, trust, source = args
    assert (scope, trust) == ("-l", "--approve") and sys.stdin.read() == ""
    if os.environ.get("FAKE_PI_OFFLINE"):
        sys.exit("npm error network unreachable")
    name = source.rpartition("@")[0]

    def packages(doc):
        kept = [p for p in doc.get("packages", []) if p.rpartition("@")[0] != name]
        doc["packages"] = kept + ([source] if action == "install" else [])
    edit(Path(".pi/settings.json"), packages)
elif args[:1] == ["mcp"]:
    home = Path(os.environ.get("PI_CODING_AGENT_DIR") or Path(os.environ["HOME"]) / ".pi/agent")
    if args[1] == "add":
        assert args[2:4] == ["--exposure", "direct"] and args[5] == "--"
        entry = {"command": args[6], "args": args[7:], "exposure": "direct"}
        edit(home / "mcp.json", lambda doc: doc.setdefault("mcpServers", {}).update({args[4]: entry}))
    else:
        assert args[1] == "remove" and len(args) == 3
        edit(home / "mcp.json", lambda doc: doc["mcpServers"].pop(args[2]))
else:
    print(json.dumps(args))
