#!/usr/bin/env bash
# copilot-policy-adapter.sh — bridge Copilot's preToolUse hook to Asha's policy handlers.
#
# Copilot's preToolUse contract differs from Claude's, so this shim translates in
# both directions and lets the policy logic stay in ONE place (policy-guard.sh +
# policies/rules.json, and block-secrets.sh):
#
#   Copilot stdin : {sessionId, timestamp, cwd, toolName, toolArgs}
#                   - toolArgs may be a JSON-ENCODED STRING, not an object
#                   - tool names are bash / create / edit / view / … (lowercase)
#   Claude stdin  : {tool_name, tool_input:{command,file_path}, session_id}
#                   - tool names are Bash / Write / Edit / Read
#   Copilot out   : deny/ask => exit 0 + stdout JSON
#                   {"permissionDecision":"deny|ask","permissionDecisionReason":…}
#                   no objection => exit 0 + EMPTY stdout (no decision)
#   Claude out    : deny => exit 2 + stderr reason ; ask => stdout hookSpecificOutput JSON
#
# We run each Claude-shaped handler with a translated payload; the first deny/ask
# wins and is re-emitted in Copilot's format.
#
# NEVER "allow": since Copilot 1.0.18 a preToolUse "allow" approves the call and
# suppresses Copilot's own approval prompt (terminal and ACP). Native permissions
# decide approvals; this guard may add deny or ask, never remove a prompt.
#
# FAIL-OPEN: any error → no decision (exit 0, empty stdout), so Copilot's own
# approval flow applies. Never exit non-zero: a failing preToolUse hook denies the
# call (Copilot 1.0.57), and a guardrail that failed *closed* would brick every
# Copilot tool call — strictly worse than the gap it closes. (And note Copilot's
# own upstream caveat: preToolUse can be bypassed under parallel tool calls /
# timeouts — github/copilot-cli#2893 — so this is a soft deterrent, not containment.)

# fail-open by design: no set -e — a handler crash must never block the session
set -uo pipefail

no_decision() { exit 0; }

command -v jq >/dev/null 2>&1 || no_decision
SELF_DIR="$(cd -P "$(dirname "$0")" >/dev/null 2>&1 && pwd)" || no_decision

INPUT="$(cat 2>/dev/null || true)"
[[ -n "$INPUT" ]] || no_decision

# Translate Copilot payload → Claude shape. Map tool names; pull command (shell)
# and file path (edits) into tool_input; carry the session id through.
CLAUDE_JSON="$(printf '%s' "$INPUT" | jq -c '
  (.toolName // "")  as $tn
  | (.toolArgs // {}) as $raw
  | (if ($raw | type) == "string" then ($raw | fromjson? // {}) else $raw end) as $a
  | ($tn | ascii_downcase) as $t
  | {
      tool_name: (
        if   $t == "bash" or $t == "shell" then "Bash"
        elif $t == "create" or $t == "write" then "Write"
        elif $t == "edit" or $t == "str_replace" or $t == "str_replace_editor" or $t == "multi_edit" or $t == "apply_patch" then "Edit"
        elif $t == "view" or $t == "read" then "Read"
        else $tn end
      ),
      tool_input: {
        command:   ($a.command // ""),
        file_path: ($a.path // $a.file_path // $a.filePath // ""),
        path:      ($a.path // $a.file_path // $a.filePath // ""),
        patch:     ($a.patch // "")
      },
      session_id: (.sessionId // ""),
      cwd:        (.cwd // "")
    }
' 2>/dev/null || true)"
[[ -n "$CLAUDE_JSON" ]] || no_decision

EMIT_DECISION=""
EMIT_REASON=""

# Run one Claude-shaped handler; set EMIT_* and return 1 if it decided (deny/ask).
consult() {
  local h="$1" to te out err rc
  [[ -x "$h" ]] || return 0
  to="$(mktemp)" || return 0
  te="$(mktemp)" || { rm -f "$to"; return 0; }
  # ASHA_HARNESS=claude so policy-guard emits its ask decision as JSON (rather than
  # degrading ask→deny as it does for codex). We translate it below.
  printf '%s' "$CLAUDE_JSON" | ASHA_HARNESS=claude "$h" >"$to" 2>"$te"
  rc=$?
  out="$(cat "$to" 2>/dev/null || true)"
  err="$(cat "$te" 2>/dev/null || true)"
  rm -f "$to" "$te"

  if [[ "$rc" -eq 2 ]]; then
    EMIT_DECISION="deny"
    EMIT_REASON="${err:-Blocked by Asha policy}"
    return 1
  fi

  # Warn-only policies exit 0 and use stderr as the portable advisory channel.
  # Preserve the warning instead of swallowing it inside the adapter.
  [[ -z "$err" ]] || printf '%s\n' "$err" >&2

  # Only a clean exit 0 can decide, and only when its whole stdout is one JSON
  # value: a crash, or a decision followed by junk, never blocks the call.
  [[ "$rc" -eq 0 ]] || return 0
  printf '%s' "$out" | jq -se 'length == 1' >/dev/null 2>&1 || return 0

  local pd
  pd="$(printf '%s' "$out" | jq -r '.hookSpecificOutput.permissionDecision // .permissionDecision // empty' 2>/dev/null || true)"
  if [[ "$pd" == "ask" || "$pd" == "deny" ]]; then
    EMIT_DECISION="$pd"
    EMIT_REASON="$(printf '%s' "$out" | jq -r '.hookSpecificOutput.permissionDecisionReason // .permissionDecisionReason // empty' 2>/dev/null || true)"
    return 1
  fi
  return 0
}

for handler in policy-guard.sh block-secrets.sh; do
  consult "$SELF_DIR/$handler" || break
done

# Build the decision before printing it: an interrupted jq must leave no
# truncated JSON on stdout.
if [[ "$EMIT_DECISION" == "deny" || "$EMIT_DECISION" == "ask" ]]; then
  DECISION_JSON="$(jq -nc --arg d "$EMIT_DECISION" --arg r "${EMIT_REASON:-Blocked by Asha policy}" \
    '{permissionDecision: $d, permissionDecisionReason: $r}' 2>/dev/null)" \
    && [[ -n "$DECISION_JSON" ]] \
    && printf '%s\n' "$DECISION_JSON"
fi
exit 0
