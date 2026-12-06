---
name: code-jj-workspace
description: "Create and use an isolated jj workspace inside its repository. Use when starting parallel, isolated, or unattended work in a jj repository, or giving a worker or Room its own checkout."
---

# Work in a jj workspace

## Create the workspace

For a repository with `.jj/`, use `jj workspace add` for isolated work.
Keep the workspace under the project root so Codex and other sandboxed
harnesses with project write access can work there. Avoid `git worktree`
and sibling directories for these jobs.

Ensure the main checkout ignores `.workspaces/` so nested files stay out
of its status. The entry can live in the global Git ignore file
(`~/.config/git/ignore`). If no global rule applies, add `/.workspaces/`
to the repository's ignore rules before creating a workspace.

From the repository root, choose a unique task name. Create the parent
directory first because `jj workspace add` requires it to exist.

```bash
mkdir -p .workspaces && jj workspace add .workspaces/task-name
```

Append `-r <base>` to the add command when the assignment specifies a
starting revision. Use `.workspaces/task-name` as the working directory
for edits and tests. Give that path to the worker or Room you launch.

## Work inside it

Use jj exclusively for version control inside the workspace. In a nested
workspace in a colocated jj/Git repository, `git rev-parse --show-toplevel`
resolves to the main checkout. Tests and tools that invoke Git there can
act on the main checkout or inspect the wrong revision. Check how they
find their source tree before running them.

Run `jj status` in your workspace before verifying a revision or handing
it off. jj snapshots edits when a jj command runs in that workspace with
working-copy snapshots enabled. If a rebase or squash elsewhere rewrites
its working-copy commit, run `jj workspace update-stale` there before
trusting its files.

## Finish

Run `jj status` inside the workspace. Once its work is retained and
removal is authorized, log out of any signed-in scratch Codex home in the
workspace with `CODEX_HOME=/path/to/scratch-home codex logout`.
From the repository root, run `jj --ignore-working-copy workspace forget task-name`,
then `gio trash .workspaces/task-name`.
