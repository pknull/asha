---
title: "Explicit Memory v2 Save Pipeline"
description: "The manual fallback for an explicit Memory v2 save when the rendered session-save workflow is unavailable; never called by hooks"
type: guide
status: stable
---

# Explicit Memory v2 Save Pipeline

This page is the manual fallback when the rendered `session-save` workflow is
unavailable. It is never called by hooks.

## 1. Resolve the publication plane

```bash
ASHA_ROOT=/path/to/asha
TOOLS="$ASHA_ROOT/plugins/session/tools"
python3 "$TOOLS/save_scope.py" resolve --scope repo --start "$PWD"
```

For a workspace-owned handoff use `--scope workspace`. The JSON result supplies
`plane_base`, `memory_root`, `memory_rel`, and `commit_repo`. Use `--scope none`
by passing `--scope none` to the resolver and using the no-Git executor in
`plugins/session/commands/save.md`; do not use repository/Git discovery.

For a bare save, omit `--scope`. From the initialized standard non-Git chair
at `$ASHA_HOME/chair` (default `~/.asha/chair`), the resolver selects effective
scope `none` without invoking Git. This recognition applies to the exact chair
directory only; repository and workspace boundaries keep their ordinary
behavior. Arbitrary non-Git directories require explicit `none` and valid
Memory v2 initialization. A malformed Control marker or initialization refuses
the save.

## 2. Author from live context

Before drafting, read a coherent snapshot:

```bash
python3 "$TOOLS/memory_v2.py" read --project-dir "$PLANE_BASE" --format json
```

Retain `digests.active` and `digests.decisions` as `EXPECTED_ACTIVE` and
`EXPECTED_DECISIONS`. Verify current repository state, then draft two temporary files:

- `activeContext.md`: exactly `Objective`, `State`, `Next`, `Blockers`, at most
  4,096 UTF-8 bytes, with at most five Next items and five Blockers.
- `decisions.md`: one `Decisions` heading and current binding decisions only.

Do not read a harness transcript or derive semantic state from recovery JSON.

## 3. Validate and publish atomically

```bash
python3 "$TOOLS/memory_v2.py" publish \
  --project-dir "$PLANE_BASE" \
  --active-file "$ACTIVE_DRAFT" \
  --decisions-file "$DECISIONS_DRAFT" \
  --expected-active "$EXPECTED_ACTIVE" --expected-decisions "$EXPECTED_DECISIONS"
```

The validator checks both drafts before replacing either published file.
After publication, resolve `SAVE_SESSION_ID` only when proposing optional
learning evidence. Missing identity skips that optional step; it never blocks
publication or the Git step.

## 4. Review and verify

Inspect the exact Memory diff (where Git ignores Memory there is none: use the
publication receipt's `changed` list and `before`/`after` hashes) and run the
repository's required verification.
Correct stale or unverifiable claims by changing the drafts and publishing
again. Recovery state remains unpublished and ignored.

## 5. Commit and push, where Git tracks Memory

Unless the effective scope is `none`, run this for the selected plane, with
`NO_PUSH=1` when `--no-push` was requested. `git check-ignore` reports a file
only when it is ignored and untracked. Memory is ignored by default: the save is
then complete once published, with no commit and no push, and the step says so
in one line and succeeds. A file Git still tracks, or does not ignore, is
committed and pushed. When such files hold no change, the step makes no commit,
says so, succeeds and still runs the push; a Git failure still fails the step.
Never force an ignored file in with `git add -f`.

```bash
MEMORY_STAGE=()
for NAME in activeContext.md decisions.md; do
  FILE="${MEMORY_REL:+$MEMORY_REL/}$NAME"
  rc=0; git -C "$COMMIT_REPO" check-ignore -q -- "$FILE" || rc=$?
  case "$rc" in
    0) ;;                          # ignored and untracked: it stays local
    1) MEMORY_STAGE+=("$FILE") ;;  # tracked (whatever the ignore rules say), or not ignored
    *) exit "$rc" ;;               # Git could not answer
  esac
done
if [ "${#MEMORY_STAGE[@]}" -eq 0 ]; then
  echo "Memory saved; Git ignores it here, so no commit and no push."
else
  for FILE in "${MEMORY_STAGE[@]}"; do
    if git -C "$COMMIT_REPO" ls-files --error-unmatch -- "$FILE" >/dev/null 2>&1; then
      git -C "$COMMIT_REPO" add -u -- "$FILE" || exit  # plain add fails on a tracked file under an ignore rule
    else
      git -C "$COMMIT_REPO" add -- "$FILE" || exit
    fi
  done
  rc=0; git -C "$COMMIT_REPO" diff --cached --quiet -- "${MEMORY_STAGE[@]}" || rc=$?
  case "$rc" in
    0) echo "Memory saved; nothing to commit." ;;
    1) git -C "$COMMIT_REPO" commit -m "Session save: ${MESSAGE:-$(date -u '+%Y-%m-%d %H:%M UTC')}" || exit ;;
    *) exit "$rc" ;;               # Git could not answer
  esac
  [ -n "${NO_PUSH:-}" ] || python3 "$TOOLS/push_retry.py" ensure --project-dir "$COMMIT_REPO"
fi
```

If `Work/markers/silence` exists, stop before all publication, learning, Git,
or push operations.
