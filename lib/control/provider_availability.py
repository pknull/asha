"""Who is out of usage, and until when: recorded provider-limit facts per harness.

Read-only (Stage F1). For Claude and Codex this reports the newest recorded
quota failure with its stated reset, the newest standing "approaching the
limit" warning and, only when asked, a live Codex ``account/rateLimits/read``.
Every fact carries its age and provenance. It never says which harness to
use: Control reports, the chair decides (operate-control skill, fallback).
"""
from __future__ import annotations

import json
import os
import select
import signal
import subprocess
import time
import uuid
from pathlib import Path

from .database import ControlDatabase, DATABASE_NAME
from .record_registry import RecordRegistry
from .store import StoreError

CONTRACT = "asha.provider-availability.v1"
HARNESSES = ("claude", "codex")
# Bounded reads: quota recoveries are few; warnings come from the most recently updated sessions.
RECENT_RECOVERIES = 200
RECENT_SESSIONS = 50
LIVE_TIMEOUT = 20
LIVE_OUTPUT_LIMIT = 1024 * 1024


def read(config, env, *, live=False, now=None, timeout=LIVE_TIMEOUT):
    now = time.time() if now is None else now
    harnesses = {harness: {"quota_failure": None, "stated_reset_ahead": None, "warning": None} for harness in HARNESSES}
    if (config.tasks_dir.parent / DATABASE_NAME).exists():
        with ControlDatabase(config, busy_timeout=2) as db, db.transaction() as c:
            tables = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if {"managed_sessions", "session_events", "records"} <= tables:
                _quota_failures(c, harnesses, now)
                _warnings(c, harnesses, now)
            if "hub_sessions" in tables:
                _terminal_failures(c, harnesses, now)
    if live:
        harnesses["codex"]["live"] = codex_live(env, timeout=timeout)
    return {"contract": CONTRACT, "read_at": now, "harnesses": harnesses}


def _reset_facts(reset, now):
    return {"reset_ahead": None if reset is None else reset > now}


def _quota_failures(c, harnesses, now):
    """The newest quota failure, and apart from it the latest reset a provider stated that is still ahead.

    A newer failure that states no reset does not hide an earlier stated one;
    a recovery the Keeper resumed with a quota reset override no longer states one.
    """
    registry = RecordRegistry("session-recovery")
    rows = c.execute("""SELECT r.record_key, m.harness FROM records r JOIN managed_sessions m ON m.session_id=r.record_key
                        WHERE r.domain=? AND r.scope=? AND (json_extract(r.payload,'$.category')='quota'
                              OR json_extract(r.payload,'$.retry_not_before') IS NOT NULL)
                        ORDER BY json_extract(r.payload,'$.recorded_at') DESC LIMIT ?""",
                     (registry.domain, registry.scope, RECENT_RECOVERIES)).fetchall()
    for sid, harness in rows:
        if harness not in harnesses:
            continue
        record = registry.read(c, sid)["value"]  # digest-checked
        reset = record.get("retry_not_before")
        # Which observation stated the reset: Claude rate_limit_event or a Codex snapshot window.
        source = next((item.get("source") for item in record.get("provider_observations") or ()
                       if reset is not None and item.get("reset_at") == reset), None)
        fact = {"session_id": sid, "turn_id": record.get("turn_id"), "recorded_at": record.get("recorded_at"),
                "age_seconds": round(now - record["recorded_at"]) if record.get("recorded_at") else None,
                "reason": (record.get("provider_observation") or {}).get("reason"),
                "retry_not_before": reset, **_reset_facts(reset, now), "reset_source": source,
                "recovery_state": record.get("state"), "provenance": "structured turn recovery"}
        if harnesses[harness]["quota_failure"] is None and record.get("category") == "quota":
            harnesses[harness]["quota_failure"] = fact
        overridden = record.get("state") == "resolved" and record.get("quota_reset_override")
        ahead = harnesses[harness]["stated_reset_ahead"]
        if (reset is not None and reset > now and not overridden
                and (ahead is None or reset > ahead["retry_not_before"])):
            harnesses[harness]["stated_reset_ahead"] = {key: fact[key] for key in (
                "session_id", "turn_id", "recorded_at", "age_seconds", "retry_not_before", "reset_source", "provenance")}


def _terminal_failures(c, harnesses, now):
    """Claude terminal rows: a StopFailure whose typed error is rate_limit. It states no reset;
    ``current`` says whether any later hook event has applied in that pane since."""
    from .session_hub import current_failure
    for harness in HARNESSES:
        row = c.execute("""SELECT session_id, payload FROM hub_sessions
                           WHERE json_extract(payload,'$.harness')=? AND json_extract(payload,'$.transport')='terminal'
                           AND json_extract(payload,'$.native_failure.error')='rate_limit'
                           ORDER BY json_extract(payload,'$.native_failure.at') DESC LIMIT 1""", (harness,)).fetchone()
        if row is None:
            continue
        payload = json.loads(row[1])
        at = payload["native_failure"]["at"]
        current = harnesses[harness]["quota_failure"]
        if current is not None and (current["recorded_at"] or 0) >= at:
            continue
        harnesses[harness]["quota_failure"] = {
            "session_id": row[0], "turn_id": None, "recorded_at": at, "age_seconds": round(now - at),
            "reason": "rate_limit", "retry_not_before": None, **_reset_facts(None, now), "reset_source": None,
            "recovery_state": None, "current": bool(current_failure(payload)),
            "provenance": "terminal StopFailure hook"}


def _warnings(c, harnesses, now):
    """Per harness, each window's newest limit status across recent sessions; a warning stands only
    while its window's newest status is still allowed_warning (limits are account-wide)."""
    from .provider_recovery import limit_windows
    newest = {}
    for sid, harness in c.execute("SELECT session_id,harness FROM managed_sessions ORDER BY updated_at DESC LIMIT ?",
                                  (RECENT_SESSIONS,)).fetchall():
        if harness not in harnesses:
            continue
        for window, (at, turn, item) in limit_windows(c, sid).items():
            key = (harness, window)
            if key not in newest or at > newest[key][0]:
                newest[key] = (at, sid, turn, item)
    for (harness, _window), (at, sid, turn, item) in newest.items():
        current = harnesses[harness]["warning"]
        if item["status"] != "allowed_warning" or (current is not None and (current["reset_at"] or 0) >= (item["reset_at"] or 0)):
            continue
        harnesses[harness]["warning"] = {
            **{key: item[key] for key in ("provider", "source", "status", "reason", "window", "reset_at")},
            "turn_id": turn, "observed_at": at, "session_id": sid, "age_seconds": round(now - at),
            **_reset_facts(item["reset_at"], now), "provenance": "structured stream rate_limit_event allowed_warning"}


def _child_env(env):
    """The structured owner's scrub (sessions.run_turn): no Control, Hub, Room or tmux authority, no persona."""
    child = {key: value for key, value in env.items()
             if not key.startswith(("TMUX", "ASHA_CONTROL_", "ASHA_HUB_", "ASHA_MANAGED_"))
             and key not in {"ASHA_ROOM_ID", "ASHA_ROOM_INPUT_FENCE", "ASHA_COORDINATOR_LAUNCH"}}
    child.update(ASHA_SESSION_PROFILE="worker", ASHA_PERSONA="0", ASHA_ORCHESTRATOR_STANCE="0")
    return child


def _windows(snapshot):
    windows = {}
    for name in ("primary", "secondary"):
        window = snapshot.get(name)
        if isinstance(window, dict) and type(window.get("usedPercent")) is int:
            windows[name] = {"used_percent": window["usedPercent"],
                             "window_minutes": window.get("windowDurationMins") if type(window.get("windowDurationMins")) is int else None,
                             "resets_at": window.get("resetsAt") if type(window.get("resetsAt")) is int else None}
    return windows


def _limits(result):
    """Per-bucket windows; account identity, plan, credits and banners are left out."""
    buckets = result.get("rateLimitsByLimitId")
    if not isinstance(buckets, dict) or not buckets:
        single = result.get("rateLimits")
        buckets = {single.get("limitId") or "default": single} if isinstance(single, dict) else {}
    limits = {}
    for limit_id, snapshot in list(buckets.items())[:32]:
        if not isinstance(limit_id, str) or not limit_id or len(limit_id) > 100 or not isinstance(snapshot, dict):
            continue
        reached = snapshot.get("rateLimitReachedType")
        limits[limit_id] = {"windows": _windows(snapshot),
                            "limit_reached": reached if isinstance(reached, str) and len(reached) <= 100 else None}
    return limits


def codex_live(env, *, argv=None, timeout=LIVE_TIMEOUT):
    """One ``codex app-server`` start: initialize, ``account/rateLimits/read``, exit. No thread, no model call.

    Fail-open: any failure is reported as unavailable with its reason, never raised.
    """
    started = time.time()
    unavailable = lambda reason: {"status": "unavailable", "read_at": started, "reason": str(reason)[:300]}
    if argv is None:
        from .session_harness import codex_argv
        try:
            argv = codex_argv(Path(__file__).resolve().parents[2], native_settings=True)
        except (StoreError, OSError):
            return unavailable("Asha launcher unavailable for codex app-server")
    try:
        process = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   cwd=env.get("HOME") or "/", env=_child_env(env), start_new_session=True)
    except OSError as exc:
        return unavailable("Codex app-server did not start: " + type(exc).__name__)
    init_id, read_id = "asha-init-" + str(uuid.uuid4()), "asha-limits-" + str(uuid.uuid4())
    deadline = time.monotonic() + timeout
    try:
        def send(frame):
            process.stdin.write((json.dumps(frame) + "\n").encode())
            process.stdin.flush()

        send({"id": init_id, "method": "initialize", "params": {
            "clientInfo": {"name": "asha", "title": "Asha", "version": "1"}, "capabilities": {"experimentalApi": False}}})
        buffered, received = b"", 0
        while time.monotonic() < deadline:
            ready, _, _ = select.select([process.stdout], [], [], min(0.2, max(0.0, deadline - time.monotonic())))
            if not ready:
                continue
            block = os.read(process.stdout.fileno(), 65536)
            if not block:
                return unavailable("Codex app-server exited before answering")
            received += len(block)
            if received > LIVE_OUTPUT_LIMIT:
                return unavailable("Codex app-server output exceeded its bound")
            buffered += block
            while b"\n" in buffered:
                line, buffered = buffered.split(b"\n", 1)
                if not line.strip():
                    continue
                try:
                    frame = json.loads(line)
                except (ValueError, RecursionError):
                    return unavailable("Codex app-server sent malformed output")
                if not isinstance(frame, dict) or not isinstance(frame.get("id"), str) or frame["id"] not in (init_id, read_id):
                    continue  # notifications and anything else are not this read's answer
                if "error" in frame:
                    # Only the JSON-RPC code: Codex's message text may name the account.
                    code = frame["error"].get("code") if isinstance(frame["error"], dict) else None
                    return unavailable("Codex refused " + ("initialize" if frame["id"] == init_id else
                                                           "account/rateLimits/read")
                                       + (f" (JSON-RPC code {code})" if type(code) is int else ""))
                if frame["id"] == init_id:
                    send({"method": "initialized", "params": {}})
                    send({"id": read_id, "method": "account/rateLimits/read",
                          "params": {"excludeResetCreditDetails": True}})
                    continue
                result = frame.get("result")
                if not isinstance(result, dict):
                    return unavailable("Codex answered account/rateLimits/read without a result")
                allowed = result.get("ordinaryUsageAllowed")
                return {"status": "read", "read_at": time.time(),
                        "provenance": "codex app-server account/rateLimits/read; no thread, no model call",
                        # The schema: null means unavailable; never infer recovery from percentages or resets.
                        "ordinary_usage_allowed": allowed if isinstance(allowed, bool) else None,
                        "limits": _limits(result)}
        return unavailable(f"Codex app-server did not answer within {timeout} s")
    except (OSError, ValueError, TypeError, RecursionError, StoreError) as exc:
        return unavailable("Codex app-server read failed: " + type(exc).__name__)
    finally:
        _stop(process)


def _exited(process, within):
    """Polls without reaping: the unreaped leader keeps the process group ID ours (as session_harness does)."""
    until = time.monotonic() + within
    while not os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT):
        if time.monotonic() >= until:
            return False
        time.sleep(0.05)
    return True


def _stop(process):
    try:
        process.stdin.close()
    except OSError:
        pass
    if not _exited(process, 2):
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        _exited(process, 2)
    try:
        os.killpg(process.pid, signal.SIGKILL)  # the leader or anything it left in the group
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        pass  # a leader stuck past SIGKILL (D state) is left to the kernel; the read already returned
    process.stdout.close()
