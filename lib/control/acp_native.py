"""Chair-facing descriptions and exact reply frames for ACP permission requests and select questions.

Allow selects the request's single ``allow_once`` option and deny its single
``reject_once`` option (``acp_protocol.options_by_kind``); ``allow_always`` is
never chosen. ACP requests carry no own-basis scope Control can check, so they
are the owner's decision (``native_requests._check_project_paths`` refuses them).

A select dialog a profile recognises (pi-acp's extension select, Keeper
2026-12-01) is a native question, answered with ``session answer-native`` in
the shape Codex questions use: ``{"answers": {ID: {"answers": [LABEL]}}}``,
where ID is the dialog's tool call ID and LABEL one offered label. The reply
selects that label's option. A select whose labels the dashboard could not take
as exact answers (review finding 5) is not offered; it is answered cancelled.
"""
import json
import unicodedata

from .acp_protocol import MAX_REVIEW_BYTES, _text, options_by_kind, request_key, selected
from .store import StoreError


def _select(payload):
    """``(choices, None)`` for a select offered as a question, ``(None, why)`` for one refused, else (None, None)."""
    if payload.get("profile") != "pi":
        return None, None
    from .acp_pi import select_choices as pi_select
    from .session_modals import ANSWER_LIMIT, _safe_text  # what the answer prompt shows and takes
    choices = pi_select(payload.get("params"))
    labels = [label for _, label in choices or ()]
    if any(unicodedata.category(character) == "Cc" for label in labels for character in label):
        return None, "a select label contains a control character"
    if any(len(label) > ANSWER_LIMIT for label in labels):
        return None, f"a select label is longer than the {ANSWER_LIMIT}-character answer prompt"
    if len({_safe_text(label) for label in labels}) < len(labels):
        return None, "select labels are not distinct as the dashboard shows them"
    return choices, None


def select_choices(payload):
    """The request's ``[(optionId, label), ...]`` if its profile recognises it as a select
    the dashboard can answer exactly, else None."""
    return _select(payload)[0]


def select_refusal(payload):
    """Why a select the profile recognises is not offered as a question, or None."""
    return _select(payload)[1]


def questions(payload):
    """A select as the one question Control's native question picker reads (Codex's shape)."""
    choices = select_choices(payload)
    if choices is None:
        raise StoreError("ACP request is not a select question")
    tool = payload["params"]["toolCall"]
    title = tool["title"][:512] if isinstance(tool.get("title"), str) else ""
    return [{"id": tool["toolCallId"], "header": title, "question": title,
             "options": [{"label": label, "description": ""} for _, label in choices]}]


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
    permission = options_by_kind(params) is not None
    if not permission and select_choices(payload) is None:
        raise StoreError("ACP request is neither a permission with single allow-once and reject-once options "
                         "nor a select dialog")
    body = json.dumps(payload, ensure_ascii=True, sort_keys=True)
    if len(body.encode()) > MAX_REVIEW_BYTES:
        raise StoreError("ACP permission request exceeds retained review size")
    if not permission:
        asked = questions(payload)[0]
        return ("native-clarification",
                f"{payload['profile']} asks you to choose one option; answer with its exact label.\n"
                + json.dumps({"id": asked["id"], "title": asked["question"],
                              "options": [option["label"] for option in asked["options"]]}, ensure_ascii=True))
    return ("native-permission",
            f"Allow this exact {payload['profile']} request for this invocation only?\n" + body)


def answer_option(payload, answers):
    """The option ID an answer selects; it must name exactly one offered label, or nothing is sent."""
    choices = select_choices(payload)
    if choices is None:
        raise StoreError("ACP request is not a select question")
    qid = payload["params"]["toolCall"]["toolCallId"]
    inner = answers.get("answers") if isinstance(answers, dict) and set(answers) == {"answers"} else None
    reply = inner.get(qid) if isinstance(inner, dict) and set(inner) == {qid} else None
    labels = reply.get("answers") if isinstance(reply, dict) and set(reply) == {"answers"} else None
    if not isinstance(labels, list) or len(labels) != 1:
        raise StoreError('a select answer names exactly one option: {"answers": {"' + qid + '": {"answers": ["LABEL"]}}}')
    for option_id, label in choices:
        if label == labels[0]:
            return option_id  # labels are distinct as offered (select_choices)
    raise StoreError("the answer names no offered option; answer with one exact label")


def frame(request):
    payload = request["payload"]["request"]
    kind, _ = describe(payload)
    if request["kind"] != kind:
        raise StoreError("retained ACP request changed kind")
    if kind == "native-clarification":
        return selected(payload["rpc_id"], answer_option(payload, json.loads(request["answer"])))
    allow, reject = options_by_kind(payload["params"])
    if request["answer"] not in {"allow", "deny"}:
        raise StoreError("invalid retained ACP native decision")
    return selected(payload["rpc_id"], allow if request["answer"] == "allow" else reject)
