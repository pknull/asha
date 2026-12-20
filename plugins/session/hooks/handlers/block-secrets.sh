#!/bin/bash
set -euo pipefail
# block-secrets.sh - PreToolUse hook for Asha
# Blocks access to sensitive credential files
#
# Override: CLAUDE_ALLOW_SECRETS=1 claude ...
# Exit codes: 0=allow, 2=block (stderr fed to Claude)
#
# Triggered by: Read, Edit, Write, MultiEdit operations
#
# With --paths, tool_input.file_paths is a list and every entry is checked in
# order: the Freehand bridge passes a command's words this way, in one process.
# A harness payload never selects this form; only the argument does.

# Override check - explicit opt-in allows access
[[ "${CLAUDE_ALLOW_SECRETS:-}" == "1" ]] && exit 0

# Read stdin JSON from Claude Code (PreToolUse provides tool_input)
INPUT=$(cat 2>/dev/null || true)

# Patterns to block (regex)
BLOCKED_PATTERNS=(
  '\.env$'             # .env files
  '\.env\.'            # .env.local, .env.production, etc.
  'secrets\.json'      # Generic secrets file
  'credentials\.json'  # Generic credentials
  '\.pem$'             # SSL/TLS certificates
  '\.key$'             # Private keys
  'id_rsa'             # SSH private keys (RSA)
  'id_ed25519'         # SSH private keys (Ed25519)
  'id_ecdsa'           # SSH private keys (ECDSA)
  'id_dsa'             # SSH private keys (DSA)
  '\.p12$'             # PKCS#12 keystores
  '\.pfx$'             # Windows certificate stores
  '\.keystore$'        # Java keystores
  'htpasswd'           # Apache password files
  'shadow$'            # Unix shadow password file
  '\.npmrc$'           # npm auth tokens
  '\.pypirc$'          # PyPI auth tokens
  '\.netrc$'           # Network credentials
  '\.git-credentials$' # Git credential store
)

# Block, and leave, when PATH matches a pattern. An empty path is none.
check_path() {
  local file_path="$1" pattern
  [[ -n "$file_path" ]] || return 0
  for pattern in "${BLOCKED_PATTERNS[@]}"; do
    if [[ "$file_path" =~ $pattern ]]; then
      echo "BLOCKED: Secrets file access denied: $file_path" >&2
      echo "Pattern matched: $pattern" >&2
      echo "" >&2
      echo "To override for this session:" >&2
      echo "  CLAUDE_ALLOW_SECRETS=1 claude ..." >&2
      exit 2
    fi
  done
}

# Extract file path: prefer env var, fall back to stdin JSON
if [[ -n "${CLAUDE_FILE_PATH:-}" ]]; then
  check_path "$CLAUDE_FILE_PATH"
elif [[ -n "$INPUT" && "${1:-}" == "--paths" ]]; then
  # Judge each path as it arrives: the bridge allows on a timeout, so a costly
  # path must not delay the verdict on another.
  while IFS= read -r -d '' FILE_PATH; do
    # $(...) drops trailing newlines, as it does for a single path below.
    [[ "$FILE_PATH" != *$'\n' ]] || FILE_PATH="$(printf '%s' "$FILE_PATH")"
    check_path "$FILE_PATH"
  done < <(echo "$INPUT" | jq -j '.tool_input.file_paths[] | split("\u0000") | join(""), "\u0000"' 2>/dev/null)
elif [[ -n "$INPUT" ]]; then
  check_path "$(echo "$INPUT" | jq -r '.tool_input.file_path // empty' 2>/dev/null || true)"
fi

exit 0
