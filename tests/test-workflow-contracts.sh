#!/usr/bin/env bash
# Static contract tests for the compact code-orchestration and panel workflows.
set -euo pipefail

SCRIPT_DIR="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$SCRIPT_DIR")"

PASS=0
FAIL=0
ok()   { echo "  ✓ $1"; PASS=$((PASS + 1)); }
fail() { echo "  ✗ $1" >&2; FAIL=$((FAIL + 1)); }

assert_contains() {
  local description="$1" needle="$2" file="$3"
  grep -Fq -- "$needle" "$file" && ok "$description" || fail "$description"
}

assert_absent() {
  local description="$1" needle="$2"; shift 2
  if grep -RFq -- "$needle" "$@" 2>/dev/null; then
    fail "$description"
  else
    ok "$description"
  fi
}

CODE_COMMAND="$REPO_ROOT/plugins/code/commands/orchestrate.md"
VERIFY_COMMAND="$REPO_ROOT/plugins/code/commands/verify.md"
REVIEW_COMMAND="$REPO_ROOT/plugins/code/commands/review.md"
PANEL_COMMAND="$REPO_ROOT/plugins/panel/commands/panel.md"
PANEL_CODIFIER="$REPO_ROOT/plugins/panel/agents/codifier.md"

echo "--- compact code orchestration ---"
for workflow in feature bugfix refactor security custom; do
  assert_contains "keeps $workflow workflow" "\`$workflow\`" "$CODE_COMMAND"
done
assert_contains "risk routing can require historian" 'codebase-historian' "$CODE_COMMAND"
assert_contains "risk routing can require reviewer" 'Append `reviewer`' "$CODE_COMMAND"
assert_contains "orchestration runs the acceptance checker" 'acceptance_evidence.py' "$CODE_COMMAND"
assert_contains "preflight creates the shared acceptance ledger" 'criteria.json' "$CODE_COMMAND"
assert_contains "handoffs and report show acceptance coverage" 'Acceptance results' "$CODE_COMMAND"
assert_absent "tier override removed" '--tier' "$CODE_COMMAND" "$REPO_ROOT/plugins/code/README.md"
assert_absent "claimed-status metrics removed" 'claimed_status' "$CODE_COMMAND"
assert_absent "harness model labels removed" 'Haiku' "$CODE_COMMAND"
assert_absent "harness model labels removed (Sonnet)" 'Sonnet' "$CODE_COMMAND"
assert_absent "harness model labels removed (Opus)" 'Opus' "$CODE_COMMAND"
[[ ! -e "$REPO_ROOT/plugins/code/modules/complexity-routing.md" ]] && ok "uninstalled routing dependency removed" || fail "uninstalled routing dependency removed"
[[ ! -e "$REPO_ROOT/plugins/code/modules/code.md" ]] && ok "orphan code module removed" || fail "orphan code module removed"
[[ ! -e "$REPO_ROOT/plugins/code/modules/parallel-agents.md" ]] && ok "orphan parallel-agents module removed" || fail "orphan parallel-agents module removed"

echo "--- read-only review guide ---"
assert_contains "review receives the native command arguments" '$ARGUMENTS' "$REVIEW_COMMAND"
assert_contains "guide defaults to the working copy" '/code:review --guide' "$REVIEW_COMMAND"
assert_contains "guide accepts a branch candidate" '--guide --branch' "$REVIEW_COMMAND"
assert_contains "guide accepts a pull request" '--guide --pr' "$REVIEW_COMMAND"
assert_contains "guide resolves divergence before gathering evidence" 'git merge-base --all' "$REVIEW_COMMAND"
assert_contains "guide keeps the index time so same-second edits stay visible" 'modification time preserved (`cp -p`)' "$REVIEW_COMMAND"
assert_contains "guide cleanup avoids the forced delete the policy guard refuses" 'then `rmdir` the directory' "$REVIEW_COMMAND"
assert_contains "guide stops before the ordinary review" 'return before Step 1' "$REVIEW_COMMAND"
assert_contains "ordinary review still runs the four lenses" 'The four lenses below always run' "$REVIEW_COMMAND"

echo "--- opt-in regression test audit ---"
for command in "$VERIFY_COMMAND" "$REVIEW_COMMAND"; do
  name="$(basename "$command" .md)"
  assert_contains "$name exposes the audit option" '--audit' "$command"
  assert_contains "$name loads the shared audit guide" '$ASHA_ROOT/plugins/code/modules/regression-audit.md' "$command"
done

echo "--- compact panel persistence ---"
for interface in '--quick' '--think' '--interview' '--list' '--show' '--resume' '--abandon'; do
  assert_contains "keeps panel $interface interface" "$interface" "$PANEL_COMMAND"
done
assert_contains "panel persists resumable state" 'state.json' "$PANEL_COMMAND"
assert_contains "panel writes final decision" 'decision.md' "$PANEL_COMMAND"
assert_contains "interview additionally writes seed" 'seed.yaml' "$PANEL_COMMAND"
assert_contains "panel can atomically replace state" '"Bash"' "$PANEL_COMMAND"
assert_contains "full mode loops on REVISE" 'On `REVISE`' "$PANEL_COMMAND"
assert_contains "legacy panels remain discoverable" 'Work/thinking/<id>/' "$PANEL_COMMAND"
assert_contains "legacy panel import preserves source" 'state.legacy.json' "$PANEL_COMMAND"
assert_contains "codifier embeds the installed schema" 'ontology_schema:' "$PANEL_CODIFIER"
[[ ! -e "$REPO_ROOT/plugins/panel/templates/seed.yaml" ]] && ok "uninstalled seed dependency removed" || fail "uninstalled seed dependency removed"
assert_absent "thought JSONL persistence removed" 'thoughts.jsonl' "$REPO_ROOT/plugins/panel"
assert_absent "full transcript artifact removed" 'transcript.md' "$REPO_ROOT/plugins/panel"
assert_absent "per-phase artifact names removed" 'phase-00-' "$REPO_ROOT/plugins/panel"
assert_absent "panel index artifact removed" 'index.json' "$REPO_ROOT/plugins/panel"
[[ ! -e "$REPO_ROOT/plugins/panel/docs/_template.md" ]] && ok "duplicated agent schema removed" || fail "duplicated agent schema removed"
[[ ! -e "$REPO_ROOT/plugins/panel/docs/characters/The Analyst.md" ]] && ok "duplicated Analyst biography removed" || fail "duplicated Analyst biography removed"
[[ ! -e "$REPO_ROOT/plugins/panel/docs/characters/The Thinker.md" ]] && ok "duplicated Thinker biography removed" || fail "duplicated Thinker biography removed"

echo "--- dispatcher retirement ---"
[[ ! -e "$REPO_ROOT/bin/calibration" ]] && ok "calibration reader removed" || fail "calibration reader removed"
help_output="$(bash "$REPO_ROOT/bin/asha" --help)"
if grep -Fq 'asha calibration' <<<"$help_output"; then
  fail "dispatcher help omits retired calibration command"
else
  ok "dispatcher help omits retired calibration command"
fi
assert_absent "dispatcher no longer scans output styles" 'output-styles' "$REPO_ROOT/bin/asha"

echo ""
echo "Passed: $PASS"
echo "Failed: $FAIL"
[[ $FAIL -eq 0 ]]
