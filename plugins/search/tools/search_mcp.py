#!/usr/bin/env python3
"""Serve the local search index over MCP stdio with the Python standard library."""

import argparse
import json
import sys
from pathlib import Path

# Installed readers may have a read-only source checkout.
sys.dont_write_bytecode = True

from search_index import MAX_QUERY_CHARS, default_config
from search_lookup import MAX_PATH, MAX_RESULTS, SearchTools, wire_json


SERVER = "asha-search"
VERSION = "0.2.0"
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
MAX_REQUEST_BYTES = 65536


def tool(name, description, properties, required):
    return {
        "name": name, "description": description,
        "inputSchema": {"type": "object", "properties": properties, "required": required,
                        "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    }


STRING = {"type": "string", "minLength": 1, "maxLength": MAX_PATH}
BEAT = {"type": "integer", "minimum": 1}
BEFORE = {**BEAT, "description": "Exclusive beat cutoff"}
ROOT = {**STRING, "description": "Configured root name or its exact absolute path"}
LIMIT = {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS, "default": MAX_RESULTS}
TOOLS = [
    tool("search", "Rank literal words or quoted phrases. With before, rank eligible RP beats and return one hit per part.",
         {"text": {"type": "string", "maxLength": MAX_QUERY_CHARS}, "kind": {"enum": ["canon", "rp"]},
          "project": {**STRING, "description": "Restrict configured roots to this absolute project directory"},
          "campaign": STRING, "root": ROOT, "limit": LIMIT, "before": BEFORE}, ["text"]),
    tool("recent", "List the newest published scene parts in a campaign by their newest eligible beat.",
         {"campaign": STRING, "root": ROOT, "limit": LIMIT, "before": BEFORE}, ["campaign"]),
    tool("read", "Return source text for root/path or an inclusive campaign/start/end range. Pass continuation as "
         "the next call's arguments unchanged. Pass before with a scene path or a range to read only eligible beats.",
         {"root": ROOT, "path": STRING, "campaign": STRING, "start": BEAT, "end": BEAT, "before": BEFORE,
          "cursor": {"type": "array", "minItems": 3, "maxItems": 3}}, []),
]


def rpc_error(code, message):
    return {"code": code, "message": message}


def call(tools, params):
    name = params.get("name")
    if name not in ("search", "recent", "read"):
        return None, rpc_error(-32602, "unknown tool")
    arguments = params.get("arguments", {})
    if not isinstance(arguments, dict):
        return None, rpc_error(-32602, "arguments must be an object")
    try:
        payload = getattr(tools, name)(**arguments)
        return {"content": [{"type": "text", "text": wire_json(payload)}], "isError": False}, None
    except TypeError:
        message = "missing or unexpected tool arguments"
    except ValueError as exc:
        message = str(exc)
    return {"content": [{"type": "text", "text": message}], "isError": True}, None


def response(tools, request):
    base = {"jsonrpc": "2.0", "id": None}
    if not isinstance(request, dict) or request.get("jsonrpc") != "2.0" or not isinstance(request.get("method"), str):
        return {**base, "error": rpc_error(-32600, "invalid request")}
    if "id" not in request:
        return None
    request_id = request["id"]
    if not (type(request_id) is int and -2**63 <= request_id < 2**63 or
            isinstance(request_id, str) and len(request_id) <= 160
            and all(not 0xD800 <= ord(char) <= 0xDFFF for char in request_id)):
        return {**base, "error": rpc_error(-32600, "invalid request id")}
    base["id"] = request_id
    params = request.get("params", {})
    if not isinstance(params, dict):
        return {**base, "error": rpc_error(-32602, "params must be an object")}
    method = request["method"]
    if method == "initialize":
        version = params.get("protocolVersion")
        result = {"protocolVersion": version if version in PROTOCOLS else PROTOCOLS[0],
                  "serverInfo": {"name": SERVER, "version": VERSION}, "capabilities": {"tools": {}}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        result, error = call(tools, params)
        if error:
            return {**base, "error": error}
    else:
        return {**base, "error": rpc_error(-32601, "method not found")}
    return {**base, "result": result}


def serve(tools, incoming, outgoing):
    while line := incoming.readline(MAX_REQUEST_BYTES + 1):
        if len(line) > MAX_REQUEST_BYTES:
            while line and not line.endswith(b"\n"):
                line = incoming.readline(MAX_REQUEST_BYTES + 1)
            reply = {"jsonrpc": "2.0", "id": None, "error": rpc_error(-32700, "request exceeds byte limit")}
        else:
            try:
                request = json.loads(line.decode("utf-8"))
            except (ValueError, RecursionError):
                reply = {"jsonrpc": "2.0", "id": None, "error": rpc_error(-32700, "invalid JSON")}
            else:
                reply = response(tools, request)
        if reply is not None:
            outgoing.write(wire_json(reply).encode() + b"\n")
            outgoing.flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=default_config())
    parser.add_argument("--index", type=Path)
    args = parser.parse_args()
    serve(SearchTools(args.config, args.index), sys.stdin.buffer, sys.stdout.buffer)


if __name__ == "__main__":
    main()
