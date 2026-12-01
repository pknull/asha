"""A stand-in for `codex app-server --listen stdio://` answering account/rateLimits/read.

FAKE_CODEX_MODE: ok (default), silent (never answers), error (JSON-RPC error),
garbage (a non-JSON line), listid (a frame whose id is a list), deep (a deeply
nested line), errormail (an error whose message names an account). FAKE_CODEX_LOG: a file receiving the methods seen and
the child's ASHA_/TMUX environment names, one JSON object per line.
"""
import json
import os
import sys

mode = os.environ.get("FAKE_CODEX_MODE", "ok")
log = os.environ.get("FAKE_CODEX_LOG")


def record(value):
    if log:
        with open(log, "a") as fh:
            fh.write(json.dumps(value) + "\n")


record({"env": sorted(k for k in os.environ if k.startswith(("ASHA_", "TMUX", "CLAUDE"))),
        "profile": os.environ.get("ASHA_SESSION_PROFILE"), "persona": os.environ.get("ASHA_PERSONA")})
SNAPSHOT = {"limitId": "codex", "limitName": None, "planType": "pro",
            "credits": {"balance": "125.0", "hasCredits": True, "unlimited": False},
            "primary": {"usedPercent": 100, "windowDurationMins": 300, "resetsAt": 2000000000},
            "secondary": {"usedPercent": 41, "windowDurationMins": 10080, "resetsAt": 2000500000},
            "rateLimitReachedType": "rate_limit_reached", "spendControlReached": False}
for line in sys.stdin:
    frame = json.loads(line)
    record({"method": frame.get("method"), "id": frame.get("id")})
    if mode == "silent":
        continue
    if frame.get("method") == "initialize":
        print(json.dumps({"method": "configWarning", "params": {"summary": "fixture"}}), flush=True)
        print(json.dumps({"id": frame["id"], "result": {"userAgent": "fake/0.172.0", "codexHome": "/nowhere"}}), flush=True)
    elif frame.get("method") == "account/rateLimits/read":
        if mode == "garbage":
            print("not json at all", flush=True)
        elif mode == "listid":
            print(json.dumps({"id": [1], "result": {}}), flush=True)
        elif mode == "deep":
            print("[" * 100000 + "]" * 100000, flush=True)
        elif mode == "errormail":
            print(json.dumps({"id": frame["id"], "error": {"code": -32001,
                  "message": "account user@example.invalid (acct-7f3a) is not allowed"}}), flush=True)
        elif mode == "error":
            print(json.dumps({"id": frame["id"], "error": {"code": -32600, "message": "not signed in"}}), flush=True)
        else:
            print(json.dumps({"id": frame["id"], "result": {
                "accountId": "acct-secret-123", "ordinaryUsageAllowed": False,
                "rateLimitResetCredits": {"availableCount": 2, "credits": None}, "rateLimitUpsell": None,
                "rateLimits": SNAPSHOT, "rateLimitsByLimitId": {"codex": SNAPSHOT}}}), flush=True)
