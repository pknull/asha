"""Exact-invocation native permission decisions and durable reply custody."""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import time
import unicodedata
import uuid

from .store import StoreError


# Protocol metadata describes this invocation; it cannot expand its grants.
# The last five are Codex 0.172.0 fields, each checked by its own rule below:
# Control replies with one plain accept, never an amendment (#12).
CODEX_COMMAND_PARAMETERS = frozenset({
    'threadId', 'turnId', 'itemId', 'approvalId', 'startedAtMs',
    'command', 'commandActions', 'cwd', 'reason', 'kind',
    'environmentId', 'availableDecisions', 'proposedExecpolicyAmendment',
    'networkApprovalContext', 'proposedNetworkPolicyAmendments',
})
CODEX_FILE_PARAMETERS = frozenset({'threadId', 'turnId', 'itemId', 'startedAtMs', 'reason'})
REFUSAL = "This kind of request is the owner's decision (--basis keeper)"
PROTECTED_PROJECT_NAMES = {
    'components': frozenset({'.git', '.claude', '.codex', '.asha'}),
    'files': frozenset({'.mcp.json', '.env', '.netrc'}),
    'prefixes': ('.env.',),
}


def _identity_part(value, fallback):
    value = value or fallback
    return value[:64] if re.fullmatch(r"[A-Za-z0-9._-]+", value) else "invalid"


def _decision_caller(*, profile, harness, session_id, basis, reason):
    if not (profile or harness):
        if basis is not None:
            raise StoreError("operator decision needs no basis; omit --basis")
        return f"operator:uid:{os.geteuid()}"
    if basis not in {"own", "keeper"}:
        raise StoreError("session permission decision requires --basis own or --basis keeper")
    if basis == "own":
        if profile != "chair":
            raise StoreError("only the chair decides on its own basis; a relayed decision uses --basis keeper")
        if (not isinstance(reason, str) or not reason.strip() or len(reason) > 300
                or reason.strip() == "Operator decision"):
            raise StoreError("--basis own requires an explicit --reason of 1 to 300 characters, other than Operator decision")
    return "session:" + ":".join((_identity_part(profile, "unknown"),
                                _identity_part(harness, "unknown"),
                                _identity_part(session_id, "unbound"), basis))


class _Refusal(StoreError):
    """An own-basis allow refused; ``rule`` names what made it the owner's decision (#12)."""
    def __init__(self, rule=None):
        self.rule = rule
        super().__init__(REFUSAL + (": " + rule if rule else ""))


def _check_codex(request, inside):
    method, params = request["method"], request["params"]
    if method == "item/permissions/requestApproval":
        raise _Refusal("a permission profile grant for the rest of the turn")
    if method == "item/commandExecution/requestApproval":
        allowed = CODEX_COMMAND_PARAMETERS
    elif method == "item/fileChange/requestApproval":
        if params.get("grantRoot") is not None:
            raise _Refusal("a session-wide write grant (grantRoot)")
        allowed = CODEX_FILE_PARAMETERS
    else:
        raise _Refusal()
    for key, value in params.items():
        if value is not None and key not in allowed:
            plain = isinstance(key, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", key)
            raise _Refusal("unrecognised Codex request field" + (" " + key if plain else ""))
    if method == "item/fileChange/requestApproval":
        if request.get("file_changes_complete") is not True:
            raise _Refusal("the complete file change scope is unavailable")
        item = request["item"]
        if (item["type"] != "fileChange" or item["id"] != params["itemId"]
                or not isinstance(item["changes"], list) or not item["changes"]):
            raise _Refusal("no exact file changes to review")
        for change in item["changes"]:
            kind = change["kind"]
            if (not isinstance(kind, dict) or kind.get("type") not in {"add", "delete", "update"}
                    or (kind.get("move_path") is not None and kind["type"] != "update")):
                raise _Refusal("an unrecognised file change kind")
            inside(change["path"])
            if kind.get("move_path") is not None:
                inside(kind["move_path"])
        return
    kind = params.get("kind", "command")
    if kind == "writeStdin":
        raise _Refusal("input to a running terminal")
    if kind != "command" or "command" not in params:
        raise _Refusal("not a disclosed command invocation")
    network = params.get("networkApprovalContext")
    if network is not None:
        host = network.get("host") if isinstance(network, dict) else None
        plain = isinstance(host, str) and re.fullmatch(r"[A-Za-z0-9.:\[\]_-]{1,253}", host)
        raise _Refusal("network access" + (" to " + host if plain else ""))
    if params.get("proposedNetworkPolicyAmendments") not in (None, []):
        raise _Refusal("a network policy amendment")
    if params.get("environmentId") not in (None, "local"):
        raise _Refusal("environment " + json.dumps(params["environmentId"], ensure_ascii=True)[:80]
                       + ", not this machine")
    amendment = params.get("proposedExecpolicyAmendment")
    if amendment is not None and (not isinstance(amendment, list)
                                  or not all(isinstance(part, str) for part in amendment)):
        raise _Refusal("an unrecognised exec policy amendment")
    decisions = params.get("availableDecisions")
    if decisions is not None and (not isinstance(decisions, list) or "accept" not in decisions):
        raise _Refusal("Codex offers no plain accept")
    inside(params.get("cwd"))


def _check_project_paths(payload):
    """Own-basis allows cover only known invocation kinds with explicit scope."""
    try:
        request, cwd = payload["request"], payload["cwd"]

        def inside(path):
            if (not isinstance(path, str) or len(path) > 4096
                    or not path.startswith('/') or path.endswith(' ')
                    or path != unicodedata.normalize('NFC', path)):
                raise _Refusal("a path that is not plain, absolute and normalised")
            for char in path:
                category = unicodedata.category(char)
                if (category.startswith('C') or category in {'Zl', 'Zp'}
                        or (category == 'Zs' and char != ' ')):
                    raise _Refusal("a path that is not plain, absolute and normalised")
            if path != os.path.normpath(path):
                raise _Refusal("a path that is not plain, absolute and normalised")
            root = os.path.realpath(cwd)
            if root != cwd:
                raise _Refusal("a session directory that is not its own real path")
            if not (path == root or path.startswith(root.rstrip('/') + '/')):
                raise _Refusal("outside the project")
            parts = path[len(root):].strip('/').split('/') if path != root else []
            if (any(part in PROTECTED_PROJECT_NAMES['components'] for part in parts)
                    or (parts and (parts[-1] in PROTECTED_PROJECT_NAMES['files']
                                   or parts[-1].startswith(PROTECTED_PROJECT_NAMES['prefixes'])))):
                raise _Refusal("a protected path (.git, .claude, .codex, .asha, .mcp.json, .env, .netrc)")
            current = root
            for part in parts:
                current = os.path.join(current, part)
                try:
                    mode = os.lstat(current).st_mode
                except FileNotFoundError:
                    break
                if stat.S_ISLNK(mode):
                    raise _Refusal("a symlink in the path")
            if os.path.realpath(path) != path:
                raise _Refusal("a path that resolves elsewhere")

        if request.get("protocol") == "codex-app-server-v2":
            _check_codex(request, inside)
            return
        tool, values = request["tool_name"], request["input"]
        if not isinstance(tool, str) or not isinstance(values, dict):
            raise _Refusal()
        if request.get('blocked_path') is not None:
            inside(request['blocked_path'])
        if tool == "Bash":
            sandbox = values.get('dangerouslyDisableSandbox')
            if sandbox is not None and sandbox is not False:
                raise _Refusal()
            inside(cwd)
            return
        if tool == 'Glob':
            pattern = values.get('pattern')
            if (not isinstance(pattern, str) or pattern.startswith(('/', '~'))
                    or '..' in pattern.split('/')):
                raise _Refusal()
        if tool in {"Read", "Write", "Edit", "MultiEdit", "NotebookEdit"}:
            inside(values.get("notebook_path" if tool == "NotebookEdit" else "file_path"))
            if tool == 'Read' and re.fullmatch(r'.+[ \u202f](AM|PM)\.png',
                                               os.path.basename(values['file_path'])):
                raise _Refusal()
        elif tool in {"Glob", "Grep", "LS"}:
            if "path" in values:
                inside(values["path"])
        else:
            raise _Refusal()
        for key in ("file_path", "notebook_path", "path"):
            if isinstance(values.get(key), str):
                inside(values[key])
        inside(cwd)
    except _Refusal:
        raise
    except (KeyError, TypeError, AttributeError, ValueError, OSError, RecursionError, UnicodeError) as exc:
        raise _Refusal() from exc


def own_basis_note(payload):
    """The question's first line: whether ``--basis own`` may allow this, and the rule if not (#12).

    Informative at open; ``decide`` reruns the same checks before any own-basis allow.
    """
    try:
        _check_project_paths(payload)
    except _Refusal as exc:
        return ("Own basis: the owner's decision (" + (exc.rule or "not a kind the chair may allow")
                + "); relay it with --basis keeper")
    if payload["request"]["method"] == "item/fileChange/requestApproval":
        return ("Own basis: the chair may decide these in-project file changes if they serve the assignment;"
                " read the changes first")
    return ("Own basis: the chair may decide this in-project command if it serves the assignment; read the"
            " command first: network, secrets, installs and effects outside the project stay the owner's")


# Request custody is authoritative even when display events have been pruned.
SESSION_DECISIONS = """r.state='answered' AND r.kind='native-permission'
    AND substr(n.decided_by,1,8)='session:'"""
DECISION_COUNTS = """SELECT
    COALESCE(SUM(substr(n.decided_by,-4)=':own' AND r.answer='allow'),0) AS own_allowed,
    COALESCE(SUM(substr(n.decided_by,-4)=':own' AND r.answer='deny'),0) AS own_denied,
    COALESCE(SUM(substr(n.decided_by,-7)=':keeper'),0) AS relayed
    FROM session_requests r INDEXED BY session_requests_pending
    JOIN session_native_requests n USING(request_id)
    WHERE r.session_id=? AND """ + SESSION_DECISIONS


def install(c):
    c.execute("""CREATE TABLE IF NOT EXISTS session_native_requests (
        request_id TEXT PRIMARY KEY REFERENCES session_requests(request_id),
        turn_id TEXT NOT NULL REFERENCES session_turns(turn_id), generation INTEGER NOT NULL,
        provider_request_id TEXT NOT NULL, payload TEXT NOT NULL,
        response_state TEXT NOT NULL CHECK(response_state IN
            ('pending','queued','submitting','submitted','cancelled','uncertain')),
        decided_by TEXT, decision_reason TEXT, submitted_at REAL,
        UNIQUE(turn_id,provider_request_id))""")
    c.execute("CREATE INDEX IF NOT EXISTS native_reply_queue ON session_native_requests(turn_id,response_state,request_id)")


def close_turn(c, turn, *, reason):
    """Keep recorded decisions, withdraw unanswered questions, never replay replies."""
    from .session_store import SessionStore
    rows = c.execute("""SELECT r.session_id,n.request_id,n.response_state
        FROM session_native_requests n JOIN session_requests r USING(request_id)
        WHERE n.turn_id=? AND n.response_state IN ('pending','queued','submitting')""", (turn,)).fetchall()
    c.execute("UPDATE session_requests SET state='cancelled',resolved_at=? WHERE turn_id=? AND kind IN ('native-permission','native-clarification') AND state='pending'", (time.time(), turn))
    c.execute("UPDATE session_native_requests SET response_state=CASE WHEN response_state='submitting' THEN 'uncertain' ELSE 'cancelled' END WHERE turn_id=? AND response_state IN ('pending','queued','submitting')", (turn,))
    for row in rows:
        SessionStore._event(c, row["session_id"], "native-permission-closed", {
            "request_id": row["request_id"], "previous_state": row["response_state"],
            "response_state": "uncertain" if row["response_state"] == "submitting" else "cancelled",
            "reason": reason}, turn)


class NativeRequests:
    def __init__(self, store):
        self.store = store

    def _active(self, c, sid, generation, turn, *, owner=True, allow_stopping=False):
        session = self.store._owner(c, sid, generation) if owner else self.store._session(c, sid)
        actual = c.execute("SELECT state,generation FROM session_turns WHERE turn_id=? AND session_id=?", (turn, sid)).fetchone()
        if (session["generation"] != generation or (session["stop_requested"] and not allow_stopping) or actual is None
                or actual["generation"] != generation or actual["state"] != "running"):
            raise StoreError("native request belongs to an unavailable turn or generation")
        return session

    @staticmethod
    def _read(c, request_id):
        row = c.execute("""SELECT r.*,s.cwd,n.generation,n.provider_request_id,n.payload,n.response_state,
            n.decided_by,n.decision_reason,n.submitted_at FROM session_requests r
            JOIN session_native_requests n USING(request_id)
            JOIN managed_sessions s ON s.session_id=r.session_id WHERE r.request_id=?""", (request_id,)).fetchone()
        if row is None:
            raise StoreError("native permission request not found")
        return {**dict(row), "payload": json.loads(row["payload"])}

    def get(self, request_id):
        with self.store.db.transaction() as c:
            return self._read(c, request_id)

    def open(self, sid, generation, turn, provider_request_id, payload):
        from .session_store import text
        text(provider_request_id, "provider request ID", 512)
        codex = isinstance(payload, dict) and payload.get("protocol") == "codex-app-server-v2"
        acp = isinstance(payload, dict) and payload.get("protocol") == "acp-v1"
        if codex:
            from .codex_native import describe
            kind, question = describe(payload)
        elif acp:
            from .acp_native import describe
            kind, question = describe(payload)
        else:
            if not isinstance(payload, dict) or payload.get("subtype") != "can_use_tool" or not isinstance(payload.get("input"), dict):
                raise StoreError("unsupported native permission request")
            text(payload.get("tool_name"), "native tool name", 512)
            kind = "native-permission"
            question = f"Allow native tool {payload['tool_name']} for this invocation?\n" + json.dumps(payload["input"], ensure_ascii=True, sort_keys=True)
            reason = payload.get("decision_reason") or payload.get("description")
            if reason:
                question += "\nProvider reason: " + json.dumps(reason, ensure_ascii=True)
        try:
            body = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
        except (ValueError, TypeError, RecursionError) as exc:
            raise StoreError("invalid native permission JSON") from exc
        from .codex_protocol import MAX_REVIEW_BYTES
        if len(body.encode()) > (MAX_REVIEW_BYTES if codex else 32768):
            raise StoreError("native permission request exceeds size limit")
        note_cwd, note = None, ""
        if codex:
            from .codex_native import scope_note
            with self.store.db.transaction() as c:
                note_cwd = self.store._session(c, sid)["cwd"]
            # Path resolution can touch a slow mount; never hold a database
            # writer while producing the informative scope notice.
            note = scope_note(payload, note_cwd)
            subagent = payload.get("subagent_thread")
            if subagent is not None:
                note = "\n".join(filter(None, ("Requested by a Codex subagent (thread "
                                                + json.dumps(subagent, ensure_ascii=True) + ") of this session", note)))
            if kind == "native-permission":
                # #12: say up front whether --basis own may allow it, and which rule if not.
                note = own_basis_note({"cwd": note_cwd, "request": json.loads(body)}) + ("\n" + note if note else "")
        request_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"asha-native:{sid}:{turn}:{provider_request_id}"))
        with self.store.db.transaction(write=True) as c:
            session = self._active(c, sid, generation, turn)
            if not session["native_id"]:
                raise StoreError("native session identity is not established")
            if session["harness"] != ("codex" if codex else payload["profile"] if acp else "claude"):
                raise StoreError("native request belongs to another provider")
            if acp:
                from .acp_protocol import request_key
                if (payload["params"]["sessionId"] != session["native_id"]
                        or provider_request_id != request_key(payload["rpc_id"])):
                    raise StoreError("ACP native request belongs to another provider or session")
            if codex:
                from .codex_protocol import request_key
                # A native subagent's request carries its thread (#6); describe() bound it to the request.
                thread = payload.get("subagent_thread", session["native_id"])
                if (session["harness"] != "codex" or payload["params"]["threadId"] != thread
                        or ("subagent_thread" in payload and thread == session["native_id"])
                        or provider_request_id != request_key(payload["rpc_id"])):
                    raise StoreError("Codex native request belongs to another provider or thread")
                if session["cwd"] != note_cwd:
                    raise StoreError("native request session directory changed")
                if note:
                    question = note + "\n" + question
            context = {"session_id": sid, "generation": generation, "turn_id": turn,
                       "cwd": session["cwd"],
                       "native_id": session["native_id"], "provider_request_id": provider_request_id,
                       "request": json.loads(body)}
            canonical = json.dumps(context, sort_keys=True, separators=(",", ":"), allow_nan=False)
            digest = hashlib.sha256(canonical.encode()).hexdigest()
            if c.execute("SELECT 1 FROM session_requests WHERE request_id=?", (request_id,)).fetchone():
                previous = self._read(c, request_id)
                if previous["digest"] != digest:
                    raise StoreError("provider request ID reused with different permission input")
                return previous
            c.execute("INSERT INTO session_requests VALUES(?,?,?,?,?,?,'pending',NULL,?,NULL)", (request_id, sid, turn, kind, question, digest, time.time()))
            c.execute("INSERT INTO session_native_requests(request_id,turn_id,generation,provider_request_id,payload,response_state) VALUES(?,?,?,?,?,'pending')", (request_id, turn, generation, provider_request_id, canonical))
            self.store._event(c, sid, "native-permission-opened", {"request_id": request_id, "digest": digest}, turn)
            return self._read(c, request_id)

    def decide(self, request_id, decision, *, expected_digest, reason=None,
               basis=None, profile=None, harness=None, session_id=None):
        from .session_store import process_live, text
        decided_by = _decision_caller(profile=profile, harness=harness, session_id=session_id,
                                      basis=basis, reason=reason)
        if decision not in {"allow", "deny"}:
            raise StoreError("native permission decision must be allow or deny")
        if reason is None:
            reason = "Relayed owner decision" if basis == "keeper" else "Operator decision"
        text(reason, "decision reason", 4096)
        if basis == "own" and decision == "allow":
            checked = self.get(request_id)
            if checked["digest"] != expected_digest:
                raise StoreError("native permission digest changed; inspect before deciding")
            if checked['kind'] != 'native-permission':
                raise StoreError('native question requires answers; use session answer-native')
            # Resolve potentially slow paths before taking the writer. The
            # transaction below rechecks the same expected payload digest.
            _check_project_paths(checked["payload"])
        with self.store.db.transaction(write=True) as c:
            request = self._read(c, request_id)
            if request["kind"] != "native-permission":
                raise StoreError('native question requires answers; use session answer-native')
            if request["digest"] != expected_digest:
                raise StoreError("native permission digest changed; inspect before deciding")
            if request["state"] == "answered":
                if (request["answer"] != decision or request["decision_reason"] != reason
                        or request["decided_by"] != decided_by):
                    raise StoreError("native permission already has a different decision")
                return request
            if request["state"] != "pending" or request["response_state"] != "pending":
                raise StoreError("native permission is no longer pending")
            session = self._active(c, request["session_id"], request["generation"], request["turn_id"], owner=False)
            if not process_live(session["owner_pid"], session["owner_identity"]):
                raise StoreError("native permission owner is gone; reconcile before deciding")
            c.execute("UPDATE session_requests SET state='answered',answer=?,resolved_at=? WHERE request_id=?", (decision, time.time(), request_id))
            c.execute("UPDATE session_native_requests SET response_state='queued',decided_by=?,decision_reason=? WHERE request_id=?", (decided_by, reason, request_id))
            self.store._event(c, request["session_id"], "native-permission-decided", {"request_id": request_id, "decision": decision, "digest": expected_digest, "reason": reason, "decided_by": decided_by, "basis": basis}, request["turn_id"])
            return self._read(c, request_id)

    def answer_native(self, request_id, answers, *, expected_digest):
        from .codex_protocol import CodexProtocol
        from .session_store import process_live
        try:
            answer = json.dumps(answers, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
        except (ValueError, TypeError, RecursionError) as exc:
            raise StoreError("invalid native answer JSON") from exc
        if len(answer.encode()) > 32768:
            raise StoreError("native answers exceed size limit")
        with self.store.db.transaction(write=True) as c:
            request = self._read(c, request_id)
            if request["kind"] != "native-clarification" or request["digest"] != expected_digest:
                raise StoreError("native question missing or changed")
            if request["payload"]["request"].get("protocol") == "acp-v1":
                from .acp_native import answer_option
                answer_option(request["payload"]["request"], answers)  # one offered label, or nothing is kept
            else:
                CodexProtocol._check_reply(request["payload"]["request"], answers)
            if request["state"] == "answered":
                if request["answer"] != answer:
                    raise StoreError("native question already has different answers")
                return request
            if request["state"] != "pending" or request["response_state"] != "pending":
                raise StoreError("native question is no longer pending")
            session = self._active(c, request["session_id"], request["generation"], request["turn_id"], owner=False)
            if not process_live(session["owner_pid"], session["owner_identity"]):
                raise StoreError("native question owner is gone; reconcile before answering")
            c.execute("UPDATE session_requests SET state='answered',answer=?,resolved_at=? WHERE request_id=?", (answer, time.time(), request_id))
            c.execute("UPDATE session_native_requests SET response_state='queued',decided_by=?,decision_reason='Operator answer' WHERE request_id=?", (f"operator:uid:{os.geteuid()}", request_id))
            self.store._event(c, request["session_id"], "native-question-answered", {"request_id": request_id, "digest": expected_digest}, request["turn_id"])
            return self._read(c, request_id)

    def claim_responses(self, sid, generation, turn):
        with self.store.db.transaction() as c:
            self._active(c, sid, generation, turn)
            if c.execute("SELECT 1 FROM session_native_requests WHERE turn_id=? AND response_state='queued' LIMIT 1", (turn,)).fetchone() is None:
                return []
        with self.store.db.transaction(write=True) as c:
            self._active(c, sid, generation, turn)
            ids = [r[0] for r in c.execute("SELECT request_id FROM session_native_requests WHERE turn_id=? AND response_state='queued' ORDER BY request_id LIMIT 16", (turn,))]
            responses = []
            for request_id in ids:
                request = self._read(c, request_id)
                if request["payload"]["request"].get("protocol") == "codex-app-server-v2":
                    from .codex_native import frame as codex_frame
                    frame = codex_frame(request)
                elif request["payload"]["request"].get("protocol") == "acp-v1":
                    from .acp_native import frame as acp_frame
                    frame = acp_frame(request)
                else:
                    decision = {"behavior": request["answer"]}
                    if request["answer"] == "allow":
                        decision["updatedInput"] = request["payload"]["request"]["input"]
                    else:
                        decision["message"] = request["decision_reason"]
                    frame = {"type": "control_response", "response": {"subtype": "success", "request_id": request["provider_request_id"], "response": decision}}
                c.execute("UPDATE session_native_requests SET response_state='submitting' WHERE request_id=?", (request_id,))
                self.store._event(c, sid, "native-response-reserved", {"request_id": request_id}, turn)
                responses.append({"request_id": request_id, "frame": frame})
            return responses

    def submitted(self, sid, generation, turn, request_id):
        with self.store.db.transaction(write=True) as c:
            # The complete frame is already written. Stop intent forbids new
            # approvals/submissions but cannot erase evidence of this write.
            self._active(c, sid, generation, turn, allow_stopping=True)
            request = self._read(c, request_id)
            if request["turn_id"] != turn or request["generation"] != generation:
                raise StoreError("native response belongs to another turn")
            if request["response_state"] not in {"submitting", "uncertain"}:
                raise StoreError("native response has no retained submission intent")
            c.execute("UPDATE session_native_requests SET response_state='submitted',submitted_at=? WHERE request_id=?", (time.time(), request_id))
            self.store._event(c, sid, "native-response-submitted", {"request_id": request_id}, turn)

    def cancel(self, sid, generation, turn, provider_request_id, *, response_not_submitted=False):
        with self.store.db.transaction(write=True) as c:
            self._active(c, sid, generation, turn, allow_stopping=True)
            row = c.execute("SELECT request_id FROM session_native_requests WHERE turn_id=? AND provider_request_id=?", (turn, provider_request_id)).fetchone()
            if row is None:
                raise StoreError("native cancellation references an unknown request")
            request_id = row[0]
            previous = self._read(c, request_id)["response_state"]
            next_state = {"pending": "cancelled", "queued": "cancelled",
                          "submitting": "cancelled" if response_not_submitted else "uncertain"}.get(previous, previous)
            c.execute("UPDATE session_native_requests SET response_state=? WHERE request_id=?", (next_state, request_id))
            c.execute("UPDATE session_requests SET state='cancelled',resolved_at=? WHERE request_id=? AND state='pending'", (time.time(), request_id))
            self.store._event(c, sid, "native-permission-cancelled", {"request_id": request_id,
                "previous_state": previous, "response_state": next_state}, turn)
