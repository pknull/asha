#!/usr/bin/env bash
# A wrapped launch exists to carry Asha's identity (#9). When that identity
# cannot be rendered or delivered, `asha <harness>` must exit non-zero with a
# clear message instead of quietly starting the plain harness. Launches that
# never carry the identity keep working: worker profiles, legacy
# ASHA_PERSONA=0 workers and native management subcommands. A successful
# launch still execs the harness, so its exit status and signals reach the
# caller unchanged.
set -uo pipefail

SCRIPT_DIR="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$SCRIPT_DIR")"
DISPATCHER="$REPO_ROOT/bin/asha"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

PASS=0
FAIL=0
ok() { echo "  ✓ $1"; PASS=$((PASS + 1)); }
fail() { echo "  ✗ $1" >&2; FAIL=$((FAIL + 1)); }

HOME_DIR="$WORK/home"
CAPTURE="$WORK/argv"
STDERR="$WORK/stderr"
mkdir -p "$HOME_DIR/.asha" "$HOME_DIR/bin"
write_identity() {
  printf 'SOUL\n' >"$HOME_DIR/.asha/soul.md"
  printf 'VOICE\n' >"$HOME_DIR/.asha/voice.md"
  printf 'KEEPER\n' >"$HOME_DIR/.asha/keeper.md"
}
write_identity
printf 'OPERATION RULES\n' >"$HOME_DIR/.asha/operation.md"

# Satisfy the launcher's freshness gate: native config where required, and one
# skill symlink into this checkout so each harness counts as configured.
for home in "$HOME_DIR/.claude" "$HOME_DIR/.codex" "$HOME_DIR/.copilot" \
            "$HOME_DIR/.config/opencode" "$HOME_DIR/.pi/agent"; do
  mkdir -p "$home/skills"
  ln -s "$REPO_ROOT/plugins/test" "$home/skills/test-fixture"
done
printf '{}\n' >"$HOME_DIR/.claude/settings.json"
printf '\n' >"$HOME_DIR/.codex/config.toml"

HARNESSES=(claude codex copilot opencode pi)
for harness in "${HARNESSES[@]}"; do
  cat >"$HOME_DIR/bin/$harness" <<'EOF'
#!/usr/bin/env bash
# Version and capability probes answer without counting as the launch.
case "${1:-}" in
  --version) [[ "$(basename "$0")" == pi ]] && echo "1.6.1" || echo "1.20.0"; exit 0 ;;
  --help) exit 0 ;;
esac
printf '%s\0' "$@" >"$ASHA_TEST_CAPTURE"
mode="${ASHA_TEST_STUB_MODE:-exit:0}"
case "$mode" in
  exit:*) exit "${mode#exit:}" ;;
  term) kill -TERM $$ ;;
esac
EOF
  chmod +x "$HOME_DIR/bin/$harness"
done

# run HARNESS [VAR=VALUE ...] -- [ARGS...]; sets RC. A scrubbed environment:
# nothing from the operator's shell (ASHA_HOME, profiles, Control markers)
# reaches the launcher.
run() {
  local harness="$1"
  shift
  local -a extra=()
  while [[ $# -gt 0 && "$1" != -- ]]; do extra+=("$1"); shift; done
  [[ "${1:-}" == -- ]] && shift
  rm -f "$CAPTURE" "$STDERR"
  (cd "$WORK" && env -i HOME="$HOME_DIR" PATH="$HOME_DIR/bin:$PATH" LANG=C.UTF-8 \
    ASHA_CLAUDE_CMD="$HOME_DIR/bin/claude" ASHA_CODEX_CMD="$HOME_DIR/bin/codex" \
    ASHA_COPILOT_CMD="$HOME_DIR/bin/copilot" ASHA_OPENCODE_CMD="$HOME_DIR/bin/opencode" \
    ASHA_PI_CMD="$HOME_DIR/bin/pi" ASHA_TEST_CAPTURE="$CAPTURE" \
    ${extra[@]+"${extra[@]}"} bash "$DISPATCHER" "$harness" "$@" >/dev/null 2>"$STDERR")
  RC=$?
}

launched() { [[ -f "$CAPTURE" ]]; }

echo "--- identity render failure refuses the wrapped launch ---"
mv "$HOME_DIR/.asha/soul.md" "$WORK/soul.md.away"
for harness in "${HARNESSES[@]}"; do
  run "$harness" -- PAYLOAD
  if [[ $RC -ne 0 ]] && ! launched && grep -qi 'identity' "$STDERR"; then
    ok "$harness: missing identity source exits $RC without launching the harness"
  else
    fail "$harness: missing identity source must refuse (rc=$RC, launched=$(launched && echo yes || echo no), stderr: $(tr '\n' ' ' <"$STDERR" 2>/dev/null))"
  fi
done

echo "--- launches that never render identity are unaffected ---"
for harness in "${HARNESSES[@]}"; do
  run "$harness" ASHA_SESSION_PROFILE=worker -- PAYLOAD
  if [[ $RC -eq 0 ]] && launched; then
    ok "$harness: worker profile launches without identity sources"
  else
    fail "$harness: worker profile launches without identity sources (rc=$RC, stderr: $(tr '\n' ' ' <"$STDERR" 2>/dev/null))"
  fi
  run "$harness" ASHA_PERSONA=0 -- PAYLOAD
  if [[ $RC -eq 0 ]] && launched; then
    ok "$harness: legacy ASHA_PERSONA=0 worker launches without identity sources"
  else
    fail "$harness: legacy ASHA_PERSONA=0 worker launches without identity sources (rc=$RC, stderr: $(tr '\n' ' ' <"$STDERR" 2>/dev/null))"
  fi
done
run claude -- doctor
if [[ $RC -eq 0 ]] && launched && [[ "$(tr '\0' ' ' <"$CAPTURE")" == "doctor " ]]; then
  ok "claude: native management subcommand is forwarded untouched"
else
  fail "claude: native management subcommand is forwarded untouched (rc=$RC)"
fi
run pi -- list
if [[ $RC -eq 0 ]] && launched && [[ "$(tr '\0' ' ' <"$CAPTURE")" == "list " ]]; then
  ok "pi: native management subcommand is forwarded untouched"
else
  fail "pi: native management subcommand is forwarded untouched (rc=$RC)"
fi
mv "$WORK/soul.md.away" "$HOME_DIR/.asha/soul.md"

echo "--- identity that cannot be delivered refuses the wrapped launch ---"
# Codex carries the render as one launch argument, capped at 120,000 bytes.
cp "$HOME_DIR/.asha/soul.md" "$WORK/soul.md.orig"
python3 -c 'import sys; open(sys.argv[1], "w").write("x" * 130000 + "\n")' "$HOME_DIR/.asha/soul.md"
run codex ASHA_IDENTITY_MAX_BYTES=400000 -- PAYLOAD
if [[ $RC -ne 0 ]] && ! launched && grep -qi 'identity' "$STDERR"; then
  ok "codex: an identity too large for one launch argument exits $RC without launching"
else
  fail "codex: an identity too large for one launch argument must refuse (rc=$RC, launched=$(launched && echo yes || echo no), stderr: $(tr '\n' ' ' <"$STDERR" 2>/dev/null))"
fi
mv "$WORK/soul.md.orig" "$HOME_DIR/.asha/soul.md"
# Copilot reads the identity from a generated instructions directory.
printf 'not a directory\n' >"$WORK/blocker"
run copilot ASHA_COPILOT_INSTR_DIR="$WORK/blocker/instr" -- PAYLOAD
if [[ $RC -ne 0 ]] && ! launched && grep -qi 'identity' "$STDERR"; then
  ok "copilot: an unwritable instructions directory exits $RC without launching"
else
  fail "copilot: an unwritable instructions directory must refuse (rc=$RC, launched=$(launched && echo yes || echo no), stderr: $(tr '\n' ' ' <"$STDERR" 2>/dev/null))"
fi

echo "--- a successful launch passes exit status and signals through ---"
for harness in "${HARNESSES[@]}"; do
  run "$harness" ASHA_TEST_STUB_MODE=exit:7 -- PAYLOAD
  if [[ $RC -eq 7 ]] && launched; then
    ok "$harness: harness exit status 7 reaches the caller"
  else
    fail "$harness: harness exit status 7 reaches the caller (rc=$RC, stderr: $(tr '\n' ' ' <"$STDERR" 2>/dev/null))"
  fi
  run "$harness" ASHA_TEST_STUB_MODE=term -- PAYLOAD
  if [[ $RC -eq 143 ]] && launched; then
    ok "$harness: harness death by SIGTERM reaches the caller as 143"
  else
    fail "$harness: harness death by SIGTERM reaches the caller as 143 (rc=$RC)"
  fi
done

echo ""
echo "test-launch-identity: $PASS passed, $FAIL failed"
[[ $FAIL -eq 0 ]]
