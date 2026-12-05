#!/usr/bin/env bash
# Every no-argument Asha launch enters the stable operator seat. Passthrough
# arguments and Control-managed launch markers preserve the caller's cwd.
set -euo pipefail

# Sandbox hermeticity: an operator shell exporting these must not leak in.
unset ASHA_HOME XDG_STATE_HOME XDG_DATA_HOME ASHA_SEAT 2>/dev/null || true

SCRIPT_DIR="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$SCRIPT_DIR")"
DISPATCHER="$REPO_ROOT/bin/asha"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
CODEX_SHIM="$WORK/asha-codex"
ln -s "$DISPATCHER" "$CODEX_SHIM"

PASS=0
FAIL=0
ok() { echo "  ✓ $1"; PASS=$((PASS + 1)); }
fail() { echo "  ✗ $1" >&2; FAIL=$((FAIL + 1)); }

HOME_DIR="$WORK/home"
SCRATCH="$WORK/caller"
CHAIR_DIR="$HOME_DIR/.asha/chair"
CAPTURE="$WORK/argv"
ENVCAP="$WORK/env"
mkdir -p "$HOME_DIR/.asha/cache" "$HOME_DIR/bin" "$SCRATCH"
printf 'SOUL\n' >"$HOME_DIR/.asha/soul.md"
printf 'VOICE\n' >"$HOME_DIR/.asha/voice.md"
printf 'KEEPER\n' >"$HOME_DIR/.asha/keeper.md"
printf 'OPERATION RULES\n' >"$HOME_DIR/.asha/operation.md"

# Satisfy the launcher's freshness gate: native config plus one skill symlink
# into this checkout for each harness home used by the suite.
for home in "$HOME_DIR/.claude" "$HOME_DIR/.codex"; do
  mkdir -p "$home/skills"
  ln -s "$REPO_ROOT/plugins/test" "$home/skills/test-fixture"
done
printf '{}\n' >"$HOME_DIR/.claude/settings.json"
printf '\n' >"$HOME_DIR/.codex/config.toml"

for harness in claude codex; do
  cat >"$HOME_DIR/bin/$harness" <<'EOF'
#!/usr/bin/env bash
printf '%s\0' "$@" >"$ASHA_TEST_CAPTURE"
env >"$ASHA_TEST_ENV"
EOF
  chmod +x "$HOME_DIR/bin/$harness"
done

run_asha() {
  local cwd="$1"
  shift
  local launcher="${ASHA_TEST_LAUNCHER:-$DISPATCHER}"
  local -a envargs=()
  while [[ "${1:-}" == *=* ]]; do
    envargs+=("$1")
    shift
  done
  rm -f "$CAPTURE" "$ENVCAP"
  if (cd "$cwd" && env -u ASHA_HOME -u ASHA_SEAT -u ASHA_PERSONA \
      -u ASHA_CONTROL_MANAGED -u ASHA_COORDINATOR_LAUNCH \
      -u ASHA_ROOM_ID -u ASHA_ORCHESTRATION_COORDINATOR_ID \
      -u ASHA_ORCHESTRATOR_STANCE -u ASHA_ORCHESTRATOR_BRIEF_FILE \
      -u ASHA_CONFIG -u ASHA_INSTRUCTIONS_FILE -u ASHA_CLAUDE_INSTRUCTIONS_FILE \
      HOME="$HOME_DIR" PATH="$HOME_DIR/bin:$PATH" \
      ASHA_CLAUDE_CMD="$HOME_DIR/bin/claude" ASHA_CODEX_CMD="$HOME_DIR/bin/codex" \
      ASHA_TEST_CAPTURE="$CAPTURE" ASHA_TEST_ENV="$ENVCAP" \
      "${envargs[@]}" \
      "$launcher" "$@" >/dev/null 2>"$WORK/stderr"); then
    LAST_STATUS=0
  else
    LAST_STATUS=$?
  fi
}

run_codex_shim() {
  ASHA_TEST_LAUNCHER="$CODEX_SHIM" run_asha "$@"
}

env_value() { sed -n "s/^$1=//p" "$ENVCAP" 2>/dev/null | head -1; }
env_has() { grep -q "^$1=" "$ENVCAP" 2>/dev/null; }

argv_ends_with() {
  local expected_first="$1" expected_second="$2"
  local -a actual=()
  mapfile -d '' -t actual <"$CAPTURE"
  local count="${#actual[@]}"
  [[ $count -ge 2 \
     && "${actual[$((count - 2))]}" == "$expected_first" \
     && "${actual[$((count - 1))]}" == "$expected_second" ]]
}

codex_has_chair_trust() {
  local expected="projects={\"$CHAIR_DIR\"={trust_level=\"trusted\"}}"
  local previous="" arg
  while IFS= read -r -d '' arg; do
    if [[ "$previous" == "-c" && "$arg" == "$expected" ]]; then
      return 0
    fi
    previous="$arg"
  done <"$CAPTURE"
  return 1
}

argv_has_exact() {
  local expected="$1" arg
  while IFS= read -r -d '' arg; do
    [[ "$arg" == "$expected" ]] && return 0
  done <"$CAPTURE"
  return 1
}

printf '{"default_harness": "claude"}\n' >"$HOME_DIR/.asha/config.json"
run_asha "$SCRATCH"
if [[ $LAST_STATUS -eq 0 \
   && "$(env_value PWD)" == "$CHAIR_DIR" \
   && "$(env_value ASHA_SEAT)" == "1" \
   && -d "$CHAIR_DIR" \
   && "$(stat -c '%a' "$CHAIR_DIR")" == "700" ]]; then
  ok "bare launch creates and enters the mode-700 seat"
else
  fail "bare launch creates and enters the mode-700 seat (status=$LAST_STATUS; pwd=$(env_value PWD); seat=$(env_value ASHA_SEAT); stderr=$(cat "$WORK/stderr"))"
fi

run_asha "$SCRATCH" claude
if [[ $LAST_STATUS -eq 0 \
   && "$(env_value PWD)" == "$CHAIR_DIR" \
   && "$(env_value ASHA_SEAT)" == "1" ]]; then
  ok "explicit no-argument harness launch enters the seat"
else
  fail "explicit no-argument harness launch enters the seat (status=$LAST_STATUS; pwd=$(env_value PWD); seat=$(env_value ASHA_SEAT); stderr=$(cat "$WORK/stderr"))"
fi

run_asha "$SCRATCH" claude PAYLOAD
if [[ $LAST_STATUS -eq 0 \
   && "$(env_value PWD)" == "$SCRATCH" ]] \
   && ! env_has ASHA_SEAT; then
  ok "explicit harness arguments preserve the caller cwd without ASHA_SEAT"
else
  fail "explicit harness arguments preserve the caller cwd without ASHA_SEAT (status=$LAST_STATUS; pwd=$(env_value PWD); stderr=$(cat "$WORK/stderr"))"
fi

run_asha "$SCRATCH" ASHA_COORDINATOR_LAUNCH=tok claude
if [[ $LAST_STATUS -eq 0 \
   && "$(env_value PWD)" == "$SCRATCH" ]] \
   && ! env_has ASHA_SEAT; then
  ok "explicit coordinator launch preserves the caller cwd without ASHA_SEAT"
else
  fail "explicit coordinator launch preserves the caller cwd without ASHA_SEAT (status=$LAST_STATUS; pwd=$(env_value PWD); stderr=$(cat "$WORK/stderr"))"
fi

run_asha "$SCRATCH" ASHA_PERSONA=0 claude
if [[ $LAST_STATUS -eq 0 \
   && "$(env_value PWD)" == "$SCRATCH" ]] \
   && ! env_has ASHA_SEAT; then
  ok "explicit persona-free launch preserves the caller cwd without ASHA_SEAT"
else
  fail "explicit persona-free launch preserves the caller cwd without ASHA_SEAT (status=$LAST_STATUS; pwd=$(env_value PWD); stderr=$(cat "$WORK/stderr"))"
fi

dispatcher_yes_ok=1
for yes_flag in --yes -y; do
  run_asha "$SCRATCH" "$yes_flag" claude
  if [[ $LAST_STATUS -ne 0 \
     || "$(env_value PWD)" != "$SCRATCH" ]] \
     || env_has ASHA_SEAT \
     || argv_has_exact "$yes_flag"; then
    dispatcher_yes_ok=0
  fi
done
if [[ $dispatcher_yes_ok -eq 1 ]]; then
  ok "dispatcher --yes/-y skips the seat and consumes the configure flag"
else
  fail "dispatcher --yes/-y skips the seat and consumes the configure flag (status=$LAST_STATUS; pwd=$(env_value PWD); stderr=$(cat "$WORK/stderr"))"
fi

run_asha "$SCRATCH" -p hi
if [[ $LAST_STATUS -eq 0 \
   && "$(env_value PWD)" == "$SCRATCH" ]] \
   && ! env_has ASHA_SEAT \
   && argv_ends_with -p hi; then
  ok "default harness passthrough arguments preserve the caller cwd and argv"
else
  fail "default harness passthrough arguments preserve the caller cwd and argv (status=$LAST_STATUS; pwd=$(env_value PWD); stderr=$(cat "$WORK/stderr"))"
fi

printf '{"default_harness": "codex"}\n' >"$HOME_DIR/.asha/config.json"
run_asha "$SCRATCH"
if [[ $LAST_STATUS -eq 0 \
   && "$(env_value PWD)" == "$CHAIR_DIR" ]] \
   && codex_has_chair_trust \
   && ! argv_has_exact -a \
   && ! argv_has_exact never \
   && ! argv_has_exact --sandbox; then
  ok "bare Codex seat trusts the chair without coordinator posture"
else
  fail "bare Codex seat trusts the chair without coordinator posture (status=$LAST_STATUS; pwd=$(env_value PWD); stderr=$(cat "$WORK/stderr"))"
fi

run_codex_shim "$SCRATCH"
if [[ $LAST_STATUS -eq 0 \
   && "$(env_value PWD)" == "$CHAIR_DIR" \
   && "$(env_value ASHA_SEAT)" == "1" ]] \
   && codex_has_chair_trust; then
  ok "no-argument Codex shim enters the seat"
else
  fail "no-argument Codex shim enters the seat (status=$LAST_STATUS; pwd=$(env_value PWD); seat=$(env_value ASHA_SEAT); stderr=$(cat "$WORK/stderr"))"
fi

run_codex_shim "$SCRATCH" PAYLOAD
if [[ $LAST_STATUS -eq 0 \
   && "$(env_value PWD)" == "$SCRATCH" ]] \
   && ! env_has ASHA_SEAT \
   && argv_has_exact PAYLOAD; then
  ok "Codex shim arguments preserve the caller cwd and argv"
else
  fail "Codex shim arguments preserve the caller cwd and argv (status=$LAST_STATUS; pwd=$(env_value PWD); stderr=$(cat "$WORK/stderr"))"
fi

run_codex_shim "$SCRATCH" ASHA_COORDINATOR_LAUNCH=tok
if [[ $LAST_STATUS -eq 0 \
   && "$(env_value PWD)" == "$SCRATCH" ]] \
   && ! env_has ASHA_SEAT; then
  ok "Codex shim coordinator launch preserves the caller cwd without ASHA_SEAT"
else
  fail "Codex shim coordinator launch preserves the caller cwd without ASHA_SEAT (status=$LAST_STATUS; pwd=$(env_value PWD); stderr=$(cat "$WORK/stderr"))"
fi

run_codex_shim "$SCRATCH" ASHA_PERSONA=0
if [[ $LAST_STATUS -eq 0 \
   && "$(env_value PWD)" == "$SCRATCH" ]] \
   && ! env_has ASHA_SEAT; then
  ok "persona-free Codex shim preserves the caller cwd without ASHA_SEAT"
else
  fail "persona-free Codex shim preserves the caller cwd without ASHA_SEAT (status=$LAST_STATUS; pwd=$(env_value PWD); stderr=$(cat "$WORK/stderr"))"
fi

shim_yes_ok=1
for yes_flag in --yes -y; do
  run_codex_shim "$SCRATCH" "$yes_flag"
  if [[ $LAST_STATUS -ne 0 \
     || "$(env_value PWD)" != "$SCRATCH" ]] \
     || env_has ASHA_SEAT \
     || argv_has_exact "$yes_flag"; then
    shim_yes_ok=0
  fi
done
if [[ $shim_yes_ok -eq 1 ]]; then
  ok "Codex shim --yes/-y skips the seat and consumes the configure flag"
else
  fail "Codex shim --yes/-y skips the seat and consumes the configure flag (status=$LAST_STATUS; pwd=$(env_value PWD); stderr=$(cat "$WORK/stderr"))"
fi

printf '{"default_harness": "claude"}\n' >"$HOME_DIR/.asha/config.json"
mkdir -p "$CHAIR_DIR"
chmod 750 "$CHAIR_DIR"
run_asha "$SCRATCH"
if [[ $LAST_STATUS -eq 0 \
   && "$(env_value PWD)" == "$CHAIR_DIR" \
   && "$(stat -c '%a' "$CHAIR_DIR")" == "750" ]]; then
  ok "pre-existing seat keeps its customized mode"
else
  fail "pre-existing seat keeps its customized mode (status=$LAST_STATUS; pwd=$(env_value PWD); mode=$(stat -c '%a' "$CHAIR_DIR"); stderr=$(cat "$WORK/stderr"))"
fi

# The fake proves argv and exclusion behavior only. The chair must separately
# demonstrate visibility inside a real native Codex conversation.
startup_prompt_ok() {
  python3 - "$CAPTURE" <<'PY_CHECK'
import pathlib, re, sys
args = pathlib.Path(sys.argv[1]).read_bytes().split(b'\0')[:-1]
prompts = [v for v in args if v.startswith(b'Asha current activity observation\n')]
assert len(prompts) == 1 and args[-1] == prompts[0]
assert len(prompts[0]) <= 4096
assert re.search(rb'Observed at: [0-9]{4}-[0-9]{2}-[0-9]{2}T', prompts[0])
assert b'freshness:' in prompts[0] and b'no execution authority' in prompts[0]
assert b'Counts are observed lower bounds' in prompts[0] or b'counts unknown' in prompts[0]
PY_CHECK
}
no_startup_prompt() {
  local arg
  while IFS= read -r -d '' arg; do
    [[ "$arg" == 'Asha current activity observation'* ]] && return 1
  done <"$CAPTURE"
  return 0
}
run_asha "$SCRATCH" codex
if [[ $LAST_STATUS -eq 0 ]] && startup_prompt_ok \
   && ! env_has chair_entered && ! env_has chair_observation; then
  ok "successful Codex chair passes one bounded native initial PROMPT, with local decision"
else
  fail "Codex native PROMPT argument contract (not a native visibility acceptance)"
fi
run_codex_shim "$SCRATCH"
if [[ $LAST_STATUS -eq 0 ]] && startup_prompt_ok; then
  ok "Codex shim carries the same bounded native PROMPT"
else
  fail "Codex shim native PROMPT argument contract"
fi
exclusions_ok=1
for marker in ASHA_PERSONA=0 ASHA_CONTROL_MANAGED=1 ASHA_ROOM_ID=room \
              ASHA_COORDINATOR_LAUNCH=tok ASHA_ORCHESTRATION_COORDINATOR_ID=coord; do
  run_asha "$SCRATCH" "$marker" ASHA_SEAT=1 chair_entered=1 codex
  if [[ $LAST_STATUS -ne 0 || "$(env_value PWD)" != "$SCRATCH" ]] || ! no_startup_prompt; then
    exclusions_ok=0
  fi
done
if [[ $exclusions_ok -eq 1 ]]; then
  ok "worker Room coordinator and persona-off exclusions ignore forged seat decisions"
else
  fail "managed/excluded Codex launch injected startup or moved cwd"
fi
run_asha "$SCRATCH" ASHA_SEAT=1 chair_entered=1 codex PAYLOAD
if [[ $LAST_STATUS -eq 0 && "$(env_value PWD)" == "$SCRATCH" ]] \
   && no_startup_prompt && argv_has_exact PAYLOAD; then
  ok "caller ASHA_SEAT and local-variable lookalikes cannot append a PROMPT to explicit argv"
else
  fail "explicit argv startup exclusion"
fi
run_asha "$SCRATCH" ASHA_SEAT=1 --yes codex
if [[ $LAST_STATUS -eq 0 && "$(env_value PWD)" == "$SCRATCH" ]] && no_startup_prompt; then
  ok "--yes Codex launch excludes startup even with caller seat marker"
else
  fail "--yes startup exclusion"
fi
mkdir -m 700 "$WORK/failed-seat"
printf 'not a directory\n' >"$WORK/failed-seat/chair"
# Only the seat fails here: the identity is present, since a wrapped launch
# without one now refuses (#9) rather than running plain.
cp "$HOME_DIR/.asha/soul.md" "$HOME_DIR/.asha/voice.md" "$HOME_DIR/.asha/keeper.md" \
  "$WORK/failed-seat/"
run_asha "$SCRATCH" "ASHA_HOME=$WORK/failed-seat" ASHA_SEAT=1 codex
if [[ $LAST_STATUS -eq 0 && "$(env_value PWD)" == "$SCRATCH" ]] \
   && no_startup_prompt && ! env_has ASHA_SEAT; then
  ok "failed seat cannot inject startup and preserves caller cwd"
else
  fail "failed seat startup exclusion"
fi
run_asha "$SCRATCH" claude
if [[ $LAST_STATUS -eq 0 ]] && startup_prompt_ok; then
  ok "Claude chair receives the same bounded startup observation"
else
  fail "Claude chair startup observation"
fi

echo "test-seat: $PASS passed, $FAIL failed"
[[ $PASS -eq 21 && $FAIL -eq 0 ]]
