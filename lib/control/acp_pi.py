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
MAX_RECORD = 16 * 1024 * 1024  # one session-file line; the turn's records are streamed one at a time
# A launching session's identity, never Pi's (review R8): harness markers, native
# session IDs and Claude Code's per-session socket and token. Asha's role
# variables (rooms.SCRUBBED_ROLE_ENV) are removed as well.
INHERITED_IDENTITY = frozenset({"AI_AGENT", "ASHA_SESSION_ID", "CODEX_THREAD_ID", "COPILOT_CLI", "OPENCODE",
                                "OPENCODE_SESSION_ID", "PI_SESSION_ID", "PI_SESSION_FILE", "PI_PROVIDER", "PI_MODEL",
                                "PI_REASONING_LEVEL"})
# pi-ai formats a provider HTTP failure "<status>: <body>" or "<prefix> (<status>): <body>".
HTTP_STATUS = re.compile(r"(?:[^\n()]{1,80} \()?([1-5][0-9]{2})\)?: ")
UNVERIFIED = "Pi's session record does not confirm the turn ended ({}); outcome unverified"


def select_choices(params):
    """A pi-acp extension select as ``[(optionId, label), ...]`` in order, or None.

    pi-acp 0.0.35 (index.js handleExtensionSelect, extensionUiToolCall) sends a
    select as ``session/request_permission`` whose ``toolCall.rawInput.method``
    is ``select`` and whose options are ``choice-0`` ... ``choice-N``, every one
    ``allow_once``, named by the labels in order. Its confirm (method
    ``confirm``: ``yes`` allow_once, ``no`` reject_once) is a permission.
    """
    tool = params.get("toolCall") if isinstance(params, dict) else None
    raw = tool.get("rawInput") if isinstance(tool, dict) else None
    options = params.get("options") if isinstance(params, dict) else None
    if (not isinstance(raw, dict) or raw.get("method") != "select" or not isinstance(tool.get("toolCallId"), str)
            or not 0 < len(tool["toolCallId"]) <= 256 or not isinstance(options, list) or not 1 <= len(options) <= 32):
        return None
    choices = []
    for index, option in enumerate(options):
        if (not isinstance(option, dict) or option.get("kind") != "allow_once" or option.get("optionId") != f"choice-{index}"
                or not isinstance(option.get("name"), str) or not 0 < len(option["name"].encode()) <= 4096):
            return None
        choices.append((option["optionId"], option["name"]))
    return choices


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


def pi_identity(env, *, root):
    """Give ``env`` the identity bin/asha gives a Pi launch and drop the launcher's (review R8).

    pi-acp is launched directly, not through bin/asha, whose ``launch pi``
    exports ASHA_HARNESS=pi, ASHA_ROOT and ASHA_HOME (default ~/.asha).
    """
    from .rooms import SCRUBBED_ROLE_ENV
    for name in list(env):
        if (name.startswith("CLAUDE") or name in INHERITED_IDENTITY
                or (name in SCRUBBED_ROLE_ENV and not name.startswith("ASHA_MANAGED_"))):
            del env[name]
    home = env.get("HOME") or os.path.expanduser("~")
    env.update(ASHA_HARNESS="pi", ASHA_ROOT=str(root), ASHA_HOME=env.get("ASHA_HOME") or os.path.join(home, ".asha"))
    return env


def _local_model(config_options):
    current = None
    for option in config_options if isinstance(config_options, list) else ():
        if isinstance(option, dict) and option.get("id") == "model":
            current = option.get("currentValue")
    if not isinstance(current, str) or not current.startswith(LOCAL_MODEL_PROVIDER) or len(current) > 256:
        raise StoreError("structured Pi runs only the local Ollama default model; the session reports "
                         + (repr(current[:100]) if isinstance(current, str) else "no model"))
    return current


def _agent_dir(env, cwd):
    home = env.get("HOME") or os.path.expanduser("~")
    configured = env.get("PI_CODING_AGENT_DIR")
    if configured:
        # As Pi resolves it (config.js getAgentDir, paths.js normalizePath): a
        # leading ~ is HOME, and a relative path is taken from Pi's working
        # directory, which pi-acp sets to the session's cwd (review R4).
        if configured == "~" or configured.startswith("~/"):
            configured = os.path.join(home, configured[2:])
        return Path(os.path.normpath(os.path.join(cwd, configured)))
    return Path(home) / ".pi" / "agent"


def session_directory_override(env, cwd):
    """What would move Pi's session file away from its default directory, or None (main.js sessionDir).

    The post-turn check reads only the default directory (STAGE0 change 4).
    Pi reads the project's settings for this even in an untrusted project.
    """
    if env.get("PI_CODING_AGENT_SESSION_DIR"):
        return "PI_CODING_AGENT_SESSION_DIR"
    for label, path in (("Pi's settings.json", _agent_dir(env, cwd) / "settings.json"),
                        ("the project's .pi/settings.json", Path(cwd) / ".pi" / "settings.json")):
        try:
            with open(path, "rb") as handle:
                settings = json.loads(handle.read(1024 * 1024))
        except (OSError, ValueError, RecursionError):
            continue
        if isinstance(settings, dict) and settings.get("sessionDir"):
            return "sessionDir in " + label
    return None


def require_default_session_directory(env, cwd):
    moved = session_directory_override(env, cwd)
    if moved:
        raise StoreError(f"structured Pi needs Pi's default session directory; {moved} moves it")


def _named_model(entry):
    """The ``provider/model`` an assistant record or model change names, or None if it names neither."""
    if entry.get("type") == "model_change":
        provider, model = entry.get("provider"), entry.get("modelId")
    elif (entry.get("type") == "message" and isinstance(entry.get("message"), dict)
          and entry["message"].get("role") == "assistant"):
        provider, model = entry["message"].get("provider"), entry["message"].get("model")
    else:
        return None
    if provider is None and model is None:
        return None
    named = f"{provider}/{model}"
    return None if isinstance(provider, str) and provider + "/" == LOCAL_MODEL_PROVIDER else named[:200]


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
                if not isinstance(detail, dict):
                    continue  # malformed optional metadata; the status still classifies (review R7)
                delay = detail.get("retryDelay")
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
        require_default_session_directory(self.env, self.cwd)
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

    def tool_output(self, update):
        """The piece of terminal output this update carries, whole as received, or None."""
        meta = update.get("_meta") if isinstance(update.get("_meta"), dict) else {}
        output = meta.get("terminal_output")
        return output["data"] if isinstance(output, dict) and isinstance(output.get("data"), str) else None

    def tool_detail(self, update, known):
        """Execute output and exit status live only in Zed's terminal _meta keys (STAGE0 change 2)."""
        detail = {}
        tool_id = update.get("toolCallId")
        meta = update.get("_meta") if isinstance(update.get("_meta"), dict) else {}
        output = self.tool_output(update)
        if output is not None and (tool_id in self.outputs or len(self.outputs) < 64):
            self.outputs[tool_id] = (self.outputs.get(tool_id, "") + output)[-(MAX_OUTPUT + 1):]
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

    def _session_file(self, session_id):
        """Pi's default session directory for this cwd (session-manager.js getDefaultSessionDirPath)."""
        encoded = "--" + re.sub(r"[/\\:]", "-", re.sub(r"^[/\\]", "", self.cwd)) + "--"
        directory = _agent_dir(self.env, self.cwd) / "sessions" / encoded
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
        # Streamed forward from the offset taken at the prompt (review R6): only
        # the verdict's facts are kept, whatever volume lies between them.
        seen_user, after_user, last, non_local = False, 0, None, None
        try:
            with open(path, "rb") as handle:
                size = os.fstat(handle.fileno()).st_size
                if size < self.offset:
                    return [], UNVERIFIED.format("the session file was rewritten during the turn")
                handle.seek(self.offset)
                remaining = size - self.offset
                while remaining > 0:
                    line = handle.readline(min(remaining, MAX_RECORD + 1))
                    if not line:
                        break
                    remaining -= len(line)
                    if len(line) > MAX_RECORD:
                        return [], UNVERIFIED.format("a record exceeds its size bound")
                    if not line.strip():
                        continue
                    entry = json.loads(line)
                    if not isinstance(entry, dict):
                        continue
                    non_local = non_local or _named_model(entry)
                    message = entry.get("message")
                    if entry.get("type") != "message" or not isinstance(message, dict):
                        continue
                    if message.get("role") == "user":
                        seen_user, after_user = True, 0
                    else:
                        after_user += 1
                    last = message
        except OSError:
            return [], UNVERIFIED.format("the session file is unreadable")
        except (ValueError, RecursionError):
            return [], UNVERIFIED.format("a malformed record")
        if non_local:
            # Review R1: a model Pi changed itself (an extension's setModel) sends no ACP config update.
            return [], (f"a non-local model ran in this turn ({non_local}); "
                        "structured Pi runs only the local Ollama default model")
        if not seen_user:
            return [], UNVERIFIED.format("no input recorded for this turn")
        stop = last.get("stopReason") if last.get("role") == "assistant" else None
        if stop in {"stop", "length"} and after_user:
            return [], None
        if stop == "error":
            status = provider_status(last)
            found = HTTP_STATUS.match(last.get("errorMessage") or "") if isinstance(last.get("errorMessage"), str) else None
            return [status], "Pi recorded a provider error" + (f" (HTTP {found.group(1)})" if found else "")
        if stop == "aborted":
            return [{**provider_status({}), "reason": "cancelled"}], "cancelled"
        return [], UNVERIFIED.format("its last message is " + (f"stopReason {str(stop)[:40]}" if stop else
                                                                 str(last.get("role", "unknown"))[:40]))
