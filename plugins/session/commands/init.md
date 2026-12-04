---
name: session-init
description: "Initialize the compact Memory v2 project contract"
argument-hint: ""
allowed-tools: ["Bash", "Read"]
---

# Initialize Memory v2

Resolve the repository root from the harness payload/current Git worktree and
run:

```bash
ASHA_ROOT="${ASHA_ROOT:-$(jq -r '.asha_root // empty' "${ASHA_HOME:-$HOME/.asha}/config.json" 2>/dev/null)}"
PROJECT_DIR="${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel)}"
python3 "$ASHA_ROOT/plugins/session/tools/memory_v2.py" init --project-dir "$PROJECT_DIR"
```

This creates only:

```text
.asha/config.json                    # stable project_id + memory_version: 2
Memory/activeContext.md              # four-section, 4 KiB publication
Memory/decisions.md                  # current binding decisions
Work/session-state/                  # ignored unpublished recovery snapshots
.gitignore                           # .asha/, Memory recovery and Control private rules
```

`.asha/` is a tool folder: it is ignored whole and never committed. A line that
re-includes it (`!.asha/`, `!.asha/config.json` and the like) is removed; every
other line stays. Files committed earlier stay tracked until the user removes
them from the index. A fresh clone is initialised again and gets a new
`project_id`; see
[local project state](../../../docs/memory-architecture.md#local-project-state-asha).

For repositories that also use workspace init/repair, the optional project config
setting `"memory_visibility": "private"` keeps the workspace's `Memory/`, `Work/`,
`knowledge/` and `memory-local/` ignored. Preserve existing config keys and the
project identity when adding it, and set it again in a fresh clone before the
workspace rules are applied. `/session:init` preserves
this setting; apply its workspace rules with `asha workspace init` or, for an
existing workspace, `asha workspace doctor --root . --fix`. Omitted or `"tracked"`
retains the existing trackable workspace publications. This setting neither
untracks existing files nor changes save scope; Git cleanup is a separate step.

Initialization preserves an existing `project_id`, existing published v2
files, and all legacy material. If either published path contains a legacy or
invalid v2 handoff, initialization fails before changing the config; rewrite
that file in the v2 format first. It never deletes or silently republishes
legacy material. It ignores `.asha/` whole, adds narrow ignores for
`/Work/session-state/` and the private `/Work/memory-migration/` directory that
holds earlier migration reviews and backups, and keeps the fixed Control
transport rules `/.asha/control-task.json`, `/.asha/result.json`, and
`/.asha/outbox/`.
Initialization upgrades earlier managed blocks idempotently and preserves
user comments and rules, reasserting the managed suffix after later negations.
The rules must be committed before an immutable task base gains that authority;
changing only the working tree or global excludes does not authorize an older
selected commit. A typed prerequisite offers only its listed missing Control
rules: applying it changes `.gitignore`, never commits or starts a task. Commit
the reviewed patch and explicitly select the new base before retrying.
