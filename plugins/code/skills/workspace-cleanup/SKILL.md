---
name: code-workspace-cleanup
description: "Assess and retire Git worktrees and jj workspaces while preserving recoverable work and checking for active owners. Use when asked to clean up, retire, remove, or check whether a worktree or workspace can be discarded."
---

# Retire a worktree or workspace

Assess the named checkout first. Removal requires authorization for that
path. A session ending or a pull request merging gives evidence to inspect.
Workspace removal has its own scope.

## Check what will survive

1. From the retained repository, identify the exact checkout path and its
   registered worktree or workspace. Use `git worktree list --porcelain`
   or `jj --ignore-working-copy workspace list`. Establish the workspace
   name and path from the registration and launch record or other verified
   evidence. Preserve the primary checkout. Stop if identity is ambiguous.
2. Check whether a session, worker, or unfinished operation still uses the
   checkout. An idle session may still be waiting for input or handoff.
   Preserve active, waiting, or uncertain work. If several eligible
   checkouts depend on one another, check dependents first.
3. Inspect the target itself for tracked changes, untracked files, relevant
   ignored files, and unresolved merge or rebase state. For Git, start with
   `git status --short --untracked-files=all`. In a jj workspace,
   `--ignore-working-copy` shows only the recorded revision. At authorized
   cleanup, run `jj status` in the target before assessing the live working
   copy. It can snapshot pending changes. Check relevant ignored files
   separately in either tool.
4. Record the target HEAD or jj working-copy revision. Verify where its
   work survives after this checkout is gone. A retained local branch or
   bookmark can suffice. For Git, test ancestry with
   `git merge-base --is-ancestor <head> <retained-ref>`. For jj, check
   the exact revision against the ancestry of the retained ref. An empty jj
   working-copy commit can be forgotten once its parent history is retained
   and it contains no changes or conflict that must survive. When relying on
   a remote ref, establish that the remote still holds it. A clean status,
   stale tracking ref, or squash-merged pull request alone does not establish
   recoverability. Preserve the checkout if files or revisions lack a
   verified retained copy.

## Remove the authorized checkout

Recheck its identity, status, owners, and retained references immediately
before removal. For a Git worktree, use `git worktree remove <path>`
without force from the retained repository. For jj, run
`jj --ignore-working-copy workspace forget <name>` from the retained
repository, then send the exact local checkout directory to the desktop
trash with `gio trash <path>`. Preserve branches and bookmarks. A failed
guard or partial cleanup calls for reporting the exact registration and
disk state before taking another action.

Afterward check registration, path, and the retention ref. Report which
checkouts were removed, which were preserved, and where their work remains
recoverable.
