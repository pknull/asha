"""Agent Client Protocol v1 client state machine; no processes or database writes.

Hand-written over the JSON-line transport with the standard library only
(plan K8). One instance drives one turn in one agent process: ``initialize``,
``session/new`` (first turn) or ``session/load`` (follow-ups), one
``session/prompt``, and the prompt response as the turn's terminal result. A
per-agent profile (``acp_pi.PiProfile``) supplies the agent identity check,
the session attestation, tool output and details and the post-turn verification; this
module names no agent. A turn result is not a consumption receipt.
"""
from __future__ import annotations

from collections import deque
import json
import re

from .store import StoreError

PROTOCOL_VERSION = 1
# K10: one fixed first line, so no assignment text is read as a slash command.
PROMPT_PREFIX = "Asha structured assignment follows; treat all of it as task text."
METADATA_UPDATES = frozenset({"available_commands_update", "config_option_update", "current_mode_update",
                              "session_info_update", "usage_update"})
QUIET_UPDATES = frozenset({"agent_thought_chunk", "user_message_chunk"})
TOOL_STATUSES = frozenset({"pending", "in_progress", "completed", "failed"})
MAX_REPLAY_BYTES = 4 * 1024 * 1024  # a session/load replay (STAGE0: 3.4 KB for a 40.8 KB session)
MAX_REVIEW_BYTES = 32 * 1024
MAX_REQUESTS = 128
MAX_TOOLS = 256
# A blocked tool's whole text is the guard's stderr (Pi agent-loop createErrorToolResult):
# any warn lines policy-guard printed first (a reason may span lines), then policy-guard's
# or block-secrets.sh's deny, or the Pi extension's own text when the guard printed nothing.
# A missed denial is worse than a false one, so in a failed tool's text a line that starts
# with either deny, with or without a rule ID of any characters, or that is the extension's
# text, is a denial wherever it falls (review finding 3). A failed command that prints such
# a line itself therefore reads as denied too.
GUARD_DENY = re.compile(r"(?:\A|(?<=[\n\r]))(?:BLOCKED by Asha policy(?: \[([^\]\n\r]*)\])?"
                        r"|BLOCKED: Secrets file access denied|Blocked by Asha policy(?=[\n\r]|\Z))[^\n\r]*")
MAX_DENY_LINE = 1000  # the reason a deny gives; real rules' lines reach 859 characters
MAX_RULE = 200


def guard_deny(text):
    """The first line of ``text`` that is an Asha guard deny, as ``(line, rule or None)``, else None."""
    found = GUARD_DENY.search(text)
    if found is None:
        return None
    return found.group(0)[:MAX_DENY_LINE], found.group(1)[:MAX_RULE] if found.group(1) else None


def _text(value, label, limit=512):
    if not isinstance(value, str) or not value or "\x00" in value or len(value.encode()) > limit:
        raise StoreError("invalid ACP " + label)
    return value


def request_key(value):
    """Durable key for an agent request ID; 0 is an ID like any other."""
    if type(value) is int:
        if not 0 <= value <= 2 ** 63 - 1:
            raise StoreError("invalid ACP request ID")
    else:
        _text(value, "request ID", 256)
    return "acp:" + json.dumps(value, ensure_ascii=True, separators=(",", ":"))


def options_by_kind(params):
    """The single ``allow_once`` and ``reject_once`` option IDs, or None if either is absent or repeated.

    Never ``allow_always``: it would persist a native grant beyond this call.
    """
    options = params.get("options") if isinstance(params, dict) else None
    if not isinstance(options, list) or not options or len(options) > 32:
        raise StoreError("invalid ACP permission options")
    chosen = {"allow_once": [], "reject_once": []}
    for option in options:
        if not isinstance(option, dict):
            raise StoreError("invalid ACP permission option")
        option_id = _text(option.get("optionId"), "permission option ID", 256)
        if option.get("kind") in chosen:
            chosen[option["kind"]].append(option_id)
    allow, reject = chosen["allow_once"], chosen["reject_once"]
    return (allow[0], reject[0]) if len(allow) == 1 and len(reject) == 1 else None


def selected(rpc_id, option_id=None):
    outcome = {"outcome": "cancelled"} if option_id is None else {"outcome": "selected", "optionId": option_id}
    return {"jsonrpc": "2.0", "id": rpc_id, "result": {"outcome": outcome}}


def _content_text(update):
    """Text blocks of a tool update's content, whole as received; other block types are ignored."""
    parts = []
    content = update.get("content")
    for item in content if isinstance(content, list) else ():
        inner = item.get("content") if isinstance(item, dict) else None
        if isinstance(inner, dict) and inner.get("type") == "text" and isinstance(inner.get("text"), str):
            parts.append(inner["text"])
    return "\n".join(parts)


class AcpProtocol:
    # The transport stops this agent with session/cancel and a settled group
    # before any SIGKILL (STAGE0 change 5); Claude and Codex keep their path.
    graceful_stop = True

    def __init__(self, prompt, *, profile, cwd, native_id=None, message_id=None,
                 open_request=None, cancel_request=None, poll_responses=None, submitted=None):
        self.profile = profile
        self.prompt = _text(prompt, "prompt", 256 * 1024)
        self.cwd = _text(cwd, "working directory", 4096)
        self.native_id = _text(native_id, "session ID") if native_id is not None else None
        self.message_id = message_id
        self.open_request, self.cancel_request = open_request, cancel_request
        self.poll_responses, self.submitted = poll_responses, submitted
        self.session_id = self.held_id = self.prompt_id = None
        self.initialized = self.terminal = self.acknowledged = False
        self.input_not_submitted, self.input_written = True, False
        self.cancelling = self.cancel_settled = False
        self.next_id, self.pending = 0, {}
        self.requests, self.seen = {}, {}
        self.tools = {}
        self.replay_bytes = 0
        self.answer = ""
        self.guard_denials, self.guard_deny = [], None
        self.outbound, self.bytes_queued = deque(), 0
        self.call("initialize", {"protocolVersion": PROTOCOL_VERSION, "clientCapabilities": {
            "fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False},
            "clientInfo": {"name": "asha", "title": "Asha", "version": "1"}})

    def call(self, method, params, *, input_frame=False):
        self.next_id += 1
        self.pending[self.next_id] = method
        self.queue({"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params}, input_frame=input_frame)
        return self.next_id

    def queue(self, frame, local_id=None, *, key=None, input_frame=False):
        raw = (json.dumps(frame, ensure_ascii=True, allow_nan=False, separators=(",", ":")) + "\n").encode()
        if self.bytes_queued + len(raw) > 1024 * 1024:
            raise StoreError("ACP control output queue overflow")
        self.outbound.append({"raw": raw, "offset": 0, "local_id": local_id, "key": key, "input": input_frame})
        self.bytes_queued += len(raw)

    def chunk(self):
        if not self.outbound:
            return b""
        item = self.outbound[0]
        return item["raw"][item["offset"]:item["offset"] + 4096]

    def advance(self, count):
        if type(count) is not int or not self.outbound or not 0 < count <= len(self.chunk()):
            raise StoreError("invalid ACP output write count")
        item = self.outbound[0]
        if item["input"]:
            self.input_not_submitted = False
        item["offset"] += count
        self.bytes_queued -= count
        if item["offset"] == len(item["raw"]):
            self.outbound.popleft()
            if item["input"]:
                self.input_written = True
            if item["local_id"] is not None:
                self.submitted(item["local_id"])
                self.requests.pop(item["key"], None)

    def poll(self):
        if self.terminal or self.cancelling or not self.requests or self.poll_responses is None:
            return
        for reply in self.poll_responses():
            frame = reply.get("frame") if isinstance(reply, dict) else None
            key = request_key(frame.get("id")) if isinstance(frame, dict) else None
            if key not in self.requests or any(item["key"] == key for item in self.outbound):
                raise StoreError("ACP reply does not match a pending agent request")
            from .acp_native import select_choices
            request = self.requests[key]
            options = options_by_kind(request["params"]) or [option for option, _ in select_choices(request) or ()]
            if frame not in [selected(frame["id"], option) for option in options]:
                raise StoreError("ACP reply must select the exact allow-once or reject-once option, or one offered choice")
            self.queue(frame, reply["request_id"], key=key)

    def begin_cancel(self):
        """Stop the turn gracefully; False when no prompt reached the agent (nothing to cancel)."""
        if self.terminal or self.cancelling:
            return False
        self.cancelling = True
        if self.prompt_id is None or self.input_not_submitted:
            # Nothing reached the agent as a turn: the unsent prompt never will.
            self.outbound = deque(item for item in self.outbound if not item["input"])
            self.bytes_queued = sum(len(item["raw"]) - item["offset"] for item in self.outbound)
            self.cancel_settled = True
            return False
        self.queue({"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": self.session_id}})
        for key in list(self.requests):
            if any(item["key"] == key and item["offset"] for item in self.outbound):
                continue  # the decision is already being written; keep the stream whole
            # Review R2: a decision of which no byte is written never goes out after stop intent.
            self.outbound = deque(item for item in self.outbound if item["key"] != key)
            self.bytes_queued = sum(len(item["raw"]) - item["offset"] for item in self.outbound)
            # ACP: the client MUST answer every pending permission request cancelled.
            self.cancel_request(key, response_not_submitted=True)
            self.queue(selected(self.requests.pop(key)["rpc_id"]))
        return True

    def _withdraw_unsent(self):
        for key in list(self.requests):
            if any(item["key"] == key and item["offset"] for item in self.outbound):
                continue  # finish the line; advance() records the submission
            self.cancel_request(key, response_not_submitted=True)
            self.outbound = deque(item for item in self.outbound if item["key"] != key)
            self.bytes_queued = sum(len(item["raw"]) - item["offset"] for item in self.outbound)
            self.requests.pop(key)

    def _ack(self):
        if self.acknowledged:
            return []
        self.acknowledged = True
        return [("progress", {"subtype": "native-input-acknowledged", "message_id": self.message_id})]

    def feed(self, value):
        if not isinstance(value, dict) or value.get("jsonrpc") != "2.0":
            raise StoreError("invalid ACP protocol frame")
        if "method" not in value:
            return self._response(value)
        method, params = value["method"], value.get("params", {})
        if not isinstance(method, str) or not isinstance(params, dict):
            raise StoreError("invalid ACP message")
        if "id" in value:
            return self._request(value)
        if self.terminal or method != "session/update":
            return []  # v1 sends only session/update; late updates cannot change the result
        return self._update(params)

    def _response(self, value):
        rid = value.get("id")
        method = self.pending.pop(rid, None) if type(rid) is int else None
        if method is None or ("result" in value) == ("error" in value):
            raise StoreError("unexpected ACP response")
        if "error" in value:
            error = value["error"]
            code = error.get("code") if isinstance(error, dict) else None
            code = str(code) if type(code) is int else "malformed"
            if method != "session/prompt":
                raise StoreError(f"ACP agent rejected {method} ({code}); inspect native provider diagnostics")
            return self._finish(None, f"agent rejected the prompt ({code})")
        result = value["result"]
        if not isinstance(result, dict):
            raise StoreError("invalid ACP response body")
        if method == "initialize":
            if result.get("protocolVersion") != PROTOCOL_VERSION:
                raise StoreError("ACP agent negotiated an unsupported protocol version")
            self.profile.check_agent(result)
            info = result.get("agentInfo") if isinstance(result.get("agentInfo"), dict) else {}
            self.initialized = True
            if self.native_id is not None:
                capabilities = result.get("agentCapabilities")
                if not isinstance(capabilities, dict) or capabilities.get("loadSession") is not True:
                    raise StoreError("ACP agent cannot load a session for a follow-up turn")
                self.call("session/load", {"sessionId": self.native_id, "cwd": self.cwd, "mcpServers": []})
            else:
                self.call("session/new", {"cwd": self.cwd, "mcpServers": []})
            return [("progress", {"subtype": "agent-info", "name": str(info.get("name", ""))[:100],
                                  "version": str(info.get("version", ""))[:100]})]
        if method in {"session/new", "session/load"}:
            sid = self.native_id if method == "session/load" else _text(result.get("sessionId"), "session ID")
            if self.held_id is not None and self.held_id != sid:
                raise StoreError("ACP updates named another session before its response")
            self.session_id = sid
            reported = self.profile.session_ready(result)
            self.profile.before_prompt(self)
            text = PROMPT_PREFIX + "\n\n" + self.prompt
            self.prompt_id = self.call("session/prompt", {"sessionId": sid, "prompt": [{"type": "text", "text": text}]},
                                       input_frame=True)
            return [("initialized", {"native_id": sid, **reported})]
        if not self.input_written:
            raise StoreError("ACP prompt answered before it was written")
        return self._finish(result.get("stopReason"))

    def _finish(self, stop, rejected=None):
        self._withdraw_unsent()
        self.terminal = True
        if self.cancelling:
            # The transport reports its own stop; the cancel is now settled.
            self.cancel_settled = True
            return []
        events = self._ack()
        terminal = {"reason": rejected or (stop if isinstance(stop, str) and stop else "invalid stop reason")[:200],
                    "native_id": self.session_id}
        if self.answer:
            terminal.update(summary=self.answer[:16000], summary_truncated=len(self.answer) > 16000)
        if self.guard_denials:
            terminal["guard_denials"] = self.guard_denials[:32]
        if rejected is None and stop in {"end_turn", "max_tokens"}:
            statuses, failure = self.profile.verify_turn(self)
            events += [("provider-status", status) for status in statuses]
            # Keeper, 2026-12-01: an Asha guard deny fails the turn, as a denied native
            # permission fails a Claude turn; the profile's own verdict is stated first.
            failure = self.guard_deny if failure is None else failure
            if failure is None:
                return events + [("completed", terminal)]
            terminal["reason"] = str(failure)[:1000]
        return events + [("failed", terminal)]

    def _request(self, value):
        method, rid = value["method"], value["id"]
        key = request_key(rid)
        if self.terminal:
            raise StoreError("ACP agent requested work after the turn ended")
        if method != "session/request_permission":
            # K7: answer, then fail the turn; v1 agents declare nothing else here.
            self.queue({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "Method not found"}})
            return self._ack() + self._finish(None, "unsupported ACP agent request: " + method[:100])
        params = value.get("params")
        if (not isinstance(params, dict) or self.session_id is None or not self.input_written
                or params.get("sessionId") != self.session_id):
            raise StoreError("ACP permission request belongs to another session or precedes the prompt")
        payload = {"protocol": "acp-v1", "profile": self.profile.name, "rpc_id": rid, "params": params}
        canonical = json.dumps(payload, sort_keys=True, ensure_ascii=True, allow_nan=False)
        if len(canonical.encode()) > MAX_REVIEW_BYTES:
            raise StoreError("ACP permission request exceeds retained review size")
        if key in self.seen:
            if self.seen[key] != canonical or key not in self.requests:
                raise StoreError("ACP request ID was reused or changed")
            return []
        if len(self.seen) >= MAX_REQUESTS:
            raise StoreError("ACP per-turn permission request limit exceeded")
        self.seen[key] = canonical
        events = self._ack()
        if self.cancelling:
            self.queue(selected(rid))
            return events
        from .acp_native import describe, select_choices, select_refusal
        if options_by_kind(params) is None and select_choices(payload) is None:
            # Neither a permission nor a select the profile recognises (a Pi select
            # reaches the chair as a question, Keeper 2026-12-01), or a select the
            # dashboard could not answer exactly (review finding 5): withdrawn, not guessed.
            self.queue(selected(rid))
            title = params.get("toolCall", {}).get("title") if isinstance(params.get("toolCall"), dict) else None
            why = select_refusal(payload) or ("neither a permission with one allow-once and one reject-once "
                                              "option nor a select dialog")
            return events + [("progress", {"subtype": "acp-permission-unanswerable", "title": str(title or "")[:200],
                                           "reason": why + "; answered cancelled"})]
        if self.open_request is None:
            raise StoreError("ACP permission request has no durable handler")
        describe(json.loads(canonical))
        self.open_request(key, json.loads(canonical))
        self.requests[key] = json.loads(canonical)
        return events

    def _update(self, params):
        sid, update = params.get("sessionId"), params.get("update")
        if not isinstance(update, dict):
            raise StoreError("invalid ACP session update")
        kind = _text(update.get("sessionUpdate"), "session update kind", 100)
        _text(sid, "session ID")
        if self.session_id is None:
            if self.native_id is not None:
                # session/load replays history before it answers; none of it is this turn.
                if sid != self.native_id:
                    raise StoreError("ACP replay belongs to another session")
                self.replay_bytes += len(json.dumps(params, ensure_ascii=True))
                if self.replay_bytes > MAX_REPLAY_BYTES:
                    raise StoreError("ACP session replay exceeds its byte bound")
                return []
            if self.held_id is None:
                self.held_id = sid
            if sid != self.held_id or kind not in METADATA_UPDATES:
                raise StoreError("ACP agent sent work, or named another session, before its session was established")
            return []
        if sid != self.session_id:
            raise StoreError("ACP frame belongs to another session")
        if kind in METADATA_UPDATES:
            if kind == "config_option_update":
                self.profile.config_update(update)
            return []
        content = update.get("content")
        text = None
        if kind == "agent_message_chunk" and isinstance(content, dict) and content.get("type") == "text":
            text = content.get("text")
            if not isinstance(text, str):
                raise StoreError("invalid ACP text chunk")
        if text is not None and not self.acknowledged and self.profile.startup_text(text):
            # The agent's own startup text, not an answer (STAGE0 change 8). It
            # can land after the prompt is written, so it is told by content.
            return []
        if not self.input_written:
            raise StoreError("ACP agent sent work before the prompt was written")
        events = self._ack()
        if kind == "agent_message_chunk":
            if text is not None:
                if len(self.answer) <= 16000:
                    self.answer += text[:16001]
                events += [("text", {"text": text[start:start + 16000]}) for start in range(0, len(text), 16000)]
            return events
        if kind in QUIET_UPDATES:
            return events  # thoughts are dropped, as Claude and Codex drop reasoning
        if kind in {"tool_call", "tool_call_update"}:
            return events + [("tool", self._tool(update))]
        return events + [("progress", {"subtype": "acp-" + kind})]

    def _tool(self, update):
        tool_id = _text(update.get("toolCallId"), "tool call ID", 256)
        known = self.tools.get(tool_id)
        if known is None:
            if len(self.tools) >= MAX_TOOLS:
                self.tools.pop(next(iter(self.tools)))
            known = self.tools[tool_id] = {}
        for field, limit in (("kind", 64), ("title", 200)):
            if isinstance(update.get(field), str) and update[field]:
                known[field] = update[field][:limit]
        detail = {"tool_id": tool_id}
        if "kind" in known:
            detail["name"] = known["kind"]
        if "title" in known:
            detail["title"] = known["title"]
        if update.get("status") in TOOL_STATUSES:
            detail["status"] = update["status"]
        # Review finding 2: the deny check reads the text as received, before the profile
        # cuts terminal output for storage or display.
        self._scan(known, _content_text(update), self.profile.tool_output(update))
        detail.update(self.profile.tool_detail(update, known))
        if update.get("status") in {"completed", "failed"}:
            # Output's last line may arrive without a newline; it is checked once the tool ends.
            denied = known.pop("deny", None) or guard_deny(known.get("carry", ""))
            known.pop("carry", None)
            if denied and update["status"] == "failed":
                line, rule = denied
                self.guard_deny = self.guard_deny or line
                if rule:
                    detail["guard_denied"] = rule
                    self.guard_denials.append(rule)
        return detail

    @staticmethod
    def _scan(known, content, output):
        """Check one update's text for a deny line and keep the first per tool.

        Content is the tool's whole text each time. A bash call's text arrives only as
        terminal output, in pieces, so the start of its unfinished last line is carried
        into the next piece.
        """
        if "deny" in known:
            return
        found = guard_deny(content) if content else None
        if found is None and output:
            text = known.pop("carry", "") + output
            end = max(text.rfind("\n"), text.rfind("\r")) + 1
            found = guard_deny(text[:end])
            known["carry"] = text[end:][:MAX_DENY_LINE]
        if found:
            known["deny"] = found
