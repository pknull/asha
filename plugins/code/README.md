# Code Plugin

**Version**: 1.12.0

Development workflows for implementation, debugging, review, refactoring,
verification, game UX design review, PostgreSQL work, technical diagrams, and
guarded issue processing.

## Choose the right surface

| Need | Use | Why |
|---|---|---|
| Review a local diff | `/code:review` | Runs separate security, logic, edge-case, and maintainability lenses, then validates findings |
| Find a reading order for a large or mixed diff | `/code:review --guide` | Starts with the contract, then points to key implementation, tests, and paths to skim |
| Run repository checks | `/code:verify` | Detects the project type and runs the appropriate type, lint, test, and security tools |
| Check what a regression test catches | `/code:verify --audit TARGET` or `/code:review --audit TARGET` | Collects focused evidence with the repository's own runner |
| Implement a non-trivial change | `/code:orchestrate` | Routes the task through bounded specialist phases and preserves handoffs |
| Process eligible GitHub issues unattended | `/code:issue-loop` | Isolated worktrees, mechanical test gates, cold review, draft PRs only |
| Diagnose one difficult bug | Ask for the `debugger` agent | Direct specialist use is clearer than a full feature workflow |
| Design or review an application UI across layouts and inputs | Include the [adaptive UI checklist](references/adaptive-ui-review.md) in the project brief | Traces task completion, recovery, accessibility and version compatibility with evidence |
| Design or critique a game's menus and input flow | Ask for the `game-ux-designer` agent | Read-only recommendation checked against the project's own rule documents |
| Review or design PostgreSQL work | Ask for the `postgres` skill | Loads database-specific guidance without starting an orchestration |
| Read or act on GitHub with `gh` | Ask for the `github-cli` skill | Portable gh foundation: bounded reads, explicit writes, separately authorized merge and release |
| Give a task, worker, or Room its own jj checkout | Ask for the `jj-workspace` skill | Creates a workspace inside the project and explains how to work in it |
| Draw or render a technical diagram | Ask for the `plantuml` skill | Creates PlantUML from a description or code and renders or checks local sources |
| Check a version bump or release candidate | Ask for the `release-check` skill | Checks the candidate against the release base and verifies that earlier results still apply |
| Retire a Git worktree or jj workspace | Ask for the `workspace-cleanup` skill | Checks active ownership and recoverability before removing the checkout |

Commands coordinate work. Agents perform one bounded role. Skills add domain
instructions. Most users should start with a command rather than selecting a
chain of agents manually.

## Invocation by harness

| Harness | Invocation |
|---|---|
| Claude Code | Use the slash commands shown below, such as `/code:review --all` |
| OpenCode | Use the native command, such as `/code-review --guide` |
| OpenAI Codex | Ask for the operation or name the rendered skill, such as `code-review` |
| GitHub Copilot CLI | Ask for the operation or name the rendered skill, such as `code-review` |
| Pi | Use the prompt template, such as `/code-review --guide` |

Codex and Copilot receive command workflows as generated skills. They do not
gain custom slash commands that their harnesses do not support.

## Quick starts

```text
/code:review --all
/code:verify --full
/code:orchestrate bugfix "Fix the cache race and add a regression test"
/code:issue-loop --dry-run
```

Natural-language equivalents work on every harness:

```text
Use code-review to review every uncommitted change.
Use code-orchestrate for a bugfix: reproduce the cache race, fix it test-first,
and run the final review phase.
```

## Commands

### `/code:review [path|--all|--audit TARGET]`

- No arguments reviews staged changes.
- A path reviews that file or subtree.
- `--all` reviews every uncommitted change.
- Findings are checked against the actual files before being reported.
- The command reviews; it does not silently implement fixes.

Use it before a commit or after a risky implementation. Split diffs larger
than roughly 1,000 lines when possible so findings remain attributable.

#### Human diff guide

```text
/code:review --guide
/code:review --guide --staged
/code:review --guide --branch feature --base master
/code:review --guide --pr https://github.com/OWNER/REPO/pull/42
```

On Codex or Copilot, ask `code-review` for a human reading guide and name the
same scope. The default Git scope is the net working-copy diff, including
untracked files. A branch guide starts from the merge base unless you ask for
an exact comparison. In jj, the guide can read recorded revisions without
snapshotting. Supply a patch to include edits outside the recorded snapshot.

The guide reports the scope, risk questions with hunk references, tests tied
to behavior, and paths to skim or check separately. It calls out any missing
evidence and stays in the conversation. Use the ordinary review for a verdict.

### `/code:verify [--quick|--full|--file PATH|--audit TARGET]`

| Mode | Intended use |
|---|---|
| `--quick` | Post-edit type and format checks |
| default | Types, lint, and tests before commit |
| `--full` | Security and dependency checks before a PR or release |
| `--file PATH` | Quick checks on one file while editing; an error with `--full` or a standard or full `--level` |
| `--audit TARGET` | Focused regression evidence for a test, fix, or bounded diff |

The verifier detects TypeScript, Python, Go, Java, and Rust projects from
their project files. It reads no configuration file; when detection does not
fit, the command infers narrow checks from the repository's own manifests.

### Regression test audit

Pass `--audit TARGET` to either workflow, or explicitly ask the rendered
`code-verify` or `code-review` workflow for a regression test audit. Name the
test or give the fix or diff and the behavior it should protect. For example,
`/code:review --audit test_rejects_empty_input` checks whether that case runs,
reaches the relevant code, and detects a break.

The [audit guide](modules/regression-audit.md) calls for the smallest applicable
comparison in isolation. The report identifies which cases ran, what they
caught or missed, and what remains unverified. Project edits require separate
authorization through the ordinary workflow.

### `/code:orchestrate TYPE DESCRIPTION`

Supported workflow types:

| Type | Default phases |
|---|---|
| `feature` | test-first implementation with risk-triggered prior art and review |
| `bugfix` | root-cause investigation → regression test and fix → review |
| `refactor` | bounded cleanup with risk-triggered prior art and review |
| `security` | parallel audit → test-first remediation plan |
| `custom` | User-specified sequential and parallel agent groups |

Examples:

```text
/code:orchestrate feature "Add token rotation"
/code:orchestrate refactor "Replace the namespace registry"
/code:orchestrate custom "codebase-historian,tdd,[reviewer,reviewer]" "Build dashboard"
```

The orchestrator writes scratch handoffs under
`Work/code-orchestrate/<run-id>/`. Architecture, lifecycle, public-interface,
and cross-plugin changes receive prior-art and independent-review gates. For
each required final review, the report shows the agreed criteria with evidence
on the candidate, a failure, or the next check to run. `SHIP` requires current
evidence for every criterion and a passing quality review. Inline reviews use
the same checker. Handoffs contain no telemetry or durable self-assessments.

### `/code:issue-loop [--dry-run]`

This is not the ordinary way to fix one issue. It is the guarded unattended
path for a backlog. It requires both:

1. the checkout's local configuration at `.asha/issue-loop.json` (never committed); and
2. an entry for that repository under `issue_loop.repos` in
   `~/.asha/config.json`.

Run `--dry-run` first. The engine creates one isolated worktree per safe issue,
requires mechanical reproduction and test gates, runs a cold review, and may
open draft PRs. It never pushes `main`/`master`, opens a ready-for-review PR, or
merges. See [engines/README.md](engines/README.md) for the operating contract.

## Agents

| Agent | Role | Direct use |
|---|---|---|
| `codebase-historian` | Find repository prior art, earlier failures, and historical decisions | Before design when existing patterns matter |
| `debugger` | Reproduce failures, test hypotheses, and isolate root causes | One difficult bug or unexplained failure |
| `game-ux-designer` | Read-only game interaction design: input parity, focus, Back, recovery, precedent and ranked options | A panel seat or design review of a game screen or flow |
| `refactor-cleaner` | Remove verified dead code and consolidate duplication | After behavior is pinned by tests |
| `reviewer` | Read-only correctness, security, regression, and maintainability review | Independent final pass |
| `tdd` | Test-first implementation using red, green, and refactor cycles | A bounded behavior change with clear acceptance criteria |

Direct agents do not replace the command's coordination contract. For example,
`reviewer` supplies the canonical severity and evidence rules, whilst
`/code:review` decides scope, applies multiple lenses, and validates the merged
findings.

### Opt into an adaptive UI review

Link the [checklist](references/adaptive-ui-review.md) from a project's UI review
brief, or name the file in a design or review request. Give the workflow access to
the file from the Asha checkout, or keep a copy with the project's design docs.
For example, ask your existing UI workflow to apply it to editing and saving a
delivery note on desktop and mobile, with the project's component, theme and
input rules. The [acceptance fixture](../../tests/fixtures/adaptive-ui-review/README.md)
includes a runnable example; its expected findings are in the separate
[review record](../../tests/fixtures/adaptive-ui-review/REVIEW.md).

### Briefing `game-ux-designer`

The agent carries method only; each game's rules stay in its project. Name them
in the request, or in a UX review brief that the project's instructions point to:

- the rule authority: an interface map (general rules, input bindings,
  supported inputs, one entry per screen), the spec that owns the screen in
  question, and the current implementation if one exists;
- any skills or references to load, if present. Include the adaptive UI
  checklist when the brief calls for it and include the game's input rules.

It reads those first. With no rule documents it says so and works from stated
assumptions. The project's specs win, it settles no mechanic, and where the
specs are silent it offers options for the owner. Claude Code alone enforces its
read-only tool allowlist; the boundary is advisory on other harnesses.

## Skills

| Skill | Purpose | Example request |
|---|---|---|
| `postgres` (installed as `code-postgres`) | Query plans, schema design, RLS, migration safety, and database security | `Use code-postgres to review this migration and RLS policy.` |
| `github-cli` (installed as `code-github-cli`) | Portable GitHub CLI foundation for bounded reads, explicit writes, and checking outgoing commits and CI effects before an authorized push | `Use code-github-cli to summarise the failing checks on PR 42 in OWNER/REPO.` |
| `jj-workspace` (installed as `code-jj-workspace`) | Create and use an in-project jj workspace for parallel, isolated, or unattended work | `Use code-jj-workspace to give this worker its own checkout from main.` |
| `plantuml` (installed as `code-plantuml`) | Author, render, and validate local PlantUML diagrams, including Markdown fences and links | `Use code-plantuml to draw the request path and render it as SVG.` |
| `release-check` (installed as `code-release-check`) | Base-relative version decisions and evidence checks for the candidate artifacts | `Check whether this branch already bumped the package version and whether the previous smoke test still applies.` |
| `workspace-cleanup` (installed as `code-workspace-cleanup`) | Assess and retire Git worktrees and jj workspaces with verified retention of their work | `Check whether this workspace can be removed without losing work.` |

`github-cli` needs no MCP server, persona, Memory or issue-loop configuration.
Repository policy and workflow limits stay with their owners: `/code:issue-loop`
uses it only for gh discovery, setup and authentication and keeps its draft-only,
never-merge rule.

## Installation

```bash
./install.sh --only code --target claude
./install.sh --only code --target codex
./install.sh --only code --target copilot
```

Re-run installation after changing command or agent sources because Codex and
Copilot receive generated artifacts rather than live symlinks for those forms.

To use `verify.py`, the `github-cli` skill or the debugging guidance without
Asha, see [Standalone reuse](../../docs/standalone-reuse.md).

## License

MIT
