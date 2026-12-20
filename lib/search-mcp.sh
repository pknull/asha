#!/usr/bin/env bash
# Native user-scope search MCP registration. Sourced by install/uninstall.
asha_search_mcp() {
  local action="$1" target="$2" config home executable
  local -a options=()
  home="$(asha_harness_home "$target")" || return $?
  case "$target" in
    claude) config="${CLAUDE_CONFIG_DIR:-$HOME}/.claude.json" ;;
    codex) config="$home/config.toml" ;;
    pi) config="$home/mcp.json" ;;
    freehand) config="$home/config.json" ;;
    *) return 0 ;;
  esac
  executable="$(asha_harness_executable "$target")" || return $?
  if [[ "${DRY_RUN:-0}" -eq 1 ]]; then
    options+=(--dry-run)
  fi
  python3 -B "$MARKET_ROOT/lib/search_mcp_registration.py" "$action" "$target" "$config" \
    "$home/.asha-search-mcp.json" "$MARKET_ROOT/plugins/search/tools/search_mcp.py" \
    "${ASHA_HOME:-$HOME/.asha}/search.json" "${XDG_CACHE_HOME:-$HOME/.cache}/asha/search/index.sqlite3" \
    --executable "$executable" "${options[@]+"${options[@]}"}"
}
