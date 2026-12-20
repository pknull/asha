#!/usr/bin/env bash
# asha-drift-check.sh — audit the asha symlink-mount install for drift.
# Exits 0 if everything is clean, 1 if any check fails, 2 on usage error.
# Intended for manual runs or scheduled via systemd-user-timer / crontab.
# `asha doctor` is the front door for this script (lib/doctor.sh).
#
# Usage:
#   asha-drift-check.sh [--target {claude,codex,copilot,opencode,pi,freehand,all}] [--with-canary] [--fix]
#
# Default target is 'all'. Per-target flags scope the checks.
# Optional plugins are checked only when --with-canary is present, matching the
# installer's default/opt-in selection.
# --fix self-heals stale codex/copilot command-skills (regenerates SKILL.md
#   from its source command MD); without --fix the script only audits.

set -uo pipefail

# Resolve the repo root from this script's own location (repo bin/), following
# symlinks (may be invoked via ~/.local/bin). Portable — no GNU `readlink -f`.
__src="${BASH_SOURCE[0]}"
while [ -h "$__src" ]; do
  __dir="$(cd -P "$(dirname "$__src")" >/dev/null 2>&1 && pwd)"
  __src="$(readlink "$__src")"
  case "$__src" in /*) ;; *) __src="$__dir/$__src" ;; esac
done
ASHA="$(dirname "$(cd -P "$(dirname "$__src")" >/dev/null 2>&1 && pwd)")"
unset __src __dir
# Source the install engine so source enumeration uses its canonical optional
# plugin selection helper rather than maintaining a second policy here.
# shellcheck disable=SC2034 # consumed while sourcing lib/install.sh
MARKET_ROOT="$ASHA"
# shellcheck source=../lib/install.sh
source "$ASHA/lib/install.sh"
CLAUDE="$(asha_harness_home claude)"
CODEX="$(asha_harness_home codex)"
COPILOT="$(asha_harness_home copilot)"
OPENCODE="$(asha_harness_home opencode)"
HOME_LABEL="~"
TARGET="all"
FIX=0          # --fix: self-heal stale codex command-skills (audit-only otherwise)
WITH_CANARY=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --target) shift; TARGET="${1:-}" ;;
    --target=*) TARGET="${1#--target=}" ;;
    --with-canary) WITH_CANARY=1 ;;
    --fix) FIX=1 ;;
    -h|--help)
      sed -n '2,/^[^#]/{/^#/!d; s/^# \{0,1\}//; p}' "$0"
      exit 0 ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
  shift
done
{ asha_harness_exists "$TARGET" || [[ "$TARGET" == all ]]; } \
  || { echo "invalid --target '$TARGET'" >&2; exit 2; }

fail=0
pass() { echo "PASS  $1"; }
nope() { echo "FAIL  $1"; fail=$((fail+1)); }
warn() { echo "WARN  $1"; }          # non-failing observation
info_line() { echo "INFO  $1"; }     # context, never a problem
section() { echo ""; echo "── $1 ──"; }

check_search_mcp() {
  local output
  if ! output="$(asha_search_mcp check "$1" 2>&1)"; then
    nope "$output"
  elif [[ "$output" == "[$1] search MCP not registered"* ]]; then
    info_line "$output"
  else
    pass "$output"
  fi
}

check_search_index() {
  local tools_dir="$ASHA/plugins/search/tools"
  local output error schema expected
  if [[ ! -f "${ASHA_HOME:-$HOME/.asha}/search.json" ]]; then
    info_line "search index not configured (no search.json)"
  elif ! output="$(PYTHONDONTWRITEBYTECODE=1 python3 "$tools_dir/search.py" status 2>&1)"; then
    error="$(jq -r '.error // empty' <<<"$output" 2>/dev/null)" || error=""
    warn "search index status failed (${error:-$output})"
  elif ! schema="$(jq -er '.schema_version | tostring' <<<"$output" 2>&1)"; then
    warn "search index status failed ($schema)"
  elif [[ "$schema" == null ]]; then
    info_line "search index absent"
  elif ! expected="$(python3 -B -c 'import sys; sys.path.insert(0, sys.argv[1]); from search_index import SCHEMA_VERSION; print(SCHEMA_VERSION)' "$tools_dir" 2>&1)"; then
    warn "search index schema version unavailable ($expected)"
  elif [[ "$schema" == "$expected" ]]; then
    pass "search index schema version $schema matches"
  else
    nope "search index schema mismatch (index $schema, expected $expected) — restart the writer: systemctl --user restart asha-search"
  fi
}

drift_include_plugin_dir() {
  [[ $WITH_CANARY -eq 1 ]] && return 0
  ONLY="" _include_plugin_dir "$1"
}

version_in_range() {
  local version="$1" min="$2" max="$3"
  awk -v version="$version" -v min="$min" -v max="$max" '
    function compare(left, right, i, l, r, n, right_n) {
      n = split(left, l, ".")
      right_n = split(right, r, ".")
      if (right_n > n) n = right_n
      for (i = 1; i <= n; i++) {
        if ((l[i] + 0) < (r[i] + 0)) return -1
        if ((l[i] + 0) > (r[i] + 0)) return 1
      }
      return 0
    }
    BEGIN { exit !(compare(version, min) >= 0 && compare(version, max) <= 0) }
  '
}

version_at_least() {
  local version="$1" min="$2"
  version_in_range "$version" "$min" "999999.999999.999999"
}

# --fix self-heal: regenerate a stale codex command-skill SKILL.md from its
# source command MD. Reuses the exact generator the installer uses
# (harnesses/codex.sh:_codex_emit_command_skill), which strips Claude-only
# frontmatter keys and writes idempotently — so a regenerated file is identical
# to what `./install.sh --target codex` would produce. The install engine and
# codex harness are sourced lazily on first use (they define the helper plus the
# say/log/resolve_path/ns_for/path globals it depends on). DRY_RUN/VERBOSE are
# pinned to 0 so the generator actually writes and stays quiet.
_FIX_CODEX_SOURCED=0
# Invoked indirectly through the fix callback selected by the audit helper.
# shellcheck disable=SC2317,SC2034
# shellcheck disable=SC2329  # invoked indirectly: passed to check_command_skills as a callback
fix_regen_command_skill() {
  local cmd="$1" skill_md="$2" mode="${3:-fix}"
  if [[ $_FIX_CODEX_SOURCED -eq 0 ]]; then
    DRY_RUN=0 VERBOSE=0
    # shellcheck source=../lib/install.sh
    source "$ASHA/lib/install.sh"
    # shellcheck source=../harnesses/codex.sh
    source "$ASHA/harnesses/codex.sh"
    _FIX_CODEX_SOURCED=1
  fi
  if [[ "$mode" == render ]]; then
    ASHA_ARTIFACT_HARNESS="" _codex_emit_command_skill "$cmd" "$skill_md"
  else
    _codex_prepare_hooks install >/dev/null || return $?
    FORCE=1
    asha_artifact_begin codex
    _codex_emit_command_skill "$cmd" "$skill_md"
    asha_artifact_finalize codex 0
  fi
}

_FIX_CODEX_AGENT_SOURCED=0
# Invoked indirectly through the fix callback selected by the audit helper.
# shellcheck disable=SC2317,SC2034
# shellcheck disable=SC2329  # invoked indirectly: passed to check_generated_agents as a callback
fix_regen_codex_agent() {
  local agent="$1" dest="$2" mode="${3:-fix}"
  if [[ $_FIX_CODEX_AGENT_SOURCED -eq 0 ]]; then
    DRY_RUN=0 VERBOSE=0
    # shellcheck source=../lib/install.sh
    source "$ASHA/lib/install.sh"
    # shellcheck source=../harnesses/codex.sh
    source "$ASHA/harnesses/codex.sh"
    _FIX_CODEX_AGENT_SOURCED=1
  fi
  if [[ "$mode" == render ]]; then
    ASHA_ARTIFACT_HARNESS="" _codex_emit_agent_toml "$agent" "$dest"
  else
    _codex_prepare_hooks install >/dev/null || return $?
    FORCE=1
    asha_artifact_begin codex
    _codex_emit_agent_toml "$agent" "$dest"
    asha_artifact_finalize codex 0
  fi
}

# Copilot twin: same lazy-source pattern, but only the shared converter module
# is needed (harnesses/copilot-common.sh defines _copilot_emit_command_skill).
_FIX_COPILOT_SOURCED=0
# Invoked indirectly through the fix callback selected by the audit helper.
# shellcheck disable=SC2317,SC2034
# shellcheck disable=SC2329  # invoked indirectly: passed to check_command_skills as a callback
fix_regen_copilot_command_skill() {
  local cmd="$1" skill_md="$2" mode="${3:-fix}"
  if [[ $_FIX_COPILOT_SOURCED -eq 0 ]]; then
    DRY_RUN=0 VERBOSE=0
    # shellcheck source=../lib/install.sh
    source "$ASHA/lib/install.sh"
    # shellcheck source=../harnesses/copilot-common.sh
    source "$ASHA/harnesses/copilot-common.sh"
    _FIX_COPILOT_SOURCED=1
  fi
  if [[ "$mode" == render ]]; then
    ASHA_ARTIFACT_HARNESS="" _copilot_emit_command_skill "$cmd" "$skill_md"
  else
    FORCE=1
    asha_artifact_begin copilot
    _copilot_emit_command_skill "$cmd" "$skill_md"
    asha_artifact_finalize copilot 0
  fi
}

_FIX_COPILOT_AGENT_SOURCED=0
# Invoked indirectly through the fix callback selected by the audit helper.
# shellcheck disable=SC2317,SC2034
# shellcheck disable=SC2329  # invoked indirectly: passed to check_generated_agents as a callback
fix_regen_copilot_agent() {
  local agent="$1" dest="$2" mode="${3:-fix}"
  if [[ $_FIX_COPILOT_AGENT_SOURCED -eq 0 ]]; then
    DRY_RUN=0 VERBOSE=0
    # shellcheck source=../lib/install.sh
    source "$ASHA/lib/install.sh"
    # shellcheck source=../harnesses/copilot-common.sh
    source "$ASHA/harnesses/copilot-common.sh"
    _FIX_COPILOT_AGENT_SOURCED=1
  fi
  if [[ "$mode" == render ]]; then
    ASHA_ARTIFACT_HARNESS="" _copilot_emit_agent_md "$agent" "$dest"
  else
    FORCE=1
    asha_artifact_begin copilot
    _copilot_emit_agent_md "$agent" "$dest"
    asha_artifact_finalize copilot 0
  fi
}

_FIX_COPILOT_HOOKS_DONE=0
fix_reconcile_copilot_hooks() {
  [[ $_FIX_COPILOT_HOOKS_DONE -eq 0 ]] || return 0
  # Consumed by lazily sourced installer/harness functions.
  # shellcheck disable=SC2034
  DRY_RUN=0 VERBOSE=0 FORCE=1
  # shellcheck source=../lib/install.sh
  source "$ASHA/lib/install.sh"
  # shellcheck source=../harnesses/copilot.sh
  source "$ASHA/harnesses/copilot.sh"
  asha_artifact_begin copilot
  copilot_install_hooks
  copilot_install_recovery_hooks
  copilot_reconcile_retired_hooks
  asha_artifact_finalize copilot 0
  _FIX_COPILOT_HOOKS_DONE=1
}

_FIX_OPENCODE_SOURCED=0
source_opencode_renderer() {
  [[ $_FIX_OPENCODE_SOURCED -eq 0 ]] || return 0
  # Consumed by lazily sourced installer/harness functions.
  # shellcheck disable=SC2034
  DRY_RUN=0 VERBOSE=0 FORCE=0
  # shellcheck source=../lib/install.sh
  source "$ASHA/lib/install.sh"
  # shellcheck source=../harnesses/opencode.sh
  source "$ASHA/harnesses/opencode.sh"
  _FIX_OPENCODE_SOURCED=1
}

check_opencode_current_source() {
  source_opencode_renderer
  local issues=0 cmd declared destination expected agent plugin_dir ns src_dir
  local manifest ledger_destination ledger_type artifact_exists
  declare -A expected_destinations=() ledger_destinations=()
  for cmd in "$ASHA"/plugins/*/commands/*.md; do
    [[ -f "$cmd" ]] || continue
    plugin_dir="$(basename "$(dirname "$(dirname "$cmd")")")"
    drift_include_plugin_dir "$plugin_dir" || continue
    ns="$(jq -r --arg k "$plugin_dir" '.[$k] // $k' "$ASHA/namespaces.json")"
    declared="$(_opencode_field "$cmd" name)"
    declared="${declared:-${ns}-$(basename "$cmd" .md)}"
    _opencode_valid_name "$declared" || continue
    destination="$OPENCODE/commands/$declared.md"
    expected_destinations["$destination"]="opencode-command"
    if [[ ! -f "$destination" || -L "$destination" ]]; then
      [[ $issues -eq 0 ]] && nope "generated OpenCode artifact set is stale against current source:"
      echo "  $destination  (missing or wrong type; source: $cmd)"
      issues=$((issues + 1))
      continue
    fi
    expected="$(mktemp)"
    _opencode_emit_command "$cmd" "$expected" render
    if ! cmp -s "$expected" "$destination"; then
      [[ $issues -eq 0 ]] && nope "generated OpenCode artifact set is stale against current source:"
      echo "  $destination  (source: $cmd)"
      issues=$((issues + 1))
    fi
    rm -f "$expected"
  done
  for agent in "$ASHA"/plugins/*/agents/*.md; do
    [[ -f "$agent" ]] || continue
    plugin_dir="$(basename "$(dirname "$(dirname "$agent")")")"
    drift_include_plugin_dir "$plugin_dir" || continue
    ns="$(jq -r --arg k "$plugin_dir" '.[$k] // $k' "$ASHA/namespaces.json")"
    src_dir="$(dirname "$agent")"
    declared="$(_opencode_field "$agent" name)"
    declared="${declared//:/-}"
    declared="${declared:-$(basename "$agent" .md)}"
    destination="$OPENCODE/agents/${ns}-${declared}.md"
    _opencode_valid_name "${ns}-${declared}" || continue
    expected_destinations["$destination"]="opencode-agent"
    if [[ ! -f "$destination" || -L "$destination" ]]; then
      [[ $issues -eq 0 ]] && nope "generated OpenCode artifact set is stale against current source:"
      echo "  $destination  (missing or wrong type; source: $agent)"
      issues=$((issues + 1))
      continue
    fi
    expected="$(mktemp)"
    _opencode_emit_agent "$agent" "$expected" "$src_dir" "$ns" render
    if ! cmp -s "$expected" "$destination"; then
      [[ $issues -eq 0 ]] && nope "generated OpenCode artifact set is stale against current source:"
      echo "  $destination  (source: $agent)"
      issues=$((issues + 1))
    fi
    rm -f "$expected"
  done
  destination="$OPENCODE/plugins/asha.js"
  expected_destinations["$destination"]="opencode-plugin"
  if [[ ! -f "$destination" || -L "$destination" ]]; then
    [[ $issues -eq 0 ]] && nope "generated OpenCode artifact set is stale against current source:"
    echo "  $destination  (missing or wrong type; source: session hook handlers)"
    issues=$((issues + 1))
  else
    expected="$(mktemp)"
    opencode_install_plugin render "$expected"
    if ! cmp -s "$expected" "$destination"; then
      [[ $issues -eq 0 ]] && nope "generated OpenCode artifact set is stale against current source:"
      echo "  $destination  (source: session hook handlers)"
      issues=$((issues + 1))
    fi
    rm -f "$expected"
  fi

  manifest="$(asha_artifact_manifest_path opencode)"
  if [[ -f "$manifest" ]]; then
    while IFS=$'\t' read -r ledger_destination ledger_type; do
      [[ -n "$ledger_destination" ]] || continue
      case "$ledger_type" in
        opencode-command|opencode-agent|opencode-plugin) ;;
        *) continue ;;
      esac
      if [[ -n "${expected_destinations[$ledger_destination]+x}" ]]; then
        ledger_destinations["$ledger_destination"]="$ledger_type"
        if [[ "$ledger_type" != "${expected_destinations[$ledger_destination]}" ]]; then
          [[ $issues -eq 0 ]] && nope "generated OpenCode artifact set is stale against current source:"
          echo "  $ledger_destination  (managed artifact type does not match current source)"
          issues=$((issues + 1))
        fi
        continue
      fi
      artifact_exists=0
      [[ -e "$ledger_destination" || -L "$ledger_destination" ]] && artifact_exists=1
      [[ $artifact_exists -eq 1 ]] || continue
      [[ $issues -eq 0 ]] && nope "generated OpenCode artifact set is stale against current source:"
      echo "  $ledger_destination  (retired managed OpenCode artifact remains installed)"
      issues=$((issues + 1))
    done < <(jq -r '.artifacts[]? | [.destination, .type] | @tsv' "$manifest" 2>/dev/null)
  fi
  for destination in "${!expected_destinations[@]}"; do
    [[ -n "${ledger_destinations[$destination]+x}" ]] && continue
    [[ $issues -eq 0 ]] && nope "generated OpenCode artifact set is stale against current source:"
    echo "  $destination  (current artifact is not recorded as managed)"
    issues=$((issues + 1))
  done
  [[ $issues -eq 0 ]] && pass "generated OpenCode command, agent, and plugin artifact set matches current source"
}

check_generated_agents() { # agents_dir label ext fix_fn
  local agents_dir="$1" label="$2" ext="$3" fix_fn="$4"
  local issues=0 agent plugin_dir ns base name dest expected
  for agent in "$ASHA"/plugins/*/agents/*.md; do
    [[ -f "$agent" ]] || continue
    plugin_dir="$(basename "$(dirname "$(dirname "$agent")")")"
    drift_include_plugin_dir "$plugin_dir" || continue
    ns="$(jq -r --arg k "$plugin_dir" '.[$k] // $k' "$ASHA/namespaces.json")"
    base="$(basename "$agent" .md)"
    name="$(awk '/^---$/{if (++c==2) exit} c==1 && /^name:/ {print $2; exit}' "$agent")"
    [[ -n "$name" ]] || name="$base"
    dest="$agents_dir/${ns}-${name}${ext}"
    if [[ ! -e "$dest" ]]; then
      if [[ $FIX -eq 1 ]]; then
        mkdir -p "$(dirname "$dest")"
        "$fix_fn" "$agent" "$dest"
        echo "FIXED  regenerated missing agent: $dest  (source: $agent)"
      else
        [[ $issues -eq 0 ]] && nope "generated agent files missing or stale ($label):"
        echo "  $agent → expected at $dest"
        issues=$((issues+1))
      fi
      continue
    fi
    if [[ -f "$dest" && ! -L "$dest" ]]; then
      expected="$(mktemp)"
      "$fix_fn" "$agent" "$expected" render
      if ! cmp -s "$expected" "$dest"; then
        if [[ $FIX -eq 1 ]]; then
          "$fix_fn" "$agent" "$dest"
          echo "FIXED  regenerated drifted agent: $dest  (source: $agent)"
        else
          [[ $issues -eq 0 ]] && nope "generated agent files missing or content-drifted ($label):"
          echo "  $dest  (source: $agent)"
          issues=$((issues+1))
        fi
      fi
      rm -f "$expected"
    fi
  done
  [[ $issues -eq 0 ]] && pass "generated agents present and fresh ($label)"
  return 0
}

# ── Shared command-skill coverage check (codex + copilot) ──
# Every plugin command MD should have a SKILL.md under
# <skills_dir>/<name>/. Generated files are checked against deterministic
# rendered bytes (--fix regenerates from source); legacy symlinked SKILL.md must resolve to
# the source; a whole-dir symlink collision (plugin skill claims the name) is
# an accepted skip.
check_command_skills() { # skills_dir label fix_fn
  local skills_dir="$1" label="$2" fix_fn="$3"
  local missing_cmd_skills=0 cmd plugin_dir name skill_md target expected
  for cmd in "$ASHA"/plugins/*/commands/*.md; do
    [[ -f "$cmd" ]] || continue
    plugin_dir="$(basename "$(dirname "$(dirname "$cmd")")")"
    drift_include_plugin_dir "$plugin_dir" || continue

    name=$(awk '/^---$/{if (++c==2) exit} c==1 && /^name:/ {print $2; exit}' "$cmd")
    [[ -z "$name" ]] && {
      [[ $missing_cmd_skills -eq 0 ]] && nope "command MDs without name: frontmatter:"
      echo "  $cmd"
      missing_cmd_skills=$((missing_cmd_skills+1))
      continue
    }

    # Collision skip FIRST: a whole-dir symlink means a plugin skill claimed
    # this name and the installer deliberately never generates a command-skill.
    # This must gate ALL arms — through the symlink a SKILL.md exists, and the
    # mtime arm would compare unrelated files, with --fix then clobbering the
    # repo's plugin-skill source THROUGH the symlink (review finding).
    if [[ -L "$skills_dir/$name" ]]; then
      continue
    fi

    skill_md="$skills_dir/$name/SKILL.md"
    if [[ ! -e "$skill_md" ]]; then
      if [[ $FIX -eq 1 ]]; then
        "$fix_fn" "$cmd" "$skill_md"
        echo "FIXED  regenerated missing command-skill: $skill_md  (source: $cmd)"
      else
        [[ $missing_cmd_skills -eq 0 ]] && nope "command-skill SKILL.md missing for command ($label):"
        echo "  $cmd → expected at $skill_md"
        missing_cmd_skills=$((missing_cmd_skills+1))
      fi
      continue
    fi

    # Generated command-skill (real file): compare deterministic bytes.
    if [[ -f "$skill_md" && ! -L "$skill_md" ]]; then
      expected="$(mktemp)"
      "$fix_fn" "$cmd" "$expected" render
      if ! cmp -s "$expected" "$skill_md"; then
        if [[ $FIX -eq 1 ]]; then
          "$fix_fn" "$cmd" "$skill_md"
          echo "FIXED  regenerated drifted command-skill: $skill_md  (source: $cmd)"
        else
          [[ $missing_cmd_skills -eq 0 ]] && nope "command-skill content drifted; rerun ./install.sh --target $label (or pass --fix):"
          echo "  $skill_md  (source: $cmd)"
          missing_cmd_skills=$((missing_cmd_skills+1))
        fi
      fi
      rm -f "$expected"
      continue
    fi

    # Symlinked SKILL.md (legacy pre-frontmatter-strip): verify resolves to source
    if [[ -L "$skill_md" ]]; then
      target="$(readlink -f "$skill_md")"
      if [[ "$target" != "$(readlink -f "$cmd")" ]]; then
        [[ $missing_cmd_skills -eq 0 ]] && nope "command-skill symlink points elsewhere ($label):"
        echo "  $skill_md -> $target (expected $(readlink -f "$cmd"))"
        missing_cmd_skills=$((missing_cmd_skills+1))
      fi
    fi
  done
  [[ $missing_cmd_skills -eq 0 ]] && pass "command-skills present and fresh ($label)"
  return 0
}

# ── Shared dangling-symlink check ──
check_dangling() { # home_dir label dir:depth...
  local home_dir="$1" label="$2"; shift 2
  local dangling=0 spec d depth f t
  for spec in "$@"; do
    d="${spec%%:*}"; depth="${spec##*:}"
    [[ -d "$home_dir/$d" ]] || continue
    while IFS= read -r f; do
      [[ -z "$f" ]] && continue
      t="$(readlink -f "$f" 2>/dev/null || true)"
      case "$t" in
        "$ASHA"|"$ASHA"/*)
          if [[ ! -e "$t" ]]; then
            [[ $dangling -eq 0 ]] && nope "dangling asha symlinks under $home_dir:"
            echo "  $f -> $t"
            dangling=$((dangling+1))
          fi
          ;;
      esac
    done < <(find "$home_dir/$d/" -maxdepth "$depth" -type l 2>/dev/null)
  done
  [[ $dangling -eq 0 ]] && pass "no dangling asha symlinks under $home_dir"
  return 0
}

# ── Shared source-skill presence check ──
# Every plugin skill directory must be installed under $home/skills, by whatever
# name the harness renderer chose: a skill counts as installed when any entry
# there resolves to its source directory. Only an installed harness home (at
# least one asha-rooted skill symlink) is audited, so an unconfigured home is
# first-use, not drift. The launcher's freshness probe only notices a different
# checkout; a skill added after the last install is invisible until this names it.
check_skill_links() { # home_dir label
  local home_dir="$1" label="$2" skills_dir="$1/skills"
  [[ -d "$skills_dir" ]] || return 0
  local entry target installed_any=0
  declare -A installed=()
  for entry in "$skills_dir"/* "$skills_dir"/.[!.]*; do
    [[ -L "$entry" ]] || continue
    target="$(readlink -f "$entry" 2>/dev/null || true)"
    case "$target" in
      "$ASHA"|"$ASHA"/*) installed_any=1; installed["$target"]=1 ;;
    esac
  done
  [[ $installed_any -eq 1 ]] || return 0
  if [[ "$label" == copilot ]] && ! declare -F _copilot_is_skip_plugin >/dev/null 2>&1; then
    # shellcheck source=../harnesses/copilot-common.sh
    source "$ASHA/harnesses/copilot-common.sh"
  fi
  local missing=0 src plugin_dir ns dest_name dest
  for src in "$ASHA"/plugins/*/skills/*/; do
    [[ -f "$src/SKILL.md" ]] || continue
    src="${src%/}"
    plugin_dir="$(basename "$(dirname "$(dirname "$src")")")"
    drift_include_plugin_dir "$plugin_dir" || continue
    if [[ "$label" == copilot ]] && _copilot_is_skip_plugin "$plugin_dir"; then
      continue
    fi
    [[ -n "${installed[$(readlink -f "$src")]:-}" ]] && continue
    ns="$(jq -r --arg k "$plugin_dir" '.[$k] // $k' "$ASHA/namespaces.json")"
    if [[ $FIX -eq 1 && "$label" == claude ]]; then
      if ! dest_name="$(plugin_skill_destination_name "$src" "$ns")"; then
        continue
      fi
      dest="$skills_dir/$dest_name"
      if [[ ! -e "$dest" && ! -L "$dest" ]]; then
        ln -s "$src" "$dest"
        echo "FIXED  linked missing skill: $dest -> $src"
        continue
      fi
    fi
    [[ $missing -eq 0 ]] && nope "installed skill symlinks missing ($label); run: asha install $label"
    echo "  $src  (no entry under $skills_dir resolves to it)"
    missing=$((missing+1))
  done
  [[ $missing -eq 0 ]] && pass "every source skill is installed ($label)"
  return 0
}

# ===========================================================================
# Repo-wide checks (always run)
# ===========================================================================

section "repo state"

# Installer scripts present
gone=0
for f in install.sh uninstall.sh namespaces.json INSTALLER.md harnesses/claude.sh harnesses/opencode.sh; do
  if [[ ! -f "$ASHA/$f" ]]; then
    [[ $gone -eq 0 ]] && nope "installer scripts missing:"
    echo "  $f"
    gone=$((gone+1))
  fi
done
[[ $gone -eq 0 ]] && pass "installer scripts present"

if check_write_helpers; then
  pass "bundled writing helpers are present (including the PDF export entry point)"
else
  nope "write plugin has incomplete bundled helpers"
fi

if check_rp_helpers; then
  pass "RP gate and scene migration helpers are present"
else
  nope "rp plugin has incomplete bundled helpers"
fi

if check_code_helpers; then
  pass "code orchestration acceptance checker is present"
else
  nope "code plugin has incomplete bundled helpers"
fi

if check_code_audit_guide; then
  pass "code regression audit guide is present"
else
  nope "code plugin is missing a readable regression audit guide"
fi

check_search_index

declare_pass_tool="$ASHA/plugins/session/tools/declare-pass.sh"
verify_pass_handler="$ASHA/plugins/session/hooks/handlers/verify-pass-complete.sh"
verify_pass_fragment="$ASHA/plugins/session/hooks/nudges/fragments/verify-pass-complete.md"
hooks_registry="$ASHA/plugins/session/hooks/hooks.json"
if [[ -x "$declare_pass_tool" && -x "$verify_pass_handler" \
    && -f "$verify_pass_fragment" ]] \
    && jq -e '
      .hooks.Stop[]
      | select(._asha_harnesses == ["claude", "codex"])
      | any(.hooks[]?; (.command // "") | endswith("verify-pass-complete.sh"))
    ' "$hooks_registry" >/dev/null 2>&1; then
  pass "verification-pass source seams are complete"
else
  nope "verification-pass source seam is missing/incomplete"
fi

if python3 - "$ASHA/harnesses/capabilities.json" "$ASHA/harnesses/capabilities.schema.json" <<'PY' >/dev/null 2>&1
import json, re, sys
caps, schema = (json.load(open(p, encoding="utf-8")) for p in sys.argv[1:])
assert caps["schema_version"] == schema["properties"]["schema_version"]["const"] == 3
assert re.match(r"^\d{4}-\d{2}-\d{2}$", caps["reviewed"])
assert caps["harnesses"]
allowed = {"native", "rendered", "partial", "unsupported"}
for name, harness in caps["harnesses"].items():
    assert set(harness) == {"executable", "home_env", "capabilities"}
    assert re.fullmatch(schema["$defs"]["harness"]["properties"]["home_env"]["pattern"], harness["home_env"]) and harness["capabilities"]
    for feature, item in harness["capabilities"].items():
        assert set(item) == {"support", "surface", "verifier", "limitations"}
        assert item["support"] in allowed and isinstance(item["limitations"], list)
PY
then
  pass "capability contract validates"
else
  nope "harnesses/capabilities.json violates normalized schema"
fi

# No residual ${CLAUDE_PLUGIN_ROOT} in plugin command/skill/agent markdown
# (symlinked verbatim, so a placeholder there would reach the model unported).
# Excludes docs/ — design docs legitimately show the hooks.json placeholder.
n="$(grep -rn 'CLAUDE_PLUGIN_ROOT' "$ASHA/plugins" --include='*.md' --exclude-dir=docs 2>/dev/null | wc -l | tr -d '[:space:]')"
if [[ "$n" -eq 0 ]]; then
  pass "no CLAUDE_PLUGIN_ROOT in plugin markdown"
else
  nope "$n CLAUDE_PLUGIN_ROOT refs remain in plugin markdown:"
  grep -rn 'CLAUDE_PLUGIN_ROOT' "$ASHA/plugins" --include='*.md' --exclude-dir=docs | head -5
fi

# ===========================================================================
# Claude harness checks
# ===========================================================================

if [[ "$TARGET" == "claude" || "$TARGET" == "all" ]]; then
  section "claude harness"
  check_search_mcp claude

  # Legacy enabledPlugins / installed_plugins.json / marketplaces symlink
  if [[ -f "$CLAUDE/settings.json" ]]; then
    n="$(jq -r '[.enabledPlugins // {} | to_entries[] | select(.key | endswith("@asha-marketplace"))] | length' "$CLAUDE/settings.json")"
    if [[ "$n" == "0" ]]; then pass "enabledPlugins clean"; else nope "$n legacy enabledPlugins entries"; fi

    if [[ -f "$CLAUDE/plugins/installed_plugins.json" ]]; then
      n="$(jq -r '[.plugins | keys[] | select(endswith("@asha-marketplace"))] | length' "$CLAUDE/plugins/installed_plugins.json")"
      if [[ "$n" == "0" ]]; then pass "installed_plugins.json clean"; else nope "$n legacy plugin keys"; fi
    fi

    if [[ -L "$CLAUDE/plugins/marketplaces/asha-marketplace" ]]; then
      nope "legacy marketplaces symlink present"
    else
      pass "no legacy marketplaces symlink"
    fi
  else
    nope "$CLAUDE/settings.json missing"
  fi

  # No dangling asha symlinks under Claude scan dirs
  check_dangling "$CLAUDE" claude skills:2 agents:2 commands:2
  check_skill_links "$CLAUDE" claude

  # Every asha hook command path exists on disk. Match by command path-prefix
  # OR source tag (mirrors register_hooks in lib/install.sh): Claude Code
  # strips the non-standard "source" key on re-serialize, so live hooks are
  # usually untagged and a tag-only selector is blind to them (issue #4).
  if [[ -f "$CLAUDE/settings.json" ]]; then
    n="$(jq -r --arg prefix "$ASHA/plugins/" '[.hooks // {} | .[] | .[]? | .hooks[]?
          | select(((.command // "") | startswith($prefix)) or ((.source // "") | test("^(asha|marketplace):")))] | length' "$CLAUDE/settings.json")"
    info_line "$n asha hook entr$([[ "$n" == "1" ]] && echo y || echo ies) registered (path-prefix or tag)"
    missing=0
    while IFS= read -r c; do
      [[ -z "$c" ]] && continue
      hook_path="$(python3 -c '
import re, shlex, sys
try:
    words = shlex.split(sys.argv[1])
except ValueError:
    words = [sys.argv[1]]
if words and words[0] == "env":
    words = words[1:]
    while words and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[0]):
        words = words[1:]
print(words[0] if words else "")
' "$c" 2>/dev/null)"
      if [[ -z "$hook_path" || ! -e "$hook_path" ]]; then
        [[ $missing -eq 0 ]] && nope "asha hook paths missing in settings.json:"
        echo "  ${hook_path:-$c}"
        missing=$((missing+1))
      fi
    done < <(jq -r --arg prefix "$ASHA/plugins/" '.hooks // {} | .[] | .[]? | .hooks[]?
          | select(((.command // "") | startswith($prefix)) or ((.source // "") | test("^(asha|marketplace):"))) | .command // empty' "$CLAUDE/settings.json")
    [[ $missing -eq 0 ]] && pass "all asha hook paths exist (claude)"
    # Every source hook must be registered, not only every registered one
    # present (#104): an event added to a plugin after the last install leaves
    # all paths valid, yet Claude never calls it. A missing control-event
    # PostToolUseFailure, for one, leaves every failed tool open and blocks
    # each later handoff receipt in its turn. Mirrors register_hooks' render.
    unregistered=()
    for plugin_root in "$ASHA"/plugins/*/; do
      plugin_root="${plugin_root%/}"
      drift_include_plugin_dir "${plugin_root##*/}" || continue
      hooks_json="$plugin_root/hooks/hooks.json"
      [[ -f "$hooks_json" ]] || hooks_json="$plugin_root/hooks.json"
      [[ -f "$hooks_json" ]] || continue
      abs_root="$(resolve_path "$plugin_root")"
      while IFS=$'\t' read -r hook_event hook_command; do
        [[ -n "$hook_event" ]] || continue
        jq -e --arg e "$hook_event" --arg c "$hook_command" \
            'any(.hooks[$e][]?.hooks[]?; (.command // "") == $c)' "$CLAUDE/settings.json" >/dev/null 2>&1 \
          || unregistered+=("$hook_event: $hook_command")
      done < <(jq -r --arg root "$abs_root" '.hooks // {} | to_entries[] | .key as $event | .value[]
            | select(((._asha_harnesses // ["claude"]) | index("claude")) != null)
            | .hooks[]? | [$event, ((.command // "") | gsub("\\$\\{CLAUDE_PLUGIN_ROOT\\}"; $root))] | @tsv' \
            "$hooks_json" 2>/dev/null)
    done
    if [[ ${#unregistered[@]} -eq 0 ]]; then
      pass "every source hook is registered (claude)"
    else
      nope "source hooks not registered in settings.json (rerun: asha install claude):"
      printf '  %s\n' "${unregistered[@]}"
    fi
    if jq -e --arg verify "$verify_pass_handler" '
        any(.hooks.Stop[]?.hooks[]?; (.command // "") == $verify)
        and any(.hooks.PostToolUse[]?.hooks[]?;
          (.command // "") | endswith("post-tool-use.sh"))
      ' "$CLAUDE/settings.json" >/dev/null 2>&1; then
      pass "Claude verification Stop and recovery PostToolUse seams are installed"
    else
      nope "Claude verification Stop or recovery PostToolUse seam is missing"
    fi
  fi
fi

# ===========================================================================
# Codex harness checks
# ===========================================================================

if [[ "$TARGET" == "codex" || "$TARGET" == "all" ]]; then
  section "codex harness"
  check_search_mcp codex

  if [[ ! -d "$CODEX" ]]; then
    nope "Codex hook installation absent; no expected commands or ownership evidence"
  else
    # No dangling asha symlinks under Codex scan dirs
    expected_rules="$(source "$ASHA/harnesses/codex.sh"; codex_render_rules)"
    rules_rc=$?
    if [[ $rules_rc -eq 0 && -f "$CODEX/rules/asha.rules" && "$(cat "$CODEX/rules/asha.rules")" == "$expected_rules" ]]; then
      pass "Codex execution rules match the source renderer"
    else
      nope "Codex execution rules missing or drifted; rerun the authorized Codex installer"
    fi
    check_dangling "$CODEX" codex skills:1 agents:1 prompts:1
    check_skill_links "$CODEX" codex

    # One real read-only ownership/legacy/expected-command inspection, shared
    # with Control. JSON-only installs are not absent; empty/malformed evidence
    # never passes vacuously. --fix does not grant native trust or edit config.
    codex_hook_out="$(PYTHONDONTWRITEBYTECODE=1 python3 - "$ASHA" "$CODEX" \
      "${ASHA_HOME:-$HOME/.asha}" "$HOME" "$WITH_CANARY" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from lib.control.doctor import codex_hooks_probe
probe = codex_hooks_probe(Path(sys.argv[2]), Path(sys.argv[3]),
                          user_home=Path(sys.argv[4]), root=Path(sys.argv[1]),
                          with_canary=sys.argv[5] == "1")
print(probe.detail)
raise SystemExit(0 if probe.outcome == "match" else 1)
PY
)"
    codex_hook_rc=$?
    if [[ $codex_hook_rc -eq 0 ]]; then
      pass "$codex_hook_out"
    else
      nope "${codex_hook_out:-Codex hook probe unavailable}"
    fi

    # ───── Command-skill coverage check (shared with copilot) ─────
    check_command_skills "$CODEX/skills" codex fix_regen_command_skill

    # ───── Native custom-agent coverage check ─────
    check_generated_agents "$CODEX/agents" codex ".toml" fix_regen_codex_agent

    manifest_out="$(asha_artifact_doctor codex 2>&1)"; manifest_rc=$?
    if [[ $manifest_rc -eq 0 ]]; then
      pass "generated-artifact ownership manifest clean (codex)"
    elif [[ $manifest_rc -eq 2 ]]; then
      nope "generated-artifact ownership manifest missing (codex; reinstall required)"
    else
      nope "generated-artifact ownership drift (codex):"
      printf '%s\n' "$manifest_out" | sed 's/^/  /'
    fi
    # ───── Cached identity check (regenerated on each `asha codex` launch) ─────
    if [[ -f "${ASHA_HOME:-$HOME/.asha}/cache/instructions.md" ]]; then
      pass "cached identity exists at ~/.asha/cache/instructions.md"
    else
      # Not actually a failure — wrapper regenerates on launch — but worth logging
      log_msg="cached identity not yet generated (run \`asha codex --version\` to seed it)"
      pass "$log_msg"
    fi

    # ───── Stale overlay warning ─────
    if [[ -d "$HOME/.codex-asha" ]]; then
      nope "legacy overlay still present at ~/.codex-asha (Step 7-revised removed it; run ./uninstall.sh --target codex && ./install.sh --target codex)"
    fi
  fi
fi

# ===========================================================================
# Copilot harness checks
# ===========================================================================

if [[ "$TARGET" == "copilot" || "$TARGET" == "all" ]]; then
  section "copilot harness"

  if [[ ! -d "$COPILOT" ]]; then
    pass "copilot not installed (skipping copilot checks)"
  else
    # No dangling asha symlinks under Copilot scan dirs
    check_dangling "$COPILOT" copilot skills:2 agents:1
    check_skill_links "$COPILOT" copilot

    # Command-skill coverage + freshness (generated SKILL.md files)
    check_command_skills "$COPILOT/skills" copilot fix_regen_copilot_command_skill

    # Generated `.agent.md` coverage + freshness
    check_generated_agents "$COPILOT/agents" copilot ".agent.md" fix_regen_copilot_agent

    # Dedicated hooks are generated artifacts too. Reconcile them before the
    # ownership audit so --fix also handles an already-current recovery file
    # coexisting with retired exact nudge/lifecycle output.
    [[ $FIX -eq 0 ]] || fix_reconcile_copilot_hooks

    manifest_out="$(asha_artifact_doctor copilot 2>&1)"; manifest_rc=$?
    if [[ $manifest_rc -eq 0 ]]; then
      pass "generated-artifact ownership manifest clean (copilot)"
    elif [[ $manifest_rc -eq 2 ]]; then
      nope "generated-artifact ownership manifest missing (copilot; reinstall required)"
    else
      nope "generated-artifact ownership drift (copilot):"
      printf '%s\n' "$manifest_out" | sed 's/^/  /'
    fi

    # ───── PreToolUse guardrails file matches what the installer emits ─────
    guardrails="$COPILOT/hooks/asha-guardrails.json"
    adapter="$ASHA/plugins/session/hooks/handlers/copilot-policy-adapter.sh"
    if [[ ! -x "$adapter" ]]; then
      nope "guardrail adapter missing or not executable: $adapter"
    elif [[ ! -f "$guardrails" ]]; then
      nope "guardrails file missing: $guardrails (run ./install.sh --target copilot)"
    elif ! jq empty "$guardrails" 2>/dev/null; then
      nope "guardrails file is invalid JSON: $guardrails"
    else
      # Recompute expected content exactly as copilot_install_hooks does.
      expected="$(jq -nc --arg cmd "$adapter" \
        '{version:1, hooks:{preToolUse:[{type:"command", bash:$cmd, timeoutSec:15}]}}')"
      if [[ "$(jq -S . "$guardrails")" == "$(jq -S . <<<"$expected")" ]]; then
        pass "guardrails file matches installer-expected content"
        info_line "guardrails fail open under parallel tool calls (copilot-cli#2893) — soft deterrent, not containment"
      else
        if [[ $FIX -eq 1 ]]; then
          printf '%s\n' "$expected" > "$guardrails"
          echo "FIXED  rewrote guardrails file: $guardrails"
        else
          nope "guardrails file content drifted from installer-expected (pass --fix or rerun ./install.sh --target copilot)"
        fi
      fi
    fi

    # ───── Memory v2 recovery hooks match what the installer emits ─────
    recovery="$COPILOT/hooks/asha-recovery.json"
    start_handler="$ASHA/plugins/session/hooks/handlers/session-start.sh"
    prompt_handler="$ASHA/plugins/session/hooks/handlers/user-prompt-submit.sh"
    post_handler="$ASHA/plugins/session/hooks/handlers/post-tool-use.sh"
    end_handler="$ASHA/plugins/session/hooks/handlers/session-end.sh"
    verify_handler="$ASHA/plugins/session/hooks/handlers/verify-pass-complete.sh"
    control_handler="$ASHA/plugins/session/hooks/handlers/control-event.sh"
    if [[ ! -x "$start_handler" || ! -x "$prompt_handler" || ! -x "$post_handler" \
        || ! -x "$end_handler" || ! -x "$verify_handler" || ! -x "$control_handler" ]]; then
      nope "Memory v2 recovery handler missing or not executable"
    elif [[ ! -f "$recovery" ]]; then
      nope "recovery hooks file missing: $recovery (run ./install.sh --target copilot)"
    elif ! jq empty "$recovery" 2>/dev/null; then
      nope "recovery hooks file is invalid JSON: $recovery"
    else
      # Twin of copilot_recovery_json in harnesses/copilot.sh: keep in step.
      expected="$(jq -nc --arg s "$start_handler" --arg p "$prompt_handler" \
        --arg t "$post_handler" --arg e "$end_handler" --arg v "$verify_handler" \
        --arg c "$control_handler" '
        def control($native): {type:"command", bash:("env -u ASHA_CONTROL_MANAGED " + ($c | @sh) + " " + $native), timeoutSec:5};
        {
        version: 1,
        hooks: {
          sessionStart:        [{type:"command", bash:$s, timeoutSec:15}, control("SessionStart")],
          userPromptSubmitted: [
            {type:"command", bash:$p, timeoutSec:10},
            {type:"command", bash:$v, timeoutSec:15},
            control("UserPromptSubmit")
          ],
          postToolUse:         [{type:"command", bash:$t, timeoutSec:15}, control("PostToolUse")],
          sessionEnd:          [{type:"command", bash:$e, timeoutSec:10}, control("SessionEnd")]
        }
      }')"
      if [[ "$(jq -S . "$recovery")" == "$(jq -S . <<<"$expected")" ]]; then
        pass "Memory v2 recovery hooks match installer-expected content"
      elif [[ $FIX -eq 1 ]]; then
        fix_reconcile_copilot_hooks
        echo "FIXED  rewrote recovery hooks file: $recovery"
      else
        nope "recovery hooks content drifted from installer-expected (pass --fix or rerun ./install.sh --target copilot)"
      fi
    fi

    [[ ! -e "$COPILOT/hooks/asha-nudges.json" && ! -e "$COPILOT/hooks/asha-lifecycle.json" ]] \
      && pass "legacy Copilot nudge/lifecycle artifacts absent" \
      || nope "legacy Copilot nudge/lifecycle artifacts remain (rerun installer)"

    # ───── Context (never failures) ─────
    info_line "persona loads via 'asha copilot' wrapper only (by design); plain 'copilot' is persona-free"
    copilot_cmd="$(asha_harness_executable copilot)"
    if command -v "$copilot_cmd" >/dev/null 2>&1; then
      copilot_version_output="$("$copilot_cmd" --version 2>/dev/null | head -1 || true)"
      copilot_version="$(printf '%s\n' "$copilot_version_output" | awk '
        match($0, /[0-9]+\.[0-9]+\.[0-9]+/) {
          print substr($0, RSTART, RLENGTH)
          exit
        }'
      )"
      info_line "copilot CLI: ${copilot_version_output:-version unknown}"
      if [[ -n "$copilot_version" ]]; then
        copilot_min="$(asha_copilot_verified_min_version)"
        copilot_max="$(asha_copilot_verified_max_version)"
        if ! version_in_range "$copilot_version" "$copilot_min" "$copilot_max"; then
          warn "copilot CLI $copilot_version is outside the live-verified range $copilot_min-$copilot_max; run tests/test-copilot-live.sh with ASHA_LIVE_COPILOT=1 before relying on runtime hooks"
        fi
      else
        warn "could not parse copilot CLI version; runtime compatibility is unverified"
      fi
    else
      warn "copilot CLI not on PATH (install state can still be audited)"
    fi
    [[ -f "$COPILOT/copilot-instructions.md" ]] \
      && info_line "user-managed $COPILOT/copilot-instructions.md present (not asha-owned; auto-loads globally)"
  fi
fi

# ===========================================================================
# Pi harness checks
# ===========================================================================
if [[ "$TARGET" == pi || "$TARGET" == all ]]; then
  section "pi harness"
  source "$ASHA/harnesses/pi.sh"
  if [[ -f "$(asha_artifact_manifest_path pi)" || -e "$PI_HOME/extensions/asha.ts" || -L "$PI_HOME/extensions/asha.ts" || -n "$(find "$PI_HOME/skills" -maxdepth 1 -type l -lname "$ASHA/plugins/*" -print -quit 2>/dev/null)" ]]; then
    check_dangling "$PI_HOME" pi skills:1
    check_skill_links "$PI_HOME" pi
    if pi_drift_check; then pass "Pi artifacts match current source"; else nope "Pi artifact drift (reinstall pi)"; fi
    check_search_mcp pi
  else
    pass "pi not configured by Asha (skipping Pi checks)"
  fi
fi

# Freehand native surfaces (no provider calls).
if [[ "$TARGET" == freehand || "$TARGET" == all ]]; then
  section "freehand harness"
  source "$ASHA/harnesses/freehand.sh"
  if [[ -f "$(asha_artifact_manifest_path freehand)" || -f "$FREEHAND_HOOK_RECEIPT"         || -e "$FREEHAND_HOME/hooks/asha.sh"         || -n "$(find "$FREEHAND_HOME/skills" -maxdepth 1 -type l -lname "$ASHA/plugins/*" -print -quit 2>/dev/null)" ]]; then
    check_dangling "$FREEHAND_HOME" freehand skills:1
    check_skill_links "$FREEHAND_HOME" freehand
    if freehand_drift_check; then pass "Freehand artifacts and hooks match source"; else nope "Freehand drift (reinstall freehand)"; fi
    check_search_mcp freehand
    info_line "Freehand 0.1.6: Bash is unsandboxed; delegation and structured execution are unsupported"
  else
    pass "freehand not configured by Asha (skipping Freehand checks)"
  fi
fi

# OpenCode harness checks
# ===========================================================================

if [[ "$TARGET" == "opencode" || "$TARGET" == "all" ]]; then
  section "opencode harness"
  if [[ -s "$ASHA/identity/opencode-chair-compact.md" ]]; then
    pass "optional compact OpenCode chair source present"
  else
    nope "optional compact OpenCode chair source missing"
  fi
  case "${ASHA_OPENCODE_CHAIR_PROFILE:-full}" in
    full|compact) info_line "OpenCode chair profile selection: ${ASHA_OPENCODE_CHAIR_PROFILE:-full}" ;;
    *) nope "ASHA_OPENCODE_CHAIR_PROFILE must be full or compact" ;;
  esac
  opencode_manifest="$(asha_artifact_manifest_path opencode)"
  opencode_link="$(find "$OPENCODE/skills" -mindepth 1 -maxdepth 1 -type l -print -quit 2>/dev/null || true)"
  if [[ ! -f "$opencode_manifest" && -z "$opencode_link" ]]; then
    pass "opencode not configured by Asha (skipping opencode checks)"
  else
    check_dangling "$OPENCODE" opencode skills:1
    check_skill_links "$OPENCODE" opencode
    manifest_out="$(asha_artifact_doctor opencode 2>&1)"; manifest_rc=$?
    if [[ $manifest_rc -eq 0 ]]; then
      pass "generated-artifact ownership manifest clean (opencode)"
    elif [[ $manifest_rc -eq 2 ]]; then
      nope "generated-artifact ownership manifest missing (opencode; reinstall required)"
    else
      nope "generated-artifact ownership drift (opencode):"
      printf '%s\n' "$manifest_out" | sed 's/^/  /'
    fi
    check_opencode_current_source
    adapter="$ASHA/plugins/session/hooks/handlers/opencode-policy-adapter.sh"
    [[ -x "$adapter" ]] \
      && pass "OpenCode policy adapter is executable" \
      || nope "OpenCode policy adapter missing or not executable: $adapter"
    plugin="$OPENCODE/plugins/asha.js"
    if [[ ! -f "$plugin" ]]; then
      nope "OpenCode integration plugin missing: $plugin"
    elif grep -q 'tool.execute.before' "$plugin" \
      && grep -q 'tool.execute.after' "$plugin" \
      && grep -q 'session.idle' "$plugin" \
      && grep -q 'verify-pass-complete.sh' "$plugin" \
      && grep -q 'shell.env' "$plugin" \
      && grep -q 'dispose' "$plugin"; then
      pass "OpenCode integration plugin carries guardrail, post-tool recovery, idle verification, session-env, and clean-exit hooks"
    else
      nope "OpenCode integration plugin is stale or incomplete: $plugin"
    fi
    opencode_cmd="$(asha_harness_executable opencode)"
    if command -v "$opencode_cmd" >/dev/null 2>&1; then
      opencode_version_output="$("$opencode_cmd" --version 2>/dev/null | head -1 || true)"
      opencode_version="$(printf '%s\n' "$opencode_version_output" | awk '
        match($0, /[0-9]+\.[0-9]+\.[0-9]+/) { print substr($0, RSTART, RLENGTH); exit }')"
      opencode_min="$(asha_opencode_min_version)"
      if [[ -z "$opencode_version" ]]; then
        nope "could not parse OpenCode CLI version: ${opencode_version_output:-<empty>}"
      elif version_at_least "$opencode_version" "$opencode_min"; then
        pass "OpenCode CLI $opencode_version satisfies >=$opencode_min"
      else
        nope "OpenCode CLI $opencode_version is unsupported; requires >=$opencode_min"
      fi
    else
      warn "OpenCode CLI not on PATH (offline install state audited only)"
    fi
    info_line "persona loads via 'asha opencode' wrapper only; plain 'opencode' is persona-free"
    info_line "dispose seals unpublished recovery only; semantic publication requires explicit /session:save"
  fi
fi

# ===========================================================================
# Memory v2 source and project checks (always run)
# ===========================================================================

section "Memory v2 contract"

memory_tool="$ASHA/plugins/session/tools/memory_v2.py"
save_scope_tool="$ASHA/plugins/session/tools/save_scope.py"
save_none_tool="$ASHA/plugins/session/tools/save_none.py"
control_marker_tool="$ASHA/plugins/session/tools/control_task_marker.py"
recovery_tool="$ASHA/plugins/session/tools/recovery_state.py"
save_identity_tool="$ASHA/plugins/session/tools/save_identity.py"
learnings_tool="$ASHA/plugins/session/tools/learnings_manager.py"
active_template="$ASHA/plugins/session/templates/activeContext.md"
decisions_template="$ASHA/plugins/session/templates/decisions.md"
hooks_registry="$ASHA/plugins/session/hooks/hooks.json"

[[ -x "$memory_tool" && -x "$recovery_tool" && -x "$save_identity_tool" \
    && -x "$learnings_tool" && -f "$save_scope_tool" && -f "$save_none_tool" \
    && -f "$control_marker_tool" ]] \
  && pass "Memory v2 publication, recovery, identity, and learning tools are executable" \
  || nope "Memory v2 publication, recovery, identity, scope, or Control marker tool missing/not executable"

if python3 - "$save_scope_tool" <<'PY' >/dev/null 2>&1
import importlib.util, pathlib, sys
path = pathlib.Path(sys.argv[1]).resolve()
sys.path.insert(0, str(path.parent))
spec = importlib.util.spec_from_file_location("save_scope_doctor", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
assert callable(module.resolve_effective_plane)
PY
then
  pass "save scope resolver includes strict managed-task no-Git resolution"
else
  nope "save scope resolver or Control marker contract is invalid"
fi

if python3 - "$save_none_tool" <<'PY' >/dev/null 2>&1
import importlib.util, pathlib, sys
path = pathlib.Path(sys.argv[1]).resolve()
sys.path.insert(0, str(path.parent))
spec = importlib.util.spec_from_file_location("save_none_doctor", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
assert callable(module.publish_managed_none)
assert 'expected_preimages' in __import__('inspect').signature(module.publish_managed_none).parameters
import memory_v2
assert callable(memory_v2.snapshot_digests)
PY
then
  pass "managed effective-none save has a no-Git publication path with pre-draft digest inputs"
else
  nope "managed effective-none save executor is missing or invalid"
fi

if [[ -f "$active_template" && -f "$decisions_template" ]] \
    && python3 - "$memory_tool" "$active_template" "$decisions_template" <<'PY' >/dev/null 2>&1
import importlib.util, pathlib, sys
sys.path.insert(0, str(pathlib.Path(sys.argv[1]).resolve().parent))
spec = importlib.util.spec_from_file_location("memory_v2_doctor", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
module.validate_active_context(pathlib.Path(sys.argv[2]).read_text(encoding="utf-8"))
module.validate_decisions(pathlib.Path(sys.argv[3]).read_text(encoding="utf-8"))
PY
then
  pass "Memory v2 templates satisfy published schemas"
else
  nope "Memory v2 templates are missing or invalid"
fi

legacy_source_count=0
for legacy in \
  agents/memory-curator.md agents/memory-steward.md \
  hooks/handlers/nudge-engine.sh hooks/handlers/save-commit-gate.sh \
  tools/jsonl_reader.py tools/event_store.py tools/pattern_analyzer.py \
  tools/detached-save.sh tools/auto-commit-memory.sh \
  tools/memory_retrieval.py tools/memory_nudge.py tools/recall_bench.py; do
  [[ ! -e "$ASHA/plugins/session/$legacy" ]] || legacy_source_count=$((legacy_source_count + 1))
done
[[ $legacy_source_count -eq 0 ]] \
  && pass "retired Memory v1 source artifacts absent" \
  || nope "$legacy_source_count retired Memory v1 source artifact(s) remain"

if [[ -f "$hooks_registry" ]] && jq -e '
    ([.hooks.Stop[]?, .hooks.SessionEnd[]?]
      | map(.hooks[]?.command // "")
      | all(test("save-session|detached-save|auto-commit|pattern_analyzer") | not))
  ' "$hooks_registry" >/dev/null 2>&1; then
  pass "hook registry contains no automatic semantic save"
else
  nope "hook registry is invalid or retains an automatic semantic save"
fi

# The Asha home also holds a config.json; a run from its parent (usually $HOME,
# e.g. a scheduled unit without WorkingDirectory) is not a project.
current_asha_dir="$(resolve_path "$PWD/.asha" 2>/dev/null || true)"
asha_home_dir="$(resolve_path "${ASHA_HOME:-$HOME/.asha}" 2>/dev/null || true)"
if [[ -d "$PWD/.asha" && -n "$current_asha_dir" && "$current_asha_dir" == "$asha_home_dir" ]]; then
  info_line "current directory holds the Asha home, not a project; project_id/ignore checks skipped"
elif [[ -f "$PWD/.asha/config.json" ]]; then
  jq -e '.memory_version == 2 and (.project_id | type == "string" and test("\\S"))' \
    "$PWD/.asha/config.json" >/dev/null 2>&1 \
    && pass "current project has stable Memory v2 project_id" \
    || nope "current project config lacks memory_version=2 or project_id (run /session:init)"
  # Reuse workspace policy, including private component Memory. Install --fix
  # does not authorize workspace repair; that remains workspace doctor --fix.
  if [[ -f "$PWD/.asha/workspace-init.json" ]]; then
    if workspace_report="$(python3 "$ASHA/plugins/session/tools/workspace_init.py" doctor --root "$PWD" 2>&1)"; then
      pass "current workspace doctor validates configured memory visibility and managed ignores"
    else
      nope "current workspace needs repair (run asha workspace doctor --fix)"
      printf '%s\n' "$workspace_report"
    fi
  fi
  current_decisions="$PWD/Memory/decisions.md"
  if [[ -f "$current_decisions" ]]; then
    decisions_measurement="$(python3 - "$memory_tool" "$current_decisions" <<'PY' 2>/dev/null || true
import importlib.util, pathlib, sys

tool = pathlib.Path(sys.argv[1]).resolve()
sys.path.insert(0, str(tool.parent))
spec = importlib.util.spec_from_file_location("memory_v2_decisions_doctor", tool)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
size = pathlib.Path(sys.argv[2]).stat().st_size
limit = module.DECISIONS_LIMIT
print(f"{size}\t{limit}\t{size:,}\t{limit:,}")
PY
)"
    IFS=$'\t' read -r decisions_size decisions_limit decisions_size_label decisions_limit_label \
      <<<"$decisions_measurement"
    if [[ "$decisions_size" =~ ^[0-9]+$ && "$decisions_limit" =~ ^[0-9]+$ ]]; then
      if (( decisions_size > decisions_limit )); then
        warn "current project Memory/decisions.md exceeds the ${decisions_limit_label}-byte publication cap (${decisions_size_label} bytes); trim it to current binding decisions before /session:save"
      else
        pass "current project Memory/decisions.md is within the ${decisions_limit_label}-byte publication cap"
      fi
    else
      warn "current project Memory/decisions.md size could not be checked against the publication cap"
    fi
  fi
  if command -v git >/dev/null 2>&1 \
      && git -C "$PWD" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    git -C "$PWD" check-ignore --no-index -q -- 'Work/session-state/.asha-ignore-probe.json' \
      && pass "current project actually ignores Work/session-state snapshots" \
      || nope "current project leaves Work/session-state JSON trackable (later negation? run /session:init)"
    git -C "$PWD" check-ignore --no-index -q -- 'Work/memory-migration/.asha-ignore-probe.json' \
      && pass "current project actually ignores Work/memory-migration reviews" \
      || nope "current project leaves Work/memory-migration reviews trackable (run /session:init)"
    git -C "$PWD" check-ignore --no-index -q -- '.asha/control-task.json' \
      && pass "current project working tree is ready to keep the Control task marker private" \
      || nope "current project working tree leaves .asha/control-task.json trackable (run /session:init, commit the rule before using that immutable base)"
    # Report only: the index is the project's, and nothing here changes it.
    if [[ -n "$(git -C "$PWD/Memory" ls-files --cached --ignored --exclude-standard -- . 2>/dev/null || true)" ]]; then
      warn "current project ignores Memory/ but Git still tracks it (nothing changed; untracking is a separate step you take yourself)"
    fi
  else
    grep -Fxq '/Work/session-state/' "$PWD/.gitignore" 2>/dev/null \
      && pass "current non-Git project declares /Work/session-state/ ignored" \
      || nope "current project does not declare /Work/session-state/ ignored (run /session:init)"
    grep -Fxq '/Work/memory-migration/' "$PWD/.gitignore" 2>/dev/null \
      && pass "current non-Git project declares /Work/memory-migration/ ignored" \
      || nope "current project does not declare /Work/memory-migration/ ignored (run /session:init)"
    grep -Fxq '/.asha/control-task.json' "$PWD/.gitignore" 2>/dev/null \
      && pass "current non-Git project declares the Control task marker ignored" \
      || nope "current project does not declare /.asha/control-task.json ignored (run /session:init)"
  fi
else
  info_line "current directory is not an initialized Asha project; project_id/ignore checks skipped"
fi

# ===========================================================================
# Bin + identity checks (always run)
# ===========================================================================

section "bin + identity"

# ~/.local/bin/asha should resolve into THIS checkout (a different checkout is
# the stale-foreign state that strands installs — see bin/asha:harness_configured).
user_bin="$HOME/.local/bin/asha"
if [[ -L "$user_bin" ]]; then
  t="$(readlink -f "$user_bin" 2>/dev/null || true)"
  case "$t" in
    "$ASHA"/*) pass "$HOME_LABEL/.local/bin/asha resolves into this checkout" ;;
    *) nope "$HOME_LABEL/.local/bin/asha resolves elsewhere: $t (foreign checkout? rerun ./install.sh --bin all)" ;;
  esac
  while IFS= read -r shim; do
    [[ -e "$HOME/.local/bin/$shim" ]] || warn "shim missing: $HOME_LABEL/.local/bin/$shim (optional; ./install.sh --bin all)"
  done < <(asha_harness_shims)
elif [[ -e "$user_bin" ]]; then
  warn "$HOME_LABEL/.local/bin/asha exists but is not a symlink (legacy standalone wrapper?)"
else
  warn "asha dispatcher not installed at $HOME_LABEL/.local/bin/asha (optional; ./install.sh --bin all)"
fi
# Compare resolved entries: ~/.local/share/../bin or a symlinked spelling is
# still ~/.local/bin to the shell.
user_bin_dir="$(resolve_path "$HOME/.local/bin" 2>/dev/null || true)"
user_bin_on_path=0
IFS=: read -r -a path_entries <<<"$PATH"
for path_entry in ${path_entries[@]+"${path_entries[@]}"}; do
  if [[ "$path_entry" == "$HOME/.local/bin" ]] \
      || [[ -n "$user_bin_dir" && -n "$path_entry" \
            && "$(resolve_path "$path_entry" 2>/dev/null || true)" == "$user_bin_dir" ]]; then
    user_bin_on_path=1
    break
  fi
done
[[ $user_bin_on_path -eq 1 ]] || warn "$HOME_LABEL/.local/bin not in PATH"

# Repo identity file is a hard requirement of identity-merge.sh. The installer
# provisions the compact ~/.asha identity triplet when any file is absent.
if [[ -f "$ASHA/identity/asha-identity-system-prompt.md" ]]; then
  pass "repo identity file present"
else
  nope "repo identity file missing: identity/asha-identity-system-prompt.md"
fi
for f in soul.md voice.md keeper.md config.json; do
  [[ -f "${ASHA_HOME:-$HOME/.asha}/$f" ]] || warn "$HOME_LABEL/.asha/$f absent (rerun installer to seed it)"
done
identity_probe="$(mktemp)"
if "$ASHA/identity/identity-merge.sh" "$identity_probe" >/dev/null 2>&1; then
  identity_bytes="$(wc -c < "$identity_probe" | tr -d '[:space:]')"
  pass "compact identity merge valid ($identity_bytes bytes)"
else
  nope "compact identity merge invalid or over budget (run identity-merge.sh for details)"
fi
rm -f "$identity_probe"

# ===========================================================================
# Summary
# ===========================================================================

echo ""
if [[ $fail -eq 0 ]]; then
  echo "All checks pass. ($TARGET)"
  exit 0
else
  echo "$fail check(s) failed. See above. ($TARGET)"
  exit 1
fi
