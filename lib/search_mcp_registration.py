"""Own one native MCP registration and leave unrelated harness configuration intact."""

import argparse
import json
import os
import stat
import sys
import tempfile
from pathlib import Path

NAME = "asha-search"
START = "# >>> Asha search MCP >>>"
END = "# <<< Asha search MCP <<<"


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


def json_bytes(doc):
    return (json.dumps(doc, ensure_ascii=True, indent=2) + "\n").encode()


def toml_data(raw):
    parser = __import__("tomllib" if sys.version_info >= (3, 11) else "tomli")
    return parser.loads(raw.decode("utf-8"))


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


def atomic_replace(path, before, after):
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = stat.S_IMODE(path.stat().st_mode) if before is not None else 0o600
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".asha-search-", delete=False) as file:
        temp = Path(file.name)
        try:
            os.fchmod(file.fileno(), mode)
            file.write(after)
            file.close()
            if read(path) != before:
                raise ValueError("configuration changed during registration")
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def config_data(harness, raw):
    key = "mcpServers" if harness == "claude" else "mcp_servers"
    doc = (json_data if harness == "claude" else toml_data)(raw) if raw is not None else {}
    entries = doc.get(key, {})
    if not isinstance(entries, dict):
        raise ValueError("native MCP registry is not a mapping")
    return doc, key, entries


def codex_block(entry, raw):
    sep = "\n" if raw else ""
    # TOML basic strings use Unicode escapes for control characters and share
    # the other JSON string escapes. Keep printable Unicode as-is.
    args = json.dumps(entry["args"], ensure_ascii=False).replace("\x7f", "\\u007F")
    return (f'{sep}{START}\n[mcp_servers."{NAME}"]\ncommand = "python3"\n'
            f"args = {args}\n{END}\n")


def without_entry(doc, key):
    copy = dict(doc)
    others = {name: value for name, value in doc.get(key, {}).items() if name != NAME}
    if others:
        copy[key] = others
    else:
        copy.pop(key, None)
    return copy


def remove_registration(harness, raw, doc, key, receipt):
    if harness == "claude":
        return json_bytes(without_entry(doc, key))
    block = receipt.get("block")
    if not isinstance(block, str) or raw.count(block.encode()) != 1:
        raise ValueError("owned Codex MCP section was edited; preserve it")
    updated = raw.replace(block.encode(), b"", 1)
    if without_entry(doc, key) != without_entry(toml_data(updated), key) or NAME in toml_data(updated).get(key, {}):
        raise ValueError("removing the owned Codex MCP section would alter other settings")
    return updated


def manage(action, harness, config, custody, server, search_config, index, dry_run):
    entry = {"command": "python3", "args": ["-B", str(server), "--config", str(search_config), "--index", str(index)]}
    if harness == "claude":
        entry["type"] = "stdio"
    receipt_raw = read(custody)
    if action == "uninstall" and receipt_raw is None:
        return ""
    receipt = json_data(receipt_raw) if receipt_raw is not None else {}
    raw = read(config)
    doc, key, entries = config_data(harness, raw)
    native = entries.get(NAME)
    same_file = receipt.get("config") == str(config.resolve())
    owned = NAME in entries and same_file and receipt.get("entry") == native
    if action == "check":
        if native != entry or not owned:
            raise ValueError("registration missing, changed or user-managed; inspect native MCP settings")
        if not server.is_file():
            raise ValueError("registered search MCP entry point is missing")
        if harness == "codex":
            remove_registration(harness, raw, doc, key, receipt)
        return "search MCP registration matches"
    if action == "uninstall":
        if not owned:
            return "user-managed search MCP entry preserved" if NAME in entries else ""
        updated = remove_registration(harness, raw, doc, key, receipt)
        if not dry_run:
            atomic_replace(config, raw, updated)
            custody.unlink()
        return "would remove search MCP registration" if dry_run else "removed search MCP registration"

    if NAME in entries:
        if not owned:
            return "user-managed search MCP entry preserved"
        if native == entry:
            return "search MCP registration matches"
        base = remove_registration(harness, raw, doc, key, receipt)
        doc, key, entries = config_data(harness, base)
    else:
        base = raw
    if not server.is_file():
        raise ValueError("search MCP entry point is missing")
    receipt = {"config": str(config.resolve()), "entry": entry}
    if harness == "claude":
        updated = json_bytes({**doc, key: {**entries, NAME: entry}})
    else:
        block = codex_block(entry, base)
        receipt["block"] = block
        updated = (base or b"") + block.encode()
        # Verify the appended table neither changes meaning elsewhere nor
        # defines the server inside a foreign multiline value.
        proposed = toml_data(updated)
        if proposed.get(key, {}).get(NAME) != entry or without_entry(doc, key) != without_entry(proposed, key):
            raise ValueError("cannot append the native MCP section to this config")
    if not dry_run:
        atomic_replace(config, raw, updated)
        atomic_replace(custody, receipt_raw, json_bytes(receipt))
    return "would register search MCP" if dry_run else "registered search MCP"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "uninstall", "check"))
    parser.add_argument("harness", choices=("claude", "codex"))
    for name in ("config", "custody", "server", "search_config", "index"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        result = manage(**vars(args))
    except (OSError, ValueError, ImportError) as exc:
        # Native parse failures can include user config values. Avoid echoing
        # configuration text or credentials to installer or doctor output.
        message = "invalid native MCP configuration" if type(exc).__name__ in (
            "JSONDecodeError", "TOMLDecodeError", "UnicodeDecodeError"
        ) else str(exc)
        print(f"[{args.harness}] search MCP: {message}", file=sys.stderr)
        return 1
    if result:
        print(f"[{args.harness}] {result}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
