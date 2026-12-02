#!/usr/bin/env bash
# Session-hub hook contract.
#
# Two independent obligations:
#   1. Asha's own context hooks (Memory, recovery, workspace, learnings, nudges)
#      go quiet under ASHA_SESSION_PROFILE=worker. A worker runs the caller's
#      repository and native harness, not an Asha-managed session.
#   2. control-event.sh still bridges hub sessions. The worker early exits above
#      must never reach it: a hub session is recognized by ASHA_HUB_SESSION_ID
#      before anything else, the whole bridge is bounded to under a second, and
#      it always answers with a harmless empty object.
set -uo pipefail

# Sandbox hermeticity: an operator shell exporting these must not leak in.
unset ASHA_HOME XDG_STATE_HOME XDG_DATA_HOME ASHA_SESSION_PROFILE \
      ASHA_HUB_SESSION_ID ASHA_HUB_GENERATION ASHA_CONTROL_MANAGED 2>/dev/null || true

REPO_ROOT="$(cd -P "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HANDLERS="$REPO_ROOT/plugins/session/hooks/handlers"
CONTROL_HANDLER="$HANDLERS/control-event.sh"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
PASS=0 FAIL=0
ok() { echo "  ✓ $1"; PASS=$((PASS + 1)); }
fail() { echo "  ✗ $1" >&2; FAIL=$((FAIL + 1)); }

PROJECT="$WORK/project"
HOME_DIR="$WORK/home"
mkdir -p "$PROJECT/.asha" "$PROJECT/Memory" "$PROJECT/Work/markers" "$HOME_DIR/.asha"
printf '{"initialized":true,"memory_version":2,"project_id":"project-test"}\n' > "$PROJECT/.asha/config.json"
printf '# Objective\nO\n# State\nS\n# Next\n- N\n# Blockers\n- None\n' > "$PROJECT/Memory/activeContext.md"
printf '# Decisions\n- D\n' > "$PROJECT/Memory/decisions.md"
printf 'operation-v2-sentinel\n' > "$HOME_DIR/.asha/operation.md"

# $1 handler, $2 payload, rest: extra environment assignments. The operator's
# own harness identity is scrubbed so no ambient session ID can stand in for
# the payload's.
run_hook() {
  local hook="$1" payload="$2"
  shift 2
  printf '%s' "$payload" | env -u CLAUDE_CODE_SESSION_ID -u ASHA_SESSION_ID \
    -u TMUX_PANE HOME="$HOME_DIR" CLAUDE_PROJECT_DIR="$PROJECT" \
    CLAUDE_PLUGIN_ROOT="$REPO_ROOT/plugins/session" ASHA_HARNESS=claude "$@" \
    "$HANDLERS/$hook" 2>/dev/null
}

echo "--- worker profile silences Asha's own context hooks ---"

START_PAYLOAD='{"session_id":"hub-start","cwd":"'"$PROJECT"'"}'
BASELINE="$(run_hook session-start.sh "$START_PAYLOAD")"
BASELINE_OPS="$(run_hook operational-context.sh "$START_PAYLOAD")"
if [[ "$BASELINE_OPS" == *operation-v2-sentinel* \
   && "$BASELINE" == *"Published repository Memory v2"* ]]; then
  ok "SessionStart still injects operations and Memory outside a worker"
else
  fail "SessionStart still injects operations and Memory outside a worker"
fi

rm -rf "$PROJECT/Work/session-state"
WORKER_START="$(run_hook session-start.sh "$START_PAYLOAD" ASHA_SESSION_PROFILE=worker)"
WORKER_OPS="$(run_hook operational-context.sh "$START_PAYLOAD" ASHA_SESSION_PROFILE=worker)"
if [[ "$WORKER_START" == '{}' && "$WORKER_OPS" == '{}' ]]; then
  ok "worker SessionStart injects no operations, Memory, workspace or learnings"
else
  fail "worker SessionStart injects no operations, Memory, workspace or learnings ($WORKER_START)"
fi
if [[ ! -e "$PROJECT/Work/session-state/claude-hub-start.json" ]]; then
  ok "worker SessionStart writes no recovery snapshot"
else
  fail "worker SessionStart writes no recovery snapshot"
fi
run_hook session-start.sh "$START_PAYLOAD" >/dev/null
if [[ -e "$PROJECT/Work/session-state/claude-hub-start.json" ]]; then
  ok "non-worker SessionStart still writes its recovery snapshot"
else
  fail "non-worker SessionStart still writes its recovery snapshot"
fi

for profile in chair room; do
  KEPT="$(run_hook operational-context.sh "$START_PAYLOAD" "ASHA_SESSION_PROFILE=$profile")"
  if [[ "$KEPT" == *operation-v2-sentinel* ]]; then
    ok "$profile SessionStart keeps Asha context"
  else
    fail "$profile SessionStart keeps Asha context ($KEPT)"
  fi
done

PROMPT_PAYLOAD='{"session_id":"hub-prompt","cwd":"'"$PROJECT"'","prompt":"do the thing"}'
touch "$PROJECT/Work/markers/rp-active"
if [[ "$(run_hook user-prompt-submit.sh "$PROMPT_PAYLOAD" ASHA_SESSION_PROFILE=worker)" == '{}' ]]; then
  ok "worker UserPromptSubmit adds no routing or nudge context"
else
  fail "worker UserPromptSubmit adds no routing or nudge context"
fi
if [[ "$(run_hook user-prompt-submit.sh "$PROMPT_PAYLOAD")" != '{}' ]]; then
  ok "non-worker UserPromptSubmit keeps its marker-gated context"
else
  fail "non-worker UserPromptSubmit keeps its marker-gated context"
fi
rm -f "$PROJECT/Work/markers/rp-active"

POST_PAYLOAD='{"session_id":"hub-post","cwd":"'"$PROJECT"'","tool_name":"Edit"}'
rm -rf "$PROJECT/Work/session-state"
run_hook post-tool-use.sh "$POST_PAYLOAD" ASHA_SESSION_PROFILE=worker >/dev/null
if [[ ! -e "$PROJECT/Work/session-state/claude-hub-post.json" ]]; then
  ok "worker PostToolUse writes no recovery state"
else
  fail "worker PostToolUse writes no recovery state"
fi
run_hook post-tool-use.sh "$POST_PAYLOAD" >/dev/null
if [[ -e "$PROJECT/Work/session-state/claude-hub-post.json" ]]; then
  ok "non-worker PostToolUse still writes recovery state"
else
  fail "non-worker PostToolUse still writes recovery state"
fi

END_PAYLOAD='{"session_id":"hub-end","cwd":"'"$PROJECT"'"}'
rm -rf "$PROJECT/Work/session-state"
run_hook session-end.sh "$END_PAYLOAD" ASHA_SESSION_PROFILE=worker >/dev/null
if [[ ! -e "$PROJECT/Work/session-state/claude-hub-end.json" ]]; then
  ok "worker SessionEnd seals no recovery snapshot"
else
  fail "worker SessionEnd seals no recovery snapshot"
fi
run_hook session-end.sh "$END_PAYLOAD" >/dev/null
if [[ -e "$PROJECT/Work/session-state/claude-hub-end.json" ]]; then
  ok "non-worker SessionEnd still seals its recovery snapshot"
else
  fail "non-worker SessionEnd still seals its recovery snapshot"
fi

# The declared old value has to live inside the project, or the nudge would
# stay silent for every profile and prove nothing.
printf 'stale-old-value\n' > "$PROJECT/still-here.txt"
printf '{"schema_version":1,"old":"stale-old-value","new":"replacement"}\n' \
  > "$PROJECT/Work/markers/pass-declaration.json"
STOP_PAYLOAD='{"session_id":"hub-stop","cwd":"'"$PROJECT"'"}'
if [[ "$(run_hook verify-pass-complete.sh "$STOP_PAYLOAD" ASHA_SESSION_PROFILE=worker)" == '{}' ]]; then
  ok "worker Stop raises no verification nudge"
else
  fail "worker Stop raises no verification nudge"
fi
if [[ "$(run_hook verify-pass-complete.sh "$STOP_PAYLOAD")" == *stale-old-value* ]]; then
  ok "non-worker Stop still raises the verification nudge"
else
  fail "non-worker Stop still raises the verification nudge"
fi
rm -f "$PROJECT/Work/markers/pass-declaration.json" "$PROJECT/still-here.txt"

echo "--- hub sessions reach Control through the bounded bridge ---"

FAKE_ROOT="$WORK/fake-root"
CAPTURE="$WORK/control.args"
mkdir -p "$FAKE_ROOT/bin"
cat > "$FAKE_ROOT/bin/asha" <<'STUB'
#!/usr/bin/env bash
# A bridge-timeout loss record runs detached after the hook returned; keep it
# out of the per-call capture so it can never overwrite a later assertion.
if [[ "$1 $2 $3" == "control session event-lost" ]]; then
  printf '%s:%s' "${ASHA_HOOK_SAID_STDIN+set}" "${ASHA_HOOK_SAID_STDIN-}" > "$CONTROL_CAPTURE.lost.flag"
  cat > "$CONTROL_CAPTURE.lost.stdin"
  printf '%s\n' "$*" >> "$CONTROL_CAPTURE.lost"
  exit 0
fi
printf '%s\n' "$*" > "$CONTROL_CAPTURE"
printf '%s\0' "$@" > "$CONTROL_CAPTURE.argv"
printf '%s:%s' "${ASHA_HOOK_SAID_STDIN+set}" "${ASHA_HOOK_SAID_STDIN-}" > "$CONTROL_CAPTURE.flag"
printf '%s' "${ASHA_HOOK_COMMAND_STDIN-}" > "$CONTROL_CAPTURE.cmdflag"
if [[ -z "${CONTROL_STUB_NO_READ:-}" ]]; then cat > "$CONTROL_CAPTURE.stdin"; fi
[[ -z "${CONTROL_STUB_SLEEP:-}" ]] || sleep "$CONTROL_STUB_SLEEP"
[[ -z "${CONTROL_STUB_OUTPUT:-}" ]] || printf '%s\n' "$CONTROL_STUB_OUTPUT"
printf '%s\n' "$*" >> "$CONTROL_CAPTURE.answered"  # reached only by a call that answered (#135)
STUB
chmod +x "$FAKE_ROOT/bin/asha"

HUB_ID="9d0a8b7c-6e5f-4a3b-8c2d-1e0f9a8b7c6d"

# $1 native hook name, $2 stdin payload, rest: extra environment assignments.
run_control() {
  local event="$1" payload="$2"
  shift 2
  rm -f "$CAPTURE" "$CAPTURE.argv" "$CAPTURE.flag" "$CAPTURE.stdin" "$CAPTURE.cmdflag"
  printf '%s' "$payload" | env -u CLAUDE_CODE_SESSION_ID -u ASHA_SESSION_ID \
    -u TMUX_PANE ASHA_ROOT="$FAKE_ROOT" CONTROL_CAPTURE="$CAPTURE" \
    ASHA_HARNESS=claude ASHA_HOOK_SAID_STDIN=1 "$@" "$CONTROL_HANDLER" "$event" 2>/dev/null
}
raw_captured() { cat "$CAPTURE" 2>/dev/null || true; }
# The hook's start time (best-effort close D2) varies per run; checked on its own below.
captured() { raw_captured | sed -E 's/ --emitted-at [0-9]+\.[0-9]+//'; }

said_empty() { [[ "$(cat "$CAPTURE.flag")" == 'set:' && -f "$CAPTURE.stdin" && ! -s "$CAPTURE.stdin" ]]; }
# Literal expected arguments work in an exported tree and after publication.
assert_frozen_argv() {
  if [[ "$(captured)" == "$1" ]] && python3 - "$CAPTURE.argv" "$1" <<'CHECK'
from pathlib import Path
import re, shlex, sys
args = Path(sys.argv[1]).read_bytes().split(b'\0')[:-1]
if b'--emitted-at' in args:
    index = args.index(b'--emitted-at')
    assert re.fullmatch(rb'[0-9]+\.[0-9]+', args[index + 1])
    del args[index:index + 2]
assert args == [arg.encode() for arg in shlex.split(sys.argv[2])], args
CHECK
  then ok 'FX3 argv equals the frozen literal'; else fail 'FX3 argv equals the frozen literal'; fi
}

OUT="$(run_control SessionStart '{"session_id":"native-abc"}' \
  ASHA_HUB_SESSION_ID="$HUB_ID" ASHA_HUB_GENERATION=2)"
if [[ "$(captured)" == "control session event --event session-start --native-id native-abc" ]]; then
  ok "hub SessionStart calls the session CLI with only event and native id"
else
  fail "hub SessionStart calls the session CLI with only event and native id ($(captured))"
fi
if [[ "$OUT" == '{}' ]]; then
  ok "hub bridge answers with an empty object"
else
  fail "hub bridge answers with an empty object ($OUT)"
fi

# F6: the hub rebinds a session's native conversation only on a SessionStart
# whose payload says clear, so the bridge forwards that source, and only there.
run_control SessionStart '{"session_id":"native-clr","source":"clear"}' \
  ASHA_HUB_SESSION_ID="$HUB_ID" ASHA_HUB_GENERATION=2 >/dev/null
if [[ "$(captured)" == "control session event --event session-start --native-id native-clr --source clear" ]]; then
  ok "hub SessionStart forwards its payload source"
else
  fail "hub SessionStart forwards its payload source ($(captured))"
fi
SOURCE_LEAKED=""
for case in 'SessionStart {"session_id":"native-bad","source":"Clear now"}' \
            'SessionStart {"session_id":"native-bad","source":["clear"]}' \
            'Stop {"session_id":"native-bad","source":"clear","stop_hook_active":false}'; do
  read -r NATIVE_NAME PAYLOAD <<<"$case"
  run_control "$NATIVE_NAME" "$PAYLOAD" ASHA_HUB_SESSION_ID="$HUB_ID" ASHA_HUB_GENERATION=2 >/dev/null
  [[ "$(captured)" != *--source* ]] || SOURCE_LEAKED="$SOURCE_LEAKED $NATIVE_NAME:$(captured)"
done
if [[ -z "$SOURCE_LEAKED" ]]; then
  ok "a malformed source, or a source on any other event, is never forwarded"
else
  fail "a malformed source, or a source on any other event, is never forwarded ($SOURCE_LEAKED)"
fi

BRIDGED=1
for pair in "UserPromptSubmit prompt-submitted" "PreToolUse tool-started" "PostToolUse tool-completed" \
            "PostToolUseFailure tool-completed" \
            "PermissionRequest permission-requested" "Stop turn-stopped" \
            "SessionEnd session-ended"; do
  read -r NATIVE_NAME SESSION_EVENT <<<"$pair"
  # A parsed object without a session id: Stop then carries no guard flag either.
  run_control "$NATIVE_NAME" '{}' ASHA_HUB_SESSION_ID="$HUB_ID" ASHA_HUB_GENERATION=1 >/dev/null
  [[ "$(captured)" == "control session event --event $SESSION_EVENT" ]] || BRIDGED=0
done
if [[ $BRIDGED -eq 1 ]]; then
  ok "every native hook name maps to its session event without a native id"
else
  fail "every native hook name maps to its session event without a native id ($(captured))"
fi

LARGE_TOOL="$(python3 - <<'PY'
import json
print(json.dumps(dict(tool_name='Bash', tool_use_id='final-42', tool_input=dict(command=
    'asha control session handoff --outcome no-durable-update --detail Reviewed --json'), tool_response='x' * 60000)))
PY
)"
# A failed tool (Claude PostToolUseFailure) ends its tool exactly like a success.
run_control PostToolUseFailure "$LARGE_TOOL" ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
FAILED_CAPTURE="$(captured)"
run_control PostToolUse "$LARGE_TOOL" ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
if [[ "$FAILED_CAPTURE" == "$(captured)" && "$(captured)" == "control session event --event tool-completed" ]]; then
  ok "a failed tool callback reports exactly like a successful one, with no tool metadata"
else
  fail "a failed tool callback reports exactly like a successful one ($FAILED_CAPTURE vs $(captured))"
fi
if [[ "$(raw_captured)" != *Reviewed* && "$(raw_captured)" != *handoff* ]]; then
  ok "large tool output forwards neither the command nor its output"
else
  fail "large tool output forwards neither the command nor its output ($(raw_captured))"
fi
BEFORE_S="$(date +%s)"
run_control UserPromptSubmit '{}' ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
STAMP="$(raw_captured | sed -nE 's/.* --emitted-at ([0-9]+)\.[0-9]+( .*)?$/\1/p')"
if [[ -n "$STAMP" && "$STAMP" -ge "$BEFORE_S" && "$STAMP" -le "$(date +%s)" ]]; then
  ok "every hub report forwards when its hook fired (--emitted-at, D2)"
else
  fail "every hub report forwards when its hook fired ($(raw_captured))"
fi

OUT="$(run_control Nonsense '' ASHA_HUB_SESSION_ID="$HUB_ID")"
if [[ "$OUT" == '{}' && ! -e "$CAPTURE" ]]; then
  ok "an unmapped hook name calls nothing and stays harmless"
else
  fail "an unmapped hook name calls nothing and stays harmless ($OUT)"
fi

# A hub session reports even with a stale managed-task marker, and the worker
# early exits in Asha's other hooks must not reach this bridge.
run_control Stop '{}' ASHA_HUB_SESSION_ID="$HUB_ID" ASHA_CONTROL_MANAGED=1 \
  ASHA_SESSION_PROFILE=worker >/dev/null
if [[ "$(captured)" == "control session event --event turn-stopped" ]]; then
  ok "a worker-profile hub session branches to the session CLI first"
else
  fail "a worker-profile hub session branches to the session CLI first ($(captured))"
fi

OUT="$(run_control Stop '' ASHA_HUB_SESSION_ID="$HUB_ID" \
  CONTROL_STUB_OUTPUT='{"decision":"block","reason":"stay"}')"
if [[ "$OUT" == '{}' ]]; then
  ok "hub bridge never forwards an arbitrary controller decision or instruction"
else
  fail "hub bridge never forwards an arbitrary controller decision or instruction ($OUT)"
fi

# The one named exception: a pending graceful close request rides back on Stop
# as the harness's own block decision, in exactly one strict shape.
CLOSE_DECISION='{"decision":"block","reason":"Asha Control close request 9d0a8b7c-6e5f-4a3b-8c2d-1e0f9a8b7c6d for session x (generation 1). Leave a handoff."}'
OUT="$(run_control Stop '{"session_id":"native-abc"}' ASHA_HUB_SESSION_ID="$HUB_ID" CONTROL_STUB_OUTPUT="$CLOSE_DECISION")"
if [[ "$OUT" == "$CLOSE_DECISION" ]]; then
  ok "a pending close request is returned on Stop as the harness's block decision"
else
  fail "a pending close request is returned on Stop as the harness's block decision ($OUT)"
fi

# #135: a controller killed at the bridge budget also answers '{}', so each
# entry also proves its call answered in time: the stub recorded the answer, and
# no detached loss record names it.
: > "$CAPTURE.lost"; : > "$CAPTURE.answered"
CONFINED=1
CONFINE_PAIRS=(PostToolUse SessionEnd UserPromptSubmit PermissionRequest)
for pair in "${CONFINE_PAIRS[@]}"; do
  OUT="$(run_control "$pair" "{\"session_id\":\"confine-$pair\"}" ASHA_HUB_SESSION_ID="$HUB_ID" CONTROL_STUB_OUTPUT="$CLOSE_DECISION")"
  [[ "$OUT" == '{}' ]] || { CONFINED=""; fail "close decision leaked through $pair ($OUT)"; }
  grep -q -- "--native-id confine-$pair\$" "$CAPTURE.answered" \
    || { CONFINED=""; fail "the $pair confinement entry's controller never answered"; }
done
sleep 0.5  # the loss record is written by a detached call after the hook returns
for pair in "${CONFINE_PAIRS[@]}"; do
  if LOST="$(grep -- "--native-id confine-$pair\$" "$CAPTURE.lost")"; then
    CONFINED=""; fail "the $pair confinement entry timed out instead of answering ($LOST)"
  fi
done
[[ -z "$CONFINED" ]] || ok "the close decision is confined to Stop"

for shape in '{"decision":"block","reason":"Asha Control close request","extra":1}' \
             '{"decision":"allow","reason":"Asha Control close request"}' \
             '{"decision":"block","reason":["Asha Control close request"]}' \
             $'{"decision":"block",\n"reason":"Asha Control close request"}' \
             'not json close request'; do
  OUT="$(run_control Stop '' ASHA_HUB_SESSION_ID="$HUB_ID" CONTROL_STUB_OUTPUT="$shape")"
  [[ "$OUT" == '{}' ]] || fail "malformed close decision leaked on Stop ($shape -> $OUT)"
done
if [[ "$OUT" == '{}' ]]; then
  ok "only the exact single-line block shape naming a close request passes"
fi

START_NS=$(date +%s%N)
OUT="$(run_control PostToolUse '{"session_id":"slow"}' ASHA_HUB_SESSION_ID="$HUB_ID" \
  CONTROL_STUB_SLEEP=10)"
ELAPSED_MS=$(( ($(date +%s%N) - START_NS) / 1000000 ))
if [[ "$OUT" == '{}' && $ELAPSED_MS -le 1000 ]]; then
  ok "a wedged controller cannot hold the hub bridge past one second (${ELAPSED_MS}ms)"
else
  fail "a wedged controller cannot hold the hub bridge past one second (${ELAPSED_MS}ms, out=$OUT)"
fi

# PermissionRequest carries a clipped, single-line request summary so Control
# shows what is being asked (answering it stays in the terminal, #100/#101).
run_control PermissionRequest '{"session_id":"native-perm","tool_name":"Bash","tool_input":{"command":"make clean\nmake all","description":"Rebuild"}}' \
  ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
if [[ "$(captured)" == "control session event --event permission-requested --native-id native-perm --text Permission requested: Bash: make clean make all" ]]; then
  ok "PermissionRequest forwards its tool and command as one clipped line"
else
  fail "PermissionRequest forwards its tool and command as one clipped line ($(captured))"
fi
LONG_COMMAND="$(printf 'x%.0s' {1..2000})"
run_control PermissionRequest '{"session_id":"native-perm","tool_name":"Write","tool_input":{"file_path":"/p/'"$LONG_COMMAND"'"}}' \
  ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
PERM_TEXT="$(captured)"; PERM_TEXT="${PERM_TEXT#*--text }"
if [[ ${#PERM_TEXT} -le 300 && "$PERM_TEXT" == "Permission requested: Write: /p/x"* ]]; then
  ok "a long request summary is clipped to 300 characters"
else
  fail "a long request summary is clipped (${#PERM_TEXT} chars)"
fi
run_control PostToolUse '{"session_id":"native-perm","tool_name":"Bash","tool_input":{"command":"ls"}}' ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
[[ "$(captured)" != *--text* ]] && ok "only PermissionRequest forwards request text" \
  || fail "only PermissionRequest forwards request text ($(captured))"

run_control UserPromptSubmit '{"session_id":"native-cwd","cwd":"/work/project dir"}' ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
if [[ "$(captured)" == "control session event --event prompt-submitted --native-id native-cwd --cwd /work/project dir" ]]; then
  ok "the native payload cwd is forwarded so the hub can refuse another project's thread (#100)"
else
  fail "the native payload cwd is forwarded ($(captured))"
fi
for payload in '{"session_id":"native-cwd","cwd":"relative/dir"}' '{"session_id":"native-cwd","cwd":7}' \
    '{"session_id":"native-cwd","cwd":"/a\nb"}'; do
  run_control UserPromptSubmit "$payload" ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
  [[ "$(captured)" == "control session event --event prompt-submitted --native-id native-cwd" ]] \
    || fail "an unusable cwd is not forwarded ($payload -> $(captured))"
done
ok "a relative, non-string or multi-line cwd is not forwarded"

OUT="$(run_control Stop '{"session_id":"native-abc","stop_hook_active":true}' ASHA_HUB_SESSION_ID="$HUB_ID")"
if [[ "$(captured)" == "control session event --event turn-stopped --native-id native-abc --stop-hook-active" && "$OUT" == '{}' ]]; then
  ok "stop_hook_active is forwarded so the hub never chains a second block"
else
  fail "stop_hook_active is forwarded so the hub never chains a second block ($(captured))"
fi
# Entries as Claude sends them: `type` is a friendly label (shell, subagent,
# workflow, monitor, MCP task, ...), falling back to the raw discriminant.
run_control Stop '{"session_id":"native-bg","stop_hook_active":false,"background_tasks":[{"id":"b1","type":"shell","status":"running","description":"suite"},{"id":"a1","type":"subagent","status":"running","description":"review"},{"id":"f1","type":"workflow","status":"running","description":"sweep"},{"id":"t1","type":"MCP task","status":"pending","description":"export"},{"id":"r1","type":"local_bash","status":"running","description":"raw"},{"id":"u1","status":"running"},"odd"]}' \
  ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
if [[ "$(captured)" == "control session event --event turn-stopped --native-id native-bg --background-tasks 7 --subagents a1" ]]; then
  ok "Stop forwards the count of outstanding background tasks (#99)"
else
  fail "Stop forwards the count of outstanding background tasks ($(captured))"
fi
# #151: a WebSocket monitor (an Artifact live watch among them) is a standing
# subscription that never ends on its own, not work a close waits on. An MCP
# monitor carries server and tool and still counts.
run_control Stop '{"session_id":"native-bg","stop_hook_active":false,"background_tasks":[{"id":"w1","type":"monitor","status":"running","description":"Live updates"}]}' \
  ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
if [[ "$(captured)" == "control session event --event turn-stopped --native-id native-bg --subagents none" ]]; then
  ok "a Stop whose only background work is a standing watch forwards no count (#151)"
else
  fail "a Stop whose only background work is a standing watch forwards no count ($(captured))"
fi
run_control Stop '{"session_id":"native-bg","stop_hook_active":false,"background_tasks":[{"id":"w1","type":"monitor","status":"running","description":"Live updates"},{"id":"b1","type":"shell","status":"running","description":"suite"},{"id":"w2","type":"monitor_ws","status":"running","description":"raw"},{"id":"m1","type":"monitor","status":"running","description":"mcp","server":"s","tool":"t"},{"id":"m2","type":"monitor_mcp","status":"running","description":"raw"}]}' \
  ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
if [[ "$(captured)" == "control session event --event turn-stopped --native-id native-bg --background-tasks 3 --subagents none" ]]; then
  ok "WebSocket monitors, by label or raw type, are left out; MCP monitors count (#151)"
else
  fail "WebSocket monitors, by label or raw type, are left out; MCP monitors count ($(captured))"
fi
NO_COUNT_OK=1
for payload in '{"session_id":"native-bg","stop_hook_active":false,"background_tasks":[]}' \
    '{"session_id":"native-bg","stop_hook_active":false,"background_tasks":"many"}' \
    '{"session_id":"native-bg","stop_hook_active":false}'; do
  run_control Stop "$payload" ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
  # An empty list still proves no subagent runs (#3); a malformed or absent one proves nothing.
  expected="control session event --event turn-stopped --native-id native-bg"
  [[ "$payload" != *'"background_tasks":[]'* ]] || expected+=" --subagents none"
  [[ "$(captured)" == "$expected" ]] \
    || { NO_COUNT_OK=0; fail "no background evidence forwards no count (${payload:50:40} -> $(captured))"; }
done
[[ $NO_COUNT_OK -eq 0 ]] || ok "an empty, malformed or absent background_tasks forwards no count"
run_control PostToolUse '{"session_id":"native-bg","background_tasks":[{"id":"b1"}]}' ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
[[ "$(captured)" != *--background-tasks* ]] && ok "background_tasks is read only at the Stop boundary" \
  || fail "background_tasks is read only at the Stop boundary ($(captured))"
run_control Stop '{"session_id":"native-abc","stop_hook_active":false}' ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
if [[ "$(captured)" == "control session event --event turn-stopped --native-id native-abc" ]]; then
  ok "a whole, parsed Stop payload with the guard off is forwarded without the flag"
else
  fail "a whole, parsed Stop payload with the guard off is forwarded without the flag ($(captured))"
fi

# FX3: the whole Stop string travels raw on stdin, never in argv.
for SAID_MESSAGE in 'The scanner test passes now.' '--json keep this literal' '-x' '"quotes" \slashes\ $(touch NEVER_RUN) 😀' $'One\nTwo\tThree\rFour\177Six\n\n'; do
  SAID_PAYLOAD="$(printf '%s' "$SAID_MESSAGE" | python3 -c 'import json,sys; print(json.dumps(dict(session_id="native-said", last_assistant_message=sys.stdin.read())))')"
  run_control Stop "$SAID_PAYLOAD" ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
  printf '%s' "$SAID_MESSAGE" > "$WORK/expected-stdin"
  if cmp -s "$CAPTURE.stdin" "$WORK/expected-stdin" && [[ "$(cat "$CAPTURE.flag")" == 'set:1' ]]; then
    ok 'FX3 exact raw Stop bytes and flag'
  else fail 'FX3 exact raw Stop bytes and flag'; fi
  assert_frozen_argv 'control session event --event turn-stopped --native-id native-said'
done
SAID_PAYLOAD='{"session_id":"native-said","stop_hook_active":false,"background_tasks":[{"type":"shell"}],"last_assistant_message":"Whole message"}'
run_control Stop "$SAID_PAYLOAD" ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
assert_frozen_argv 'control session event --event turn-stopped --native-id native-said --background-tasks 1 --subagents none'
for SAID_VALUE in null 123 '[]' '""' '"   "' '"\n\t "'; do
  run_control Stop "{\"session_id\":\"native-said\",\"last_assistant_message\":$SAID_VALUE}" ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
  said_empty && ok "FX3 unusable message has empty stdin and flag ($SAID_VALUE)" || fail "FX3 unusable message ($SAID_VALUE)"
  assert_frozen_argv 'control session event --event turn-stopped --native-id native-said'
done
for SAID_SUFFIX in ' trailing garbage' ' {}'; do
  SAID_PAYLOAD='{"session_id":"native-said","cwd":"/invented","last_assistant_message":"Not one valid object"}'"$SAID_SUFFIX"
  run_control Stop "$SAID_PAYLOAD" ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
  said_empty && ok 'FX3 invalid whole payload forwards no message' || fail 'FX3 invalid whole payload forwards no message'
  if [[ "$SAID_SUFFIX" == ' {}' ]]; then
    assert_frozen_argv 'control session event --event turn-stopped --native-id native-said --cwd /invented'
  else
  assert_frozen_argv 'control session event --event turn-stopped --native-id native-said --cwd /invented --stop-hook-active'
  fi
done
for NATIVE_NAME in SessionStart UserPromptSubmit PreToolUse PostToolUse PostToolUseFailure PermissionRequest SessionEnd; do
  run_control "$NATIVE_NAME" '{"session_id":"native-said","source":"clear","cwd":"/invented","last_assistant_message":"Not a Stop"}' ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
  said_empty && ok "FX3 $NATIVE_NAME clears inherited stdin flag" || fail "FX3 $NATIVE_NAME clears inherited stdin flag"
  case "$NATIVE_NAME" in
    SessionStart) assert_frozen_argv 'control session event --event session-start --native-id native-said --cwd /invented --source clear' ;;
    UserPromptSubmit) assert_frozen_argv 'control session event --event prompt-submitted --native-id native-said --cwd /invented' ;;
    PreToolUse) assert_frozen_argv 'control session event --event tool-started --native-id native-said --cwd /invented' ;;
    PostToolUse|PostToolUseFailure) assert_frozen_argv 'control session event --event tool-completed --native-id native-said --cwd /invented' ;;
    PermissionRequest) assert_frozen_argv 'control session event --event permission-requested --native-id native-said --cwd /invented' ;;
    SessionEnd) assert_frozen_argv 'control session event --event session-ended --native-id native-said --cwd /invented' ;;
  esac
done
# Extra bytes beyond the read cap must not become a controller's stdin.
printf -v EXTRA_INPUT '%300000s' ''
run_control SessionStart '{"session_id":"native-extra"}'"$EXTRA_INPUT" ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
said_empty && ok 'FX3 unread bridge stdin is not inherited' || fail 'FX3 unread bridge stdin is not inherited'
assert_frozen_argv 'control session event --event session-start --native-id native-extra'
run_control Stop '{"last_assistant_message":"Reply without identity"}' ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
[[ "$(cat "$CAPTURE.stdin")" == 'Reply without identity' && "$(cat "$CAPTURE.flag")" == 'set:1' ]] \
  && ok 'FX3 Stop without identity keeps message' || fail 'FX3 Stop without identity keeps message'
assert_frozen_argv 'control session event --event turn-stopped'
# Large messages also work with an older controller that never reads stdin.
LARGE_RAW="$(head -c 200000 /dev/zero | tr '\0' 'q')"
printf '%s' "$LARGE_RAW" > "$WORK/expected-stdin"
for NO_READ in '' 1; do
  START_NS=$(date +%s%N)
  OUT="$(run_control Stop '{"session_id":"native-raw","last_assistant_message":"'"$LARGE_RAW"'"}' \
    ASHA_HUB_SESSION_ID="$HUB_ID" CONTROL_STUB_NO_READ="$NO_READ" CONTROL_STUB_OUTPUT="$CLOSE_DECISION")"
  BRIDGE_RC=$?
  ELAPSED_MS=$(( ($(date +%s%N) - START_NS) / 1000000 ))
  if [[ $BRIDGE_RC -eq 0 && "$OUT" == "$CLOSE_DECISION" && $ELAPSED_MS -lt 2000 && "$(cat "$CAPTURE.flag")" == 'set:1' ]] \
      && { [[ -n "$NO_READ" ]] || cmp -s "$CAPTURE.stdin" "$WORK/expected-stdin"; }; then
    ok "FX3 200000-byte Stop with no-read=$NO_READ (${ELAPSED_MS}ms)"
  else fail "FX3 200000-byte Stop with no-read=$NO_READ (${ELAPSED_MS}ms, rc=$BRIDGE_RC)"; fi
  assert_frozen_argv 'control session event --event turn-stopped --native-id native-raw'
done
# Stop is 200 KB after escaping; the 200 KB command is 240 KB after escaping.
# Both must parse whole to exercise the regex inside the 256 KiB read bound.
for NATIVE_NAME in Stop PermissionRequest; do
  SAID_PAYLOAD="$(python3 - "$NATIVE_NAME" <<'PAYLOAD'
import json, sys
payload = dict(session_id='native-speed')
if sys.argv[1] == 'Stop':
    payload['last_assistant_message'] = '\n' * 100000
else:
    payload.update(tool_name='Bash', tool_input=dict(command='line\n' * 40000))
print(json.dumps(payload))
PAYLOAD
)"
  START_NS=$(date +%s%N)
  run_control "$NATIVE_NAME" "$SAID_PAYLOAD" ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
  ELAPSED_MS=$(( ($(date +%s%N) - START_NS) / 1000000 ))
  SPEED_CAPTURE="$(captured)"
  if [[ "$NATIVE_NAME" == Stop ]]; then
    SPEED_VALID=""; [[ "$SPEED_CAPTURE" == 'control session event --event turn-stopped --native-id native-speed' ]] && SPEED_VALID=1
  else
    PERM_TEXT="${SPEED_CAPTURE#*--text }"
    SPEED_VALID=""; [[ "$SPEED_CAPTURE" == *'--native-id native-speed --text Permission requested: Bash: line '* \
      && ${#PERM_TEXT} -le 300 ]] && SPEED_VALID=1
  fi
  if [[ -n "$SPEED_VALID" && $ELAPSED_MS -lt 2000 ]]; then
    ok "F2.8 $NATIVE_NAME handles newline-heavy text within two seconds (${ELAPSED_MS}ms)"
  else
    fail "F2.8 $NATIVE_NAME handles newline-heavy text within two seconds (${ELAPSED_MS}ms)"
  fi
done

# The exact limit counts characters, including four-byte Unicode characters.
for SAID_LENGTH in 400 401; do
  SAID_PAYLOAD="$(python3 - "$SAID_LENGTH" <<'PAYLOAD'
import json, sys
print(json.dumps(dict(session_id='native-unicode', last_assistant_message='😀' * int(sys.argv[1]))))
PAYLOAD
)"
  run_control Stop "$SAID_PAYLOAD" ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
  if python3 - "$CAPTURE" "$SAID_LENGTH" <<'CHECK'
from pathlib import Path
import sys
message = '😀' * int(sys.argv[2])
assert Path(sys.argv[1] + '.stdin').read_bytes() == message.encode()
assert Path(sys.argv[1] + '.flag').read_text() == 'set:1'
CHECK
  then
    ok "F2.2 Unicode raw transport at $SAID_LENGTH characters"
  else
    fail "F2.2 Unicode raw transport at $SAID_LENGTH characters"
  fi
done
SAID_PAYLOAD="$(python3 - <<'PAYLOAD'
import json
print(json.dumps(dict(session_id='native-speed', last_assistant_message='Head' + '\n' * 100000 + 'Tail')))
PAYLOAD
)"
START_NS=$(date +%s%N)
run_control Stop "$SAID_PAYLOAD" ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
ELAPSED_MS=$(( ($(date +%s%N) - START_NS) / 1000000 ))
if [[ $ELAPSED_MS -lt 2000 && "$(captured)" == *'--native-id native-speed' && "$(cat "$CAPTURE.flag")" == set:1 && "$(cat "$CAPTURE.stdin")" == Head*Tail ]]; then
  ok "F2.8 nonblank Stop with 200 KB of escaped newlines stays bounded (${ELAPSED_MS}ms)"
else
  fail "F2.8 nonblank Stop with 200 KB of escaped newlines stays bounded (${ELAPSED_MS}ms)"
fi

SAID_PAYLOAD="$(python3 - <<'PAYLOAD'
import json
print(json.dumps(dict(session_id='native-nul', last_assistant_message='ab\0' * 30000)))
PAYLOAD
)"
START_NS=$(date +%s%N)
run_control Stop "$SAID_PAYLOAD" ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
BRIDGE_RC=$?
ELAPSED_MS=$(( ($(date +%s%N) - START_NS) / 1000000 ))
if [[ $BRIDGE_RC -eq 0 && $ELAPSED_MS -lt 2000 && "$(captured)" == *'--native-id native-nul' \
      && "$(cat "$CAPTURE.flag")" == set:1 ]] && python3 - "$CAPTURE.stdin" <<'CHECK'
from pathlib import Path
import sys
assert Path(sys.argv[1]).read_bytes() == b'ab' * 30000
CHECK
then
  ok "FX4 T6 Stop removes 30000 NULs and delivers exact text under 2 seconds (${ELAPSED_MS}ms)"
else
  fail "FX4 T6 Stop removes 30000 NULs and delivers exact text under 2 seconds (${ELAPSED_MS}ms, rc=$BRIDGE_RC)"
fi

# Verifier defect 2: a Stop payload carries the last assistant message and can
# exceed the old 4 KiB read. Truncation must never drop the guard, and an
# absent, malformed or truncated payload is never authority for another block.
BIG_MESSAGE="$(head -c 300000 /dev/zero | tr '\0' 'x')"
OUT="$(run_control Stop '{"session_id":"native-big","stop_hook_active":true,"last_assistant_message":"'"$BIG_MESSAGE"'"}' \
  ASHA_HUB_SESSION_ID="$HUB_ID" CONTROL_STUB_OUTPUT="$CLOSE_DECISION")"
if [[ "$(captured)" == *"--stop-hook-active" && "$OUT" == '{}' ]]; then
  ok "an oversized Stop payload keeps the recursion guard and emits no block"
else
  fail "an oversized Stop payload keeps the recursion guard and emits no block ($(captured) -> $OUT)"
fi
[[ "$(captured)" == *--stop-hook-active && "$(raw_captured)" != *--said* ]] && said_empty \
  && ok "F2.6 truncated Stop keeps its guard and forwards no excerpt" \
  || fail "F2.6 truncated Stop keeps its guard and forwards no excerpt ($(captured))"
# Truncation can leave valid JSON when only trailing whitespace was cut off.
PADDED_STOP='{"session_id":"native-padded","stop_hook_active":false,"last_assistant_message":"Must be dropped"}'
printf -v STOP_PADDING '%300000s' ''
run_control Stop "$PADDED_STOP$STOP_PADDING" ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
[[ "$(captured)" == 'control session event --event turn-stopped --native-id native-padded --stop-hook-active' ]] && said_empty \
  && ok "F2.6 parseable but truncated Stop still forwards no excerpt" \
  || fail "F2.6 parseable but truncated Stop still forwards no excerpt ($(captured))"
# The bound is enforced by size, not by the read's time budget: a 200 KiB
# payload with the guard off still delivers.
LARGE_MESSAGE="$(head -c 200000 /dev/zero | tr '\0' 'z')"
OUT="$(run_control Stop '{"session_id":"native-large","stop_hook_active":false,"last_assistant_message":"'"$LARGE_MESSAGE"'"}' \
  ASHA_HUB_SESSION_ID="$HUB_ID" CONTROL_STUB_OUTPUT="$CLOSE_DECISION")"
if [[ "$(captured)" == "control session event --event turn-stopped --native-id native-large" && "$OUT" == "$CLOSE_DECISION" ]]; then
  ok "a 200 KiB Stop payload inside the size bound is read whole and delivers"
else
  fail "a 200 KiB Stop payload inside the size bound is read whole and delivers ($(captured) -> ${OUT:0:40})"
fi
MID_MESSAGE="$(head -c 20000 /dev/zero | tr '\0' 'y')"
run_control Stop '{"session_id":"native-mid","stop_hook_active":true,"last_assistant_message":"'"$MID_MESSAGE"'"}' \
  ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
if [[ "$(captured)" == "control session event --event turn-stopped --native-id native-mid --stop-hook-active" ]]; then
  ok "a Stop payload above 4 KiB but inside the Stop read bound is parsed whole"
else
  fail "a Stop payload above 4 KiB but inside the Stop read bound is parsed whole ($(captured))"
fi
for payload in '' 'not json at all' '{"session_id":"cut","stop_hook_active":tr'; do
  OUT="$(run_control Stop "$payload" ASHA_HUB_SESSION_ID="$HUB_ID" CONTROL_STUB_OUTPUT="$CLOSE_DECISION")"
  [[ "$(captured)" == *"--stop-hook-active" && "$OUT" == '{}' ]] || fail "unparsed Stop payload allowed a block (${payload:0:20} -> $(captured) -> $OUT)"
done
if [[ "$OUT" == '{}' ]]; then
  ok "an absent or malformed Stop payload is treated as the guard being set"
fi
run_control PostToolUse '{"session_id":"native-abc","stop_hook_active":true}' ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
if [[ "$(captured)" == "control session event --event tool-completed --native-id native-abc" ]]; then
  ok "stop_hook_active is read only at the Stop boundary"
else
  fail "stop_hook_active is read only at the Stop boundary ($(captured))"
fi

# Stop is a turn boundary and answers the close request, so it gets a larger
# budget; it is still bounded and still fails open.
START_NS=$(date +%s%N)
OUT="$(run_control Stop '{"session_id":"slow"}' ASHA_HUB_SESSION_ID="$HUB_ID" CONTROL_STUB_SLEEP=10)"
ELAPSED_MS=$(( ($(date +%s%N) - START_NS) / 1000000 ))
if [[ "$OUT" == '{}' && $ELAPSED_MS -ge 2500 && $ELAPSED_MS -le 4000 ]]; then
  ok "a wedged controller on Stop is bounded by the larger turn-boundary budget (${ELAPSED_MS}ms)"
else
  fail "a wedged controller on Stop is bounded by the larger turn-boundary budget (${ELAPSED_MS}ms, out=$OUT)"
fi

# A bridge timeout is a lost report: the hook records it through a detached,
# bounded call (cheap loss metric), and still returns within its own budget.
LOST_CAPTURE="$CAPTURE.lost"
: > "$LOST_CAPTURE"
START_NS=$(date +%s%N)
OUT="$(run_control PostToolUse '{"session_id":"slow-tool"}' ASHA_HUB_SESSION_ID="$HUB_ID" CONTROL_STUB_SLEEP=5)"
ELAPSED_MS=$(( ($(date +%s%N) - START_NS) / 1000000 ))
# Records from earlier timed-out tests may still be landing: match by native id.
for _ in $(seq 1 40); do grep -q -- '--native-id slow-tool$' "$LOST_CAPTURE" && break; sleep 0.1; done
LOST="$(grep -- '--native-id slow-tool$' "$LOST_CAPTURE" | sed -E 's/ --emitted-at [0-9]+\.[0-9]+//')"
if [[ "$(cat "$CAPTURE.lost.flag")" == 'set:' && -f "$CAPTURE.lost.stdin" && ! -s "$CAPTURE.lost.stdin" ]]; then
  ok "FX1 loss controller call explicitly clears stdin and flag"
else
  fail "FX1 loss controller call explicitly clears stdin and flag"
fi
if [[ "$OUT" == '{}' && $ELAPSED_MS -le 1500 \
   && "$LOST" == "control session event-lost --event tool-completed --reason bridge-timeout --budget 0.6 --native-id slow-tool" ]] \
   && grep -Eq -- '--emitted-at [0-9]+\.[0-9]+ --native-id slow-tool$' "$LOST_CAPTURE"; then
  ok "a timed-out bridge call is recorded as lost without extending the hook (${ELAPSED_MS}ms)"
else
  fail "a timed-out bridge call is recorded as lost without extending the hook (${ELAPSED_MS}ms, out=$OUT, lost=$LOST)"
fi
# #110: SessionStart and SessionEnd are lifecycle boundaries, not keystrokes.
# They share Stop's budget, so a call slower than the keystroke budget lands.
for lifecycle in SessionStart SessionEnd; do
  : > "$LOST_CAPTURE"
  START_NS=$(date +%s%N)
  OUT="$(run_control "$lifecycle" '{"session_id":"slow-life"}' ASHA_HUB_SESSION_ID="$HUB_ID" CONTROL_STUB_SLEEP=1.2)"
  ELAPSED_MS=$(( ($(date +%s%N) - START_NS) / 1000000 ))
  sleep 0.3
  if [[ "$OUT" == '{}' && $ELAPSED_MS -ge 1100 && $ELAPSED_MS -le 2500 ]] && ! grep -q -- 'slow-life' "$LOST_CAPTURE"; then
    ok "a slow $lifecycle report lands within the lifecycle budget (${ELAPSED_MS}ms)"
  else
    fail "a slow $lifecycle report lands within the lifecycle budget (${ELAPSED_MS}ms, lost=$(cat "$LOST_CAPTURE"))"
  fi
done

: > "$LOST_CAPTURE"
run_control PostToolUse '{"session_id":"fast-tool"}' ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
sleep 0.3
if ! grep -q -- 'fast-tool' "$LOST_CAPTURE"; then
  ok "a bridge call that answers in time records no loss"
else
  fail "a bridge call that answers in time records no loss ($(cat "$LOST_CAPTURE"))"
fi

# Worst case: a harness that never closes the payload pipe and a controller
# that never returns. Both budgets are spent and the bound still has to hold.
# The writer runs through a FIFO rather than a pipeline, so the measurement is
# the handler's own runtime and not how long the harness happens to live.
FIFO="$WORK/held-payload.pipe"
rm -f "$FIFO"
mkfifo "$FIFO"
{ printf '%s' '{"session_id":"held"}'; sleep 10; } >"$FIFO" &
WRITER_PID=$!
START_NS=$(date +%s%N)
OUT="$(env -u CLAUDE_CODE_SESSION_ID -u ASHA_SESSION_ID -u TMUX_PANE \
      ASHA_ROOT="$FAKE_ROOT" CONTROL_CAPTURE="$CAPTURE" ASHA_HARNESS=claude \
      ASHA_HUB_SESSION_ID="$HUB_ID" CONTROL_STUB_SLEEP=10 \
      "$CONTROL_HANDLER" PostToolUse <"$FIFO" 2>/dev/null)"
ELAPSED_MS=$(( ($(date +%s%N) - START_NS) / 1000000 ))
kill "$WRITER_PID" 2>/dev/null || true
wait "$WRITER_PID" 2>/dev/null || true
if [[ "$OUT" == '{}' && $ELAPSED_MS -le 1000 && "$(captured)" == *"--native-id held"* ]]; then
  ok "an open payload pipe plus a wedged controller stay inside the bound and keep the payload (${ELAPSED_MS}ms)"
else
  fail "an open payload pipe plus a wedged controller stay inside the bound and keep the payload (${ELAPSED_MS}ms, out=$OUT, $(captured))"
fi

# The same held-open pipe at the Stop boundary: the guard must be read from
# the payload that was written, not assumed because the writer never closed.
FIFO_STOP="$WORK/held-stop.pipe"
mkfifo "$FIFO_STOP"
{ printf '%s' '{"session_id":"held-stop","stop_hook_active":false}'; sleep 10; } >"$FIFO_STOP" &
WRITER_PID=$!
OUT="$(env -u CLAUDE_CODE_SESSION_ID -u ASHA_SESSION_ID -u TMUX_PANE \
      ASHA_ROOT="$FAKE_ROOT" CONTROL_CAPTURE="$CAPTURE" ASHA_HARNESS=claude \
      ASHA_HUB_SESSION_ID="$HUB_ID" CONTROL_STUB_OUTPUT="$CLOSE_DECISION" \
      "$CONTROL_HANDLER" Stop <"$FIFO_STOP" 2>/dev/null)"
kill "$WRITER_PID" 2>/dev/null || true
wait "$WRITER_PID" 2>/dev/null || true
if [[ "$(captured)" == "control session event --event turn-stopped --native-id held-stop" && "$OUT" == "$CLOSE_DECISION" ]]; then
  ok "a Stop payload on a held-open pipe is read whole and the guard is taken from it"
else
  fail "a Stop payload on a held-open pipe is read whole and the guard is taken from it ($(captured) -> ${OUT:0:40})"
fi

# Without stdbuf the bridge falls back to bash's own bounded read; that branch
# must not lose a held-open payload either.
THIN_PATH="$WORK/thin-path"
mkdir -p "$THIN_PATH"
for tool in bash env sleep timeout head jq wc date cat mkfifo printf; do
  real="$(command -v "$tool" 2>/dev/null || true)"
  [[ -z "$real" ]] || ln -s "$real" "$THIN_PATH/$tool"
done
FIFO_FALLBACK="$WORK/held-fallback.pipe"
mkfifo "$FIFO_FALLBACK"
{ printf '%s' '{"session_id":"held-fallback","stop_hook_active":false}'; sleep 10; } >"$FIFO_FALLBACK" &
WRITER_PID=$!
OUT="$(env -u CLAUDE_CODE_SESSION_ID -u ASHA_SESSION_ID -u TMUX_PANE PATH="$THIN_PATH" \
      ASHA_ROOT="$FAKE_ROOT" CONTROL_CAPTURE="$CAPTURE" ASHA_HARNESS=claude \
      ASHA_HUB_SESSION_ID="$HUB_ID" CONTROL_STUB_OUTPUT="$CLOSE_DECISION" \
      "$CONTROL_HANDLER" Stop <"$FIFO_FALLBACK" 2>/dev/null)"
kill "$WRITER_PID" 2>/dev/null || true
wait "$WRITER_PID" 2>/dev/null || true
if [[ "$(captured)" == "control session event --event turn-stopped --native-id held-fallback" && "$OUT" == "$CLOSE_DECISION" ]]; then
  ok "without stdbuf the fallback read still keeps a held-open Stop payload"
else
  fail "without stdbuf the fallback read still keeps a held-open Stop payload ($(captured) -> ${OUT:0:40})"
fi

echo "--- StopFailure: a turn ended by an API error (Stage F1) ---"
# Claude 2.1.333 fires StopFailure, not Stop, when an API error ends a turn
# (0p, 2026-12-01). Its typed error is forwarded; its message rides standard input.
FAIL_PAYLOAD='{"session_id":"native-fail","hook_event_name":"StopFailure","error":"rate_limit","last_assistant_message":"You have hit your limit, resets 3pm"}'
OUT="$(run_control StopFailure "$FAIL_PAYLOAD" ASHA_HUB_SESSION_ID="$HUB_ID" ASHA_HUB_GENERATION=1 \
  CONTROL_STUB_OUTPUT='{"decision":"block","reason":"close request: save Memory"}')"
if [[ "$(captured)" == "control session event --event turn-failed --native-id native-fail --error rate_limit" ]]; then
  ok "StopFailure reaches Control as turn-failed with its typed error"
else
  fail "StopFailure reaches Control as turn-failed with its typed error ($(captured))"
fi
assert_frozen_argv 'control session event --event turn-failed --native-id native-fail --error rate_limit'
if [[ "$(cat "$CAPTURE.flag")" == 'set:1' && "$(cat "$CAPTURE.stdin")" == 'You have hit your limit, resets 3pm' ]]; then
  ok "StopFailure carries the last message on standard input, never argv"
else
  fail "StopFailure carries the last message on standard input, never argv ($(cat "$CAPTURE.flag"))"
fi
if [[ "$OUT" == '{}' ]]; then
  ok "StopFailure never relays a block decision"
else
  fail "StopFailure never relays a block decision ($OUT)"
fi
BAD_ERRORS=""
for payload in '{"session_id":"native-fail","error":"Rate Limit"}' '{"session_id":"native-fail","error":["rate_limit"]}' \
               '{"session_id":"native-fail","error":"rate_limit\nx"}' '{"session_id":"native-fail"}' 'not json'; do
  run_control StopFailure "$payload" ASHA_HUB_SESSION_ID="$HUB_ID" ASHA_HUB_GENERATION=1 >/dev/null
  [[ "$(captured)" == "control session event --event turn-failed"* && "$(captured)" != *--error* ]] \
    || BAD_ERRORS="$BAD_ERRORS [$payload -> $(captured)]"
done
if [[ -z "$BAD_ERRORS" ]]; then
  ok "a missing or malformed StopFailure error is not forwarded, and the turn still ends failed"
else
  fail "a missing or malformed StopFailure error is not forwarded, and the turn still ends failed ($BAD_ERRORS)"
fi
run_control StopFailure '{"session_id":"native-fail","error":"rate_limit_v2"}' ASHA_HUB_SESSION_ID="$HUB_ID" ASHA_HUB_GENERATION=1 >/dev/null
if [[ "$(captured)" == "control session event --event turn-failed --native-id native-fail --error rate_limit_v2" ]]; then
  ok "a StopFailure error token may carry digits"
else
  fail "a StopFailure error token may carry digits ($(captured))"
fi
run_control Stop '{"session_id":"native-x","error":"rate_limit","stop_hook_active":false}' \
  ASHA_HUB_SESSION_ID="$HUB_ID" ASHA_HUB_GENERATION=1 >/dev/null
if [[ "$(captured)" != *--error* ]]; then
  ok "only StopFailure forwards an error"
else
  fail "only StopFailure forwards an error ($(captured))"
fi

echo "--- the retired managed-task consumer reaches nothing ---"

# `asha control event` left with the task substrate (L-b): a managed-task
# environment without a hub session is answered locally and calls nothing.
OUT="$(run_control PermissionRequest '{"session_id":"permission-live-gate"}' \
  ASHA_CONTROL_MANAGED=1 ASHA_HARNESS=codex TMUX_PANE=%42)"
if [[ "$OUT" == '{}' && ! -e "$CAPTURE" ]]; then
  ok "a managed task without a hub session calls no controller"
else
  fail "a managed task without a hub session calls no controller ($OUT, $(captured))"
fi

BLOCK='{"decision":"block","reason":"Control wake test"}'
OUT="$(run_control Stop '' ASHA_CONTROL_MANAGED=1 CONTROL_STUB_OUTPUT="$BLOCK")"
if [[ "$OUT" == '{}' && ! -e "$CAPTURE" ]]; then
  ok "a managed task without a hub session never relays a block decision"
else
  fail "a managed task without a hub session never relays a block decision ($OUT)"
fi

OUT="$(run_control Stop '' ASHA_SESSION_PROFILE=worker)"
if [[ "$OUT" == '{}' && ! -e "$CAPTURE" ]]; then
  ok "an unmanaged session calls no controller at all"
else
  fail "an unmanaged session calls no controller at all ($OUT)"
fi

echo "--- operational layer budget: one truncation for every harness ---"

# 15-byte head then 2-byte characters: a raw byte cut at 4000 splits one.
{ printf 'OPERATION_HEAD:'; printf 'é%.0s' $(seq 1 3000); printf 'OPERATION_TAIL_SENTINEL\n'; } \
  > "$HOME_DIR/.asha/operation.md"
rm -rf "$PROJECT/Work/session-state"
OVER="$(run_hook operational-context.sh "$START_PAYLOAD")"
if [[ "$OVER" == *OPERATION_HEAD:* && "$OVER" != *OPERATION_TAIL_SENTINEL* \
   && "$OVER" == *"[Truncated: operation.md"* ]]; then
  ok "SessionStart truncates an over-budget operation.md with a notice"
else
  fail "SessionStart truncates an over-budget operation.md with a notice"
fi
if printf '%s' "$OVER" | iconv -f UTF-8 -t UTF-8 >/dev/null 2>&1; then
  ok "SessionStart truncation never splits a UTF-8 character"
else
  fail "SessionStart truncation never splits a UTF-8 character"
fi
MERGED="$WORK/operational.md"
env -u ASHA_HOME HOME="$HOME_DIR" bash "$REPO_ROOT/identity/operational-merge.sh" "$MERGED" >/dev/null 2>&1
HOOK_BODY="$(printf '%s' "$OVER" | sed -n '/^OPERATION_HEAD:/,/^\[Truncated: operation.md/p')"
MERGE_BODY="$(sed -n '/^OPERATION_HEAD:/,/^\[Truncated: operation.md/p' "$MERGED" 2>/dev/null)"
if [[ -n "$HOOK_BODY" && "$HOOK_BODY" == "$MERGE_BODY" ]]; then
  ok "Claude and file-based harnesses receive identical operational text"
else
  fail "Claude and file-based harnesses receive identical operational text"
fi
printf 'operation-v2-sentinel\n' > "$HOME_DIR/.asha/operation.md"

echo "--- the helpers a session starts reach Control (#3) ---"

# A subagent's start and end carry its id and type, never its prompt or reply.
run_control SubagentStart '{"session_id":"native-h","agent_id":"a1c74365a621c9ed5","agent_type":"general-purpose","hook_event_name":"SubagentStart"}' \
  ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
assert_frozen_argv 'control session event --event subagent-started --native-id native-h --agent-id a1c74365a621c9ed5 --agent-type general-purpose'
REPLY="$(printf 'r%.0s' $(seq 1 20000))"
run_control SubagentStop '{"session_id":"native-h","agent_id":"a1c74365a621c9ed5","agent_type":"plugin:reviewer","last_assistant_message":"'"$REPLY"'","background_tasks":[]}' \
  ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
assert_frozen_argv 'control session event --event subagent-stopped --native-id native-h --agent-id a1c74365a621c9ed5 --agent-type plugin:reviewer'
[[ ! -s "$CAPTURE.stdin" ]] && ok "a subagent's reply never reaches Control" || fail "a subagent's reply never reaches Control"
for bad in '"bad id"' '"-x"' '7' 'null' "\"$(printf 'a%.0s' $(seq 1 80))\""; do
  run_control SubagentStart '{"session_id":"native-h","agent_id":'"$bad"',"agent_type":"weird type!"}' ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
  assert_frozen_argv 'control session event --event subagent-started --native-id native-h'
done

# A shell command that names a harness rides stdin, never argv; the hub classifies it and keeps no text.
run_control PreToolUse '{"session_id":"native-h","tool_name":"Bash","tool_use_id":"toolu_01ABC","tool_input":{"command":"cd /x && claude -p --model haiku \"hi\"","description":"run"}}' \
  ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
assert_frozen_argv 'control session event --event tool-started --native-id native-h --tool-id toolu_01ABC'
[[ "$(cat "$CAPTURE.cmdflag")" == 1 && "$(cat "$CAPTURE.stdin")" == 'cd /x && claude -p --model haiku "hi"' ]] \
  && ok "a command naming a harness is forwarded on stdin" \
  || fail "a command naming a harness is forwarded on stdin ($(cat "$CAPTURE.stdin"))"
for payload in '{"session_id":"native-h","tool_name":"Bash","tool_use_id":"toolu_02","tool_input":{"command":"ls -la"}}' \
    '{"session_id":"native-h","tool_name":"Write","tool_use_id":"toolu_03","tool_input":{"file_path":"/p/brief.md","content":"codex exec x"}}' \
    '{"session_id":"native-h","tool_name":"Bash","tool_use_id":"toolu_04","tool_input":{"command":["codex","exec"]}}'; do
  run_control PreToolUse "$payload" ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
  if [[ -z "$(cat "$CAPTURE.cmdflag" 2>/dev/null)" && ! -s "$CAPTURE.stdin" && "$(captured)" != *--tool-id* ]]; then
    ok "no harness named, no command forwarded (${payload:40:40})"
  else
    fail "no harness named, no command forwarded (${payload:40:40} -> $(captured))"
  fi
done

# The Stop's list of running subagents, typed, bounded.
run_control Stop '{"session_id":"native-h","stop_hook_active":false,"background_tasks":[{"id":"aefe3c0d59cb6530b","type":"subagent","status":"running","description":"bg","agent_type":"general-purpose"},{"id":"b1","type":"shell","status":"running"},{"id":"bad id","type":"subagent","status":"running"},{"id":"a2","type":"subagent","status":"completed","agent_type":"Plan"}]}' \
  ASHA_HUB_SESSION_ID="$HUB_ID" >/dev/null
assert_frozen_argv 'control session event --event turn-stopped --native-id native-h --background-tasks 4 --subagents aefe3c0d59cb6530b=general-purpose'

# A structured worker's hooks report its helpers only, and never carry a decision back.
MANAGED_ENV=(ASHA_MANAGED_SESSION_ID="$HUB_ID" ASHA_MANAGED_GENERATION=1 ASHA_MANAGED_STATE_DIR=/invented/state ASHA_MANAGED_TURN_ID=t1)
OUT="$(run_control SubagentStart '{"session_id":"native-w","agent_id":"a1","agent_type":"Explore"}' "${MANAGED_ENV[@]}" \
  CONTROL_STUB_OUTPUT='{"decision":"block","reason":"close request"}')"
[[ "$OUT" == '{}' ]] && ok "a structured worker's helper event answers the harmless object" || fail "structured helper answer ($OUT)"
assert_frozen_argv 'control session event --event subagent-started --native-id native-w --agent-id a1 --agent-type Explore'
run_control PreToolUse '{"session_id":"native-w","tool_name":"Bash","tool_use_id":"toolu_9","tool_input":{"command":"opencode run hi"}}' "${MANAGED_ENV[@]}" >/dev/null
assert_frozen_argv 'control session event --event tool-started --native-id native-w --tool-id toolu_9'
OUT="$(run_control Stop '{"session_id":"native-w","background_tasks":[]}' "${MANAGED_ENV[@]}" CONTROL_STUB_OUTPUT="$CLOSE_DECISION")"
assert_frozen_argv 'control session event --event turn-stopped --native-id native-w --subagents none'
[[ "$OUT" == '{}' ]] && ok "a structured worker's Stop never relays a close decision" || fail "structured Stop relayed ($OUT)"
MANAGED_QUIET=1
for pair in 'PreToolUse {"session_id":"native-w","tool_name":"Bash","tool_input":{"command":"ls"}}' \
    'Stop {"session_id":"native-w"}' 'UserPromptSubmit {"session_id":"native-w"}' 'SessionStart {"session_id":"native-w"}' \
    'PostToolUse {"session_id":"native-w"}' 'PermissionRequest {"session_id":"native-w"}' 'SessionEnd {"session_id":"native-w"}'; do
  OUT="$(run_control "${pair%% *}" "${pair#* }" "${MANAGED_ENV[@]}")"
  [[ "$OUT" == '{}' && ! -e "$CAPTURE" ]] || { MANAGED_QUIET=0; fail "structured worker forwards nothing else (${pair%% *} -> $(captured))"; }
done
[[ $MANAGED_QUIET -eq 0 ]] || ok "a structured worker forwards nothing but helper evidence"

echo "test-session-hub-hooks: $PASS passed, $FAIL failed"
[[ $FAIL -eq 0 ]]
