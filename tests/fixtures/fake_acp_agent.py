"""A stand-in ACP agent shaped like pi-acp, for orderings no recording can show.

The adapter process (this script) starts a Pi child in its own process group at
the prompt; the Pi child starts a shell tool in its own session (Pi spawns bash
detached, STAGE0 0k), and kills it on abort (SIGUSR1 here) or 0.3 s after a
SIGTERM, as Node's asynchronous handler would.

FAKE_ACP_MODE: end (default; the turn ends end_turn with the shell still
running in the background), hang (never ends), permission (asks with id 0 and
ends the turn once answered), select (asks with id 0 as pi-acp asks an
extension select dialog, index.js handleExtensionSelect, and ends the turn once
it is answered with a choice; a cancelled answer ends nothing), ask (a detached shell runs `asha control session
ask`, then the turn ends), shell (runs FAKE_ACP_COMMANDS from a detached
shell, then ends), vanish (exits at the prompt while a process of its group
keeps its stdout open, so the client's next write breaks the pipe). At
initialize the adapter logs the names of harness identity variables it
received and its ASHA_HARNESS, ASHA_ROOT and ASHA_HOME. FAKE_ACP_CANCEL: obey (default; session/cancel
aborts the shell and answers cancelled), exit (aborts the shell and exits without answering) or ignore. FAKE_ACP_EOF: exit (default;
SIGTERM the Pi child and exit at once, as pi-acp's dispose does) or ignore.
FAKE_ACP_RECORD: stop (default) or error429: what the Pi session file under
$HOME/.pi/agent/sessions records for the turn. FAKE_ACP_BLOCKED: a JSON
object {"route": "terminal" or "content", "text": ...}: before the turn ends,
a tool call fails with that text as a blocked Pi tool reaches pi-acp's client
(a bash call's text only in _meta.terminal_output, any other tool's in its
content; pi-acp index.js tool_execution_end). FAKE_ACP_LOG: a file receiving
one JSON object per event.
"""
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

LOG = os.environ["FAKE_ACP_LOG"]


def log(**fields):
    with open(LOG, "a") as handle:
        handle.write(json.dumps({"t": time.monotonic(), "pid": os.getpid(), "pgid": os.getpgrp(), **fields}) + "\n")


def pi_child():
    shell = subprocess.Popen(["sleep", "30"], start_new_session=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    log(role="pi", shell=shell.pid)

    def stop_shell(label):
        try:
            os.killpg(shell.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        log(role="pi", **{label: shell.pid})

    def term(*_):
        log(role="pi", signal="SIGTERM")
        time.sleep(0.3)
        stop_shell("cleaned")
        os._exit(0)

    signal.signal(signal.SIGTERM, term)
    signal.signal(signal.SIGUSR1, lambda *_: stop_shell("aborted"))
    while True:
        time.sleep(1)


def record(cwd, sid, *entries):
    """Append to the session file where Pi keeps it (session-manager.js)."""
    directory = Path(os.environ["HOME"]) / ".pi" / "agent" / "sessions" / (
        "--" + re.sub(r"[/\\:]", "-", re.sub(r"^[/\\]", "", cwd)) + "--")
    directory.mkdir(parents=True, exist_ok=True)
    with open(directory / f"2026-12-01T00-00-00-000Z_{sid}.jsonl", "a") as handle:
        for role, fields in entries:
            handle.write(json.dumps({"type": "message", "message": {"role": role, **fields}}) + "\n")


def adapter():
    mode = os.environ.get("FAKE_ACP_MODE", "end")
    obey = os.environ.get("FAKE_ACP_CANCEL", "obey") == "obey"
    pi, prompt_id, sid, cwd = None, None, "fake-session", None

    def finish(text):
        blocked = json.loads(os.environ.get("FAKE_ACP_BLOCKED", "null"))
        if blocked is not None and blocked["route"] == "terminal":
            update("tool_call", toolCallId="call-2", title="ls -R ~", kind="execute", status="in_progress",
                   content=[{"type": "terminal", "terminalId": "call-2"}],
                   _meta={"terminal_info": {"terminal_id": "call-2", "cwd": cwd}})
            update("tool_call_update", toolCallId="call-2", status="failed", _meta={
                "terminal_output": {"terminal_id": "call-2", "data": blocked["text"]},
                "terminal_exit": {"terminal_id": "call-2", "exit_code": 1, "signal": None}})
        elif blocked is not None:
            update("tool_call", toolCallId="call-2", title="write", kind="edit", status="in_progress")
            update("tool_call_update", toolCallId="call-2", status="failed",
                   content=[{"type": "content", "content": {"type": "text", "text": blocked["text"]}}])
        update("agent_message_chunk", content={"type": "text", "text": text})
        if os.environ.get("FAKE_ACP_RECORD", "stop") == "error429":
            record(cwd, sid, ("assistant", {"stopReason": "error", "errorMessage": '429: {"message":"rate limit"}'}))
        else:
            record(cwd, sid, ("assistant", {"stopReason": "stop"}))
        send({"id": prompt_id, "result": {"stopReason": "end_turn"}})

    def send(frame):
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", **frame}) + "\n")
        sys.stdout.flush()

    def update(which, **fields):
        send({"method": "session/update", "params": {"sessionId": sid, "update": {"sessionUpdate": which, **fields}}})

    for line in sys.stdin:
        frame = json.loads(line)
        method = frame.get("method")
        log(role="adapter", received=method or "reply", id=frame.get("id"), result=frame.get("result"))
        if method == "initialize":
            log(role="adapter", environ=sorted(name for name in os.environ if name.startswith(
                ("ASHA_", "CLAUDE", "CODEX_", "COPILOT_", "OPENCODE", "PI_SESSION", "AI_AGENT"))),
                harness=os.environ.get("ASHA_HARNESS"), asha_root=os.environ.get("ASHA_ROOT"),
                asha_home=os.environ.get("ASHA_HOME"))
            send({"id": frame["id"], "result": {"protocolVersion": 1, "agentInfo": {"name": "pi-acp", "version": "0.0.35"},
                                                "agentCapabilities": {"loadSession": True}}})
        elif method in {"session/new", "session/load"}:
            cwd = frame["params"]["cwd"]
            if method == "session/load" and frame["params"]["sessionId"] != sid:
                send({"id": frame["id"], "error": {"code": -32002, "message": "Unknown sessionId"}})
                continue
            send({"id": frame["id"], "result": {"sessionId": sid, "configOptions": [
                {"id": "model", "currentValue": "ollama/fake"}]}})
        elif method == "session/prompt":
            prompt_id = frame["id"]
            if mode == "vanish":
                # Stays in the group (the group kill reaps it) and holds stdout, never stdin.
                holder = subprocess.Popen(["sleep", "30"], stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                log(role="adapter", holder=holder.pid, exiting=True)
                os._exit(0)
            record(cwd, sid, ("user", {"content": frame["params"]["prompt"][0]["text"]}))
            log(role="adapter", prompt=frame["params"]["prompt"][0]["text"][:200])
            # pi-acp gives Pi its own pipes; Pi never holds the client's stream.
            pi = subprocess.Popen([sys.executable, __file__, "pi"], stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            until = time.monotonic() + 5
            while time.monotonic() < until and '"shell"' not in open(LOG).read():
                time.sleep(0.02)
            update("tool_call", toolCallId="call-1", title="bash sleep 30 &", kind="execute", status="in_progress")
            if mode == "end":
                finish("Started it.")
            elif mode == "ask":
                # Pi's bash tool runs detached: its own session, still a descendant.
                asked = subprocess.run([sys.executable, "-m", "lib.control.sessions", "ask", "--question",
                                        "Which chapter?", "--json"], capture_output=True, text=True,
                                       start_new_session=True, cwd=os.environ["FAKE_ACP_ROOT"])
                log(role="shell", ask=asked.returncode, stderr=asked.stderr[-300:])
                finish("Asked.")
            elif mode == "shell":
                # FAKE_ACP_COMMANDS: a JSON list of argv lists, run as Pi's bash would,
                # on prompts containing FAKE_ACP_SHELL_WHEN (default: every prompt).
                when = os.environ.get("FAKE_ACP_SHELL_WHEN", "")
                text = frame["params"]["prompt"][0]["text"]
                for argv in json.loads(os.environ["FAKE_ACP_COMMANDS"]) if when in text else []:
                    ran = subprocess.run(argv, capture_output=True, text=True, start_new_session=True)
                    log(role="shell", argv=argv[:4], rc=ran.returncode, stdout=ran.stdout[-300:], stderr=ran.stderr[-300:])
                finish("Ran the commands.")
            elif mode == "permission":
                send({"id": 0, "method": "session/request_permission", "params": {"sessionId": sid, "toolCall": {
                    "toolCallId": "pi-ui-1", "title": "Confirm", "kind": "other"}, "options": [
                    {"optionId": "yes", "name": "Yes", "kind": "allow_once"},
                    {"optionId": "no", "name": "No", "kind": "reject_once"}]}})
            elif mode == "select":
                labels = ["allow-like", "block-like"]
                send({"id": 0, "method": "session/request_permission", "params": {"sessionId": sid, "toolCall": {
                    "toolCallId": "pi-ui-select-1", "title": "Pick a tone", "kind": "other", "status": "pending",
                    "rawInput": {"method": "select", "title": "Pick a tone", "options": labels}}, "options": [
                    {"optionId": f"choice-{index}", "name": label, "kind": "allow_once"}
                    for index, label in enumerate(labels)]}})
        elif method is None and frame.get("id") == 0 and mode in {"permission", "select"}:
            outcome = frame.get("result", {}).get("outcome", {})
            if outcome.get("outcome") == "selected":
                finish("Chose " + str(outcome.get("optionId")))
        elif method == "session/cancel" and os.environ.get("FAKE_ACP_CANCEL") == "exit" and pi is not None:
            pi.send_signal(signal.SIGUSR1)
            time.sleep(0.1)
            log(role="adapter", exiting=True)
            os._exit(0)
        elif method == "session/cancel" and obey and pi is not None:
            pi.send_signal(signal.SIGUSR1)
            time.sleep(0.1)
            send({"id": prompt_id, "result": {"stopReason": "cancelled"}})
    log(role="adapter", eof=True)
    if os.environ.get("FAKE_ACP_EOF", "exit") == "ignore":
        while True:
            time.sleep(1)
    if pi is not None:
        pi.send_signal(signal.SIGTERM)
    sys.exit(0)


if __name__ == "__main__":
    pi_child() if sys.argv[1:] == ["pi"] else adapter()
