#!/usr/bin/env bash
# lib/doctor.sh — `asha doctor` verb: thin adapter over bin/asha-drift-check.sh
# (the diagnostic engine; kept at its path for cron/systemd users).
#
# Usage:  asha doctor [claude|codex|copilot|opencode|pi|freehand|all] [--with-canary] [--fix]
# Exit:   0 clean, 1 one-or-more failures, 2 usage error.
#
# Note: `asha claude doctor` still reaches Claude Code's OWN doctor (launch
# forwarding); this verb is asha's install-health audit.
#
# Does NOT `set -e` at source scope (callers own shell options; bin/asha wraps
# invocations in a `set -euo pipefail` subshell).
#
# Public entry point: asha_doctor_main "$@".

# Resolve repo root from THIS file's location (portable; no GNU readlink -f).
# asha-bootstrap-symlink-walk: resolve our own real path, portable (readlink -f is GNU-only).
# Duplicated across 7 scripts — find all: `grep -rn asha-bootstrap-symlink-walk`. Cannot DRY into
# lib/portable.sh:resolve_path() — this runs *before* portable.sh is locatable. Keep copies in sync.
__eng_src="${BASH_SOURCE[0]}"
while [ -h "$__eng_src" ]; do
  __eng_dir="$(cd -P "$(dirname "$__eng_src")" >/dev/null 2>&1 && pwd)"
  __eng_src="$(readlink "$__eng_src")"
  case "$__eng_src" in /*) ;; *) __eng_src="$__eng_dir/$__eng_src" ;; esac
done
__ASHA_LIB_DIR="$(cd -P "$(dirname "$__eng_src")" >/dev/null 2>&1 && pwd)"
unset __eng_src __eng_dir
MARKET_ROOT="${MARKET_ROOT:-$(dirname "$__ASHA_LIB_DIR")}"
# shellcheck source=../harnesses/registry.sh
source "$MARKET_ROOT/harnesses/registry.sh"
# shellcheck source=lib/imported-skills.sh
source "$MARKET_ROOT/lib/imported-skills.sh"

asha_doctor_main() {
  local target="all" fix=0 with_canary=0
  while [[ $# -gt 0 ]]; do
    case "$1" in
      claude|codex|copilot|opencode|pi|freehand|all) target="$1" ;;
      # Value validated BEFORE the shift: with the flag as last arg, the
      # loop-bottom shift would fail under bin/asha's set -e wrap and die
      # silently with rc=1 — doctor's "findings" code (review pass 2).
      --target) [[ -n "${2:-}" ]] || { echo "ERROR: --target requires a value" >&2; return 2; }
                target="$2"; shift ;;
      --target=*) target="${1#--target=}" ;;
      --with-canary) with_canary=1 ;;
      --fix) fix=1 ;;
      -h|--help)
        cat <<'EOF'
asha doctor — audit the asha install for drift.

Usage:
  asha doctor [claude|codex|copilot|opencode|pi|freehand|all] [--with-canary] [--fix]

Targets default to 'all'. --with-canary audits optional plugins; --fix
self-heals stale command-skills and drifted guardrails. Exit: 0 clean,
1 failures, 2 usage error.
(Claude Code's native doctor remains at: asha claude doctor)
EOF
        return 0 ;;
      *) echo "ERROR: unknown arg: $1 (see: asha doctor --help)" >&2; return 2 ;;
    esac
    shift
  done
  { asha_harness_exists "$target" || [[ "$target" == all ]]; } \
    || { echo "ERROR: invalid target '$target'" >&2; return 2; }

  local -a args=(--target "$target")
  [[ $with_canary -eq 1 ]] && args+=(--with-canary)
  [[ $fix -eq 1 ]] && args+=(--fix)
  # Child process, not sourced: drift-check is a standalone set -uo script
  # that exits directly. rc captured with `|| rc=$?` because this runs under
  # bin/asha's set -e wrapper — a bare non-zero here would skip the
  # workspace section below.
  local drift_rc=0
  bash "$MARKET_ROOT/bin/asha-drift-check.sh" "${args[@]}" || drift_rc=$?
  local ws_rc=0
  _asha_doctor_workspace_section "$target" || ws_rc=$?
  local imported_rc=0
  _asha_doctor_imported_skills_section || imported_rc=$?
  _asha_doctor_local_skills_section
  _asha_doctor_session_profile_section "$target"
  local daemon_rc=0
  _asha_doctor_codex_daemon_section "$target" || daemon_rc=$?
  local voice_rc=0
  _asha_doctor_codex_voice_section "$target" || voice_rc=$?
  local budget_rc=0
  _asha_doctor_operational_budget_section || budget_rc=$?
  local okf_rc=0
  _asha_doctor_okf_bundle_section || okf_rc=$?
  [[ $drift_rc -eq 0 && $ws_rc -eq 0 && $imported_rc -eq 0 && $daemon_rc -eq 0 \
     && $voice_rc -eq 0 && $budget_rc -eq 0 && $okf_rc -eq 0 ]]
}

# ~/.asha is an OKF bundle once its root index.md exists (Keeper, 2026-10-31):
# the strict gate for the identity, reference and learnings concepts, scoped by
# the bundle's .okfignore. Doctor is that bundle's gate, so lints fail here.
# Exit 2 from the validator (PyYAML absent) is "validator unavailable", a FAIL.
_asha_doctor_okf_bundle_section() {
  local asha_home="${ASHA_HOME:-$HOME/.asha}"
  local gate="$MARKET_ROOT/plugins/okf/tools/okf_validate.py"
  local indexer="$MARKET_ROOT/plugins/okf/tools/okf_index.py"
  echo ""
  echo "── OKF bundle (~/.asha) ──"
  if [[ ! -f "$asha_home/index.md" ]]; then
    echo "INFO  $asha_home is not an OKF bundle yet (no root index.md); see docs/okf.md"
    return 0
  fi
  command -v python3 >/dev/null 2>&1 || { echo "FAIL  python3 missing; the OKF gate cannot run"; return 1; }
  [[ -f "$gate" && -f "$indexer" ]] || { echo "FAIL  okf plugin tools missing under $MARKET_ROOT/plugins/okf/tools"; return 1; }
  local out rc=0
  out="$(python3 "$gate" "$asha_home" --strict 2>&1)" || rc=$?
  local summary
  summary="$(printf '%s\n' "$out" | grep -E '^okf_validate: (pass|failed)' | tail -1)"
  if [[ $rc -eq 0 ]]; then
    echo "PASS  ${summary#okf_validate: }"
  elif [[ $rc -eq 2 ]]; then
    echo "FAIL  OKF validator unavailable (exit 2: PyYAML missing or bad path); this is not a pass"
    printf '%s\n' "$out" | grep -E '^error' | head -3 | sed 's/^/      /'
  else
    echo "FAIL  ${summary#okf_validate: }"
    printf '%s\n' "$out" | grep -E '^(ERROR|LINT)' | head -8 | sed 's/^/      /'
  fi
  local stale_rc=0
  python3 "$indexer" "$asha_home" --check >/dev/null 2>&1 || stale_rc=$?
  if [[ $stale_rc -eq 0 ]]; then
    echo "PASS  bundle indexes are current"
  else
    echo "FAIL  bundle indexes are stale; run: python3 $indexer $asha_home"
  fi
  [[ $rc -eq 0 && $stale_rc -eq 0 ]]
}

# Every harness receives operation.md through one byte budget; anything past it
# never reaches a session, so an over-budget file fails rather than warns.
_asha_doctor_operational_budget_section() {
  echo ""
  echo "── Operational layer budget ──"
  # shellcheck source=../plugins/session/hooks/handlers/operational-budget.sh
  source "$MARKET_ROOT/plugins/session/hooks/handlers/operational-budget.sh"
  asha_operation_budget_report
}

# Codex 0.157's shared app-server daemon runs hooks with the environment of
# whichever process spawned it (#100): check that Asha's TUI launches opt out
# and that no running daemon or updater carries a hub session identity.
_asha_doctor_codex_daemon_section() {
  [[ "${1:-all}" == codex || "${1:-all}" == all ]] || return 0
  local codex
  codex="$(asha_harness_executable codex)"
  command -v "$codex" >/dev/null 2>&1 || return 0
  command -v python3 >/dev/null 2>&1 || return 0
  echo ""
  echo "── Codex shared app-server daemon (#100) ──"
  (cd "$MARKET_ROOT" && python3 -m lib.control.codex_daemon "$MARKET_ROOT" "$(command -v "$codex")" \
    "${ASHA_HOME:-$HOME/.asha}/state/control/hub-rejected-events.jsonl")
}

# Offline capability probe only: no provider request, audio capture or daemon.
# A native version without the startup contract keeps its ordinary launch;
# missing/broken Asha tooling is a failure rather than an apparent clean skip.
_asha_doctor_codex_voice_section() {
  [[ "${1:-all}" == codex || "${1:-all}" == all ]] || return 0
  echo ""
  echo "── Codex voice startup ──"
  local helper="$MARKET_ROOT/lib/codex_voice.py" codex out rc=0
  [[ -f "$helper" ]] || { echo "FAIL  Codex voice helper missing: $helper"; return 1; }
  command -v python3 >/dev/null 2>&1 || { echo "FAIL  python3 missing for Codex voice check"; return 1; }
  command -v jq >/dev/null 2>&1 || { echo "FAIL  jq missing for Codex voice check"; return 1; }
  codex="$(asha_harness_executable codex)"
  codex="$(command -v "$codex")" || { echo "INFO  Codex executable unavailable; voice capability not checked"; return 0; }
  out="$(python3 "$helper" --check "$codex" 2>/dev/null)" || rc=$?
  if ! printf '%s' "$out" | jq -e -s 'length == 1 and (.[0] | type == "object" and (.supported | type == "boolean") and (.reason | type == "string"))' >/dev/null 2>&1; then
    echo "FAIL  Codex voice capability check returned an invalid result"
    return 1
  fi
  local supported reason
  supported="$(printf '%s' "$out" | jq -r .supported)"
  reason="$(printf '%s' "$out" | jq -r .reason)"
  if [[ "$supported" == true && $rc -eq 0 ]]; then
    echo "PASS  Codex voice startup contract available: $reason"
  elif [[ "$supported" == false && $rc -eq 1 ]]; then
    echo "WARN  Asha voice unavailable: $reason; ordinary native launch retained"
  else
    echo "FAIL  Codex voice capability check failed (exit $rc)"
    return 1
  fi
}

# What each harness actually does with ASHA_SESSION_PROFILE, read from the
# capability registry rather than restated here. Never fails doctor: an
# operator launching a worker needs to see which observations that harness
# genuinely delivers, and which it honestly does not.
_asha_doctor_session_profile_section() {
  echo ""
  echo "── Session profiles (ASHA_SESSION_PROFILE) ──"
  _asha_doctor_capability_report session-profile "${1:-all}"
  _asha_doctor_capability_report project-memory "${1:-all}"
  echo ""
  echo "── Session guidance (selected active learnings) ──"
  _asha_doctor_capability_report session-guidance "${1:-all}"
}

# Imported skills are a user-owned source plane, so repository drift checks
# cannot attest their bytes. Reuse the bundled importer's offline status verb;
# it recomputes every recorded file hash and never contacts Skills.sh/GitHub.
_asha_doctor_imported_skills_section() {
  local asha_home="${ASHA_HOME:-$HOME/.asha}"
  local store="$asha_home/skills"
  local tool="$MARKET_ROOT/plugins/asha/skills/find-skills/tools/find_skills.py"
  [[ -d "$store" ]] || return 0
  [[ -f "$tool" ]] || {
    echo "FAIL  imported skill store exists but status tool is missing: $tool"
    return 1
  }
  command -v python3 >/dev/null 2>&1 || {
    echo "FAIL  imported skill store exists but python3 is unavailable"
    return 1
  }
  echo ""
  echo "── Imported skills ──"
  python3 "$tool" status --asha-home "$asha_home"
}

# Local skills have no content drift policy. Report the same eligible set as
# install without writing mounts or hashing user content.
_asha_doctor_local_skills_section() {
  local store skill count=0
  store="$(asha_local_skills_root)"
  echo ""
  echo "── Local skills ──"
  while IFS= read -r skill; do
    if plugin_skill_destination_name "$skill" local >/dev/null; then
      count=$((count+1))
    fi
  done < <(skill_dirs_from_source "$store" local)
  echo "INFO  $count local skill(s) available at $store"
}

# Workspace v1 (issue #35): report workspace state from CWD. No workspace is
# a silent pass; warnings print but pass; an invalid manifest FAILS doctor —
# fail-closed, a broken workspace definition is install-grade breakage.
_asha_doctor_workspace_section() {
  local tool="$MARKET_ROOT/plugins/session/tools/workspace_status.py"
  [[ -f "$tool" ]] || return 0
  if ! command -v python3 >/dev/null 2>&1; then
    # Visible skip, not silence: an invalid manifest coexisting with a green
    # doctor because python was missing would be a hidden gap (pass-2).
    echo ""
    echo "── Workspace (asha workspace status) ──"
    echo "skipped: python3 unavailable — workspace manifest NOT validated"
    return 0
  fi
  local out rc=0
  out="$(python3 "$tool" 2>/dev/null)" || rc=$?
  # Single-project mode: nothing to report, doctor stays quiet.
  [[ $rc -eq 0 && "$out" == "workspace: none"* ]] && return 0
  echo ""
  echo "── Workspace (asha workspace status) ──"
  printf '%s\n' "$out"
  # A workspace is in play (valid or broken): surface what each harness can
  # actually enforce for it (#39 acceptance criterion). Informational — the
  # support level being `partial` is documented reality, not drift.
  _asha_doctor_capability_report workspace "${1:-all}"
  return $rc
}

# Print one per-harness capability entry (support + limitations) from
# harnesses/capabilities.json, scoped to the doctor target. Never fails
# doctor: capability limitations are attested facts, and file validation is
# owned by the schema tests, not this section.
_asha_doctor_capability_report() {
  local feature="$1" target="${2:-all}"
  local caps="$MARKET_ROOT/harnesses/capabilities.json"
  [[ -f "$caps" ]] || {
    echo "skipped: harnesses/capabilities.json missing — $feature matrix not shown"
    return 0
  }
  command -v python3 >/dev/null 2>&1 || {
    echo "skipped: python3 unavailable — $feature matrix not shown"
    return 0
  }
  python3 - "$caps" "$target" "$feature" <<'PYEOF' 2>/dev/null || true
import json, sys

path, target, feature = sys.argv[1], sys.argv[2], sys.argv[3]
try:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
except (OSError, ValueError):
    print(f"WARN: harnesses/capabilities.json unreadable — "
          f"{feature} capability matrix not shown")
    sys.exit(0)

harnesses = data.get("harnesses", {})
names = list(harnesses) if target == "all" else [target]
print(f"{feature} capability (harnesses/capabilities.json):")
for name in names:
    entry = (harnesses.get(name, {}).get("capabilities", {})
             .get(feature))
    if not isinstance(entry, dict):
        print(f"  {name}: none declared")
        continue
    support = entry.get("support", "?")
    limitations = entry.get("limitations") or []
    if limitations:
        print(f"  {name}: {support}")
        for item in limitations:
            print(f"    - {item}")
    else:
        print(f"  {name}: {support} — no limitations")
PYEOF
}
