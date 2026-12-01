"""Chair-facing descriptions and exact reply frames for ACP permission requests.

Allow selects the request's single ``allow_once`` option and deny its single
``reject_once`` option (``acp_protocol.options_by_kind``); ``allow_always`` is
never chosen. ACP requests carry no own-basis scope Control can check, so they
are the owner's decision (``native_requests._check_project_paths`` refuses them).
"""
import json

from .acp_protocol import MAX_REVIEW_BYTES, _text, options_by_kind, request_key, selected
from .store import StoreError


def describe(payload):
    if (not isinstance(payload, dict) or payload.get("protocol") != "acp-v1"
            or set(payload) != {"protocol", "profile", "rpc_id", "params"}):
        raise StoreError("unsupported ACP native request")
    _text(payload["profile"], "agent profile", 64)
    request_key(payload["rpc_id"])
    params = payload["params"]
    if not isinstance(params, dict) or not isinstance(params.get("toolCall"), dict):
        raise StoreError("ACP permission request lacks its tool call")
    _text(params.get("sessionId"), "session ID")
    if options_by_kind(params) is None:
        raise StoreError("ACP permission request has no single allow-once and reject-once option")
    body = json.dumps(payload, ensure_ascii=True, sort_keys=True)
    if len(body.encode()) > MAX_REVIEW_BYTES:
        raise StoreError("ACP permission request exceeds retained review size")
    return ("native-permission",
            f"Allow this exact {payload['profile']} request for this invocation only?\n" + body)


def frame(request):
    payload = request["payload"]["request"]
    describe(payload)
    allow, reject = options_by_kind(payload["params"])
    if request["answer"] not in {"allow", "deny"}:
        raise StoreError("invalid retained ACP native decision")
    return selected(payload["rpc_id"], allow if request["answer"] == "allow" else reject)
