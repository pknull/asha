"""Pi through pi-acp: the agent profile for the shared ACP client (plan rev 1 R-C).

Structured Pi runs the Keeper's local Ollama default model only (ruling,
2026-12-01): Control selects no model, and every turn attests the session's
``model`` option and refuses anything outside the ``ollama/`` provider before
the prompt is written. pi-acp is launched by absolute path, never through
``npx`` (R13); it finds Pi through ``PI_ACP_PI_COMMAND``. Asha's Pi extension
loads as a global extension; project-local Pi resources stay untrusted because
pi-acp passes no ``--approve`` (R-C item 1).
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
from pathlib import Path

from .store import StoreError

TESTED_VERSION = "0.0.35"  # pi-acp, with Pi 1.7.0 (STAGE0)
LOCAL_MODEL_PROVIDER = "ollama/"
MAX_OUTPUT = 16000
MAX_TURN_RECORD = 16 * 1024 * 1024
# pi-ai formats a provider HTTP failure "<status>: <body>" or "<prefix> (<status>): <body>".
HTTP_STATUS = re.compile(r"(?:[^\n()]{1,80} \()?([1-5][0-9]{2})\)?: ")
UNVERIFIED = "Pi's session record does not confirm the turn ended ({}); outcome unverified"


def launch(env):
    """Absolute argv and environment additions for one pi-acp process."""
    found = {}
    for name in ("pi-acp", "pi"):
        path = shutil.which(name, path=env.get("PATH", ""))
        if not path:
            raise StoreError(f"{name} is not installed on PATH; structured Pi needs pi-acp {TESTED_VERSION} and pi")
        found[name] = os.path.abspath(path)
    # STAGE0 change 9 (tested): no version checks or registry calls per session.
    return [found["pi-acp"]], {"PI_ACP_PI_COMMAND": found["pi"], "PI_OFFLINE": "1",
                               "PI_SKIP_VERSION_CHECK": "1", "npm_config_offline": "true"}


def _local_model(config_options):
    current = None
    for option in config_options if isinstance(config_options, list) else ():
        if isinstance(option, dict) and option.get("id") == "model":
            current = option.get("currentValue")
    if not isinstance(current, str) or not current.startswith(LOCAL_MODEL_PROVIDER) or len(current) > 256:
        raise StoreError("structured Pi runs only the local Ollama default model; the session reports "
                         + (repr(current[:100]) if isinstance(current, str) else "no model"))
    return current


def _agent_dir(env):
    configured = env.get("PI_CODING_AGENT_DIR")
    if configured:
        return Path(os.path.abspath(configured))
    return Path(env.get("HOME") or os.path.expanduser("~")) / ".pi" / "agent"


def provider_status(message):
    """A recorded Pi provider failure as an Asha provider observation; reasons from the HTTP status only."""
    text = message.get("errorMessage") if isinstance(message.get("errorMessage"), str) else ""
    found = HTTP_STATUS.match(text)
    code = int(found.group(1)) if found else None
    reason = "unknown" if code is None else {429: "rate_limit", 401: "authentication_failed", 402: "billing_error"}.get(
        code, "server_error" if code >= 500 else "invalid_request" if code >= 400 else "unknown")
    reset = None
    stamp = message.get("timestamp")
    if code == 429 and type(stamp) is int:
        # A reset counts only when the body states one (Google RetryInfo).
        try:
            body = json.loads(text[found.end():])
            details = body["error"]["details"] if isinstance(body, dict) and isinstance(body.get("error"), dict) else []
            for detail in details if isinstance(details, list) else ():
                delay = detail.get("retryDelay") if isinstance(detail, dict) else None
                if (str(detail.get("@type", "")).endswith("google.rpc.RetryInfo") and isinstance(delay, str)
                        and re.fullmatch(r"[0-9]{1,6}(\.[0-9]{1,9})?s", delay)):
                    candidate = stamp / 1000 + float(delay[:-1])
                    if math.isfinite(candidate) and 0 <= candidate <= 253402300799:
                        reset = candidate
        except (ValueError, KeyError, TypeError, RecursionError):
            pass
    return {"contract": "asha.provider-status.v1", "provider": "pi", "source": "session_record",
            "status": "rejected", "reason": reason, "reset_at": reset, "window": None}


class PiProfile:
    name = harness = "pi"

    def __init__(self, *, cwd, env):
        self.cwd, self.env = cwd, env
        self.startup = None
        self.outputs = {}
        self.record, self.offset = None, 0

    def check_agent(self, result):
        info = result.get("agentInfo")
        if not isinstance(info, dict) or info.get("name") != "pi-acp":
            raise StoreError("the ACP agent is not pi-acp")

    def session_ready(self, result):
        model = _local_model(result.get("configOptions"))
        self._require_default_session_directory()
        meta = result.get("_meta")
        info = meta.get("piAcp") if isinstance(meta, dict) else None
        startup = info.get("startupInfo") if isinstance(info, dict) else None
        self.startup = startup if isinstance(startup, str) and startup else None
        return {"model": model}

    def startup_text(self, text):
        return self.startup is not None and text == self.startup

    def config_update(self, update):
        if "configOptions" in update:
            _local_model(update["configOptions"])

    def tool_detail(self, update, known):
        """Execute output and exit status live only in Zed's terminal _meta keys (STAGE0 change 2)."""
        detail = {}
        tool_id = update.get("toolCallId")
        meta = update.get("_meta") if isinstance(update.get("_meta"), dict) else {}
        output = meta.get("terminal_output")
        if (isinstance(output, dict) and isinstance(output.get("data"), str)
                and (tool_id in self.outputs or len(self.outputs) < 64)):
            self.outputs[tool_id] = (self.outputs.get(tool_id, "") + output["data"])[-(MAX_OUTPUT + 1):]
        exited = meta.get("terminal_exit")
        if isinstance(exited, dict) and type(exited.get("exit_code")) is int:
            detail["exit_code"] = exited["exit_code"]
        if update.get("status") in {"completed", "failed"} and tool_id in self.outputs:
            text = self.outputs.pop(tool_id)
            detail.update(output=text[-MAX_OUTPUT:], output_truncated=len(text) > MAX_OUTPUT)
        locations = update.get("locations")
        if isinstance(locations, list):
            paths = [item["path"][:4096] for item in locations[:8]
                     if isinstance(item, dict) and isinstance(item.get("path"), str) and item["path"].startswith("/")]
            if paths:
                detail["paths"] = paths
        return detail

    def _require_default_session_directory(self):
        # STAGE0 change 4: the post-turn check reads Pi's default session
        # directory; a configured one is not followed.
        try:
            with open(_agent_dir(self.env) / "settings.json", "rb") as handle:
                settings = json.loads(handle.read(1024 * 1024))
        except (OSError, ValueError):
            return
        if isinstance(settings, dict) and settings.get("sessionDir"):
            raise StoreError("structured Pi needs Pi's default session directory; remove sessionDir from Pi settings")

    def _session_file(self, session_id):
        """Pi's default session directory for this cwd (session-manager.js getDefaultSessionDirPath)."""
        encoded = "--" + re.sub(r"[/\\:]", "-", re.sub(r"^[/\\]", "", self.cwd)) + "--"
        directory = _agent_dir(self.env) / "sessions" / encoded
        try:
            found = [entry.path for entry in os.scandir(directory)
                     if entry.name.endswith("_" + session_id + ".jsonl") and entry.is_file(follow_symlinks=False)]
        except OSError:
            return None
        return found[0] if len(found) == 1 else None

    def before_prompt(self, protocol):
        self.record = self._session_file(protocol.session_id)
        try:
            self.offset = os.stat(self.record).st_size if self.record else 0
        except OSError:
            self.record, self.offset = None, 0

    def verify_turn(self, protocol):
        """R12: pi-acp reports a failed Pi turn as end_turn; Pi's own record decides."""
        path = self.record or self._session_file(protocol.session_id)
        if path is None:
            return [], UNVERIFIED.format("no session file")
        try:
            with open(path, "rb") as handle:
                size = os.fstat(handle.fileno()).st_size
                if size < self.offset:
                    return [], UNVERIFIED.format("the session file was rewritten during the turn")
                start = max(self.offset, size - MAX_TURN_RECORD)
                handle.seek(start)
                raw = handle.read(size - start)
        except OSError:
            return [], UNVERIFIED.format("the session file is unreadable")
        lines = raw.split(b"\n")
        if start > self.offset:
            lines = lines[1:]  # a partial line before the bounded tail
        try:
            entries = [json.loads(line) for line in lines if line.strip()]
        except (ValueError, RecursionError):
            return [], UNVERIFIED.format("a malformed record")
        messages = [entry["message"] for entry in entries if isinstance(entry, dict) and entry.get("type") == "message"
                    and isinstance(entry.get("message"), dict)]
        users = [index for index, message in enumerate(messages) if message.get("role") == "user"]
        if not users:
            return [], UNVERIFIED.format("no input recorded for this turn")
        last = messages[-1]
        stop = last.get("stopReason") if last.get("role") == "assistant" else None
        if stop in {"stop", "length"} and len(messages) > users[-1] + 1:
            return [], None
        if stop == "error":
            status = provider_status(last)
            found = HTTP_STATUS.match(last.get("errorMessage") or "") if isinstance(last.get("errorMessage"), str) else None
            return [status], "Pi recorded a provider error" + (f" (HTTP {found.group(1)})" if found else "")
        if stop == "aborted":
            return [{**provider_status({}), "reason": "cancelled"}], "cancelled"
        return [], UNVERIFIED.format("its last message is " + (f"stopReason {str(stop)[:40]}" if stop else
                                                                 str(last.get("role", "unknown"))[:40]))
