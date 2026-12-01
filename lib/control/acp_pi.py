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

import os
import shutil

from .store import StoreError

TESTED_VERSION = "0.0.35"  # pi-acp, with Pi 1.7.0 (STAGE0)
LOCAL_MODEL_PROVIDER = "ollama/"
MAX_OUTPUT = 16000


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


class PiProfile:
    name = harness = "pi"

    def __init__(self, *, cwd, env):
        self.cwd, self.env = cwd, env
        self.startup = None
        self.outputs = {}

    def check_agent(self, result):
        info = result.get("agentInfo")
        if not isinstance(info, dict) or info.get("name") != "pi-acp":
            raise StoreError("the ACP agent is not pi-acp")

    def session_ready(self, result):
        model = _local_model(result.get("configOptions"))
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

    def before_prompt(self, protocol):
        pass

    def verify_turn(self, protocol):
        return [], None
