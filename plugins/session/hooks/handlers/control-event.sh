#!/usr/bin/env bash
# Narrow fail-open bridge from native hook names to bounded Control snapshots.
#
# One consumer: a hub session (ASHA_HUB_SESSION_ID) -> `asha control session
# event`. Session identity and generation are inherited environment. Event name, the hook's start time,
# optional native session ID and the native cwd are forwarded, plus a clipped
# one-line request summary on PermissionRequest, the whole last assistant
# message on Stop and StopFailure, StopFailure's typed error and the payload
# source on SessionStart. That text travels on standard input; the hub redacts
# before taking an excerpt.
# What the session starts (#3) is forwarded too: a subagent's id and type on
# SubagentStart and SubagentStop, the running subagents a Stop lists, and on
# PreToolUse a Bash command that names a harness, on standard input. The hub
# parses that command into the runs it starts and keeps no command text.
# A structured worker (ASHA_MANAGED_SESSION_ID, no hub session) forwards this
# helper evidence alone; its stream reports everything else.
# No prompt, tool input or tool output is retained beyond the permission summary. The
# bridge is bounded (under a second on keystroke-facing events, a few seconds
# at the session-start, Stop and session-end lifecycle boundaries), and the
# answer is a harmless empty object — with one named exception. On Stop only, a pending graceful close request is
# returned as the harness's own single-line block decision, so the session's
# final memory-handoff turn starts at the turn boundary the harness itself
# declared. The hub emits it once per confirmed delivery attempt and never
# when the harness reports stop_hook_active; every other event, and every
# other shape, still answers '{}'.
#
# ASHA_SESSION_PROFILE is not consulted here. The worker profile silences
# Asha's own context hooks; silencing this one too would make a worker
# invisible to the operator watching the session.

# When the native hook fired, taken first (best-effort close D2). The hub skips
# a hook report older than the newest one it applied (within 30 s), so a slow
# report never undoes newer activity.
EMITTED_AT="$(date +%s.%N 2>/dev/null || true)"
set -uo pipefail

case "${1:-}" in
  SessionStart)      CONTROL_EVENT="session-start" ;;
  UserPromptSubmit)  CONTROL_EVENT="prompt-submitted" ;;
  PreToolUse)        CONTROL_EVENT="tool-started" ;;
  PostToolUse)       CONTROL_EVENT="tool-completed" ;;
  # Claude reports a failed tool here instead of PostToolUse; either way the
  # tool has ended.
  PostToolUseFailure) CONTROL_EVENT="tool-completed" ;;
  PermissionRequest) CONTROL_EVENT="permission-requested" ;;
  Stop)              CONTROL_EVENT="turn-stopped" ;;
  # Claude ends a turn that an API error stopped (a usage limit among them)
  # with StopFailure instead of Stop (2.1.333, Stage F1 0p).
  StopFailure)       CONTROL_EVENT="turn-failed" ;;
  SessionEnd)        CONTROL_EVENT="session-ended" ;;
  # A harness's own subagent (Claude Code's Agent tool) starting or ending (#3).
  SubagentStart)     CONTROL_EVENT="subagent-started" ;;
  SubagentStop)      CONTROL_EVENT="subagent-stopped" ;;
  *) echo '{}'; exit 0 ;;
esac

HUB_SESSION="${ASHA_HUB_SESSION_ID:-}"
# A structured worker's hooks carry helper evidence only (#3): its own stream
# reports activity, so no other event is forwarded and no decision comes back.
MANAGED=""
if [[ -z "$HUB_SESSION" && -n "${ASHA_MANAGED_SESSION_ID:-}" ]]; then
  case "$CONTROL_EVENT" in
    subagent-started|subagent-stopped|tool-started|turn-stopped) MANAGED=1 ;;
  esac
fi
# The legacy task consumer (`asha control event`) was retired with the task
# substrate (L-b); anything outside a hub session answers the harmless object.
if [[ -z "$HUB_SESSION" && -z "$MANAGED" ]]; then
  echo '{}'
  exit 0
fi

# A hub session sits in front of the operator's own keystrokes, so its share of
# the bridge is fixed and small. Worst case is a harness that never closes the
# payload pipe AND a wedged controller: the two budgets together still leave
# room under one second for jq and the interpreter. A real observation costs
# about 0.13s, so the controller budget is roughly five times what it needs.
HUB_READ_SECONDS=0.15
HUB_CONTROLLER_SECONDS=0.6
# Lifecycle boundaries are not keystrokes: SessionStart, Stop and SessionEnd
# fire when the harness starts, goes idle or exits. Under CPU contention the
# call is slower than the keystroke budget (#110: p50 0.5 s at 2x CPU
# oversubscription, p99 1.6 s with 16 concurrent writers; interpreter start and
# imports dominate). They get a larger, still bounded, budget, which stays
# under Copilot's 5 s per-hook timeout. A Stop killed here is only counted as
# lost; its close request is re-emitted at the next Stop.
HUB_LIFECYCLE_SECONDS=3
case "$CONTROL_EVENT" in
  session-start|turn-stopped|turn-failed|session-ended) HUB_CONTROLLER_SECONDS="$HUB_LIFECYCLE_SECONDS" ;;
esac

# Forward only the clipped permission summary and the whole Stop message,
# never prompt text, tool input or tool output beyond that summary. Identity
# parsing remains best-effort; optional Stop text requires a whole valid object.
# Stop and tool results carry potentially large text. Read a bounded 256 KiB
# for those events so ordinary output does not hide boundary identity. Oversized
# or failed callbacks remain unverified until a new turn after observed idle.
HUB_READ_CHARS=4096
# SubagentStop carries the subagent's whole reply; only its id and type are read.
if [[ "$CONTROL_EVENT" == "turn-stopped" || "$CONTROL_EVENT" == "turn-failed" || "$CONTROL_EVENT" == "tool-started" || "$CONTROL_EVENT" == "tool-completed" || "$CONTROL_EVENT" == "permission-requested" || "$CONTROL_EVENT" == "subagent-stopped" ]]; then
  HUB_READ_CHARS=262144
fi
INPUT=""
if [[ -n "$HUB_SESSION" || -n "$MANAGED" ]]; then
  # Bounded in both axes: bash's own `read` fetches a pipe one byte at a time
  # and would spend the whole time budget at roughly 100 KiB, so the size bound
  # is enforced by head(1) and the time bound by timeout(1). Without timeout
  # the payload is not read at all rather than read unbounded.
  # head's stdout must be unbuffered: a harness that holds the pipe open leaves
  # head to be killed at the deadline, and a buffered head dies with the payload
  # still in its buffer. Without stdbuf, fall back to bash's own bounded read,
  # which is slower on a pipe but never loses what was written.
  if [[ ! -t 0 ]]; then
    if command -v timeout >/dev/null 2>&1 && command -v stdbuf >/dev/null 2>&1 && command -v head >/dev/null 2>&1; then
      INPUT="$(timeout --signal=TERM --kill-after=0.1 "$HUB_READ_SECONDS" stdbuf -o0 head -c "$HUB_READ_CHARS" 2>/dev/null || true)"
    else
      IFS= read -r -t "$HUB_READ_SECONDS" -N "$HUB_READ_CHARS" INPUT || true
    fi
  fi
fi
INPUT_TRUNCATED=""
[[ "$(printf '%s' "$INPUT" | wc -c)" -lt "$HUB_READ_CHARS" ]] || INPUT_TRUNCATED=1
SESSION_ID=""
HOOK_CWD=""
HOOK_SOURCE=""
HOOK_SAID=""
HOOK_SAID_STDIN=""
STOP_HOOK_ACTIVE=""
if command -v jq >/dev/null 2>&1 && [[ -n "$INPUT" ]]; then
  # One jq, three lines: the native session ID, the native thread's own cwd
  # (#100) and the payload source. Hook identity is inherited environment,
  # which a shared harness process can carry from another session, so the hub
  # refuses a different conversation reporting from outside the session's
  # project. A value holding a newline is dropped rather than split.
  { IFS= read -r SESSION_ID; IFS= read -r HOOK_CWD; IFS= read -r HOOK_SOURCE; } < <(printf '%s' "$INPUT" | jq -r '
    def line: if type == "string" and (contains("\n") | not) then . else "" end;
    ((.session_id // .sessionId // .sessionID // "") | line),
    ((.cwd // "") | line | select(startswith("/")) // ""),
    ((.source // "") | line)' 2>/dev/null || true)
  [[ -n "$HUB_SESSION" && ${#HOOK_CWD} -le 4096 ]] || HOOK_CWD=""
  # Only a SessionStart's source matters: /clear (source "clear") may rebind the
  # hub session to its new conversation, a nested `claude -p` ("startup") may not (F6).
  [[ -n "$HUB_SESSION" && "$CONTROL_EVENT" == "session-start" && "$HOOK_SOURCE" =~ ^[a-z]{1,16}$ ]] || HOOK_SOURCE=""
fi
# Stop and StopFailure alone supply display text from exactly one whole JSON
# object. A NUL delimiter preserves trailing newlines without adding any bytes
# to the message. Bash cannot hold NULs; removing them agrees with the shared
# redaction rule.
if [[ -n "$HUB_SESSION" && ( "$CONTROL_EVENT" == "turn-stopped" || "$CONTROL_EVENT" == "turn-failed" ) && -z "$INPUT_TRUNCATED" && -n "$INPUT" ]] \
    && command -v jq >/dev/null 2>&1; then
  IFS= read -r -d '' HOOK_SAID < <(printf '%s' "$INPUT" | jq -j -s '
    select(length == 1) | .[0] | select(type == "object")
    | .last_assistant_message | select(type == "string") | select(test("\\S"))
    | (split("\u0000") | join("")), "\u0000"' 2>/dev/null || true) && HOOK_SAID_STDIN=1
fi
# A PermissionRequest names what it asks for; Control shows that summary as the
# session's question (answering stays in the terminal: #100 scope, #101). One
# line, control characters blanked, clipped to 300 characters. Only a payload
# read whole with a string tool_name yields one.
PERMISSION_TEXT=""
if [[ -n "$HUB_SESSION" && "$CONTROL_EVENT" == "permission-requested" && -z "$INPUT_TRUNCATED" && -n "$INPUT" ]] \
    && command -v jq >/dev/null 2>&1; then
  PERMISSION_TEXT="$(printf '%s' "$INPUT" | jq -r '
    select(type == "object" and (.tool_name | type) == "string")
    | ("Permission requested: " + .tool_name
       + (if (.tool_input | type) == "object" then
            ": " + ((.tool_input.command // .tool_input.file_path // .tool_input.url
                     // .tool_input.description // .tool_input) | if type == "string" then . else tojson end)
          else "" end))
    | .[0:300] | gsub("[\u0000-\u001f\u007f]"; " ")' 2>/dev/null || true)"
fi
# StopFailure's typed error (rate_limit, model_not_found, ...): one lowercase
# token from a whole payload, else nothing; the hub records the turn as failed
# either way. Display text never stands in for it.
FAILURE_ERROR=""
if [[ -n "$HUB_SESSION" && "$CONTROL_EVENT" == "turn-failed" && -z "$INPUT_TRUNCATED" && -n "$INPUT" ]] && command -v jq >/dev/null 2>&1; then
  FAILURE_ERROR="$(printf '%s' "$INPUT" | jq -r 'select(type == "object") | .error | select(type == "string")' 2>/dev/null || true)"
  [[ "$FAILURE_ERROR" =~ ^[a-z][a-z0-9_]{0,39}$ ]] || FAILURE_ERROR=""
fi
# The harness's own guard against chained Stop blocks. Only a payload that was
# read whole and parsed as an object can prove the guard is off; an absent,
# truncated or malformed payload is never authority to issue another block, so
# it is reported as if the guard were set. One extra jq, only at the turn
# boundary, where the budget allows it.
if [[ -n "$HUB_SESSION" && "$CONTROL_EVENT" == "turn-stopped" ]]; then
  STOP_HOOK_ACTIVE=1
  if [[ -z "$INPUT_TRUNCATED" && -n "$INPUT" ]] && command -v jq >/dev/null 2>&1 \
      && printf '%s' "$INPUT" | jq -e 'type == "object" and .stop_hook_active != true' >/dev/null 2>&1; then
    STOP_HOOK_ACTIVE=""
  fi
fi
# Claude's Stop lists background work (shells, Monitors, agents) still running
# or pending; such a turn ended but is not idle (#99). Only a payload read
# whole and parsed can prove it; anything else forwards no count, which keeps
# the plain Stop meaning. The count alone is forwarded, never the entries.
# A WebSocket monitor is left out (#151): label "monitor" with no MCP
# server or tool, or raw monitor_ws. An Artifact live watch is one, with no
# timeout, so every Stop after a publish or resume listed it and the session
# never read idle; Claude itself calls a live-update watcher "not activity"
# (2.1.325). It is a standing subscription, like a session cron. An MCP
# monitor (it carries server and tool) and the Monitor tool's command form
# (labelled shell) still count.
BACKGROUND_TASKS=""
if [[ -n "$HUB_SESSION" && "$CONTROL_EVENT" == "turn-stopped" && -z "$INPUT_TRUNCATED" && -n "$INPUT" ]] \
    && command -v jq >/dev/null 2>&1; then
  BACKGROUND_TASKS="$(printf '%s' "$INPUT" | jq -r '
    select(type == "object" and (.background_tasks | type) == "array")
    | .background_tasks
    | map(select((type == "object" and (.type == "monitor_ws"
        or (.type == "monitor" and (has("server") or has("tool") | not)))) | not))
    | length' 2>/dev/null || true)"
  [[ "$BACKGROUND_TASKS" =~ ^[1-9][0-9]{0,3}$ ]] || BACKGROUND_TASKS=""
fi
# What the session starts (#3). A subagent's id and type on its start and end;
# a malformed id or type is left out, never repaired.
AGENT_ID=""
AGENT_TYPE=""
if [[ ( "$CONTROL_EVENT" == "subagent-started" || "$CONTROL_EVENT" == "subagent-stopped" ) && -n "$INPUT" ]] \
    && command -v jq >/dev/null 2>&1; then
  { IFS= read -r AGENT_ID; IFS= read -r AGENT_TYPE; } < <(printf '%s' "$INPUT" | jq -r '
    def line: if type == "string" and (contains("\n") | not) then . else "" end;
    select(type == "object") | ((.agent_id | line), (.agent_type | line))' 2>/dev/null || true)
  [[ "$AGENT_ID" =~ ^[A-Za-z0-9_.][A-Za-z0-9_.-]{0,63}$ ]] || AGENT_ID=""
  [[ "$AGENT_TYPE" =~ ^[A-Za-z0-9_.:@/+-]{1,64}$ && "$AGENT_TYPE" != -* ]] || AGENT_TYPE=""
fi
# The subagents a Stop lists as running, as ID=TYPE (at most 64), or "none":
# only a whole parsed payload with a background_tasks list proves either.
SUBAGENTS=""
if [[ "$CONTROL_EVENT" == "turn-stopped" && -z "$INPUT_TRUNCATED" && -n "$INPUT" ]] \
    && command -v jq >/dev/null 2>&1; then
  SUBAGENTS="$(printf '%s' "$INPUT" | jq -r '
    select(type == "object" and (.background_tasks | type) == "array")
    | [.background_tasks[]
       | select(type == "object" and .type == "subagent" and .status == "running"
                and (.id | type) == "string" and (.id | test("^[A-Za-z0-9_.][A-Za-z0-9_.-]{0,63}$")))
       | .id + (if (.agent_type | type) == "string" and (.agent_type | test("^[A-Za-z0-9_.:@/+-]{1,64}$"))
                then "=" + .agent_type else "" end)][0:64]
    | if length == 0 then "none" else join(",") end' 2>/dev/null || true)"
  [[ "$SUBAGENTS" =~ ^(none|[A-Za-z0-9_.][A-Za-z0-9_.,=:@/+-]*)$ ]] || SUBAGENTS=""
fi
# A Bash command that names a harness, for the hub to parse into the direct
# runs it starts (claude -p, codex exec, ...). Any other tool, or a command
# naming none, forwards nothing. At most 64 KiB, on stdin, never argv.
HOOK_COMMAND=""
HOOK_COMMAND_STDIN=""
TOOL_ID=""
if [[ "$CONTROL_EVENT" == "tool-started" && -z "$INPUT_TRUNCATED" && -n "$INPUT" ]] \
    && command -v jq >/dev/null 2>&1 && printf '%s' "$INPUT" | jq -e '
      type == "object" and .tool_name == "Bash" and (.tool_input.command | type) == "string"
      and (.tool_input.command | length) <= 65536
      and (.tool_input.command | test("(^|[^A-Za-z0-9_.-])(claude|codex|copilot|opencode|pi)([^A-Za-z0-9_]|$)"))' \
      >/dev/null 2>&1; then
  IFS= read -r -d '' HOOK_COMMAND < <(printf '%s' "$INPUT" | jq -j '.tool_input.command | (split("\u0000") | join("")), "\u0000"' 2>/dev/null || true) \
    && HOOK_COMMAND_STDIN=1
  TOOL_ID="$(printf '%s' "$INPUT" | jq -r '.tool_use_id | if type == "string" then . else "" end' 2>/dev/null || true)"
  [[ "$TOOL_ID" =~ ^[A-Za-z0-9_.:-]{1,128}$ && -n "$HOOK_COMMAND_STDIN" ]] || TOOL_ID=""
fi
SESSION_ID="${SESSION_ID:-${ASHA_SESSION_ID:-${CLAUDE_CODE_SESSION_ID:-}}}"

# Prefer the launcher's own checkout over a PATH lookup. `bin/asha` exports
# ASHA_ROOT before exec'ing the harness, so this hook child inherits it; relying
# on PATH alone would make the whole bridge vanish silently in a pane without it.
ASHA_CMD=""
if [[ -n "${ASHA_ROOT:-}" && -x "${ASHA_ROOT}/bin/asha" ]]; then
  ASHA_CMD="${ASHA_ROOT}/bin/asha"
elif command -v asha >/dev/null 2>&1; then
  ASHA_CMD="asha"
fi

# A structured worker forwards only an event that carries helper evidence.
if [[ -n "$MANAGED" ]] && ! [[ "$CONTROL_EVENT" == subagent-* || -n "$HOOK_COMMAND_STDIN" || -n "$SUBAGENTS" ]]; then
  echo '{}'
  exit 0
fi

if [[ -n "$HUB_SESSION" || -n "$MANAGED" ]]; then
  # Without timeout(1) there is no way to hold the promised bound, so the
  # observation is dropped rather than allowed to run unbounded. A missing
  # observation never gates the session; a wedged hook would.
  HUB_RESPONSE=""
  if [[ -n "$ASHA_CMD" ]] && command -v timeout >/dev/null 2>&1; then
    HUB_ARGS=(control session event --event "$CONTROL_EVENT")
    [[ ! "$EMITTED_AT" =~ ^[0-9]{1,12}\.[0-9]{1,9}$ ]] || HUB_ARGS+=(--emitted-at "$EMITTED_AT")
    [[ -z "$SESSION_ID" ]] || HUB_ARGS+=(--native-id "$SESSION_ID")
    [[ -z "$HOOK_CWD" ]] || HUB_ARGS+=(--cwd "$HOOK_CWD")
    [[ -z "$HOOK_SOURCE" ]] || HUB_ARGS+=(--source "$HOOK_SOURCE")
    [[ -z "$PERMISSION_TEXT" ]] || HUB_ARGS+=(--text "$PERMISSION_TEXT")
    [[ -z "$STOP_HOOK_ACTIVE" ]] || HUB_ARGS+=(--stop-hook-active)
    [[ -z "$BACKGROUND_TASKS" ]] || HUB_ARGS+=(--background-tasks "$BACKGROUND_TASKS")
    [[ -z "$FAILURE_ERROR" ]] || HUB_ARGS+=(--error "$FAILURE_ERROR")
    [[ -z "$SUBAGENTS" ]] || HUB_ARGS+=(--subagents "$SUBAGENTS")
    [[ -z "$AGENT_ID" ]] || HUB_ARGS+=(--agent-id "$AGENT_ID")
    [[ -z "$AGENT_TYPE" ]] || HUB_ARGS+=(--agent-type "$AGENT_TYPE")
    [[ -z "$TOOL_ID" ]] || HUB_ARGS+=(--tool-id "$TOOL_ID")
    HUB_RC=0
    if [[ "$HOOK_COMMAND_STDIN" == 1 ]]; then
      HUB_RESPONSE="$(
        ASHA_HOOK_SAID_STDIN="" ASHA_HOOK_COMMAND_STDIN=1 timeout --signal=TERM --kill-after=0.1 "$HUB_CONTROLLER_SECONDS" \
          "$ASHA_CMD" "${HUB_ARGS[@]}" < <(printf '%s' "$HOOK_COMMAND") 2>/dev/null
      )" || HUB_RC=$?
    elif [[ "$HOOK_SAID_STDIN" == 1 ]]; then
      HUB_RESPONSE="$(
        ASHA_HOOK_SAID_STDIN=1 ASHA_HOOK_COMMAND_STDIN="" timeout --signal=TERM --kill-after=0.1 "$HUB_CONTROLLER_SECONDS" \
          "$ASHA_CMD" "${HUB_ARGS[@]}" < <(printf '%s' "$HOOK_SAID") 2>/dev/null
      )" || HUB_RC=$?
    else
      HUB_RESPONSE="$(
        ASHA_HOOK_SAID_STDIN="" ASHA_HOOK_COMMAND_STDIN="" timeout --signal=TERM --kill-after=0.1 "$HUB_CONTROLLER_SECONDS" \
          "$ASHA_CMD" "${HUB_ARGS[@]}" </dev/null 2>/dev/null
      )" || HUB_RC=$?
    fi
    # A timed-out call is a lost report (cheap loss metric, beside the
    # rejection log). It is recorded by a separate, bounded call that is
    # fully detached, so the hook still returns within its own budget, and its
    # bound outlasts the load that caused the timeout (one live record landed
    # 5 s after a 3 s Stop budget). A lost report is never delivered late.
    if [[ $HUB_RC -eq 124 || $HUB_RC -eq 137 ]]; then
      LOST_ARGS=(control session event-lost --event "$CONTROL_EVENT" --reason bridge-timeout
                 --budget "$HUB_CONTROLLER_SECONDS")
      [[ ! "$EMITTED_AT" =~ ^[0-9]{1,12}\.[0-9]{1,9}$ ]] || LOST_ARGS+=(--emitted-at "$EMITTED_AT")
      [[ -z "$SESSION_ID" ]] || LOST_ARGS+=(--native-id "$SESSION_ID")
      DETACH=()
      ! command -v setsid >/dev/null 2>&1 || DETACH=(setsid)
      ( ASHA_HOOK_SAID_STDIN="" ASHA_HOOK_COMMAND_STDIN="" "${DETACH[@]}" timeout --signal=TERM --kill-after=0.5 20 "$ASHA_CMD" "${LOST_ARGS[@]}" \
          </dev/null >/dev/null 2>&1 & )
    fi
  fi
  # Stop is the one seam where a close request may ride back. The shape is
  # checked strictly: one line, one object, exactly decision=block plus a
  # string reason. Anything else, on any event, collapses to '{}'.
  # The bridge itself also refuses to relay a block while the guard is (or
  # must be assumed) set, independently of what the controller answered.
  if [[ -n "$HUB_SESSION" && "$CONTROL_EVENT" == "turn-stopped" && -z "$STOP_HOOK_ACTIVE" ]] && command -v jq >/dev/null 2>&1 \
      && [[ "$HUB_RESPONSE" == \{* && "$HUB_RESPONSE" != *$'\n'* ]] \
      && printf '%s' "$HUB_RESPONSE" | jq -e '
           type == "object" and (keys == ["decision", "reason"])
           and .decision == "block" and (.reason | type == "string")
           and (.reason | test("close request"))' >/dev/null 2>&1; then
    printf '%s\n' "$HUB_RESPONSE"
    exit 0
  fi
  echo '{}'
  exit 0
fi
