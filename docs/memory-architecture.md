---
title: "Memory System v2"
description: "Memory v2: the authority order, deliberate publication versus bounded crash recovery, planes and workspace visibility"
type: guide
status: stable
---

# Memory System v2

Memory v2 separates deliberate semantic publication from bounded mechanical
crash recovery. Nothing infers meaning from host transcripts or hook telemetry.

## Authority order

1. Live system state and verified disk
2. Current explicit publication in `Memory/`
3. Unpublished recovery snapshot
4. Candidate or retired learning evidence

Lower tiers never overwrite higher tiers merely to make notes agree.

## Published semantic memory

Every repository or workspace operational plane has only:

```text
Memory/activeContext.md
Memory/decisions.md
```

A project's root `Memory/` is local working memory, not project content: it is
ignored by default and never committed unless the project opts in
([visibility](#workspace-git-visibility)). The files stay on disk and sessions
read and write them either way.

`activeContext.md` is no more than 4,096 UTF-8 bytes and has exactly four
level-one headings, in order: Objective, State, Next, Blockers. The latter two
hold at most five items each. `decisions.md` contains only current binding
decisions; resolved/superseded decisions leave the publication rather than
forming a history.

`/session:save` is the sole semantic writer. The live model drafts both files,
checks claims against disk, and calls `memory_v2.py publish`. Both drafts are
validated before publication. A project lock serializes publishers; a private,
ignored recovery journal rolls both files back after a partial replacement and
is replayed before the next validation/publication. Where Git tracks Memory, or
does not ignore it, the explicit command then commits the pair and pushes unless
`--scope none` or `--no-push` says otherwise; with no change to commit it makes
no commit, still runs the push, and succeeds. Where both files are ignored and
untracked, the save ends at publication: no commit, no push, one line saying so,
and success. The command asks `git check-ignore`, not a setting.
Every shipped reader acquires the same lock through `memory_v2.py read`, so it
cannot observe a mixed pair during the two sequential file replacements.

No hook, SessionEnd, OpenCode `dispose`, timer, or background process publishes
semantic memory or invokes Git.

One further explicit writer exists for Control project sessions: the graceful
close handoff (`asha control session handoff`). It is not a lifecycle save. The
operator's `session close` requests one final turn; the session's live model
drafts both files from its own context and Control publishes them through the
same validator, lock and journal, with a compare-and-swap on the digests the
model took before rereading the pair, so a concurrent save is never
overwritten (`docs/session-hub.md`, #136). The Stop hook only
carries that request to the model at a turn boundary; it never publishes. The
handoff path has no Git seam and never commits or pushes. See
`docs/session-hub.md`.

At SessionStart, every initialized project reads the pair through
`memory_v2.py startup-context`, which acquires the same publication lock and
labels the result as background state requiring verification. The active
handoff is included in full; decisions are bounded in the injected context and
the exact file path is given when the remainder must be read from disk. This is
orientation, not a lifecycle save.

## Unpublished recovery

Prompt and post-tool callbacks atomically replace:

```text
Work/session-state/<harness>-<session>.json
```

Each file is mode `0600`, no more than 2,048 bytes, project-local, path-safe,
secret-scrubbed, and isolated by session. Touched paths are deduplicated and
capped at ten. SessionStart removes snapshots older than seven days and may
surface the newest one with an explicit unpublished/verify-first label.
SessionEnd only adds its seal timestamp and prunes. `Work/markers/silence`
disables these writes. Silence does not hide an already-clean publication from
SessionStart; if a recovery journal is pending, the read fails closed rather
than repairing state behind the override.

## Learnings

One learning per file lives under:

```text
~/.asha/learnings/candidate/
~/.asha/learnings/active/
~/.asha/learnings/retired/
```

Evidence records date, harness session identity when available, stable project identity
from `.asha/config.json`, kind, and reviewed reason. Explicit save resolves
available native environment seams, with Copilot recovery as a fallback. Duplicate
`(session_id, project_id)` evidence does not count twice. Activation requires
three distinct positive sessions across two projects. This automatic gate is a
user-controlled corroboration heuristic, not a security boundary: a project is
the `project_id` in its local config, so a second clone of one project counts as
a second project. Activation
measures recurrence, not effect: nothing checks that an active learning improves
outcomes. Only active learnings are rendered at SessionStart, within a
4,500-byte budget; learnings past it, and a render that fails, are named rather
than dropped silently. SessionStart runs `maintain`, which replays a pending
transition journal and lists candidates stale 90 days after their last
corroboration in `.stale.json`; nothing retires or is deleted without the
Keeper's `retire` or `extend`. Contradiction is an explicit transition back to
candidate; retirement is explicit and keeps the record. The store is an OKF
v0.2 bundle once migrated; `docs/okf.md` holds the record mapping and the gate.

## Legacy Memory

The reviewed v1-to-v2 migration (`/session:consolidate`, the learning
manager's `migrate-plan`, `migrate-amend` and `migrate-apply`) was retired on
2026-10-07 after it had run on the one home that runs Asha. Initialization
still refuses a published file that is not valid v2; rewrite it in the v2
format first. Legacy sources, earlier review plans and private backups under
`Work/memory-migration/` stay where they are, and the narrow ignore rule for
that directory remains. `~/.asha/learnings/.migration-v2.json` is an inert
record of the completed migration.

## Separate workspace planes

The shared workspace root (`knowledge/` by default), private `memory-local/`,
and harness-native memory remain independent of the operational pair. The
shared root is an ordinary folder of Markdown notes: workspace init creates it
empty and the ignore policy below keeps it trackable, but Asha no longer lints,
indexes or promotes into it (the knowledge, promotion, work-item and worktree
tools were removed on 2026-10-07).

Repository and workspace publications are distinct planes. A workspace-root
session receives the workspace pair once plus metadata. A session in a
declared child repository receives the child pair and the workspace pair. The
SessionStart handler suppresses the workspace publication body only at the
root, preventing accidental duplicate injection without hiding either plane
from a child session.

### Local project state (`.asha/`)

A project's `.asha/` is a tool folder: its configuration, workspace manifest,
ownership record and Control transport files are local to one checkout. Both
`/session:init` and workspace init ignore it whole (`.asha/`) and write nothing
that re-includes part of it. When either meets a line that does (`!.asha/`,
`!.asha/config.json`, `!/.asha/...`, `!**/.asha/...`) it removes that line and
leaves the others; `asha workspace doctor --fix` does the same. Negations of
paths below another directory (`!sample/.asha/config.json`) are left alone.
Ignore rules do not untrack: files committed earlier stay tracked until
`git rm -r --cached .asha`, a separate step.

A fresh clone or new worktree therefore has no `.asha/` and is initialised
again:

- Set the project's own choices first: `mode_manifest_dir`
  ([rp README](../plugins/rp/README.md)) and, only for a project that commits
  its Memory, `"memory_visibility": "tracked"` (below) live in
  `.asha/config.json`. Without the latter, initialisation keeps `Memory/`
  ignored.
- Initialisation assigns a new `project_id`. Learnings corroboration counts
  evidence by that id, and Control project entries recorded under the old id
  need the project registered again.
- For a workspace, pass `--name` and every `--repo` again, and restore any hand
  edits to the manifest (custom memory roots, repository roles); until then, a
  managed block that is not private is rewritten for the default roots.
  `AGENTS.md`,
  `CLAUDE.md` and the Copilot instructions that came with the clone are taken
  back as Asha's when they are byte for byte what init would write; otherwise
  init asks for `--adopt` or `--force`.

Workspace detection, save scope resolution and learnings read these files from
disk; none of them asks whether Git tracks them.

### Workspace Git visibility

Workspace init and `asha workspace doctor --fix` write a managed `.gitignore`
block. It ignores the operational root (`/Memory/`), the personal root
(`memory-local/`), `.asha/`, `Work/worktrees/` and the narrow recovery and
migration directories, and keeps the shared notes root (`knowledge/`) trackable.
The rest of `Work/` is not ignored by it. `/session:init` ignores `/Memory/`,
`.asha/` and its narrow recovery and migration directories in its own block.

The optional top-level `memory_visibility` key in the selected project's
`.asha/config.json` changes this. Merge it into the existing config, preserving
the project identity and other settings:

```json
{
  "initialized": true,
  "memory_version": 2,
  "project_id": "existing-project-id",
  "memory_visibility": "tracked"
}
```

- Absent: the default above.
- `"private"`: the block instead ignores the entire operational, shared and
  personal roots (normally `Memory/`, `knowledge/`, `memory-local/`), all of
  `Work/`, and `.asha/`, with no re-inclusion rules.
- `"tracked"`: an explicit opt-in for a project that commits its Memory.
  Operational Markdown (`Memory/*.md`) is trackable, as the shared notes root is,
  `/session:init` writes no `/Memory/` rule, and saves commit. `.asha/` stays
  ignored.

Workspace init and repair refuse any other value before writing, and repair
refuses an unreadable or missing project config. `/session:init` treats any
other value as the default.

A managed block that is already private stays private while the key is absent:
its rules are kept, because the config and custom roots that wrote it are local
files that a clone does not have. Only `"tracked"` replaces it.

Lines outside the managed block stay where they are and as they are under every
setting. The exceptions are lines that re-include `.asha/` (above) and, while
Memory is ignored, lines that re-include the folder itself (`!Memory/`,
`!/Memory/`, with or without the final slash); both are removed. The managed
block goes last, so its own re-includes (the shared notes root, and Memory under
`"tracked"`) override an earlier hand-written ignore of those same paths.

Workspace repair does not read an umbrella's setting or modify child
repositories. An existing workspace that never set the key shows
`managed_ignore_drift` until repaired. The read-only doctor names the rules a
repair would add or remove, and those the managed block would move below:

```bash
asha workspace doctor --root .
asha workspace doctor --root . --fix
asha workspace doctor --root .
```

Doctor detects stale managed blocks and later negations, and repair reasserts the
selected policy at the end of `.gitignore`. The installation drift check delegates
initialized workspace checks to this same doctor; even with `--fix`, it reports
workspace drift without repairing project files.

Git ignores do not untrack files or erase history. Untracked Memory is not drift.
A project whose rules ignore Memory while its index still tracks it is reported
(`memory_tracked_while_ignored` from workspace doctor and status,
`tracked_while_ignored` from `/session:status`, a warning from the drift check)
and nothing is changed; until the files are removed from the index, saves keep
committing them. Any index or history cleanup is a separate authorized step.

## Harness seams

- Claude reads `hooks.json` directly and receives context in native
  `SessionStart` output. Claude Code replaces any hook output string over
  10,000 characters with a file path and a 2,000-character preview, so Memory
  and the operational layer (`operation.md` plus active learnings) ride
  separate entries, `session-start.sh` and the Claude-only
  `operational-context.sh`. Each admits context blocks in order within 9,500
  bytes and names any omitted block first.
- Codex renders the supported shared hooks to an installer-owned `hooks.json`,
  recorded in the generated-artifact ledger, and receives the same startup
  context from the shared handler. Hook setup reads the hooks feature flag and
  hash-bound hook trust from native `config.toml`. Search registration uses the
  separate Codex MCP CLI.
- Copilot installs one `asha-recovery.json`; its SessionStart wrapper carries
  the shared handler output in `additionalContext`.
- OpenCode generates `plugins/asha.js`, calling the same startup/recovery
  handlers through system-prompt transformation and sealing on dispose.

All four use the same coherent publication reader, validator, recovery writer,
and learning manager. The hook transports differ; the authority model does
not.

## Retired session experience

Session experience capture, review and adoption were retired on 2026-10-07
(subtraction N2); records captured before then stay unread in the Control
database. Ordinary and scope-none Memory publication require both pre-draft
snapshot digests.
