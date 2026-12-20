#!/usr/bin/env bash
# Source-scoped adapter for Freehand 0.1.6. No package changes or provider calls.
FREEHAND_HOME="$(asha_harness_home freehand)"
FREEHAND_HOOK_RECEIPT="${ASHA_HOME:-$HOME/.asha}/install-manifests/freehand-hooks.json"

freehand_settings() {
  local action="$1"
  shift
  python3 -I "${MARKET_ROOT:-$ASHA_ROOT}/lib/freehand_bridge.py" "$action" \
    --home "$FREEHAND_HOME" --custody "$FREEHAND_HOOK_RECEIPT" "$@"
}

freehand_check_version() {
  local cmd actual
  cmd="$(asha_harness_executable freehand)"
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "WARN: Freehand not on PATH; artifacts can be installed offline" >&2
    return 0
  fi
  actual="$("$cmd" --version 2>/dev/null)" || return 1
  # Startup injection depends on hook-before-prompt-loading, not a guessed
  # version range. Qualify the native lifecycle before widening this pin.
  [[ "$actual" == '0.1.6' || "$actual" == 'freehand 0.1.6' ]] || {
    echo "Freehand $actual is not qualified; this adapter requires 0.1.6" >&2
    return 1
  }
}

freehand_render_command() {
  python3 - "$1" <<'PY'
import json, re, sys
text = open(sys.argv[1], encoding='utf-8').read()
fm, body = text[4:].split('\n---\n', 1) if text.startswith('---\n') else ('', text)
m = re.search(r'^description:\s*(.+)$', fm, re.M)
description = m.group(1).strip().strip('\"\'') if m else 'Asha command'
print('---\ndescription: ' + json.dumps(description) + '\n---\n')
print('## Freehand harness adapter\n')
print('Use the Bash tool for read, write, edit and search intent. Freehand has no native '
      'named agents, Task/Agent/Workflow tool or independent-review facility. '
      'Do not invent delegation, run an independent gate inline, or silently launch '
      'another model. If a required step needs one, stop and report it unsupported. '
      'MCP calls use `freehand mcp tools` and `freehand mcp call` through Bash. '
      'Room save instructions outrank generic Git steps; a checkpoint authorizes no commit or push.\n')
print(body.lstrip(), end='')
PY
}

freehand_render_hook() {
  python3 - "${MARKET_ROOT:-$ASHA_ROOT}/lib/freehand_bridge.py" <<'PY'
import shlex, sys
print('#!/bin/sh\nexec python3 -I ' + shlex.quote(sys.argv[1]) + ' hook\n')
PY
}

freehand_install_skills() {
  local src="$1" ns="$2" kind="$3" skill name
  [[ -d "$src" ]] || return 0
  validate_skill_source "$src" "$kind" "$FREEHAND_HOME/skills"
  while IFS= read -r skill; do
    [[ -f "$skill/SKILL.md" ]] || continue
    if [[ "$kind" == imported ]]; then
      name="$ns-$(basename "$skill")"
      prepare_imported_skill_adapter "$skill" "$name"
      mklink_imported_skill "$skill" "$ASHA_IMPORTED_SKILL_ADAPTER" "$FREEHAND_HOME/skills/$name" freehand-skill
    else
      name="$(plugin_skill_destination_name "$skill" "$ns")" || continue
      mklink "$skill" "$FREEHAND_HOME/skills/$name" freehand-skill "$kind" || return $?
    fi
  done < <(skill_dirs_from_source "$src" "$kind")
}

freehand_install() {
  freehand_check_version || return $?
  local -a options=(--dry-run)
  [[ ${FORCE:-0} -eq 0 ]] || options+=(--force)
  # Refuse malformed or modified shared config before any mounts or staging.
  freehand_settings install "${options[@]}" || return $?
  local src ns kind label plugin cmd name prepared
  asha_artifact_begin freehand
  while IFS=$'\t' read -r src ns kind label; do
    [[ -n "$src" ]] || continue
    say "== [freehand] $label skills (ns=$ns) =="
    freehand_install_skills "$src" "$ns" "$kind" || return $?
  done < <(selected_user_skill_sources)
  while read -r plugin; do
    ns="$(ns_for "$plugin")"
    freehand_install_skills "$PLUGINS_DIR/$plugin/skills" "$ns" plugin || return $?
    for cmd in "$PLUGINS_DIR/$plugin/commands/"*.md; do
      [[ -f "$cmd" ]] || continue
      name="$ns-$(basename "$cmd" .md)"
      [[ "$name" =~ ^[a-z0-9][a-z0-9_-]{0,39}$ ]] || { echo "Invalid Freehand command name: $name" >&2; return 1; }
      prepared="$(mktemp)"
      freehand_render_command "$cmd" > "$prepared" || { rm -f "$prepared"; return 1; }
      asha_artifact_install_prepared freehand "$cmd" "$FREEHAND_HOME/commands/$name.md" freehand-command "$prepared" || { rm -f "$prepared"; return 1; }
      rm -f "$prepared"
    done
  done < <(selected_plugins)
  prepared="$(mktemp)"
  freehand_render_hook > "$prepared"
  asha_artifact_install_prepared freehand "$MARKET_ROOT/lib/freehand_bridge.py" "$FREEHAND_HOME/hooks/asha.sh" freehand-hook "$prepared" || { rm -f "$prepared"; return 1; }
  rm -f "$prepared"
  [[ ${DRY_RUN:-0} -eq 1 ]] || chmod 700 "$FREEHAND_HOME/hooks/asha.sh"
  options=()
  [[ ${DRY_RUN:-0} -eq 0 ]] || options+=(--dry-run)
  [[ ${FORCE:-0} -eq 0 ]] || options+=(--force)
  freehand_settings install ${options[@]+"${options[@]}"} || return $?
  asha_artifact_finalize freehand "$([[ -z "${ONLY:-}" ]] && echo 1 || echo 0)"
}

freehand_uninstall() {
  local -a options=()
  [[ ${DRY_RUN:-0} -eq 0 ]] || options+=(--dry-run)
  freehand_settings uninstall ${options[@]+"${options[@]}"} || return $?
  local links=0 artifacts=0
  [[ ! -d "$FREEHAND_HOME/skills" ]] || links="$(remove_symlinks_under "$FREEHAND_HOME/skills" 2)"
  artifacts="$(asha_artifact_uninstall freehand)"
  FREEHAND_UNINSTALL_TOTAL=$((links + artifacts))
  say "[freehand] removed $FREEHAND_UNINSTALL_TOTAL managed artifact(s)"
}

freehand_drift_check() {
  local result=0 plugin ns cmd name
  freehand_check_version || result=1
  asha_artifact_doctor freehand || result=1
  freehand_settings check || result=1
  if [[ ! -x "$FREEHAND_HOME/hooks/asha.sh" ]] || ! cmp -s "$FREEHAND_HOME/hooks/asha.sh" <(freehand_render_hook); then
    echo 'Freehand hook missing, non-executable or stale' >&2; result=1
  fi
  while read -r plugin; do
    ns="$(ns_for "$plugin")"
    for cmd in "$PLUGINS_DIR/$plugin/commands/"*.md; do
      [[ -f "$cmd" ]] || continue
      name="$ns-$(basename "$cmd" .md)"
      if ! cmp -s "$FREEHAND_HOME/commands/$name.md" <(freehand_render_command "$cmd"); then
        echo "Freehand command missing or stale: $name" >&2; result=1
      fi
    done
  done < <(selected_plugins)
  return "$result"
}

freehand_launch() {
  local cmd dir brief
  cmd="$(asha_harness_executable freehand)"
  command -v "$cmd" >/dev/null 2>&1 || die "Freehand executable not found: $cmd"
  case "${1:-}" in
    login|logout|status|models|sessions|trace|skills|mcp|acp|web|stats|doctor|gc|update|check|--help|-h|--version)
      unset ASHA_FREEHAND_LAUNCH_DIR
      exec "$cmd" "$@" ;;
  esac
  unset ASHA_FREEHAND_LAUNCH_DIR FREEHAND_SESSION
  if ! asha_persona_enabled; then exec "$cmd" "$@"; fi
  freehand_check_version || die 'Freehand lifecycle is unqualified'
  freehand_settings check || die 'Freehand startup hook is unavailable; reinstall freehand'
  [[ -x "$FREEHAND_HOME/hooks/asha.sh" ]] && cmp -s "$FREEHAND_HOME/hooks/asha.sh" <(freehand_render_hook) \
    || die 'Freehand startup hook differs from current source; reinstall freehand'
  mkdir -p "$ASHA_HOME/cache"
  dir="$(mktemp -d "$ASHA_HOME/cache/freehand-launch.XXXXXX")" || die 'cannot prepare Freehand context'
  if ! "$MERGE_SCRIPT" "$dir/context.md" >&2; then
    rm -f "$dir/context.md"; rmdir "$dir"
    asha_identity_unavailable "$cmd"
  fi
  if ! asha_render_operational_layer "$dir/operations.md"; then
    rm -f "$dir/context.md" "$dir/operations.md"; rmdir "$dir"
    die 'Freehand operational render failed'
  fi
  { printf '\n\n'; cat "$dir/operations.md"; } >> "$dir/context.md"
  rm -f "$dir/operations.md"
  if asha_orchestrator_stance_enabled; then
    brief="$(asha_orchestrator_brief_file)"
    [[ ! -s "$brief" ]] || { printf '\n\n'; cat "$brief"; } >> "$dir/context.md"
  fi
  export ASHA_FREEHAND_LAUNCH_DIR="$dir"
  exec python3 -I "$ASHA_ROOT/lib/freehand_launch.py" "$dir" "$cmd" "$@"
}
