---
name: session-save
description: "Publish compact Memory v2 from live context and validate; commit and push only where Git tracks Memory"
argument-hint: "[--scope repo|workspace|none] [--no-push] [commit message]"
allowed-tools: ["Bash", "Read", "Write"]
---

# Save Session

This explicit command is the **only semantic publication path** for a chair or
Room session. Never call it from a lifecycle hook, timer, background process, or
transcript parser. The other explicit writer is the project-worker completion or operator-requested close
handoff of a Control project session (`asha control session handoff`), which
publishes the model's own drafts through the same validator with a
compare-and-swap and no Git seam; see `docs/session-hub.md`.

## Contract

1. Resolve the effective plane through
   `"$ASHA_ROOT/plugins/session/tools/save_scope.py" resolve`, passing
   `--scope` only when the user supplied it. For bare and explicit `none`
   saves, the resolver checks a strict `.asha/control-task.json` marker before
   repository or Git discovery; a malformed marker fails closed. Bare save in
   a valid managed Control workspace becomes effective scope `none`. Explicit
   `repo` and `workspace` bypass marker discovery and keep their existing
   ordinary-plane meaning. Explicit `none` performs no Git discovery.
   A bare save from the exact standard chair directory, `$ASHA_HOME/chair`
   (default `~/.asha/chair`), also becomes `none` when that directory has valid
   Memory v2 initialization and no repository or workspace boundary. The chair
   route performs no Git discovery. Other directories, including children of
   the chair, retain ordinary scope resolution; use explicit `none` for other
   initialized non-Git projects. A profile environment variable alone does not
   identify a chair, and malformed initialization fails closed.
2. Set `TOOLS="$ASHA_ROOT/plugins/session/tools"`. Before drafting, run
   `python3 "$TOOLS/memory_v2.py" read --project-dir "$PLANE_BASE" --format json`.
   Retain both `digests.active` and `digests.decisions` as `EXPECTED_ACTIVE` and
   `EXPECTED_DECISIONS` alongside the coherent file contents. Missing or stale
   baselines refuse publication: re-read, merge contributions, and retry. Never
   compute a fresh baseline to justify an already-written draft.
   Read the live conversation and verify every state claim against current
   disk. A recovery snapshot is low-authority orientation only.
3. Draft, from live model context:
   - `activeContext.md`, at most 4,096 UTF-8 bytes, with exactly the level-one
     headings `Objective`, `State`, `Next`, and `Blockers` in that order;
   - `decisions.md`, at most 65,536 UTF-8 bytes, headed only `Decisions`,
     containing current binding decisions—not a history. Remove decisions that
     no longer bind.
   `Next` and `Blockers` each contain at most five items.
4. Write both drafts outside `Memory/`. Choose an owned private scratch
   `PUBLICATION_FILE` for the JSON receipt. When effective scope is `none`, run
   the executable managed path below. It publishes through the validator,
   returns a receipt from the validated bytes under the publication lock, resolves the local save
   identity, and has no Git seam:

   ```bash
   SAVE_NONE_SCOPE=()
   if [[ "${REQUESTED_SCOPE:-}" == "none" ]]; then SAVE_NONE_SCOPE=(--scope none); fi
   python3 "$TOOLS/save_none.py" publish "${SAVE_NONE_SCOPE[@]}" --start "$PLANE_BASE" \
     --active-file "$ACTIVE_DRAFT" --decisions-file "$DECISIONS_DRAFT" \
     --expected-active "$EXPECTED_ACTIVE" --expected-decisions "$EXPECTED_DECISIONS" > "$PUBLICATION_FILE" || exit
   ```

   For effective `repo` or `workspace`, publish directly through the validator:

   ```bash
   TOOLS="$ASHA_ROOT/plugins/session/tools"
   python3 "$TOOLS/memory_v2.py" publish --project-dir "$PLANE_BASE" \
     --active-file "$ACTIVE_DRAFT" --decisions-file "$DECISIONS_DRAFT" \
     --expected-active "$EXPECTED_ACTIVE" --expected-decisions "$EXPECTED_DECISIONS" > "$PUBLICATION_FILE" || exit
   ```

   A later publication is reported as superseded, not a failed earlier save.
   The validator checks both drafts before either replacement and writes by
   same-directory `fsync` + `os.replace`. Never bypass it with direct edits.
5. Inspect and show the resulting change. For effective scope `none`, use only
   the exact before/after Memory hashes and changed-path list emitted by
   `save_none.py`; do not invoke `git diff`, Git discovery, staging, commit, or
   push. For `repo` or `workspace`, show the Git diff; where Git ignores Memory
   there is none, so show the receipt's `changed` list and `before`/`after`
   hashes. Run relevant verification
   for code/config changed during the session. Correct and republish stale,
   vague, or unverifiable drafts.
6. Subject to silence, a save may author learning proposals. In a Control
   Room, use the verified publication's `hub_session_id` as `SAVE_SESSION_ID`
   for these proposals. Outside a Room, resolve the native identity below.
   Propose at most three cross-project learning candidates when the evidence
   warrants it. Resolve the save identity from `ASHA_SESSION_ID`, then
   `CLAUDE_CODE_SESSION_ID`, then `CODEX_THREAD_ID`; Copilot may fall back to
   its current/latest validated recovery snapshot. The manager obtains the
   stable project id from `.asha/config.json`:

   ```bash
   if [[ -n "${SAVE_SESSION_ID:-}" ]] || SAVE_SESSION_ID="$(python3 "$TOOLS/save_identity.py" \
       --project-dir "$PLANE_BASE" --harness "${ASHA_HARNESS:-}")"; then
     python3 "$TOOLS/learnings_manager.py" propose \
       --id ID --trigger TRIGGER --action ACTION --reason REASON \
       --project-dir "$PLANE_BASE" --session-id "$SAVE_SESSION_ID" || true
     python3 "$TOOLS/learnings_manager.py" activate-if-eligible --id ID \
       --project-dir "$PLANE_BASE" || true
   else
     echo "learning evidence skipped: session identity unavailable" >&2
   fi
   ```

   For effective scope `none`, reuse a non-null session identity returned by
   `save_none.py`; a null identity with `identity_status=skipped` is nonfatal
   and skips learning evidence. Do not run `save_identity.py` again. The learning manager is
   a local filesystem operation and must remain no-Git on this path. If a
   future identity or learning implementation requires Git, skip it whenever
   effective scope is `none`.

   A learning activates only after three distinct session ids across two
   project ids. This is a user-controlled corroboration heuristic over local
   save evidence, not a security boundary: a second clone of one project has its
   own project id and counts as a second project. Candidates are not
   SessionStart instructions. A learning proposal failure is non-fatal after
   publication: report it and continue to the diff and the Git step.

   Once the store carries the OKF marker, run the strict bundle gate after the
   learning writes and report its verdict beside the Memory result. Exit 1 is
   "Memory saved; learnings bundle failed strict validation" with the printed
   lints; exit 2 is "Memory saved; learnings validator unavailable" (PyYAML
   missing or a bad path). Neither is a pass, neither undoes the Memory
   publication, and neither is omitted from the summary:

   ```bash
   LEARNINGS="${ASHA_HOME:-$HOME/.asha}/learnings"
   if [[ -f "$LEARNINGS/.okf-0.2.json" ]]; then
     python3 "$ASHA_ROOT/plugins/okf/tools/okf_validate.py" "$LEARNINGS" --strict \
       || echo "learnings bundle gate failed (rc=$?)" >&2
     python3 "$ASHA_ROOT/plugins/okf/tools/okf_index.py" "$LEARNINGS" --check \
       || echo "learnings indexes are stale (a derived write failed earlier); the next learning save rebuilds them" >&2
   fi
   ```
7. Unless the **effective** scope is `none`, run the Git step below, exactly as
   written, for the selected plane. Set `NO_PUSH=1` for `--no-push`. It asks
   `git check-ignore` about each of the two files; that reports a file only when
   it is ignored **and** untracked. Memory is ignored by default, and then the
   save is complete once published: **no commit and no push**, the step prints
   one line saying so, and the save succeeds. Report that line; never force the
   files in with `git add -f`. A file that Git still tracks (whatever the ignore
   rules say), or does not ignore, is staged, committed, and pushed through the
   durable push path unless `--no-push`. When those files hold no change, the
   step makes no commit, says so, succeeds and still runs the push; a Git failure
   still fails the step. Only the plane's `activeContext.md` and `decisions.md`
   are staged; do not stage unrelated work:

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

## Control publication record

A verified Control worker or Room gets `hub_publication_status` from the
publisher (under `publication` on scope none): `recorded` means Control shows
the session as saved; `unavailable` means the Memory transaction succeeded but
Control could not record it, so say so. When closing, a save that lands before
the close's deadline lets it close as saved; name the close with `--request ID`
on handoff commands if you use them.

Silence, failed saves, denied permissions or scope restrictions require a blocked
handoff (`asha control session handoff --outcome blocked --detail REASON --json`)
and an honest needs-input report. Never use a no-update attestation to hide an
unsaved durable change. Recording the save does not authorize the Git steps
above when the user's assignment withholds commit/push authority.

## Hard exclusions

Do not read Claude/Codex/Copilot/OpenCode transcript stores. Do not derive or
archive events. Do not run a pattern analyzer, recall index, nudge metric,
calibration extractor, or automatic save. Do not modify identity files.

## Silence

If `Work/markers/silence` exists, stop before publication, learning mutation,
Git commit, or push.
