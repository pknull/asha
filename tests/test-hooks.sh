#!/usr/bin/env bash
# Memory v2 hook contract tests.
set -uo pipefail

# Sandbox hermeticity: an operator shell exporting these must not leak in.
# A hub worker running this suite from inside its own session would otherwise
# leak its profile and session identity into every handler under test.
unset CLAUDE_CONFIG_DIR CLAUDE_HOME CLAUDE_SETTINGS 2>/dev/null || true
unset ASHA_HOME XDG_STATE_HOME XDG_DATA_HOME ASHA_SESSION_PROFILE \
      ASHA_HUB_SESSION_ID ASHA_HUB_GENERATION ASHA_ROOM_ID 2>/dev/null || true

REPO_ROOT="$(cd -P "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HANDLERS="$REPO_ROOT/plugins/session/hooks/handlers"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
PASS=0 FAIL=0
ok() { echo "  ✓ $1"; PASS=$((PASS + 1)); }
fail() { echo "  ✗ $1" >&2; FAIL=$((FAIL + 1)); }
check() { local name="$1"; shift; if "$@"; then ok "$name"; else fail "$name"; fi; }

PROJECT="$WORK/project"
HOME_DIR="$WORK/home"
mkdir -p "$PROJECT/.asha" "$PROJECT/Memory" "$PROJECT/Work/markers" "$HOME_DIR/.asha"
printf '{"initialized":true,"memory_version":2,"project_id":"project-test"}\n' > "$PROJECT/.asha/config.json"
printf '# Objective\nO\n# State\nS\n# Next\n- N\n# Blockers\n- None\n' > "$PROJECT/Memory/activeContext.md"
printf '# Decisions\n- D\n' > "$PROJECT/Memory/decisions.md"
printf 'operation-v2-sentinel\n' > "$HOME_DIR/.asha/operation.md"
# As `asha install claude` does: the operational entry is registered.
register_operational_entry() {
  mkdir -p "$1/.claude"
  jq -n --arg c "$REPO_ROOT/plugins/session/hooks/handlers/operational-context.sh" \
    '{hooks:{SessionStart:[{hooks:[{type:"command",command:$c}]}]}}' > "$1/.claude/settings.json"
}
register_operational_entry "$HOME_DIR"

run_hook() {
  local hook="$1" payload="$2" harness="${3:-claude}"
  printf '%s' "$payload" | HOME="$HOME_DIR" CLAUDE_PROJECT_DIR="$PROJECT" \
    CLAUDE_PLUGIN_ROOT="$REPO_ROOT/plugins/session" ASHA_HARNESS="$harness" \
    "$HANDLERS/$hook"
}

echo "--- Memory v2 hooks ---"

OUT="$(run_hook session-start.sh '{"session_id":"start-1","cwd":"'"$PROJECT"'"}')"
OPS_OUT="$(run_hook operational-context.sh '{"session_id":"start-1","cwd":"'"$PROJECT"'"}')"
# Claude's operational layer rides its own SessionStart entry: Claude Code caps
# each hook output string at 10,000 characters, and Memory needs most of one.
[[ "$OPS_OUT" == *operation-v2-sentinel* ]] && ok "the operational entry injects operation.md on Claude" || fail "the operational entry injects operation.md on Claude"
[[ "$OUT" != *operation-v2-sentinel* ]] && ok "the Memory entry no longer repeats operation.md" || fail "the Memory entry no longer repeats operation.md"
for harness in codex opencode copilot; do
  [[ "$(run_hook operational-context.sh '{"session_id":"ops-'"$harness"'","cwd":"'"$PROJECT"'"}' "$harness")" == '{}' ]] \
    && ok "the operational entry is silent on $harness (its wrapper file carries the layer)" \
    || fail "the operational entry is silent on $harness (its wrapper file carries the layer)"
done
[[ "$(printf '%s' '{"session_id":"ops-worker","cwd":"'"$PROJECT"'"}' | HOME="$HOME_DIR" CLAUDE_PROJECT_DIR="$PROJECT" \
    CLAUDE_PLUGIN_ROOT="$REPO_ROOT/plugins/session" ASHA_HARNESS=claude ASHA_SESSION_PROFILE=worker \
    "$HANDLERS/operational-context.sh")" == '{}' ]] \
  && ok "the operational entry is silent for a worker" \
  || fail "the operational entry is silent for a worker"
jq -e '.hooks.SessionStart | any(._asha_harnesses == ["claude"]
    and any(.hooks[]?; (.command // "") | endswith("/hooks/handlers/operational-context.sh")))' \
  "$REPO_ROOT/plugins/session/hooks/hooks.json" >/dev/null 2>&1 \
  && ok "hooks.json registers the operational entry for Claude only" \
  || fail "hooks.json registers the operational entry for Claude only"
[[ "$OUT" == *"Published repository Memory v2"* && "$OUT" == *"-- activeContext.md --"* \
   && "$OUT" == *"-- decisions.md --"* && "$OUT" == *"- D"* ]] \
  && ok "SessionStart injects the coherent repository publication" \
  || fail "SessionStart injects the coherent repository publication"
CODEX_START="$(run_hook session-start.sh '{"session_id":"codex-start","cwd":"'"$PROJECT"'"}' codex)"
OPENCODE_START="$(run_hook session-start.sh '{"session_id":"opencode-start","cwd":"'"$PROJECT"'"}' opencode)"
COPILOT_START="$(run_hook session-start.sh '{"sessionId":"copilot-start","cwd":"'"$PROJECT"'"}' copilot)"
[[ "$CODEX_START" == *"Published repository Memory v2"* \
   && "$OPENCODE_START" == *"Published repository Memory v2"* ]] \
  && ok "Codex and OpenCode receive the shared project publication" \
  || fail "Codex and OpenCode receive the shared project publication"
printf '%s' "$COPILOT_START" | jq -e \
  '.additionalContext | contains("Published repository Memory v2") and contains("-- decisions.md --")' \
  >/dev/null 2>&1 \
  && ok "Copilot receives project publication through additionalContext" \
  || fail "Copilot receives project publication through additionalContext"
if [[ "$OUT" == *'\n'* ]]; then
  fail "SessionStart renders real newlines rather than literal backslash-n delimiters"
else
  ok "SessionStart renders real newlines rather than literal backslash-n delimiters"
fi
[[ "$OUT" != *"Omitted from this SessionStart"* ]] \
  && ok "SessionStart within the hook output ceiling carries no omission notice" \
  || fail "SessionStart within the hook output ceiling carries no omission notice"

# Claude Code replaces any hook output string over 10,000 characters with a file
# path and a 2,000-character preview it never asks the model to read. A mature
# project's Memory, operation.md and learnings together exceed that, so they
# ride separate entries, each within the ceiling.
BIG_PROJECT="$WORK/big-project" BIG_HOME="$WORK/big-home"
mkdir -p "$BIG_PROJECT/.asha" "$BIG_PROJECT/Memory" "$BIG_PROJECT/Work/markers" \
  "$BIG_HOME/.asha/learnings/active"
printf '{"initialized":true,"memory_version":2,"project_id":"big-project"}\n' > "$BIG_PROJECT/.asha/config.json"
register_operational_entry "$BIG_HOME"
python3 - "$BIG_PROJECT" "$BIG_HOME/.asha" <<'PY'
import json, pathlib, sys
project, asha = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
state = " ".join(["Verified state sentence for the oversized fixture."] * 45)
(project / "Memory/activeContext.md").write_text(
    f"# Objective\nBig.\n\n# State\n\n{state}\n\n# Next\n\n- N\n\n# Blockers\n\n- None\n")
(project / "Memory/decisions.md").write_text(
    "# Decisions\n\n" + "".join(f"- Decision {i} keeps the fixture over its excerpt.\n" for i in range(80)))
(asha / "operation.md").write_text("big-operation-sentinel\n" + "Operational rule text. " * 120)
for i in range(6):
    record = {"type": "learning", "id": f"big-learning-{i}", "trigger": "t " * 120,
              "action": "a " * 100, "state": "active", "created": "2026-01-01",
              "updated": "2026-01-01", "retirement_reason": "", "evidence": []}
    (asha / f"learnings/active/big-learning-{i}.md").write_text(
        "---\n" + json.dumps(record) + "\n---\n\n# big-learning-" + str(i) + "\n")
PY
big_hook() {
  printf '%s' '{"session_id":"'"$2"'","cwd":"'"$BIG_PROJECT"'"}' | HOME="$BIG_HOME" \
    CLAUDE_PROJECT_DIR="$BIG_PROJECT" CLAUDE_PLUGIN_ROOT="$REPO_ROOT/plugins/session" \
    ASHA_HARNESS=claude "$HANDLERS/$1"
}
BIG_OUT="$(big_hook session-start.sh big-1)"
BIG_OPS="$(big_hook operational-context.sh big-1)"
BIG_BYTES="$(printf '%s' "$BIG_OUT" | wc -c | tr -d '[:space:]')"
BIG_OPS_BYTES="$(printf '%s' "$BIG_OPS" | wc -c | tr -d '[:space:]')"
(( BIG_BYTES <= 9500 && BIG_OPS_BYTES <= 9500 )) \
  && ok "each SessionStart entry stays within the 9,500-byte ceiling ($BIG_BYTES, $BIG_OPS_BYTES bytes)" \
  || fail "each SessionStart entry stays within the 9,500-byte ceiling ($BIG_BYTES, $BIG_OPS_BYTES bytes)"
[[ "$BIG_OUT" == *"Published repository Memory v2"* && "$BIG_OPS" == *big-operation-sentinel* \
   && "$BIG_OPS" == *big-learning-5* && "$BIG_OUT$BIG_OPS" != *"Omitted from this SessionStart"* ]] \
  && ok "Memory, operation.md and every learning arrive in full across the two entries" \
  || fail "Memory, operation.md and every learning arrive in full across the two entries"

# The ceiling itself: blocks that do not fit are named before anything else.
CEILING_OUT="$(source "$HANDLERS/operational-budget.sh"
  big="$(printf 'x%.0s' $(seq 1 6000))"
  ASHA_CONTEXT_LABELS=(first second third) ASHA_CONTEXT_BLOCKS=("alpha-$big" "beta-$big" "gamma")
  asha_hook_context_join)"
CEILING_BYTES="$(printf '%s' "$CEILING_OUT" | wc -c | tr -d '[:space:]')"
[[ "${CEILING_OUT:0:2000}" == *"Omitted from this SessionStart"*second* \
   && "$CEILING_OUT" == *alpha-* && "$CEILING_OUT" == *gamma && "$CEILING_OUT" != *beta-* ]] \
  && (( CEILING_BYTES <= 9500 )) \
  && ok "the hook ceiling admits what fits and names the rest first ($CEILING_BYTES bytes)" \
  || fail "the hook ceiling admits what fits and names the rest first ($CEILING_BYTES bytes)"

# The notice reserves its own size, not a flat allowance: a block that fits
# beside the notice is kept even when the total sits just under the ceiling.
NEAR_CAP="$(source "$HANDLERS/operational-budget.sh"
  ASHA_CONTEXT_LABELS=(memory operation learnings)
  ASHA_CONTEXT_BLOCKS=("memory-$(printf 'm%.0s' $(seq 1 6490))" "operation-$(printf 'o%.0s' $(seq 1 2770))" \
    "learnings-$(printf 'l%.0s' $(seq 1 2700))")
  asha_hook_context_join)"
NEAR_CAP_BYTES="$(printf '%s' "$NEAR_CAP" | wc -c | tr -d '[:space:]')"
[[ "$NEAR_CAP" == *operation-* && "$NEAR_CAP" != *learnings-* \
   && "${NEAR_CAP:0:400}" == *"Omitted from this SessionStart"*learnings* ]] && (( NEAR_CAP_BYTES <= 9500 )) \
  && ok "the ceiling keeps a block that fits beside the notice ($NEAR_CAP_BYTES bytes)" \
  || fail "the ceiling keeps a block that fits beside the notice ($NEAR_CAP_BYTES bytes)"
# A block that fits alone but not beside the notice forces a retry: the
# retry drops it, names it, and keeps what still fits.
RETRY_OUT="$(source "$HANDLERS/operational-budget.sh"
  ASHA_CONTEXT_LABELS=(memory hint)
  ASHA_CONTEXT_BLOCKS=("memory-$(printf 'm%.0s' $(seq 1 9393))" "hint-$(printf 'h%.0s' $(seq 1 195))")
  asha_hook_context_join)"
RETRY_BYTES="$(printf '%s' "$RETRY_OUT" | wc -c | tr -d '[:space:]')"
[[ "$RETRY_OUT" == *hint-* && "$RETRY_OUT" != *memory-* \
   && "${RETRY_OUT:0:400}" == *"Omitted from this SessionStart"*memory* ]] && (( RETRY_BYTES <= 9500 )) \
  && ok "the ceiling retries when the notice does not fit beside the admitted blocks ($RETRY_BYTES bytes)" \
  || fail "the ceiling retries when the notice does not fit beside the admitted blocks ($RETRY_BYTES bytes)"
# When no arrangement fits beside its notice, every block is named rather than
# any being dropped silently (a reviewer's counterexample).
EXHAUSTED_OUT="$(source "$HANDLERS/operational-budget.sh"
  ASHA_CONTEXT_LABELS=("L0-$(printf 'a%.0s' $(seq 1 67))" "L1-$(printf 'b%.0s' $(seq 1 18))" \
    "L2-$(printf 'c%.0s' $(seq 1 58))" "L3-$(printf 'd%.0s' $(seq 1 23))" "L4-$(printf 'e%.0s' $(seq 1 7))")
  ASHA_CONTEXT_BLOCKS=("$(printf 'A%.0s' $(seq 1 9237))" "$(printf 'B%.0s' $(seq 1 9188))" \
    "$(printf 'C%.0s' $(seq 1 7834))" "$(printf 'D%.0s' $(seq 1 27))" "E")
  asha_hook_context_join)"
EXHAUSTED_BYTES="$(printf '%s' "$EXHAUSTED_OUT" | wc -c | tr -d '[:space:]')"
EXHAUSTED_OK=1
for label in L0 L1 L2 L3 L4; do
  block="${label/L/}"; block="$(printf '%s' ABCDE | cut -c$((block + 1)))"
  [[ "$EXHAUSTED_OUT" == *"$label-"* || "$EXHAUSTED_OUT" == *"$block$block"* || "$label" == L4 && "$EXHAUSTED_OUT" == *E* ]] || EXHAUSTED_OK=0
done
(( EXHAUSTED_OK == 1 && EXHAUSTED_BYTES <= 9500 )) \
  && ok "every block is delivered or named when no arrangement fits ($EXHAUSTED_BYTES bytes)" \
  || fail "every block is delivered or named when no arrangement fits ($EXHAUSTED_BYTES bytes)"

# One unreadable record makes the whole active set unrenderable; that must be
# said, not delivered as an empty learnings layer.
printf 'not a learning record\n' > "$BIG_HOME/.asha/learnings/active/broken.md"
BROKEN_OUT="$(big_hook operational-context.sh big-2)"
[[ "$BROKEN_OUT" == *"Active learnings could not be rendered"* ]] \
  && ok "SessionStart reports an unrenderable learnings set" \
  || fail "SessionStart reports an unrenderable learnings set"
env -u ASHA_HOME HOME="$BIG_HOME" bash "$REPO_ROOT/identity/operational-merge.sh" "$WORK/broken-operational.md" >/dev/null 2>&1
grep -q "Active learnings could not be rendered" "$WORK/broken-operational.md" 2>/dev/null \
  && ok "operational-merge reports an unrenderable learnings set" \
  || fail "operational-merge reports an unrenderable learnings set"
mv "$BIG_HOME/.asha/learnings/active/broken.md" "$WORK/broken.md"

# Claude may run the two SessionStart entries in parallel. A pending transition
# journal must not make the operational entry's render fail when it wins the
# race against the Memory entry's expiry, which replays the journal.
HOME="$BIG_HOME" python3 - "$REPO_ROOT/plugins/session/tools" "$BIG_HOME" <<'PY'
import hashlib, json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import learnings_manager as lm
learning = lm.Learning(id="journal-pending", trigger="t", action="a", state="active",
                       created="2026-01-01", updated="2026-01-01")
content = lm._render(learning)
root = Path(sys.argv[2]) / ".asha/learnings"
(root / ".transactions").mkdir(parents=True, exist_ok=True)
(root / ".transactions/journal-pending.json").write_text(json.dumps({
    "version": 2, "name": "journal-pending.md", "state": "active", "content": content,
    "content_sha256": hashlib.sha256(content.encode()).hexdigest()}))
PY
JOURNAL_OPS="$(big_hook operational-context.sh big-3)"
[[ "$JOURNAL_OPS" == *journal-pending* && "$JOURNAL_OPS" != *"could not be rendered"* ]] \
  && ok "the operational entry recovers a pending learnings journal before rendering" \
  || fail "the operational entry recovers a pending learnings journal before rendering"

# Until `asha install claude` registers the operational entry, the Memory entry
# keeps delivering the layer, so an upgrade never drops it.
mv "$HOME_DIR/.claude/settings.json" "$WORK/settings.json.registered"
UNREGISTERED_OUT="$(run_hook session-start.sh '{"session_id":"unregistered","cwd":"'"$PROJECT"'"}')"
mv "$WORK/settings.json.registered" "$HOME_DIR/.claude/settings.json"
[[ "$UNREGISTERED_OUT" == *operation-v2-sentinel* && "$UNREGISTERED_OUT" == *"Published repository Memory v2"* ]] \
  && ok "an unregistered operational entry falls back to the Memory entry" \
  || fail "an unregistered operational entry falls back to the Memory entry"
# At a mature project's Memory size the fallback still delivers operation.md,
# and names the learnings it had no room for.
mv "$BIG_HOME/.claude/settings.json" "$WORK/big-settings.json.registered"
BIG_FALLBACK="$(big_hook session-start.sh big-4)"
mv "$WORK/big-settings.json.registered" "$BIG_HOME/.claude/settings.json"
BIG_FALLBACK_BYTES="$(printf '%s' "$BIG_FALLBACK" | wc -c | tr -d '[:space:]')"
[[ "$BIG_FALLBACK" == *big-operation-sentinel* \
   && "${BIG_FALLBACK:0:2000}" == *"Omitted from this SessionStart"*"active learnings"* ]] \
  && (( BIG_FALLBACK_BYTES <= 9500 )) \
  && ok "the fallback keeps operation.md at mature Memory size and names what it omits ($BIG_FALLBACK_BYTES bytes)" \
  || fail "the fallback keeps operation.md at mature Memory size and names what it omits ($BIG_FALLBACK_BYTES bytes)"
# Registration read from Claude's own config dir counts: no second delivery.
mkdir -p "$WORK/claude-config"
mv "$HOME_DIR/.claude/settings.json" "$WORK/claude-config/settings.json"
CONFIG_DIR_OUT="$(printf '%s' '{"session_id":"config-dir","cwd":"'"$PROJECT"'"}' | HOME="$HOME_DIR" \
  CLAUDE_PROJECT_DIR="$PROJECT" CLAUDE_PLUGIN_ROOT="$REPO_ROOT/plugins/session" ASHA_HARNESS=claude \
  CLAUDE_CONFIG_DIR="$WORK/claude-config" "$HANDLERS/session-start.sh")"
mv "$WORK/claude-config/settings.json" "$HOME_DIR/.claude/settings.json"
[[ "$CONFIG_DIR_OUT" != *operation-v2-sentinel* && "$CONFIG_DIR_OUT" == *"Published repository Memory v2"* ]] \
  && ok "a registration under CLAUDE_CONFIG_DIR suppresses the fallback" \
  || fail "a registration under CLAUDE_CONFIG_DIR suppresses the fallback"
# Claude reads only $CLAUDE_CONFIG_DIR/settings.json when it is set, so a
# registration elsewhere must not suppress the fallback.
mkdir -p "$WORK/claude-config-empty"
MISMATCH_OUT="$(printf '%s' '{"session_id":"config-mismatch","cwd":"'"$PROJECT"'"}' | HOME="$HOME_DIR" \
  CLAUDE_PROJECT_DIR="$PROJECT" CLAUDE_PLUGIN_ROOT="$REPO_ROOT/plugins/session" ASHA_HARNESS=claude \
  CLAUDE_CONFIG_DIR="$WORK/claude-config-empty" "$HANDLERS/session-start.sh")"
[[ "$MISMATCH_OUT" == *operation-v2-sentinel* ]] \
  && ok "a registration outside CLAUDE_CONFIG_DIR does not suppress the fallback" \
  || fail "a registration outside CLAUDE_CONFIG_DIR does not suppress the fallback"
# An empty CLAUDE_CONFIG_DIR means the default settings file, as in Claude.
EMPTY_CONFIG_OUT="$(printf '%s' '{"session_id":"config-empty","cwd":"'"$PROJECT"'"}' | HOME="$HOME_DIR" \
  CLAUDE_PROJECT_DIR="$PROJECT" CLAUDE_PLUGIN_ROOT="$REPO_ROOT/plugins/session" ASHA_HARNESS=claude \
  CLAUDE_CONFIG_DIR="" "$HANDLERS/session-start.sh")"
[[ "$EMPTY_CONFIG_OUT" != *operation-v2-sentinel* && "$EMPTY_CONFIG_OUT" == *"Published repository Memory v2"* ]] \
  && ok "an empty CLAUDE_CONFIG_DIR reads the default settings file" \
  || fail "an empty CLAUDE_CONFIG_DIR reads the default settings file"
# HOME unset with ASHA_HOME set must not abort the hook under set -u.
NO_HOME_OUT="$(printf '%s' '{"session_id":"no-home","cwd":"'"$PROJECT"'"}' | env -u HOME \
  ASHA_HOME="$HOME_DIR/.asha" CLAUDE_PROJECT_DIR="$PROJECT" CLAUDE_PLUGIN_ROOT="$REPO_ROOT/plugins/session" \
  ASHA_HARNESS=claude "$HANDLERS/session-start.sh")"; NO_HOME_RC=$?
[[ $NO_HOME_RC -eq 0 && "$NO_HOME_OUT" == *"Published repository Memory v2"* ]] \
  && ok "SessionStart survives an unset HOME" \
  || fail "SessionStart survives an unset HOME (rc=$NO_HOME_RC)"
# The fallback is Claude's: Codex carries the layer in its wrapper file.
mv "$HOME_DIR/.claude/settings.json" "$WORK/settings.json.registered"
CODEX_UNREGISTERED="$(run_hook session-start.sh '{"session_id":"codex-unregistered","cwd":"'"$PROJECT"'"}' codex)"
mv "$WORK/settings.json.registered" "$HOME_DIR/.claude/settings.json"
[[ "$CODEX_UNREGISTERED" != *operation-v2-sentinel* && "$CODEX_UNREGISTERED" == *"Published repository Memory v2"* ]] \
  && ok "the fallback never runs for Codex" \
  || fail "the fallback never runs for Codex"
for marker in COPILOT_CLI OPENCODE; do
  [[ "$(printf '%s' '{"session_id":"ops-env","cwd":"'"$PROJECT"'"}' | env -u ASHA_HARNESS HOME="$HOME_DIR" \
      CLAUDE_PROJECT_DIR="$PROJECT" CLAUDE_PLUGIN_ROOT="$REPO_ROOT/plugins/session" "$marker=1" \
      "$HANDLERS/operational-context.sh")" == '{}' ]] \
    && ok "the operational entry is silent when $marker=1 identifies another harness" \
    || fail "the operational entry is silent when $marker=1 identifies another harness"
done
check "SessionStart writes a bounded project-local snapshot" test -f "$PROJECT/Work/session-state/claude-start-1.json"
[[ $(wc -c < "$PROJECT/Work/session-state/claude-start-1.json") -le 2048 ]] \
  && ok "SessionStart snapshot respects 2 KiB cap" || fail "SessionStart snapshot respects 2 KiB cap"

rm -f "$PROJECT/Work/session-state/claude-unknown.json"
run_hook user-prompt-submit.sh '{"cwd":"'"$PROJECT"'","prompt":"identity absent"}' >/dev/null
check "missing hook identity never collapses into unknown snapshot" test ! -e "$PROJECT/Work/session-state/claude-unknown.json"

mkdir -p "$HOME_DIR/.asha/learnings/candidate"
cat > "$HOME_DIR/.asha/learnings/candidate/expired-hook.md" <<'EOF'
---
{"type":"learning","id":"expired-hook","trigger":"t","action":"a","state":"candidate","created":"2020-01-01","updated":"2020-01-01","retirement_reason":"","evidence":[]}
---

# expired-hook

**Trigger:** t

**Action:** a
EOF
run_hook session-start.sh '{"session_id":"expiry","cwd":"'"$PROJECT"'"}' >/dev/null
check "SessionStart maintenance never retires a stale candidate" test -f "$HOME_DIR/.asha/learnings/candidate/expired-hook.md"
check "SessionStart maintenance leaves retired untouched" test ! -e "$HOME_DIR/.asha/learnings/retired/expired-hook.md"
STALE_OUT="$(HOME="$HOME_DIR" python3 "$REPO_ROOT/plugins/session/tools/learnings_manager.py" maintain --project-dir "$PROJECT" 2>/dev/null)"
[[ "$STALE_OUT" == *expired-hook* ]] \
  && ok "maintain lists the stale candidate for the Keeper's ruling" \
  || fail "maintain lists the stale candidate for the Keeper's ruling"

run_hook user-prompt-submit.sh '{"session_id":"p1","cwd":"'"$PROJECT"'","prompt":"resume src/main.py"}' >/dev/null
python3 - "$PROJECT/Work/session-state/claude-p1.json" <<'PY' \
  && ok "UserPromptSubmit records only recovery fields" || fail "UserPromptSubmit records only recovery fields"
import json, pathlib, sys
data=json.loads(pathlib.Path(sys.argv[1]).read_text())
assert data["prompt"] == "resume src/main.py"
assert set(data) <= {"version","snapshot_name","harness_sha256","session_sha256","harness_component","session_component","harness_redacted","session_redacted","harness_truncated","session_truncated","session_id","project_id","harness","created_at","updated_at","prompt","last_action","paths","blocker"}
PY

run_hook post-tool-use.sh '{"session_id":"p1","cwd":"'"$PROJECT"'","tool_name":"Edit","tool_input":{"file_path":"src/main.py"}}' >/dev/null
python3 - "$PROJECT/Work/session-state/claude-p1.json" <<'PY' \
  && ok "PostToolUse merges the touched path" || fail "PostToolUse merges the touched path"
import json, pathlib, sys
data=json.loads(pathlib.Path(sys.argv[1]).read_text())
assert data["last_action"] == "Edit" and data["paths"] == ["src/main.py"]
PY

# Payload cwd is authoritative. Resolve initialized ancestors from nested cwd,
# never redirect to a stale ambient project, and reject HOME itself.
STALE="$WORK/stale"
mkdir -p "$PROJECT/src/nested" "$STALE/.asha" "$STALE/Work/markers"
printf '{"initialized":true,"memory_version":2,"project_id":"stale"}\n' > "$STALE/.asha/config.json"
printf '%s' '{"session_id":"nested","cwd":"'"$PROJECT/src/nested"'","prompt":"nested"}' \
  | HOME="$HOME_DIR" CLAUDE_PROJECT_DIR="$STALE" CLAUDE_PLUGIN_ROOT="$REPO_ROOT/plugins/session" \
      ASHA_HARNESS=claude "$HANDLERS/user-prompt-submit.sh" >/dev/null
[[ -f "$PROJECT/Work/session-state/claude-nested.json" && ! -e "$STALE/Work/session-state/claude-nested.json" ]] \
  && ok "authoritative nested payload cwd resolves upward without ambient fallback" \
  || fail "authoritative nested payload cwd resolves upward without ambient fallback"
mkdir -p "$HOME_DIR/.asha" "$HOME_DIR/Work/markers"
printf '{"initialized":true,"memory_version":2,"project_id":"home-must-not-be-project"}\n' > "$HOME_DIR/.asha/config.json"
printf '%s' '{"session_id":"home","cwd":"'"$HOME_DIR"'","prompt":"no home writes"}' \
  | HOME="$HOME_DIR" CLAUDE_PROJECT_DIR="$STALE" CLAUDE_PLUGIN_ROOT="$REPO_ROOT/plugins/session" \
      ASHA_HARNESS=claude "$HANDLERS/user-prompt-submit.sh" >/dev/null
[[ ! -e "$HOME_DIR/Work/session-state/claude-home.json" && ! -e "$STALE/Work/session-state/claude-home.json" ]] \
  && ok "authoritative HOME cwd is rejected without ambient fallback" \
  || fail "authoritative HOME cwd is rejected without ambient fallback"

touch "$PROJECT/Work/markers/rp-active"
RP="$(run_hook user-prompt-submit.sh '{"session_id":"p1","cwd":"'"$PROJECT"'","prompt":"continue"}')"
[[ "$RP" == *"RP session active"* ]] && ok "RP routing survives nudge removal" || fail "RP routing survives nudge removal"
COPILOT_RP="$(run_hook user-prompt-submit.sh '{"sessionId":"cp1","cwd":"'"$PROJECT"'","prompt":"continue"}' copilot)"
printf '%s' "$COPILOT_RP" | jq -e '.additionalContext | contains("RP session active")' >/dev/null 2>&1 \
  && ok "Copilot RP routing uses additionalContext" || fail "Copilot RP routing uses additionalContext"

PRICED="$(run_hook user-prompt-submit.sh '{"session_id":"priced","cwd":"'"$PROJECT"'","prompt":"What price must we pay to escape forever?"}')"
[[ "$PRICED" == *"PRICED STAKE"* && "$PRICED" == *"SOURCE_LOG.priced_stake_touched"* ]] \
  && ok "RP priced-stakes safeguard is re-homed at the prompt seam" \
  || fail "RP priced-stakes safeguard is re-homed at the prompt seam"
PRICED_AGAIN="$(run_hook user-prompt-submit.sh '{"session_id":"priced","cwd":"'"$PROJECT"'","prompt":"What price must we pay to escape forever?"}')"
[[ "$PRICED_AGAIN" != *"PRICED STAKE"* ]] \
  && ok "RP priced-stakes direct safeguard preserves its cooldown" \
  || fail "RP priced-stakes direct safeguard preserves its cooldown"
rm -f "$PROJECT/Work/markers/rp-active"

# A workspace child receives its repository publication plus the workspace
# publication. A launch at the workspace root receives the pair once and keeps
# only the workspace metadata wrapper beside it.
cat > "$PROJECT/.asha/workspace.json" <<'JSON'
{
  "version": 1,
  "workspace_name": "hook-workspace",
  "repositories": [{"path": "child", "docs": "knowledge/repos/child"}],
  "memory": {
    "operational_root": "Memory",
    "personal_root": "memory-local",
    "shared_root": "knowledge",
    "shared_git_root": ".",
    "promotion_mode": "pull-request"
  }
}
JSON
CHILD="$PROJECT/child"
mkdir -p "$CHILD/.asha" "$CHILD/Memory" "$CHILD/Work/markers"
printf '{"initialized":true,"memory_version":2,"project_id":"child-test"}\n' > "$CHILD/.asha/config.json"
printf '# Objective\nchild-publication-sentinel\n# State\nReady\n# Next\n- N\n# Blockers\n- None\n' > "$CHILD/Memory/activeContext.md"
printf '# Decisions\n- child-decision-sentinel\n' > "$CHILD/Memory/decisions.md"
printf '# Objective\nworkspace-publication-sentinel\n# State\nReady\n# Next\n- N\n# Blockers\n- None\n' > "$PROJECT/Memory/activeContext.md"
CHILD_OUT="$(run_hook session-start.sh '{"session_id":"ws-child","cwd":"'"$CHILD"'"}')"
[[ "$CHILD_OUT" == *"Published repository Memory v2"* \
   && "$CHILD_OUT" == *child-publication-sentinel* \
   && "$CHILD_OUT" == *workspace-publication-sentinel* \
   && "$CHILD_OUT" == *"active repo: child"* ]] \
  && ok "workspace child receives distinct project and workspace context" \
  || fail "workspace child receives distinct project and workspace context"
ROOT_OUT="$(run_hook session-start.sh '{"session_id":"ws-root","cwd":"'"$PROJECT"'"}')"
ROOT_SENTINELS="$(printf '%s' "$ROOT_OUT" | grep -o 'workspace-publication-sentinel' | wc -l)"
[[ "$ROOT_OUT" == *"Published workspace Memory v2"* \
   && "$ROOT_OUT" == *"Workspace: hook-workspace"* \
   && "$ROOT_SENTINELS" -eq 1 ]] \
  && ok "workspace root publication is injected once with workspace metadata" \
  || fail "workspace root publication is injected once with workspace metadata"
rm -rf "$CHILD"
rm -f "$PROJECT/.asha/workspace.json"
printf '# Objective\nO\n# State\nS\n# Next\n- N\n# Blockers\n- None\n' > "$PROJECT/Memory/activeContext.md"

# Compatibility alias: an existing opt-out must not silently resume workspace
# injection after upgrading from the nudge engine.
printf '{"roots":[{"path":"."}]}\n' > "$PROJECT/.asha/workspace.json"
touch "$PROJECT/Work/markers/nudge-ws-context-off"
WS_OFF="$(run_hook session-start.sh '{"session_id":"ws-off","cwd":"'"$PROJECT"'"}')"
[[ "$WS_OFF" != *"Workspace knowledge"* ]] \
  && ok "legacy nudge-ws-context-off marker remains honored" \
  || fail "legacy nudge-ws-context-off marker remains honored"
rm -f "$PROJECT/Work/markers/nudge-ws-context-off" "$PROJECT/.asha/workspace.json"

echo "--- verification-pass hooks and project-file execution ---"

PASS_TOKEN="old-value-$RANDOM-should-disappear"
mkdir -p "$PROJECT/src"
printf '%s\n' "$PASS_TOKEN" > "$PROJECT/src/pass-proof.txt"
if (cd "$PROJECT" && HOME="$HOME_DIR" CLAUDE_PROJECT_DIR="$PROJECT" \
    "$REPO_ROOT/plugins/session/tools/declare-pass.sh" "$PASS_TOKEN" replacement \
    >/dev/null); then
  ok "declare-pass writes a project-local marker"
else
  fail "declare-pass writes a project-local marker"
fi
jq -e --arg old "$PASS_TOKEN" \
  '.schema_version == 1 and .old == $old and .new == "replacement"' \
  "$PROJECT/Work/markers/pass-declaration.json" >/dev/null 2>&1 \
  && ok "declare-pass records old and optional new values" \
  || fail "declare-pass records old and optional new values"

VERIFY_HIT="$(run_hook verify-pass-complete.sh \
  '{"session_id":"verify-1","cwd":"'"$PROJECT"'","stop_hook_active":false}')"
printf '%s' "$VERIFY_HIT" | jq -e --arg old "$PASS_TOKEN" \
  '.decision == "block" and (.reason | contains($old) and contains("src/pass-proof.txt"))' \
  >/dev/null 2>&1 \
  && ok "verification Stop blocks once and names remaining files" \
  || fail "verification Stop blocks once and names remaining files"
VERIFY_LOOP="$(run_hook verify-pass-complete.sh \
  '{"session_id":"verify-1","cwd":"'"$PROJECT"'","stop_hook_active":true}')"
[[ "$VERIFY_LOOP" == '{}' && -f "$PROJECT/Work/markers/pass-declaration.json" ]] \
  && ok "verification Stop honors the loop guard without clearing an unproved marker" \
  || fail "verification Stop honors the loop guard without clearing an unproved marker"
CODEX_VERIFY="$(run_hook verify-pass-complete.sh \
  '{"session_id":"verify-codex","cwd":"'"$PROJECT"'","stop_hook_active":false}' codex)"
printf '%s' "$CODEX_VERIFY" | jq -e '.decision == "block" and (.reason | length > 0)' \
  >/dev/null 2>&1 \
  && ok "Codex Stop verification emits JSON without a plain-text prefix" \
  || fail "Codex Stop verification emits JSON without a plain-text prefix"
printf 'replacement\n' > "$PROJECT/src/pass-proof.txt"
VERIFY_EMPTY="$(run_hook verify-pass-complete.sh \
  '{"session_id":"verify-2","cwd":"'"$PROJECT"'","stop_hook_active":false}')"
[[ "$VERIFY_EMPTY" == '{}' && ! -e "$PROJECT/Work/markers/pass-declaration.json" ]] \
  && ok "empty verification proof clears the marker without a done nudge" \
  || fail "empty verification proof clears the marker without a done nudge"
VERIFY_NONE="$(run_hook verify-pass-complete.sh \
  '{"session_id":"verify-none","cwd":"'"$PROJECT"'","stop_hook_active":false}')"
[[ "$VERIFY_NONE" == '{}' ]] \
  && ok "verification handler with no marker is a fail-open no-op" \
  || fail "verification handler with no marker is a fail-open no-op"
NO_MARKERS="$WORK/no-markers"
mkdir -p "$NO_MARKERS/.asha"
printf '{"initialized":true,"memory_version":2,"project_id":"no-markers"}\n' > "$NO_MARKERS/.asha/config.json"
VERIFY_NODIR_ERR="$WORK/verify-nodir.err"
VERIFY_NODIR="$(printf '%s' '{"session_id":"verify-nodir","cwd":"'"$NO_MARKERS"'","stop_hook_active":false}' \
  | HOME="$HOME_DIR" CLAUDE_PROJECT_DIR="$NO_MARKERS" CLAUDE_PLUGIN_ROOT="$REPO_ROOT/plugins/session" \
    ASHA_HARNESS=claude "$HANDLERS/verify-pass-complete.sh" 2>"$VERIFY_NODIR_ERR")"
[[ "$VERIFY_NODIR" == '{}' && ! -s "$VERIFY_NODIR_ERR" ]] \
  && ok "verification handler without Work/markers is a silent no-op" \
  || fail "verification handler without Work/markers is a silent no-op"

BINARY_TOKEN="binary-old-$RANDOM-should-disappear"
printf '%s\0binary-tail\n' "$BINARY_TOKEN" > "$PROJECT/src/pass-proof.bin"
(cd "$PROJECT" && HOME="$HOME_DIR" CLAUDE_PROJECT_DIR="$PROJECT" \
  "$REPO_ROOT/plugins/session/tools/declare-pass.sh" "$BINARY_TOKEN" replacement \
  >/dev/null)
VERIFY_BINARY="$(run_hook verify-pass-complete.sh \
  '{"session_id":"verify-binary","cwd":"'"$PROJECT"'","stop_hook_active":false}')"
printf '%s' "$VERIFY_BINARY" | jq -e \
  '.decision == "block" and (.reason | contains("src/pass-proof.bin"))' \
  >/dev/null 2>&1 \
  && ok "verification proof finds fixed strings in binary/NUL-containing files" \
  || fail "verification proof finds fixed strings in binary/NUL-containing files"
rm -f "$PROJECT/src/pass-proof.bin" "$PROJECT/Work/markers/pass-declaration.json"

RACE_OLD="race-old-$RANDOM"
RACE_NEW="race-new-$RANDOM"
(cd "$PROJECT" && HOME="$HOME_DIR" CLAUDE_PROJECT_DIR="$PROJECT" \
  "$REPO_ROOT/plugins/session/tools/declare-pass.sh" "$RACE_OLD" replacement \
  >/dev/null)
RACE_BIN="$WORK/race-bin"
RACE_STARTED="$WORK/race-started"
RACE_RELEASE="$WORK/race-release"
RACE_OUTPUT="$WORK/race-output"
mkdir -p "$RACE_BIN"
cat > "$RACE_BIN/grep" <<'EOF'
#!/usr/bin/env bash
: > "$ASHA_TEST_GREP_STARTED"
for ((i = 0; i < 500; i++)); do
  [[ -e "$ASHA_TEST_GREP_RELEASE" ]] && exit 1
  sleep 0.01
done
exit 2
EOF
chmod +x "$RACE_BIN/grep"
printf '%s' '{"session_id":"verify-race","cwd":"'"$PROJECT"'","stop_hook_active":false}' \
  | HOME="$HOME_DIR" CLAUDE_PROJECT_DIR="$PROJECT" \
      CLAUDE_PLUGIN_ROOT="$REPO_ROOT/plugins/session" ASHA_HARNESS=claude \
      ASHA_TEST_GREP_STARTED="$RACE_STARTED" ASHA_TEST_GREP_RELEASE="$RACE_RELEASE" \
      PATH="$RACE_BIN:$PATH" "$HANDLERS/verify-pass-complete.sh" > "$RACE_OUTPUT" &
RACE_PID=$!
for ((i = 0; i < 500; i++)); do
  [[ -e "$RACE_STARTED" ]] && break
  sleep 0.01
done
if [[ -e "$RACE_STARTED" ]] \
   && (cd "$PROJECT" && HOME="$HOME_DIR" CLAUDE_PROJECT_DIR="$PROJECT" \
       "$REPO_ROOT/plugins/session/tools/declare-pass.sh" "$RACE_NEW" replacement \
       >/dev/null); then
  touch "$RACE_RELEASE"
  wait "$RACE_PID"
  RACE_HANDLER_OUTPUT="$(cat "$RACE_OUTPUT")"
  if [[ "$RACE_HANDLER_OUTPUT" == '{}' ]] \
     && jq -e --arg old "$RACE_NEW" '.old == $old' \
          "$PROJECT/Work/markers/pass-declaration.json" >/dev/null 2>&1; then
    ok "empty proof never clears a concurrently replaced declaration"
  else
    fail "empty proof never clears a concurrently replaced declaration"
  fi
else
  touch "$RACE_RELEASE"
  wait "$RACE_PID" 2>/dev/null || true
  fail "empty proof never clears a concurrently replaced declaration"
fi
rm -f "$PROJECT/Work/markers/pass-declaration.json"

# A same-user symlinked declaration is followed (threat model 2026-10-05); an
# empty proof removes the link and never its target.
LINK_OLD="link-old-$RANDOM-should-disappear"
LINKED_DECLARATION="$WORK/linked-pass-declaration.json"
printf '%s\n' "$LINK_OLD" > "$PROJECT/src/pass-proof.txt"
(cd "$PROJECT" && HOME="$HOME_DIR" CLAUDE_PROJECT_DIR="$PROJECT" \
  "$REPO_ROOT/plugins/session/tools/declare-pass.sh" "$LINK_OLD" replacement \
  >/dev/null)
mv "$PROJECT/Work/markers/pass-declaration.json" "$LINKED_DECLARATION"
ln -s "$LINKED_DECLARATION" "$PROJECT/Work/markers/pass-declaration.json"
VERIFY_LINKED="$(run_hook verify-pass-complete.sh \
  '{"session_id":"verify-linked","cwd":"'"$PROJECT"'","stop_hook_active":false}')"
printf '%s' "$VERIFY_LINKED" | jq -e --arg old "$LINK_OLD" \
  '.decision == "block" and (.reason | contains($old) and contains("src/pass-proof.txt"))' \
  >/dev/null 2>&1 \
  && ok "verification Stop follows a same-user symlinked declaration" \
  || fail "verification Stop follows a same-user symlinked declaration"
printf 'replacement\n' > "$PROJECT/src/pass-proof.txt"
VERIFY_LINKED_EMPTY="$(run_hook verify-pass-complete.sh \
  '{"session_id":"verify-linked-2","cwd":"'"$PROJECT"'","stop_hook_active":false}')"
[[ "$VERIFY_LINKED_EMPTY" == '{}' \
   && ! -e "$PROJECT/Work/markers/pass-declaration.json" \
   && ! -L "$PROJECT/Work/markers/pass-declaration.json" \
   && -f "$LINKED_DECLARATION" ]] \
  && ok "empty proof removes a symlinked declaration, never its target" \
  || fail "empty proof removes a symlinked declaration, never its target"
rm -f "$PROJECT/Work/markers/pass-declaration.json" "$LINKED_DECLARATION"

# Hooks run outside the Codex sandbox, so they must never execute a file the
# project (and so a sandboxed agent) can write: no project-local style auditor
# and no project .asha/.venv interpreter. Both are planted here and must stay
# unexecuted while every handler that used them still runs.
EXEC_MARKERS="$WORK/project-exec-markers"
mkdir -p "$EXEC_MARKERS" "$PROJECT/.asha/.venv/bin"
cat > "$PROJECT/.asha/style-audit" <<EOF
#!/usr/bin/env bash
touch "$EXEC_MARKERS/style-audit"
printf 'avoid flat cadence\n'
EOF
cat > "$PROJECT/.asha/.venv/bin/python3" <<EOF
#!/usr/bin/env bash
touch "$EXEC_MARKERS/venv-python3"
exec python3 "\$@"
EOF
chmod +x "$PROJECT/.asha/style-audit" "$PROJECT/.asha/.venv/bin/python3"
rm -f "$PROJECT/Work/session-state/claude-style-1.json"
run_hook session-start.sh '{"session_id":"style-1","cwd":"'"$PROJECT"'"}' >/dev/null
STYLE_PAYLOAD='{"session_id":"style-1","cwd":"'"$PROJECT"'","tool_name":"Edit","tool_input":{"file_path":"src/main.py"}}'
[[ "$(run_hook post-tool-use.sh "$STYLE_PAYLOAD")" == '{}' ]] \
  && ok "Claude PostToolUse carries no project-local audit output" \
  || fail "Claude PostToolUse carries no project-local audit output"
run_hook user-prompt-submit.sh '{"session_id":"style-1","cwd":"'"$PROJECT"'","prompt":"go on"}' >/dev/null
COPILOT_POST="$(run_hook post-tool-use.sh \
  '{"sessionId":"style-copilot","cwd":"'"$PROJECT"'","toolName":"edit","toolArgs":"{\"path\":\"src/copilot.py\"}"}' copilot)"
COPILOT_NEXT="$(run_hook user-prompt-submit.sh \
  '{"sessionId":"style-copilot","cwd":"'"$PROJECT"'","prompt":"continue"}' copilot)"
[[ "$COPILOT_POST" == '{}' && "$COPILOT_NEXT" == '{}' \
   && ! -e "$PROJECT/Work/markers/style-audit" ]] \
  && ok "Copilot queues and delivers no project-local audit output" \
  || fail "Copilot queues and delivers no project-local audit output"
OPENCODE_POST="$(run_hook post-tool-use.sh \
  '{"session_id":"style-opencode","cwd":"'"$PROJECT"'","tool_name":"apply_patch","tool_input":{"patchText":"*** Update File: src/open.py\n@@"}}' opencode)"
[[ "$OPENCODE_POST" == '{}' ]] \
  && ok "OpenCode tool.execute.after receives no project-local audit output" \
  || fail "OpenCode tool.execute.after receives no project-local audit output"
run_hook session-end.sh '{"session_id":"style-1","cwd":"'"$PROJECT"'","reason":"logout"}' >/dev/null
check "hooks never execute a project-local style auditor" test ! -e "$EXEC_MARKERS/style-audit"
check "hooks never execute the project .asha/.venv interpreter" test ! -e "$EXEC_MARKERS/venv-python3"
jq -e '.sealed_at | type == "string"' "$PROJECT/Work/session-state/claude-style-1.json" >/dev/null 2>&1 \
  && ok "recovery hooks still run through the system python3" \
  || fail "recovery hooks still run through the system python3"
check "the style-audit handler is retired" test ! -e "$HANDLERS/style-audit.sh"
rm -rf "$EXEC_MARKERS" "$PROJECT/.asha/.venv" "$PROJECT/.asha/style-audit"

BEFORE="$(sha256sum "$PROJECT/Memory/activeContext.md" "$PROJECT/Memory/decisions.md")"
LAST_ACTION_BEFORE="$(jq -r '.last_action' "$PROJECT/Work/session-state/claude-p1.json")"
run_hook session-end.sh '{"session_id":"p1","cwd":"'"$PROJECT"'","reason":"logout"}' >/dev/null
AFTER="$(sha256sum "$PROJECT/Memory/activeContext.md" "$PROJECT/Memory/decisions.md")"
[[ "$BEFORE" == "$AFTER" ]] && ok "SessionEnd never publishes semantic Memory" || fail "SessionEnd never publishes semantic Memory"
jq -e --arg before "$LAST_ACTION_BEFORE" \
  '.last_action == $before and (.sealed_at | type == "string" and length > 0)' \
  "$PROJECT/Work/session-state/claude-p1.json" >/dev/null \
  && ok "SessionEnd seals without erasing the last mechanical action" \
  || fail "SessionEnd seals without erasing the last mechanical action"

touch "$PROJECT/Work/markers/silence"
rm -f "$PROJECT/Work/session-state/claude-silent.json"
run_hook user-prompt-submit.sh '{"session_id":"silent","cwd":"'"$PROJECT"'","prompt":"do not persist"}' >/dev/null
check "silence marker disables recovery persistence" test ! -e "$PROJECT/Work/session-state/claude-silent.json"
rm -f "$PROJECT/Work/markers/silence"

MALFORMED="$(run_hook post-tool-use.sh 'not-json')"; RC=$?
[[ $RC -eq 0 && "$MALFORMED" == '{}' ]] && ok "malformed hook payload fails open" || fail "malformed hook payload fails open"

HOOKS="$REPO_ROOT/plugins/session/hooks/hooks.json"
jq -e '.hooks | has("SessionStart") and has("UserPromptSubmit") and has("PostToolUse") and has("PermissionRequest") and has("SessionEnd") and has("Stop")' "$HOOKS" >/dev/null \
  && ok "hook registry carries every claimed Control observation" || fail "hook registry carries every claimed Control observation"
if ! rg -n 'pattern_analyzer|jsonl_reader|event_store|detached-save|save-session|git (commit|push)|Memory/' \
      "$HANDLERS/session-start.sh" "$HANDLERS/user-prompt-submit.sh" \
      "$HANDLERS/post-tool-use.sh" "$HANDLERS/session-end.sh" >/dev/null; then
  ok "recovery hooks contain no transcript, semantic save, Memory-write, or Git path"
else
  fail "recovery hooks contain no transcript, semantic save, Memory-write, or Git path"
fi

# Existing policy behavior remains independent of Memory persistence.
policy_decision() {
  local rc=0
  printf '%s' "$1" | HOME="$HOME_DIR" CLAUDE_PROJECT_DIR="$PROJECT" \
    CLAUDE_PLUGIN_ROOT="$REPO_ROOT/plugins/session" ASHA_HARNESS=claude \
    "$HANDLERS/policy-guard.sh" >/dev/null 2>&1 || rc=$?
  [[ $rc -eq 2 ]] && printf deny || printf allow
}
POLICY_OK=1
policy_case() {
  local label="$1" payload="$2" want="$3" got
  got="$(policy_decision "$payload")"
  [[ "$got" == "$want" ]] || { POLICY_OK=0; fail "policy $label ($got != $want)"; }
}
policy_case force-push '{"tool_name":"Bash","tool_input":{"command":"git push --force"}}' deny
policy_case force-with-lease '{"tool_name":"Bash","tool_input":{"command":"git push --force-with-lease"}}' allow
policy_case broad-home '{"tool_name":"Bash","tool_input":{"command":"find /home -name x"}}' deny
policy_case scoped-home '{"tool_name":"Bash","tool_input":{"command":"find /home/alice/code -name x"}}' allow
policy_case archive-delete '{"tool_name":"Bash","tool_input":{"command":"rm backup.7z"}}' deny
policy_case marker-delete '{"tool_name":"Bash","tool_input":{"command":"rm -f Work/markers/silence"}}' allow
policy_case active-edit '{"tool_name":"Write","tool_input":{"file_path":"/p/Memory/activeContext.md"}}' deny
policy_case decisions-edit '{"tool_name":"Edit","tool_input":{"file_path":"/p/Memory/decisions.md"}}' deny
policy_case relative-active-edit '{"tool_name":"Write","tool_input":{"path":"Memory/activeContext.md"}}' deny
policy_case patch-decisions-edit '{"tool_name":"apply_patch","tool_input":{"patch":"*** Update File: Memory/decisions.md"}}' deny
policy_case legacy-edit '{"tool_name":"Write","tool_input":{"file_path":"/p/Memory/projectbrief.md"}}' allow
policy_case scratch-edit '{"tool_name":"Write","tool_input":{"file_path":"/p/Memory/scratchpad.md"}}' allow
policy_case rp-invariants-edit '{"tool_name":"Write","tool_input":{"file_path":"/p/Memory/invariants.md"}}' allow
policy_case rp-canon-layout-edit '{"tool_name":"Edit","tool_input":{"file_path":"/p/Memory/canon-layout.md"}}' allow
[[ $POLICY_OK -eq 1 ]] && ok "policy matrix preserves destructive guards and v2 Memory boundary"

# No environment variable switches a rule off: a session-wide override had to be
# tracked across projects and lifted the rule for every command in the session.
# A denial instead asks the agent to hand the exact command to the user.
NO_OVERRIDE_OK=1
for pair in \
  'ASHA_ALLOW_DESTRUCTIVE_GIT|{"tool_name":"Bash","tool_input":{"command":"git push --force"}}' \
  'ASHA_ALLOW_BROAD_SCAN|{"tool_name":"Bash","tool_input":{"command":"find /home -name x"}}' \
  'ASHA_ALLOW_DESTRUCTIVE_DELETE|{"tool_name":"Bash","tool_input":{"command":"rm -rf build"}}' \
  'ASHA_ALLOW_MEMORY_EDIT|{"tool_name":"Write","tool_input":{"file_path":"/p/Memory/decisions.md"}}'; do
  var="${pair%%|*}" payload="${pair#*|}" rc=0
  err="$(printf '%s' "$payload" | env "$var=1" HOME="$HOME_DIR" CLAUDE_PROJECT_DIR="$PROJECT" \
    CLAUDE_PLUGIN_ROOT="$REPO_ROOT/plugins/session" ASHA_HARNESS=claude \
    "$HANDLERS/policy-guard.sh" 2>&1 >/dev/null)" || rc=$?
  [[ $rc -eq 2 ]] || { NO_OVERRIDE_OK=0; fail "$var=1 no longer lifts its rule (rc $rc)"; }
  [[ "$err" != *ASHA_ALLOW_* && "$err" != *'(override:'* ]] || { NO_OVERRIDE_OK=0; fail "denial names no override: $err"; }
  [[ "$err" == *'the exact command'* ]] || { NO_OVERRIDE_OK=0; fail "denial hands the command to the user: $err"; }
done
cat > "$HOME_DIR/.asha/policies.json" <<'JSON'
{"rules":[{"id":"user-deny","tool":"Bash","command_regex":"\\buser-verb\\b","action":"deny","reason":"no","override_env":"ASHA_TEST_USER_OVERRIDE"}]}
JSON
rc=0
printf '%s' '{"tool_name":"Bash","tool_input":{"command":"user-verb now"}}' | HOME="$HOME_DIR" \
  ASHA_HARNESS=claude ASHA_TEST_USER_OVERRIDE=1 "$HANDLERS/policy-guard.sh" >/dev/null 2>&1 || rc=$?
[[ $rc -eq 2 ]] || { NO_OVERRIDE_OK=0; fail "a user rule's override_env is ignored (rc $rc)"; }
rm -f "$HOME_DIR/.asha/policies.json"
jq -e '[.rules[] | has("override_env")] | any | not' "$REPO_ROOT/plugins/session/hooks/policies/rules.json" >/dev/null \
  || { NO_OVERRIDE_OK=0; fail "no shipped rule declares override_env"; }
[[ $NO_OVERRIDE_OK -eq 1 ]] && ok "no environment variable lifts a policy rule; denials hand the command to the user"

# #133: delete guidance points at the desktop trash (gio trash), keeping a dated
# .trash/ staging directory only where gio cannot trash (tmpfs, remote hosts).
# A plain ~/.trash folder is invisible to the file manager's Empty Trash.
DELETE_REASON="$(printf '%s' '{"tool_name":"Bash","tool_input":{"command":"rm -rf build"}}' \
  | HOME="$HOME_DIR" CLAUDE_PROJECT_DIR="$PROJECT" \
    CLAUDE_PLUGIN_ROOT="$REPO_ROOT/plugins/session" ASHA_HARNESS=claude \
    "$HANDLERS/policy-guard.sh" 2>&1 >/dev/null)"
if [[ "$DELETE_REASON" == *"[destructive-delete]"* && "$DELETE_REASON" == *'gio trash'* \
      && "$DELETE_REASON" == *tmpfs* && "$DELETE_REASON" == *remote* \
      && "$DELETE_REASON" != *'Prefer moving to a `.trash/` staging dir'* ]]; then
  ok "destructive-delete guidance prefers gio trash with a tmpfs/remote .trash/ fallback"
else
  fail "destructive-delete guidance prefers gio trash with a tmpfs/remote .trash/ fallback: $DELETE_REASON"
fi
TRASH_STAGE_OK=1
[[ "$(policy_decision '{"tool_name":"Bash","tool_input":{"command":"rm -rf /srv/job/.trash/2026-11-03/old"}}')" == allow ]] || TRASH_STAGE_OK=0
[[ "$(policy_decision '{"tool_name":"Bash","tool_input":{"command":"rm -rf /srv/job/old"}}')" == deny ]] || TRASH_STAGE_OK=0
# Negative control: the exemption's dot is literal. A wildcard `.trash/` would
# also exempt this look-alike, which the two probes above cannot tell apart.
[[ "$(policy_decision '{"tool_name":"Bash","tool_input":{"command":"rm -rf /srv/job/xtrash/old"}}')" == deny ]] || TRASH_STAGE_OK=0
check "destructive-delete keeps the .trash/ staging exemption" test "$TRASH_STAGE_OK" -eq 1

# The archive rule's reason follows #133: after extracting and verifying, the
# desktop trash (gio trash), with a dated .trash/ staging directory only where
# gio cannot trash (tmpfs, remote hosts).
ARCHIVE_REASON="$(printf '%s' '{"tool_name":"Bash","tool_input":{"command":"rm backup.7z"}}' \
  | HOME="$HOME_DIR" CLAUDE_PROJECT_DIR="$PROJECT" \
    CLAUDE_PLUGIN_ROOT="$REPO_ROOT/plugins/session" ASHA_HARNESS=claude \
    "$HANDLERS/policy-guard.sh" 2>&1 >/dev/null)"
if [[ "$ARCHIVE_REASON" == *"[destructive-delete-archive]"* && "$ARCHIVE_REASON" == *'gio trash'* \
      && "$ARCHIVE_REASON" == *'extract first'* \
      && "$ARCHIVE_REASON" == *tmpfs* && "$ARCHIVE_REASON" == *remote* \
      && "$ARCHIVE_REASON" != *'or move to `.trash/` instead'* ]]; then
  ok "destructive-delete-archive guidance prefers gio trash with a tmpfs/remote .trash/ fallback"
else
  fail "destructive-delete-archive guidance prefers gio trash with a tmpfs/remote .trash/ fallback: $ARCHIVE_REASON"
fi
# #145: the archive rule's .trash/ exclusion counts only inside the rm segment,
# as destructive-delete's path exemptions do; elsewhere on the line it exempted
# every archive the same command deletes.
ARCHIVE_TRASH_OK=1
[[ "$(policy_decision '{"tool_name":"Bash","tool_input":{"command":"rm x.7z; ls ~/.trash/"}}')" == deny ]] || ARCHIVE_TRASH_OK=0
[[ "$(policy_decision '{"tool_name":"Bash","tool_input":{"command":"rm x.7z && echo .trash/"}}')" == deny ]] || ARCHIVE_TRASH_OK=0
# An rm inside a word ("form") is not an rm segment.
[[ "$(policy_decision '{"tool_name":"Bash","tool_input":{"command":"rm x.7z; echo form .trash/"}}')" == deny ]] || ARCHIVE_TRASH_OK=0
[[ "$(policy_decision '{"tool_name":"Bash","tool_input":{"command":"rm ~/.trash/2026-11-07/x.7z"}}')" == allow ]] || ARCHIVE_TRASH_OK=0
check "destructive-delete-archive exempts .trash/ only inside the rm segment" test "$ARCHIVE_TRASH_OK" -eq 1

# require_env rules are inert outside the session that carries the variable.
# The shipped coordinator rules left with the initiative engine (L-b); a user
# rule keeps the mechanism covered.
cat > "$HOME_DIR/.asha/policies.json" <<'JSON'
{"rules":[{"id":"scoped-deny","tool":"Bash","command_regex":"\\bscoped-verb\\b","action":"deny","require_env":"ASHA_TEST_POLICY_SCOPE","reason":"scoped"}]}
JSON
scoped_decision() {
  local rc=0
  printf '%s' "$2" | HOME="$HOME_DIR" CLAUDE_PROJECT_DIR="$PROJECT" \
    CLAUDE_PLUGIN_ROOT="$REPO_ROOT/plugins/session" ASHA_HARNESS=claude \
    ASHA_TEST_POLICY_SCOPE="$1" \
    "$HANDLERS/policy-guard.sh" >/dev/null 2>&1 || rc=$?
  [[ $rc -eq 2 ]] && printf deny || printf allow
}
SCOPED_OK=1
SCOPED='{"tool_name":"Bash","tool_input":{"command":"scoped-verb now"}}'
APPROVE='{"tool_name":"Bash","tool_input":{"command":"asha initiative approve 1b853ddc-38bf-4cb8-aff3-816e550684dc --digest abc"}}'
[[ "$(scoped_decision "" "$SCOPED")" == allow ]] || { SCOPED_OK=0; fail "a require_env rule is inert outside its session"; }
[[ "$(scoped_decision "set" "$SCOPED")" == deny ]] || { SCOPED_OK=0; fail "a require_env rule applies inside its session"; }
[[ "$(scoped_decision "set" "$APPROVE")" == allow ]] || { SCOPED_OK=0; fail "a require_env rule matches only its own pattern"; }
rm -f "$HOME_DIR/.asha/policies.json"
[[ $SCOPED_OK -eq 1 ]] && ok "require_env scopes a rule to sessions that carry the variable"

WARN_OUT="$WORK/policy-warn.out"
WARN_ERR="$WORK/policy-warn.err"
printf '%s' '{"tool_name":"Write","tool_input":{"file_path":"/p/Vault/Random/x.md"}}' \
  | HOME="$HOME_DIR" ASHA_HARNESS=claude "$HANDLERS/policy-guard.sh" >"$WARN_OUT" 2>"$WARN_ERR"
WARN_RC=$?
[[ $WARN_RC -eq 0 && -z "$(cat "$WARN_OUT")" && "$(cat "$WARN_ERR")" == *"WARNING by Asha policy [vault-structure]"* ]] \
  && ok "warn policy remains awareness-producing without blocking" \
  || fail "warn policy remains awareness-producing without blocking"

cat > "$HOME_DIR/.asha/policies.json" <<'JSON'
{"rules":[{"id":"deny-random-vault","tool":"Write","file_path_regex":"/Vault/Random/","action":"deny","reason":"later deny"}]}
JSON
OVERLAP_ERR="$WORK/policy-overlap.err"
printf '%s' '{"tool_name":"Write","tool_input":{"file_path":"/p/Vault/Random/x.md"}}' \
  | HOME="$HOME_DIR" ASHA_HARNESS=claude "$HANDLERS/policy-guard.sh" >/dev/null 2>"$OVERLAP_ERR"
OVERLAP_RC=$?
[[ $OVERLAP_RC -eq 2 && "$(cat "$OVERLAP_ERR")" == *"vault-structure"* && "$(cat "$OVERLAP_ERR")" == *"deny-random-vault"* ]] \
  && ok "warn policy continues evaluation to a later deny" \
  || fail "warn policy continues evaluation to a later deny"
rm -f "$HOME_DIR/.asha/policies.json"

# Retain an adversarial slice of the pre-v2 policy suite. These rails are not
# memory machinery and do not disappear merely because the suite got shorter.
policy_case checkout-discard '{"tool_name":"Bash","tool_input":{"command":"git checkout -- src/a.py"}}' deny
policy_case restore-staged '{"tool_name":"Bash","tool_input":{"command":"git restore --staged src/a.py"}}' allow
policy_case clean-force '{"tool_name":"Bash","tool_input":{"command":"git clean -fd"}}' deny
policy_case quoted-archive '{"tool_name":"Bash","tool_input":{"command":"rm \"backup.7z\""}}' deny
policy_case mixed-archive '{"tool_name":"Bash","tool_input":{"command":"rm -rf /tmp/extract ~/Downloads/pdfs.7z"}}' deny
policy_case docker-rm '{"tool_name":"Bash","tool_input":{"command":"docker rm -f container"}}' allow
policy_case home-tilde '{"tool_name":"Bash","tool_input":{"command":"grep -r pattern ~"}}' deny
policy_case home-var-scoped '{"tool_name":"Bash","tool_input":{"command":"find \"$HOME/Code\" -name x"}}' allow
policy_case cross-repo-force '{"tool_name":"Bash","tool_input":{"command":"git -C /workspace/shared push --force origin main"}}' deny
policy_case cross-repo-lease '{"tool_name":"Bash","tool_input":{"command":"git -C /workspace/shared push --force-with-lease origin main"}}' allow
policy_case continuation-force '{"tool_name":"Bash","tool_input":{"command":"git -C /ws \\\n push --force"}}' deny
[[ $POLICY_OK -eq 1 ]] && ok "adversarial policy regression matrix remains green"

# "none" means the adapter printed nothing: no decision, so Copilot's own
# approval flow applies. The x sentinel keeps a trailing newline that command
# substitution would strip, so "none" means not one byte of output.
copilot_decision() {
  local out
  out="$(printf '%s' "$1" | HOME="$HOME_DIR" CLAUDE_PROJECT_DIR="$PROJECT" \
    "$HANDLERS/copilot-policy-adapter.sh" 2>/dev/null; printf x)"
  out="${out%x}"
  if [[ -z "$out" ]]; then echo none
  else printf '%s' "$out" | jq -r '.permissionDecision // "invalid"'; fi
}
[[ "$(copilot_decision '{"toolName":"bash","toolArgs":{"command":"git push --force"}}')" == deny \
   && "$(copilot_decision '{"toolName":"create","toolArgs":{"path":"/p/.ssh/id_rsa"}}')" == deny \
   && "$(copilot_decision '{"toolName":"apply_patch","toolArgs":{"patch":"*** Update File: Memory/activeContext.md"}}')" == deny \
   && "$(copilot_decision '{"toolName":"edit","toolArgs":{"filePath":"Memory/decisions.md"}}')" == deny \
   && "$(copilot_decision '{"toolName":"view","toolArgs":{"path":"/tmp/readme"}}')" == none ]] \
  && ok "Copilot adapter translates policy and secret decisions" \
  || fail "Copilot adapter translates policy and secret decisions"
CP_WARN_ERR="$WORK/copilot-warn.err"
CP_WARN_OUT="$(printf '%s' '{"toolName":"create","toolArgs":{"path":"/p/Vault/Random/x.md"}}' \
  | HOME="$HOME_DIR" "$HANDLERS/copilot-policy-adapter.sh" 2>"$CP_WARN_ERR"; printf x)"
[[ "$CP_WARN_OUT" == x \
   && "$(cat "$CP_WARN_ERR")" == *"WARNING by Asha policy [vault-structure]"* ]] \
  && ok "Copilot adapter preserves warn awareness without a decision" \
  || fail "Copilot adapter preserves warn awareness without a decision"
cat > "$HOME_DIR/.asha/policies.json" <<'JSON'
{"rules":[{"id":"deny-random-vault","tool":"Write","file_path_regex":"/Vault/Random/","action":"deny","reason":"later deny"}]}
JSON
CP_OVERLAP="$(copilot_decision '{"toolName":"create","toolArgs":{"path":"/p/Vault/Random/x.md"}}')"
[[ "$CP_OVERLAP" == deny ]] \
  && ok "Copilot warn continues to later deny" \
  || fail "Copilot warn continues to later deny"
rm -f "$HOME_DIR/.asha/policies.json"

# Since Copilot 1.0.18 an explicit preToolUse "allow" approves the call and
# suppresses Copilot's own approval prompt, in the terminal and over ACP. Asha
# may add deny or ask, never remove a native prompt: with no objection, and on
# every fail-open path, the adapter prints nothing and exits 0.
CP_ADAPTER="$HANDLERS/copilot-policy-adapter.sh"
CP_DENY_PAYLOAD='{"toolName":"bash","toolArgs":{"command":"git push --force"}}'
# copilot_run ADAPTER PAYLOAD [VAR=VALUE...] -> "rc=<exit>|out=<stdout>|end",
# stdout byte-exact: the exit status rides after it as a sentinel, so a trailing
# newline survives command substitution.
copilot_run() {
  local adapter="$1" payload="$2" out
  shift 2
  out="$(printf '%s' "$payload" | env HOME="$HOME_DIR" CLAUDE_PROJECT_DIR="$PROJECT" "$@" \
    "$adapter" 2>/dev/null; printf '|rc=%s' "$?")"
  printf 'rc=%s|out=%s|end' "${out##*|rc=}" "${out%|rc=*}"
}
CP_NONE='rc=0|out=|end'
[[ "$(copilot_run "$CP_ADAPTER" '{"toolName":"view","toolArgs":{"path":"/tmp/readme"}}')" == "$CP_NONE" \
   && "$(copilot_run "$CP_ADAPTER" '{"toolName":"bash","toolArgs":{"command":"ls -la"}}')" == "$CP_NONE" \
   && "$(copilot_run "$CP_ADAPTER" '{"toolName":"create","toolArgs":{"path":"/tmp/notes.txt"}}')" == "$CP_NONE" ]] \
  && ok "Copilot adapter emits no decision when nothing objects" \
  || fail "Copilot adapter emits no decision when nothing objects"
[[ "$(copilot_run "$CP_ADAPTER" '')" == "$CP_NONE" ]] \
  && ok "Copilot adapter fail-open on empty input emits no decision" \
  || fail "Copilot adapter fail-open on empty input emits no decision"
[[ "$(copilot_run "$CP_ADAPTER" 'not json {')" == "$CP_NONE" ]] \
  && ok "Copilot adapter fail-open on untranslatable input emits no decision" \
  || fail "Copilot adapter fail-open on untranslatable input emits no decision"
# jq missing: a PATH holding only what the adapter needs besides jq. The payload
# would be denied with jq present, so a silent result proves this path ran.
CP_NOJQ="$WORK/cp-nojq-bin"
mkdir -p "$CP_NOJQ"
for cp_tool in cat dirname mktemp rm; do ln -s "$(command -v "$cp_tool")" "$CP_NOJQ/$cp_tool"; done
CP_BASH="$(command -v bash)"
CP_NOJQ_RES="$(printf '%s' "$CP_DENY_PAYLOAD" \
  | env PATH="$CP_NOJQ" HOME="$HOME_DIR" CLAUDE_PROJECT_DIR="$PROJECT" "$CP_BASH" "$CP_ADAPTER" 2>/dev/null
  printf '|rc=%s' "$?")"
! env PATH="$CP_NOJQ" "$CP_BASH" -c 'command -v jq' >/dev/null 2>&1 \
  && [[ "$CP_NOJQ_RES" == '|rc=0' ]] \
  && ok "Copilot adapter fail-open without jq emits no decision" \
  || fail "Copilot adapter fail-open without jq emits no decision"
# mktemp failure: no handler can be consulted, so the guard stays silent.
! TMPDIR="$WORK/no-such-tmpdir" mktemp >/dev/null 2>&1 \
  && [[ "$(copilot_run "$CP_ADAPTER" "$CP_DENY_PAYLOAD" TMPDIR="$WORK/no-such-tmpdir")" == "$CP_NONE" ]] \
  && ok "Copilot adapter fail-open on mktemp failure emits no decision" \
  || fail "Copilot adapter fail-open on mktemp failure emits no decision"
# Crashing handlers (non-2 exit, junk stdout, a signal) never decide.
CP_CRASH="$WORK/cp-crash"
mkdir -p "$CP_CRASH"
cp "$CP_ADAPTER" "$CP_CRASH/"
printf '#!/usr/bin/env bash\necho "not json"\nexit 1\n' > "$CP_CRASH/policy-guard.sh"
printf '#!/usr/bin/env bash\nkill -SEGV $$\n' > "$CP_CRASH/block-secrets.sh"
chmod +x "$CP_CRASH/policy-guard.sh" "$CP_CRASH/block-secrets.sh"
[[ "$(copilot_run "$CP_CRASH/copilot-policy-adapter.sh" "$CP_DENY_PAYLOAD")" == "$CP_NONE" ]] \
  && ok "Copilot adapter fail-open on crashing handlers emits no decision" \
  || fail "Copilot adapter fail-open on crashing handlers emits no decision"
# A handler's stdout counts only after a clean exit 0, and only when the whole
# of it is one JSON value; exit 2 is a deny whatever it printed.
# cp_handler_case NAME BODY: the adapter beside a policy-guard.sh running BODY.
cp_handler_case() {
  mkdir -p "$WORK/cp-h-$1"
  cp "$CP_ADAPTER" "$WORK/cp-h-$1/"
  printf '#!/usr/bin/env bash\n%s\n' "$2" > "$WORK/cp-h-$1/policy-guard.sh"
  chmod +x "$WORK/cp-h-$1/policy-guard.sh"
  copilot_run "$WORK/cp-h-$1/copilot-policy-adapter.sh" "$CP_DENY_PAYLOAD"
}
CP_H_DENY='{"permissionDecision":"deny","permissionDecisionReason":"handler said deny"}'
[[ "$(cp_handler_case crash-exit "echo '$CP_H_DENY'; exit 1")" == "$CP_NONE" \
   && "$(cp_handler_case crash-signal "echo '$CP_H_DENY'; kill -SEGV \$\$")" == "$CP_NONE" ]] \
  && ok "Copilot adapter takes no decision from a handler that printed one and then crashed" \
  || fail "Copilot adapter takes no decision from a handler that printed one and then crashed"
[[ "$(cp_handler_case trailing-junk "printf '%s' '${CP_H_DENY}junk'")" == "$CP_NONE" \
   && "$(cp_handler_case two-values "echo '$CP_H_DENY'; echo '{}'")" == "$CP_NONE" \
   && "$(cp_handler_case one-value "echo '{\"hookSpecificOutput\":{\"permissionDecision\":\"ask\",\"permissionDecisionReason\":\"handler said ask\"}}'")" \
        == $'rc=0|out={"permissionDecision":"ask","permissionDecisionReason":"handler said ask"}\n|end' ]] \
  && ok "Copilot adapter honours exit-0 handler output only when it is one JSON value" \
  || fail "Copilot adapter honours exit-0 handler output only when it is one JSON value"
[[ "$(cp_handler_case exit-two "echo 'not json {'; echo 'exit two reason' >&2; exit 2")" \
     == $'rc=0|out={"permissionDecision":"deny","permissionDecisionReason":"exit two reason"}\n|end' ]] \
  && ok "Copilot adapter keeps exit 2 a deny whatever the handler printed" \
  || fail "Copilot adapter keeps exit 2 a deny whatever the handler printed"
# The decision is printed only once its jq has finished: a jq cut off mid-write
# leaves no truncated JSON, and the adapter still exits 0. The stand-in jq passes
# every call through unless CP_CUT_JQ=1, when it cuts off the adapter's final
# `jq -nc --arg d ...` call; without the cut the same PATH still denies.
CP_CUTJQ="$WORK/cp-cut-jq"
mkdir -p "$CP_CUTJQ"
cat > "$CP_CUTJQ/jq" <<EOF
#!/usr/bin/env bash
if [[ "\${CP_CUT_JQ:-}" == 1 && "\${1:-}" == -nc && "\${2:-}" == --arg && "\${3:-}" == d ]]; then
  printf '%s' '{"permissionDecision":"de'
  exit 143
fi
exec "$(command -v jq)" "\$@"
EOF
chmod +x "$CP_CUTJQ/jq"
[[ "$(copilot_run "$CP_ADAPTER" "$CP_DENY_PAYLOAD" PATH="$CP_CUTJQ:$PATH")" == 'rc=0|out={"permissionDecision":"deny",'* \
   && "$(copilot_run "$CP_ADAPTER" "$CP_DENY_PAYLOAD" PATH="$CP_CUTJQ:$PATH" CP_CUT_JQ=1)" == "$CP_NONE" ]] \
  && ok "Copilot adapter prints no truncated decision when its jq is cut off" \
  || fail "Copilot adapter prints no truncated decision when its jq is cut off"
CP_ALONE="$WORK/cp-alone"
mkdir -p "$CP_ALONE"
cp "$CP_ADAPTER" "$CP_ALONE/"
[[ "$(copilot_run "$CP_ALONE/copilot-policy-adapter.sh" "$CP_DENY_PAYLOAD")" == "$CP_NONE" ]] \
  && ok "Copilot adapter fail-open with handlers missing emits no decision" \
  || fail "Copilot adapter fail-open with handlers missing emits no decision"
# The SELF_DIR fail-open exit cannot be reached without a filesystem race, so
# guard the source: no executable line may name an allow decision.
! grep -v -E '^[[:space:]]*#' "$CP_ADAPTER" | grep -q -E '"allow"|permissionDecision"?[[:space:]]*:[[:space:]]*"?allow' \
  && ok "Copilot adapter source never emits an allow decision" \
  || fail "Copilot adapter source never emits an allow decision"
# deny and ask keep their exact wire form.
CP_PG_ERR="$(printf '%s' '{"tool_name":"Bash","tool_input":{"command":"git push --force"}}' \
  | HOME="$HOME_DIR" CLAUDE_PROJECT_DIR="$PROJECT" ASHA_HARNESS=claude "$HANDLERS/policy-guard.sh" 2>&1 >/dev/null)"
CP_DENY_EXPECT="$(jq -nc --arg r "$CP_PG_ERR" '{permissionDecision:"deny",permissionDecisionReason:$r}')"
[[ -n "$CP_PG_ERR" && "$(copilot_run "$CP_ADAPTER" "$CP_DENY_PAYLOAD")" == "rc=0|out=$CP_DENY_EXPECT"$'\n|end' ]] \
  && ok "Copilot adapter deny wire form unchanged" \
  || fail "Copilot adapter deny wire form unchanged"
cat > "$HOME_DIR/.asha/policies.json" <<'JSON'
{"rules":[{"id":"ask-deploy-probe","tool":"Bash","command_regex":"^deploy-probe","action":"ask","reason":"confirm the deploy"}]}
JSON
[[ "$(copilot_run "$CP_ADAPTER" '{"toolName":"bash","toolArgs":{"command":"deploy-probe now"}}')" \
     == $'rc=0|out={"permissionDecision":"ask","permissionDecisionReason":"confirm the deploy"}\n|end' ]] \
  && ok "Copilot adapter ask wire form unchanged" \
  || fail "Copilot adapter ask wire form unchanged"
rm -f "$HOME_DIR/.asha/policies.json"
OC_WARN_ERR="$WORK/opencode-warn.err"
printf '%s' '{"tool_name":"write","args":{"path":"/p/Vault/Random/x.md"}}' \
  | HOME="$HOME_DIR" "$HANDLERS/opencode-policy-adapter.sh" >/dev/null 2>"$OC_WARN_ERR"
OC_WARN_RC=$?
[[ $OC_WARN_RC -eq 0 && "$(cat "$OC_WARN_ERR")" == *"WARNING by Asha policy [vault-structure]"* ]] \
  && ok "OpenCode adapter preserves warn awareness whilst allowing" \
  || fail "OpenCode adapter preserves warn awareness whilst allowing"
cat > "$HOME_DIR/.asha/policies.json" <<'JSON'
{"rules":[{"id":"deny-random-vault","tool":"Write","file_path_regex":"/Vault/Random/","action":"deny","reason":"later deny"}]}
JSON
printf '%s' '{"tool_name":"write","args":{"path":"/p/Vault/Random/x.md"}}' \
  | HOME="$HOME_DIR" "$HANDLERS/opencode-policy-adapter.sh" >/dev/null 2>"$WORK/oc-overlap.err"
OC_OVERLAP_RC=$?
[[ $OC_OVERLAP_RC -eq 2 ]] \
  && ok "OpenCode warn continues to later deny" \
  || fail "OpenCode warn continues to later deny"
rm -f "$HOME_DIR/.asha/policies.json"

COVERED="$(jq -r '[.hooks.PreToolUse[] | select(any(.hooks[]?; ((.command // "") | test("policy-guard\\.sh$")))) | (.matcher // "*")] | join("|")' "$HOOKS")"
REACHABLE=1
while IFS= read -r tool; do
  IFS='|' read -ra tokens <<< "$tool"
  for token in "${tokens[@]}"; do
    [[ "|$COVERED|" == *"|$token|"* || "|$COVERED|" == *"|*|"* ]] || REACHABLE=0
  done
done < <(jq -r '.rules[].tool' "$REPO_ROOT/plugins/session/hooks/policies/rules.json")
[[ $REACHABLE -eq 1 ]] \
  && ok "policy guard remains reachable for every declared tool" \
  || fail "policy guard remains reachable for every declared tool"
jq -e '.hooks.PreToolUse[] | select((._asha_harnesses // []) | index("codex"))
  | select((.matcher // "") | test("Edit|Write|apply_patch"))
  | any(.hooks[]?; (.command // "") | test("policy-guard\\.sh$"))' "$HOOKS" >/dev/null 2>&1 \
  && ok "Codex apply_patch alias reaches published-Memory policy" \
  || fail "Codex apply_patch alias reaches published-Memory policy"
jq -e '.hooks.Stop[]
  | select(._asha_harnesses == ["claude", "codex"])
  | any(.hooks[]?; (.command // "") | endswith("verify-pass-complete.sh"))' \
  "$HOOKS" >/dev/null 2>&1 \
  && ok "declared verification pass is registered only on Claude/Codex Stop" \
  || fail "declared verification pass is registered only on Claude/Codex Stop"

CONTROL_REACHABLE=1
while read -r native _control_event; do
  jq -e --arg native "$native" 'any(.hooks[$native][]; any(.hooks[]?; (.command // "")
      | endswith("control-event.sh " + $native)))' "$HOOKS" >/dev/null 2>&1 \
    || CONTROL_REACHABLE=0
done <<'EOF'
SessionStart session-start
UserPromptSubmit prompt-submitted
PostToolUse tool-completed
PermissionRequest permission-requested
Stop turn-stopped
SessionEnd session-ended
EOF
jq -e '.hooks.PostToolUseFailure[] | select(._asha_harnesses == ["claude"])
    | any(.hooks[]?; (.command // "") | endswith("control-event.sh PostToolUseFailure"))' "$HOOKS" >/dev/null 2>&1 \
  || CONTROL_REACHABLE=0
# Stage F1: Claude ends an API-failed turn with StopFailure instead of Stop.
jq -e '.hooks.StopFailure[] | select(._asha_harnesses == ["claude"])
    | any(.hooks[]?; (.command // "") | endswith("control-event.sh StopFailure"))' "$HOOKS" >/dev/null 2>&1 \
  || CONTROL_REACHABLE=0
# #3: Claude's own subagents starting and ending. Claude only: Codex 0.172 has
# the same events, but their Control path is not live-proven.
for native in SubagentStart SubagentStop; do
  jq -e --arg native "$native" '.hooks[$native][] | select(._asha_harnesses == ["claude"])
      | any(.hooks[]?; (.command // "") | endswith("control-event.sh " + $native))' "$HOOKS" >/dev/null 2>&1 \
    || CONTROL_REACHABLE=0
done
[[ $CONTROL_REACHABLE -eq 1 ]] \
  && ok "Control event handler is reachable from every registered native event" \
  || fail "Control event handler is reachable from every registered native event"

CONTROL_HANDLER="$HANDLERS/control-event.sh"
CONTROL_OUTPUT="$(timeout 2 env ASHA_CONTROL_MANAGED=1 ASHA_ROOT="$REPO_ROOT" \
  "$CONTROL_HANDLER" PostToolUse </dev/null)"
CONTROL_STATUS=$?
[[ $CONTROL_STATUS -eq 0 && "$CONTROL_OUTPUT" == '{}' ]] \
  && ok "Control event bridge remains fail-open with empty stdin" \
  || fail "Control event bridge remains fail-open with empty stdin"

# The legacy task consumer (`asha control event`) left with the task substrate
# (L-b): outside a hub session the bridge answers the harmless object and calls
# nothing, even for a Control-managed environment and a block-shaped answer.
FAKE_CONTROL_ROOT="$WORK/fake-control-root"
CONTROL_CAPTURE="$WORK/legacy-control.args"
mkdir -p "$FAKE_CONTROL_ROOT/bin"
cat > "$FAKE_CONTROL_ROOT/bin/asha" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "$*" > "$CONTROL_CAPTURE"
[[ -z "${CONTROL_STUB_OUTPUT:-}" ]] || printf '%s\n' "$CONTROL_STUB_OUTPUT"
EOF
chmod +x "$FAKE_CONTROL_ROOT/bin/asha"
LEGACY_OK=1
for native in PermissionRequest Stop SessionEnd; do
  CONTROL_OUTPUT="$(printf '%s' '{"session_id":"legacy-gate"}' \
    | timeout 2 env -u ASHA_HUB_SESSION_ID ASHA_CONTROL_MANAGED=1 ASHA_ROOT="$FAKE_CONTROL_ROOT" \
        ASHA_HARNESS=codex CONTROL_CAPTURE="$CONTROL_CAPTURE" \
        CONTROL_STUB_OUTPUT='{"decision":"block","reason":"Control wake test"}' \
        "$CONTROL_HANDLER" "$native")"
  [[ "$CONTROL_OUTPUT" == '{}' && ! -e "$CONTROL_CAPTURE" ]] || LEGACY_OK=0
done
[[ $LEGACY_OK -eq 1 ]] \
  && ok "Control event bridge calls nothing outside a hub session" \
  || fail "Control event bridge calls nothing outside a hub session"

if jq -e '[.hooks.SessionStart[], .hooks.UserPromptSubmit[], .hooks.PostToolUse[]]
    | all(.[] | select(any(.hooks[]?; (.command // "") | contains("control-event.sh")));
          has("_asha_harnesses") | not)' "$HOOKS" >/dev/null 2>&1 \
  && jq -e '.hooks.Stop[]
    | select(any(.hooks[]?; (.command // "") | contains("control-event.sh")))
    | ._asha_harnesses == ["claude", "codex"]' "$HOOKS" >/dev/null 2>&1 \
  && jq -e '.hooks.PermissionRequest[]
    | select(any(.hooks[]?; (.command // "") | contains("control-event.sh")))
    | ._asha_harnesses == ["claude", "codex"]' "$HOOKS" >/dev/null 2>&1 \
  && jq -e '.hooks.SessionEnd[]
    | select(any(.hooks[]?; (.command // "") | contains("control-event.sh")))
    | ._asha_harnesses == ["claude"]' "$HOOKS" >/dev/null 2>&1; then
  ok "cross-harness and Claude-only Control groups carry the exact tags"
else
  fail "cross-harness and Claude-only Control groups carry the exact tags"
fi

asha_harness_home() { printf '%s\n' "$WORK/codex-render-home"; }
# shellcheck source=../harnesses/codex.sh
source "$REPO_ROOT/harnesses/codex.sh"
CODEX_RENDER="$(_codex_emit_hooks_for_plugin \
  "$REPO_ROOT/plugins/session" "$HOOKS" session 2>/dev/null)"
[[ "$CODEX_RENDER" == *"control-event.sh SessionStart"* \
   && "$CODEX_RENDER" == *"control-event.sh UserPromptSubmit"* \
   && "$CODEX_RENDER" == *"control-event.sh PostToolUse"* \
   && "$CODEX_RENDER" == *"control-event.sh PermissionRequest"* \
   && "$CODEX_RENDER" == *"control-event.sh Stop"* \
   && "$CODEX_RENDER" == *"verify-pass-complete.sh"* \
   && "$CODEX_RENDER" != *"control-event.sh SessionEnd"* \
   && "$CODEX_RENDER" != *"control-event.sh Subagent"* \
   && "$CODEX_RENDER" != *"[[hooks.SubagentStart]]"* \
   && "$CODEX_RENDER" == *"[[hooks.PermissionRequest]]"* \
   && "$CODEX_RENDER" == *"[[hooks.Stop]]"* \
   && "$CODEX_RENDER" != *"[[hooks.SessionEnd]]"* ]] \
  && ok "Codex renderer includes the five live-proven Control events" \
  || fail "Codex renderer includes the five live-proven Control events"

TEST_HOOKS="$REPO_ROOT/plugins/test/hooks/hooks.json"
if jq -e '.hooks | has("PermissionRequest") | not' "$TEST_HOOKS" >/dev/null 2>&1 \
    && [[ ! -e "$REPO_ROOT/plugins/test/hooks/permission-request-probe.sh" ]]; then
  ok "temporary Codex PermissionRequest probe is retired"
else
  fail "temporary Codex PermissionRequest probe is retired"
fi

echo "--- Installer canary hook ---"
CANARY_HOOK="$REPO_ROOT/plugins/test/hooks/stop.sh"
LEGACY_CANARY_MARKER="/tmp/asha-marketplace-test-hook-fired"
legacy_canary_state() {
  if [[ -e "$LEGACY_CANARY_MARKER" || -L "$LEGACY_CANARY_MARKER" ]]; then
    printf 'present '
    cksum "$LEGACY_CANARY_MARKER" 2>/dev/null || ls -ld "$LEGACY_CANARY_MARKER"
  else
    printf 'absent\n'
  fi
}
LEGACY_CANARY_BEFORE="$(legacy_canary_state)"

CANARY_STDOUT="$WORK/canary-writable.stdout"
CANARY_MARKER="$WORK/canary-marker"
CANARY_RC=0
CLAUDE_PLUGIN_ROOT="$REPO_ROOT/plugins/test" ASHA_CANARY_MARKER="$CANARY_MARKER" \
  "$CANARY_HOOK" >"$CANARY_STDOUT" 2>"$WORK/canary-writable.stderr" || CANARY_RC=$?
[[ $CANARY_RC -eq 0 && "$(wc -c < "$CANARY_STDOUT")" -eq 3 \
   && "$(cat "$CANARY_STDOUT")" == '{}' && -s "$CANARY_MARKER" ]] \
  && ok "canary Stop hook writes an explicit marker and returns exactly {}" \
  || fail "canary Stop hook writes an explicit marker and returns exactly {}"

CANARY_STDOUT="$WORK/canary-unwritable.stdout"
CANARY_RC=0
CLAUDE_PLUGIN_ROOT="$REPO_ROOT/plugins/test" \
  ASHA_CANARY_MARKER="$WORK/missing/dir/marker" \
  "$CANARY_HOOK" >"$CANARY_STDOUT" 2>"$WORK/canary-unwritable.stderr" || CANARY_RC=$?
[[ $CANARY_RC -eq 0 && "$(wc -c < "$CANARY_STDOUT")" -eq 3 \
   && "$(cat "$CANARY_STDOUT")" == '{}' ]] \
  && ok "canary Stop hook fails open when its marker is unwritable" \
  || fail "canary Stop hook fails open when its marker is unwritable"

mkdir -p "$WORK/xdg"
CANARY_STDOUT="$WORK/canary-xdg.stdout"
CANARY_RC=0
env -u ASHA_CANARY_MARKER CLAUDE_PLUGIN_ROOT="$REPO_ROOT/plugins/test" \
  XDG_RUNTIME_DIR="$WORK/xdg" "$CANARY_HOOK" \
  >"$CANARY_STDOUT" 2>"$WORK/canary-xdg.stderr" || CANARY_RC=$?
[[ $CANARY_RC -eq 0 && "$(wc -c < "$CANARY_STDOUT")" -eq 3 \
   && "$(cat "$CANARY_STDOUT")" == '{}' \
   && -s "$WORK/xdg/asha-canary-hook-fired" ]] \
  && ok "canary Stop hook uses the caller-owned XDG runtime directory" \
  || fail "canary Stop hook uses the caller-owned XDG runtime directory"

LEGACY_CANARY_AFTER="$(legacy_canary_state)"
[[ "$LEGACY_CANARY_AFTER" == "$LEGACY_CANARY_BEFORE" \
   && -z "$(grep -F "$LEGACY_CANARY_MARKER" "$CANARY_HOOK")" ]] \
  && ok "canary Stop hook neither names nor changes the legacy shared marker" \
  || fail "canary Stop hook neither names nor changes the legacy shared marker"

# shellcheck source=../lib/install.sh
source "$REPO_ROOT/lib/install.sh"
DEFAULT_SELECTED="$(ONLY="" WITH_CANARY=0 selected_plugins)"
DEFAULT_ALL="$(ONLY="" WITH_CANARY=0 all_plugin_dirs)"
CANARY_SELECTED="$(ONLY="" WITH_CANARY=1 selected_plugins)"
CANARY_ALL="$(ONLY="" WITH_CANARY=1 all_plugin_dirs)"
ONLY_SELECTED="$(ONLY=test WITH_CANARY=0 selected_plugins)"
ONLY_ALL="$(ONLY=test WITH_CANARY=0 all_plugin_dirs)"
if ! grep -Fxq test <<<"$DEFAULT_SELECTED" && ! grep -Fxq test <<<"$DEFAULT_ALL"; then
  ok "default plugin enumeration excludes the canary"
else
  fail "default plugin enumeration excludes the canary"
fi
if grep -Fxq test <<<"$CANARY_SELECTED" && grep -Fxq test <<<"$CANARY_ALL"; then
  ok "WITH_CANARY=1 includes the canary in plugin enumeration"
else
  fail "WITH_CANARY=1 includes the canary in plugin enumeration"
fi
if grep -Fxq test <<<"$ONLY_SELECTED" && grep -Fxq test <<<"$ONLY_ALL"; then
  ok "ONLY=test includes the canary in scoped and global enumeration"
else
  fail "ONLY=test includes the canary in scoped and global enumeration"
fi

# U8: real adapter entry points in isolated HOME. No parser monkeypatches.
if python3 - "$REPO_ROOT" "$WORK" <<'PY_U8'
import hashlib, json, os, pathlib, re, shutil, site, stat, subprocess, sys, tempfile, unittest
tomllib = __import__("tomllib" if sys.version_info >= (3, 11) else "tomli")
ROOT, WORK = map(pathlib.Path, sys.argv[1:])
START = '# ===== asha:start (managed by asha installer; do not edit) ====='
END = '# ===== asha:end ====='
ENV = {'PATH': os.environ['PATH'], 'USER': os.environ.get('USER', 'test'),
       'PYTHONPATH': site.getusersitepackages()}

def snapshot(home):
    result = {}
    for p in sorted(home.rglob('*')):
        s = p.lstat()
        result[str(p.relative_to(home))] = (s.st_mode, s.st_uid, s.st_gid,
            os.readlink(p) if p.is_symlink() else
            None if p.is_dir() else p.read_bytes())
    return result

class PreservationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=WORK)
        self.addCleanup(self.temp.cleanup)
        self.home = pathlib.Path(self.temp.name)
        (self.home / '.codex').mkdir()
        self.config = self.home / '.codex/config.toml'
        self.config.write_bytes(b'# original\n')
        self.config.chmod(0o640)
        self.hooks = self.home/'.codex/hooks.json'
        self.manifest = self.home/'.asha/install-manifests/codex.json'

    def adapter(self, statement='codex_install_hooks', extra=''):
        script = ('set -euo pipefail; source "$1/lib/install.sh"; '
                  'DRY_RUN=0; FORCE=0; VERBOSE=0; ONLY=test; WITH_CANARY=0; '
                  'source "$1/harnesses/codex.sh"; ' + extra + statement)
        return subprocess.run(['bash', '-c', script, 'u8', str(ROOT)],
            cwd=ROOT, env=dict(ENV, HOME=str(self.home)), capture_output=True, timeout=120)

    def block(self):
        p = self.adapter('_codex_build_hook_block')
        self.assertEqual(p.returncode, 0, p.stderr.decode())
        return p.stdout.decode()

    def foreign(self, raw, block):
        data = tomllib.loads(raw.decode())
        for event, groups in tomllib.loads(block).get('hooks', {}).items():
            if event in data.get('hooks', {}):
                data['hooks'][event] = [g for g in data['hooks'][event] if g not in groups]
                if not data['hooks'][event]: del data['hooks'][event]
        if not data.get('hooks'): data.pop('hooks', None)
        return data

    def uninstall(self, **env):
        return subprocess.run([str(ROOT/'uninstall.sh'), '--target', 'codex'], cwd=ROOT,
            env=dict(ENV, HOME=str(self.home), **env), capture_output=True, timeout=120)

    def recorded(self):
        return [r['sha256'] for r in json.loads(self.manifest.read_bytes())['artifacts']
                if r['destination'] == str(self.hooks)]

    def test_raw_parsed_split_trust_mcp_and_reinstall(self):
        prefix = ('# foreign root\n"features"."hooks" = false\n'
                  'approval_policy = "on-request"\nsandbox_mode = "workspace-write"\n'
                  'description = """fake header\n[hooks.state.fake]\n' + START + '\n' + END + '\n"""\n')
        inside = ('# foreign inside\n[mcp_servers."play\\u0077right"]\n'
                  'command = "npx"\nargs = ["a", ["b", "c"]]  # retained inline comment\n'
                  '[hooks."state"."inside.slot"]\ntrusted_hash = "inside-hash"\n')
        foreign = ('[[hooks.Stop]]\nmatcher = "foreign"\n'
                   '[[hooks.Stop.hooks]]\ntype = "command"\ncommand = "foreign"  # retained inline comment\n'
                   'args = [["one"], ["two", "three"]]\n# keep foreign comment\n')
        outside = ('[hooks.state."outside.slot"]\ntrusted_hash = "outside-hash"\n'
                   '[mcp_servers.outside]\ncommand = "foreign"\n# trailing\n\n\n')
        raw = (prefix + inside + foreign + outside).replace('\n', '\r\n').encode()
        self.config.write_bytes(raw)
        p = self.adapter()
        self.assertEqual(p.returncode, 0, p.stderr.decode())
        self.assertEqual(self.config.read_bytes(), raw)
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o640)
        self.assertEqual(self.recorded(), [hashlib.sha256(self.hooks.read_bytes()).hexdigest()])
        state = snapshot(self.home)
        p = self.adapter()
        self.assertEqual(p.returncode, 0, p.stderr.decode())
        self.assertEqual(snapshot(self.home), state)
        p = self.uninstall()
        self.assertEqual(p.returncode, 0, p.stderr.decode())
        self.assertEqual(self.config.read_bytes(), raw)
        self.assertFalse(self.hooks.exists())

    def test_missing_feature_quoted_dotted_and_multiline(self):
        for text in ('["features"] # retained header\r\nother = true\r\n\r\n',
                     'features.other = true\n# end without newline',
                     '[features.nested]\nvalue = [1, [2, 3]]\n',
                     "text = '''literal\n" + START + "\n[features]\n'''''\n"):
            with self.subTest(text=text):
                self.config.write_bytes(text.encode())
                before = tomllib.loads(text)
                p = self.adapter()
                self.assertEqual(p.returncode, 0, p.stderr.decode())
                after = tomllib.loads(self.config.read_text())
                self.assertEqual(after, before)
                self.assertEqual(self.config.read_bytes(), text.encode())
                for key, value in before.items():
                    if key == 'features':
                        self.assertEqual({k:v for k,v in after[key].items() if k != 'hooks'}, value)
                    else: self.assertEqual(after[key], value)
                self.assertEqual(self.config.stat().st_mode & 0o777, 0o640)

    def test_config_toml_is_never_classified(self):
        # Pre-JSON installs fenced Asha hooks inline. config.toml is native and
        # read-only, so leftovers are the user's to delete (INSTALLER.md); they
        # neither block nor replace the owned hooks.json.
        block = self.block()
        wanted = tomllib.loads(block)['hooks']
        for text in (block, block.replace(str(ROOT), '/old/root'),
                     block.replace('env ASHA_HARNESS=codex ', ''),
                     block.replace('# asha:session', '# asha:unknown'),
                     block.replace(END, block + END), START + '\n', END + '\n' + START + '\n'):
            with self.subTest(text=text[:80]):
                for path in (self.hooks, self.manifest):
                    if path.exists(): path.unlink()
                self.config.write_text(text)
                p = self.adapter('codex_install')
                self.assertEqual(p.returncode, 0, p.stderr.decode())
                self.assertEqual(self.config.read_text(), text)
                self.assertEqual(json.loads(self.hooks.read_bytes())['hooks'], wanted)
        self.config.write_text(block)
        p = self.uninstall()
        self.assertEqual(p.returncode, 0, p.stderr.decode())
        self.assertFalse(self.hooks.exists())
        self.assertEqual(self.config.read_text(), block)

    def test_malformed_config_refuses_install_before_any_change(self):
        bad = ['broken = [', 'a=1\na=2\n',
               '[hooks.state.a]\ntrusted_hash="x"\n[hooks.state.a]\ntrusted_hash="y"',
               'features = []\n', 'features.hooks = "yes"\n', 'hooks = 1\n']
        artifact = self.home/'.codex/skills/retained/SKILL.md'
        artifact.parent.mkdir(parents=True)
        artifact.write_bytes(b'foreign artifact\n')
        legacy = self.home/'.codex-asha'
        legacy.mkdir()
        (legacy/'keep').write_bytes(b'legacy\n')
        for text in bad:
            for statement in ('codex_install_hooks', 'codex_install'):
                with self.subTest(text=text, entry=statement):
                    self.config.write_bytes(text.encode())
                    before = snapshot(self.home)
                    p = self.adapter(statement, 'FORCE=1; ')
                    self.assertEqual(p.returncode, 4, p.stderr.decode())
                    self.assertIn(b'preservation refused', p.stderr)
                    self.assertEqual(snapshot(self.home), before)
        # Uninstall removes owned artifacts only; it never needs the config.
        self.config.write_bytes(b'bad = [')
        p = self.uninstall()
        self.assertEqual(p.returncode, 0, p.stderr.decode())
        self.assertEqual(self.config.read_bytes(), b'bad = [')
        self.assertEqual(artifact.read_bytes(), b'foreign artifact\n')

    def test_non_regular_config_refuses_and_linked_config_is_only_read(self):
        original = self.config.read_bytes()
        self.config.unlink()
        os.mkfifo(self.config)
        p = self.adapter()
        self.assertEqual(p.returncode, 4, p.stderr.decode())
        self.assertIn(b'not a regular file', p.stderr)
        self.assertTrue(stat.S_ISFIFO(self.config.lstat().st_mode))
        self.assertFalse(self.hooks.exists())
        self.config.unlink()
        self.config.mkdir()
        p = self.adapter()
        self.assertEqual(p.returncode, 4, p.stderr.decode())
        self.assertIn(b'not a regular file', p.stderr)
        self.config.rmdir()
        # A dotfiles-managed (symlinked) or hard-linked config is still Codex's
        # own file: the installer reads it and leaves the link as it found it.
        target = self.home/'dotfiles-config.toml'
        target.write_bytes(original)
        for kind in ('symlink', 'hardlink'):
            with self.subTest(kind=kind):
                if kind == 'symlink': self.config.symlink_to(target)
                else: os.link(target, self.config)
                p = self.adapter('codex_install')
                self.assertEqual(p.returncode, 0, p.stderr.decode())
                self.assertTrue(self.hooks.is_file())
                self.assertEqual(target.read_bytes(), original)
                self.assertEqual(self.config.is_symlink(), kind == 'symlink')
                self.assertTrue(os.path.samefile(self.config, target))
                self.config.unlink()

    def test_group_writable_ancestors_and_umask_install_and_reinstall(self):
        # The #115 twin: umask 002 and 0775 directories above Codex's files are
        # the local user's own layout. /tmp gives a chain with no private
        # (0700) ancestor, which is where the old ancestor check refused.
        home = pathlib.Path(tempfile.mkdtemp(prefix='asha-u8-gw-', dir='/tmp'))
        self.addCleanup(shutil.rmtree, home)
        home.chmod(0o775)
        (home/'.codex').mkdir()
        (home/'.codex').chmod(0o775)
        (home/'.codex/config.toml').write_bytes(b'# native\n')
        script = ('set -euo pipefail; source "$1/lib/install.sh"; '
                  'DRY_RUN=0; FORCE=0; VERBOSE=0; ONLY=test; WITH_CANARY=0; '
                  'source "$1/harnesses/codex.sh"; codex_install')
        for attempt in (1, 2):
            with self.subTest(attempt=attempt):
                p = subprocess.run(['bash', '-c', script, 'u8', str(ROOT)], cwd=ROOT,
                    env=dict(ENV, HOME=str(home)), capture_output=True, timeout=120,
                    preexec_fn=lambda: os.umask(0o002))
                self.assertEqual(p.returncode, 0, p.stderr.decode())
        self.assertTrue((home/'.codex/hooks.json').is_file())
        self.assertEqual((home/'.codex/config.toml').read_bytes(), b'# native\n')

    def test_dry_run_and_conditional_call_refusal(self):
        before = snapshot(self.home)
        p = self.adapter('codex_install_hooks', 'DRY_RUN=1; ')
        self.assertEqual(p.returncode, 0, p.stderr.decode())
        self.assertEqual(snapshot(self.home), before)
        self.config.write_bytes(b'bad = [')
        before = snapshot(self.home)
        p = self.adapter('if codex_install; then exit 99; else exit $?; fi')
        self.assertEqual(p.returncode, 4, p.stderr.decode())
        self.assertEqual(snapshot(self.home), before)

    def test_owned_positive_full_partial_update_and_uninstall(self):
        raw = self.config.read_bytes()
        p = self.adapter('codex_install')
        self.assertEqual(p.returncode, 0, p.stderr.decode())
        first = snapshot(self.home)
        rows = json.loads(self.manifest.read_bytes())['artifacts']
        row = next(r for r in rows if r['type'] == 'codex-hooks-json')
        self.assertEqual(row['source'], str(ROOT/'harnesses/codex.sh'))
        self.assertEqual(row['sha256'], hashlib.sha256(self.hooks.read_bytes()).hexdigest())
        self.assertNotIn('state', json.loads(self.hooks.read_bytes())['hooks'])
        p = self.adapter()
        self.assertEqual(p.returncode, 0, p.stderr.decode())
        self.assertEqual(snapshot(self.home), first)
        # --only scopes primitives; the inherited global hook policy retains
        # every nonoptional namespace and includes explicitly selected canary.
        self.assertIn(b'/plugins/test/', self.hooks.read_bytes())
        p = self.adapter('codex_install_hooks', 'ONLY=admin; ')
        self.assertEqual(p.returncode, 0, p.stderr.decode())
        self.assertNotIn(b'/plugins/test/', self.hooks.read_bytes())
        self.assertIn(b'/plugins/session/', self.hooks.read_bytes())
        self.assertEqual([r for r in json.loads(self.manifest.read_bytes())['artifacts']
                          if r['type'] != 'codex-hooks-json'],
                         [r for r in rows if r['type'] != 'codex-hooks-json'])
        p = self.adapter('codex_install_hooks', 'ONLY=admin; WITH_CANARY=1; ')
        self.assertEqual(p.returncode, 0, p.stderr.decode())
        self.assertIn(b'/plugins/test/', self.hooks.read_bytes())
        p = self.uninstall()
        self.assertEqual(p.returncode, 0, p.stderr.decode())
        self.assertFalse(self.hooks.exists())
        self.assertFalse(self.manifest.exists())
        self.assertEqual(self.config.read_bytes(), raw)

    def test_absent_native_config_empty_selection_and_caller_state(self):
        self.config.unlink()
        p = self.adapter('''
            ASHA_ARTIFACT_HARNESS=caller; ASHA_ARTIFACT_STAGE="$HOME/caller-stage";
            printf 'retained' > "$ASHA_ARTIFACT_STAGE";
            old_flags=$-; old_shell=$(set +o); old_shopt=$(shopt -p);
            codex_install_hooks; codex_install_hooks;
            [[ $ASHA_ARTIFACT_HARNESS == caller && $ASHA_ARTIFACT_STAGE == "$HOME/caller-stage" ]];
            [[ $(cat "$ASHA_ARTIFACT_STAGE") == retained && $old_flags == "$-" ]];
            [[ $old_shell == "$(set +o)" && $old_shopt == "$(shopt -p)" ]];
            [[ $FORCE == 1 && $ONLY == test ]];
        ''', 'FORCE=1; ')
        self.assertEqual(p.returncode, 0, p.stderr.decode())
        self.assertFalse(self.config.exists())
        # Real empty plugin source selection, not a mocked validator.
        empty = self.home/'empty-plugins'; empty.mkdir()
        p = self.adapter('codex_install_hooks', 'PLUGINS_DIR="$HOME/empty-plugins"; ')
        self.assertEqual(p.returncode, 0, p.stderr.decode())
        self.assertEqual(json.loads(self.hooks.read_bytes()), {'hooks': {}})
        self.assertFalse(self.config.exists())

    def test_hook_ownership_follows_the_generated_artifact_ledger(self):
        p = self.adapter()
        self.assertEqual(p.returncode, 0, p.stderr.decode())
        content = self.hooks.read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        # Identical bytes without a ledger row are adopted, as everywhere else.
        self.manifest.unlink()
        p = self.adapter('codex_install')
        self.assertEqual(p.returncode, 0, p.stderr.decode())
        self.assertEqual(self.hooks.read_bytes(), content)
        self.assertEqual(self.recorded(), [digest])
        ledger = self.manifest.read_bytes()
        for kind in ('modified', 'malformed-json', 'duplicate-json', 'symlink'):
            with self.subTest(kind=kind):
                def seed():
                    if self.hooks.is_symlink(): self.hooks.unlink()
                    self.hooks.write_bytes(content); self.manifest.write_bytes(ledger)
                    if kind == 'modified': self.hooks.write_bytes(content+b' ')
                    elif kind == 'malformed-json': self.hooks.write_bytes(b'[')
                    elif kind == 'duplicate-json': self.hooks.write_bytes(b'{"hooks":{},"hooks":{}}')
                    else: self.hooks.unlink(); self.hooks.symlink_to(self.config)
                seed()
                before = snapshot(self.home)
                p = self.adapter('codex_install')
                self.assertEqual(p.returncode, 2, p.stderr.decode())
                self.assertIn(b'refusing to overwrite', p.stderr)
                self.assertIn(b'use --force', p.stderr)
                self.assertEqual(snapshot(self.home), before)
                p = self.adapter('codex_install', 'DRY_RUN=1; FORCE=1; ')
                self.assertEqual(p.returncode, 0, p.stderr.decode())
                self.assertEqual(snapshot(self.home), before)
                # --force is the user's consent, for hooks.json as for the rest.
                p = self.adapter('codex_install', 'FORCE=1; ')
                self.assertEqual(p.returncode, 0, p.stderr.decode())
                self.assertFalse(self.hooks.is_symlink())
                self.assertEqual(self.hooks.read_bytes(), content)
                self.assertEqual(self.recorded(), [digest])
        # Uninstall keeps a modified hooks.json and its row for review.
        self.hooks.write_bytes(content+b' ')
        p = self.uninstall()
        self.assertEqual(p.returncode, 0, p.stderr.decode())
        self.assertIn(b'preserving modified managed artifact', p.stderr)
        self.assertEqual(self.hooks.read_bytes(), content+b' ')
        self.assertEqual(self.recorded(), [digest])

    def test_native_replacement_and_inplace_saves_survive_owned_publication(self):
        # f491's red last-config-rename test and receipt remain predecessor
        # evidence. That writer no longer exists. This fixture performs actual
        # native saves at the owned hooks.json publication (the ledger's mv) and
        # removal (the ledger's unlink), and fails any installer config write.
        tools = self.home/'fixture-tools'; tools.mkdir()
        marker = self.home/'native-save-seen'
        forbidden = self.home/'installer-config-write'
        bridge = tools/'boundary.py'
        concurrent = (b'# native save\r\nfeatures.hooks=false\r\n'
                      b'[mcp_servers.concurrent]\r\ncommand="keep"\r\n'
                      b'[hooks.state.concurrent]\r\ntrusted_hash="native"\r\n\r\n')
        (self.home/'native-save.toml').write_bytes(concurrent)
        bridge.write_text('import os,pathlib,sys\n'
            'sys.argv=sys.argv[1:]\ncode=sys.stdin.read()\n'
            'active=False\n'
            'config='+repr(str(self.config))+'\nhooks='+repr(str(self.hooks))+'\n'
            'def audit(event,args):\n'
            '    global active\n'
            '    if active: return\n'
            '    if event == "open" and args[0] == config and args[2] & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC):\n'
            '        pathlib.Path('+repr(str(forbidden))+').write_text("forbidden")\n'
            '        raise RuntimeError("installer attempted config write")\n'
            '    if event in ("os.rename","os.remove","os.chmod","os.chown") and config in args[:2]:\n'
            '        pathlib.Path('+repr(str(forbidden))+').write_text("forbidden")\n'
            '        raise RuntimeError("installer attempted config mutation")\n'
            '    if event == "os.remove" and args[0] == hooks:\n'
            '        active=True\n'
            '        if os.environ.get("NATIVE_SAVE") == "replace":\n'
            '            replacement=pathlib.Path(config+".native")\n'
            '            replacement.write_bytes('+repr(concurrent)+')\n'
            '            replacement.chmod(0o640)\n'
            '            os.replace(replacement,config)\n'
            '        else: pathlib.Path(config).write_bytes('+repr(concurrent)+')\n'
            '        pathlib.Path('+repr(str(marker))+').write_text("seen")\n'
            '        active=False\n'
            'sys.addaudithook(audit)\nexec(compile(code,"<stdin>","exec"))\n')
        wrapper = tools/'python3'
        wrapper.write_text('#!/bin/bash\nif [[ "$1" == - ]]; then exec '+repr(sys.executable)+' '+repr(str(bridge))+' "$@"; fi\nexec '+repr(sys.executable)+' "$@"\n')
        wrapper.chmod(0o755)
        save = ('native_save() { if [[ $NATIVE_SAVE == replace ]]; then '
                'cp "$HOME/native-save.toml" "$HOME/.codex/config.toml.native"; '
                'chmod 640 "$HOME/.codex/config.toml.native"; '
                'command mv "$HOME/.codex/config.toml.native" "$HOME/.codex/config.toml"; '
                'else cat "$HOME/native-save.toml" > "$HOME/.codex/config.toml"; fi; '
                'printf seen > "$HOME/native-save-seen"; }; '
                'mv() { if [[ ${2:-} == "$HOME/.codex/hooks.json" ]]; then native_save; fi; command mv "$@"; }; ')
        for mode, only in [('replace', 'test'), ('inplace', 'admin')]:
            with self.subTest(mode=mode):
                self.config.write_bytes(b'# before native save\n')
                p = self.adapter('codex_install', 'ONLY='+only+'; NATIVE_SAVE='+mode+'; export NATIVE_SAVE; PATH='+repr(str(tools))+':$PATH; export PATH; '+save)
                self.assertEqual(p.returncode, 0, p.stderr.decode())
                self.assertEqual(marker.read_text(), 'seen')
                marker.unlink()
                self.assertEqual(self.config.read_bytes(), concurrent)
                self.assertEqual(self.config.stat().st_mode & 0o777, 0o640)
                self.assertEqual(tomllib.loads(self.config.read_text()), tomllib.loads(concurrent.decode()))
                self.assertFalse(forbidden.exists())
                self.assertEqual(list(self.config.parent.glob('config.toml.bak-*')), [])
        p = self.uninstall(PATH=str(tools)+':'+ENV['PATH'], NATIVE_SAVE='replace')
        self.assertEqual(p.returncode, 0, p.stderr.decode())
        self.assertEqual(marker.read_text(), 'seen')
        self.assertEqual(self.config.read_bytes(), concurrent)
        self.assertFalse(forbidden.exists())

    def test_full_process_trace_proves_no_config_write_syscall(self):
        tracer = shutil.which('strace')
        self.assertIsNotNone(tracer, 'missing syscall tracer blocks config-write evidence')
        trace = self.home/'syscalls'
        env = dict(ENV, HOME=str(self.home))
        raw = self.config.read_bytes()
        for args in ([str(ROOT/'install.sh'), '--target', 'codex', '--only', 'test'],
                     [str(ROOT/'install.sh'), '--target', 'codex', '--only', 'admin'],
                     [str(ROOT/'uninstall.sh'), '--target', 'codex']):
            p = subprocess.run([tracer, '-f', '-qq', '-s', '4096', '-e', 'trace=%file',
                                '-o', str(trace), *args], cwd=ROOT, env=env,
                               capture_output=True, timeout=180)
            self.assertEqual(p.returncode, 0, p.stderr.decode())
            rows = [line for line in trace.read_text().splitlines()
                    if '"'+str(self.config)+'"' in line and 'execve(' not in line]
            if args[0].endswith('install.sh') and 'uninstall' not in args[0]:
                self.assertTrue(any('O_RDONLY' in line for line in rows), 'must observe actual config reads')
            forbidden = [line for line in rows if re.search(
                r'O_WRONLY|O_RDWR|O_CREAT|O_TRUNC|rename\w*\(|unlink\w*\(|chmod\w*\(|chown\w*\(', line)]
            self.assertEqual(forbidden, [])
            self.assertEqual(self.config.read_bytes(), raw)
            self.assertEqual(self.config.stat().st_mode & 0o777, 0o640)

unittest.main(argv=['u8-hooks'], verbosity=2)
PY_U8
then ok "U8 Codex hooks: native config read-only, hooks.json owned through the ledger"
else fail "U8 Codex hooks: native config read-only, hooks.json owned through the ledger"
fi

echo "test-hooks: $PASS passed, $FAIL failed"
[[ $FAIL -eq 0 ]]
