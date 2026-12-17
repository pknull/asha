---
name: code-orchestrate
description: "Run a bounded feature, bugfix, refactor, security, or custom workflow"
argument-hint: "[feature|bugfix|refactor|security|custom] <description>"
---

# Orchestrate Command

Coordinate specialist phases for a non-trivial code change. Select the workflow
from the task type, then add historical or review gates only when the change's
risk warrants them. Delegated and inline final reviews use the same acceptance
checker.

## Usage

```text
/code:orchestrate feature "Add user authentication"
/code:orchestrate bugfix "Fix the cache race"
/code:orchestrate refactor "Extract the payment module"
/code:orchestrate security "Audit API authorization"
/code:orchestrate custom "codebase-historian,tdd,[reviewer,reviewer]" "Redesign caching"
```

The workflow name is required. For `custom`, the first quoted argument is the
phase expression and the second is the task.

## Workflow Shapes

| Type | Core phases |
|---|---|
| `feature` | `tdd` |
| `bugfix` | `debugger` -> `tdd` |
| `refactor` | `refactor-cleaner` |
| `security` | `[reviewer (security), reviewer (correctness)]` -> `tdd` |
| `custom` | User-specified sequence; brackets denote a parallel group |

Apply the risk preflight before execution:

- Prepend `codebase-historian` when the task changes architecture, lifecycle,
  harness integration, public interfaces, schemas, migrations, a new plugin,
  multiple plugin directories, registry/namespace behavior, or established
  cross-file patterns.
- Append `reviewer` after changes to logic, security boundaries, public
  interfaces, installers, uninstallers, doctors, hooks, migrations, generated
  artifacts, or more than one plugin. Also append it after a repeated failed
  implementation attempt.
- Use a distinct security-focused reviewer when authentication, authorization,
  cryptography, secrets, untrusted input, or dependency trust is involved.
- A documentation-only or wholly mechanical edit may omit both gates. State
  that decision; do not silently treat uncertain work as low risk.

This yields common paths such as:

```text
feature:  [historian when indicated] -> tdd -> [reviewer when indicated]
bugfix:   debugger -> tdd -> reviewer
refactor: [historian when indicated] -> refactor-cleaner -> reviewer
security: [security reviewer, correctness reviewer] -> tdd -> reviewer
```

## Phase Notation

- `a,b,c` runs phases sequentially and passes a handoff between them.
- `[a,b]` runs independent phases concurrently when the harness supports it.
- On a harness without subagent spawning, perform the same charges inline and
  preserve their order. Parallel groups may run sequentially inline.

Do not parallelize agents that edit the same files. Give every writing agent
explicit file ownership and tell it not to revert concurrent changes.

## Execution

### 1. Preflight

1. Parse and validate the workflow name and custom expression.
2. Read repository instructions and inspect the relevant files or current diff.
3. Classify risk using the rules above. Repository-local orchestration rules
   may add gates but may not suppress a required historian or reviewer.
4. Resolve the exact phase sequence and report it in one line:

```text
WORKFLOW: bugfix | debugger -> tdd -> reviewer | review: logic change
```

If the task lacks a concrete success condition, ask for that condition before
starting. Do not turn a bounded implementation request into a requirements
interview merely because several files are involved.

Save the agreed acceptance criteria in `Work/code-orchestrate/<run-id>/brief.json`
as a JSON array of strings in brief order. Preserve the wording, including
criteria agreed during clarification. Use the criteria already stated in a
concrete brief without asking for confirmation again. Run the checker to
assign IDs (`AC-1`, `AC-2`, …) and save the ledger once. A shell variable may
not outlast its command, so set `run_dir` to that directory in the same shell
as each block below that uses it:

```bash
ASHA_ROOT="${ASHA_ROOT:-$(jq -r '.asha_root // empty' "${ASHA_HOME:-$HOME/.asha}/config.json" 2>/dev/null || true)}"
[[ -n "$ASHA_ROOT" ]] || { echo "ERROR: asha_root unresolved — run ./install.sh or launch via the asha wrapper" >&2; exit 1; }
ledger="$run_dir/criteria.json"
[[ ! -e "$ledger" ]] || { echo "ERROR: $ledger already exists; edit it in place or use a new run directory" >&2; exit 1; }
python3 "$ASHA_ROOT/plugins/code/tools/acceptance_evidence.py" criteria "$run_dir/brief.json" > "$ledger.tmp" &&
  mv "$ledger.tmp" "$ledger"
```

Use the saved ID and wording pairs throughout the run. For user-approved
scope changes, edit the ledger in place and record the change. Keep IDs on
unchanged criteria and use a fresh, unused ID for each addition or
replacement.

### 2. Run phases

For each sequential phase:

1. Give the agent the task, repository constraints, owned paths, the acceptance
   ledger with IDs and wording, verification commands, and the previous handoff
   path. An inline phase uses the same inputs. A reviewer also receives up to
   five input classes the implementation's tests do not exercise.
2. Collect its result and branch on its returned status.
3. Write the normalized handoff beneath
   `Work/code-orchestrate/<run-id>/` and pass the path to the next phase.

For a parallel group, start every independent charge together where supported,
wait for all results, then merge them into one handoff. Label findings by
reviewer focus so disagreement remains visible.

### 3. Status contract

Every spawned phase must end with:

```text
STATUS: <DONE | DONE_WITH_CONCERNS | NEEDS_CONTEXT | BLOCKED>
summary: <1-3 sentences>
files_modified: <absolute paths or []>
open_questions: <items or []>
recommendations: <items or []>
```

Handle the status rather than merely recording it:

| Status | Action |
|---|---|
| `DONE` | Continue. |
| `DONE_WITH_CONCERNS` | Continue and carry concerns into later phases and the final report. |
| `NEEDS_CONTEXT` | Gather the named context, then retry the same phase once informed. |
| `BLOCKED` | Stop and report the blocker. |

A missing status is a malformed handoff. Ask the phase to restate its result in
the contract; do not infer success from prose.

Decide rather than stall. A conflict, ambiguity, or plan defect that the task
and repository do not settle is ruled on by the phase, recorded in its handoff
as `Ruling: <decision> — <why> — <cost if wrong>`, and carried forward. Only
four things stop a phase: a destructive or irreversible step, a
security-sensitive action, an outward side effect nobody requested (push,
publish, merge), or a defect that leaves every path a guess (`BLOCKED`).
<!-- Adapted from obra/superpowers executing-plans (MIT). -->

### 4. Handoffs

Use one file per phase or parallel group:

```markdown
## HANDOFF: debugger -> tdd [DONE]

### Context
What was examined or changed.

### Findings
Root cause, decisions, and evidence.

### Acceptance results
Criterion ID and wording, status, and evidence or next check. Implementation
handoffs cite observations as provisional reviewer inputs. The final review
handoff uses the normalized coverage results below.

### Files Modified
Paths, or `None`.

### Open Questions
Unresolved items, or `None`.

### Recommendations
Checks or follow-up for the next phase.
```

Use filenames that preserve order, for example `01-debugger.md`,
`02-tdd.md`, and `03-review.md`. Handoffs are scratch coordination artifacts,
not project documentation and not durable metrics.

### 5. Verification and report

The implementing phase runs the narrow relevant checks. Do not commit, push,
merge, deploy, or perform destructive cleanup unless the user explicitly
requested it.

Whenever a final review is required, add the following charge to the existing
code-quality review. Use it for the delegated reviewer or perform it inline.

1. Identify the candidate to review. Capture the state for each check and
   resolve it again from live files before the final verdict. Exclude only
   this run's generated `review.json` from the candidate fingerprint. Keep
   tracking and ignore rules in effect. Include actual test inputs if they
   live outside the fingerprinted state.

   For jj, run from the workspace root. The block prints the candidate ID and
   refuses a `run_dir` outside the workspace. Use the same fingerprint before
   and after review:

```bash
set -euo pipefail
review_path="$(jq -n --arg path "$run_dir/review.json" '$path')"
candidate="$(
  { jj log -r @- --no-graph -T 'commit_id ++ "\n"' &&
    jj --color never diff --git "~cwd-file:$review_path"; } |
    python3 -c 'import hashlib, sys; print("jj:" + hashlib.sha256(sys.stdin.buffer.read()).hexdigest())'
)"
printf '%s\n' "$candidate"
```

   In Git, digest the full base revision, staged and unstaged diffs, and
   untracked candidate inputs using the same review-file exclusion. A branch
   name or a bare “working copy” is insufficient.
2. Read the actual diff, tests and output. For each ledger ID, return one row
   with the exact criterion wording:
   - `verified`: describe what was observed and name the evidence location
     and the candidate it covers. A green suite covers only behavior its
     assertions exercise.
   - `failed`: describe how the observed behavior falls short and identify
     the evidence location and candidate.
   - `unverified`: describe the missing observation and the smallest check
     that could resolve it.
3. Save the proposed review as `review.json` in the run directory. The
   top-level `candidate` is the state the quality review covers. `quality`
   carries the existing verdict (`APPROVED`, `APPROVED WITH WARNINGS`, or
   `BLOCKED`). Include a `blocker` string only for a concrete dependency
   preventing further verification, naming the dependency and affected check.
   If several reviewers share the final phase, consolidate their evidence into
   one row per ID. Preserve quality findings and resolve disagreements against
   the evidence. Mark a criterion `unverified` while its evidence is disputed.
   The `results` array uses the fields below:

```json
{
  "candidate": "<reviewed state>",
  "quality": "APPROVED",
  "results": [
    {
      "id": "AC-1",
      "criterion": "<exact wording from the ledger>",
      "status": "verified",
      "observation": "<what the check established>",
      "evidence": "<specific check, output or source location>",
      "candidate": "<state the evidence covers>"
    },
    {
      "id": "AC-2",
      "criterion": "<exact wording from the ledger>",
      "status": "unverified",
      "observation": "<what still needs to be observed>",
      "next_check": "<smallest direct check>"
    }
  ]
}
```

4. Use the same checker for both review modes. Set `candidate` to the live
   identifier from step 1, independent of the review's claims:

```bash
ASHA_ROOT="${ASHA_ROOT:-$(jq -r '.asha_root // empty' "${ASHA_HOME:-$HOME/.asha}/config.json" 2>/dev/null || true)}"
[[ -n "$ASHA_ROOT" ]] || { echo "ERROR: asha_root unresolved — run ./install.sh or launch via the asha wrapper" >&2; exit 1; }
python3 "$ASHA_ROOT/plugins/code/tools/acceptance_evidence.py" check \
  "$run_dir/criteria.json" "$run_dir/review.json" --candidate "$candidate"
```

Use the checker's verdict, normalized rows, and any unmatched review rows in
the review handoff and final report. Fill in a specific next check for each
default `unverified` row, keeping its status until there is evidence.
Resolve malformed input with the reviewer or report `NEEDS WORK` with the
missing coverage. If a concrete dependency
prevents the check, report `BLOCKED` with that dependency and the unresolved
criteria. Only a successful checker result can authorize `SHIP` when a final
review is required. When the workflow omits final review, show the criterion
IDs and any available phase observations and state that final review was omitted.

Before changing code for a finding, the implementing phase checks it against
the code: the cited lines exist, the claim holds here, and whatever the
reviewer wants built out has callers (grep first). Fix confirmed findings one
at a time, each with a test that failed first; answer a wrong one with evidence
as a ruling. Never pre-judge a reviewer ("do not flag X", "at most Minor").
The fix diff gets its own review pass before the report. Recheck each affected
criterion. Carry forward a prior result only when the final reviewer inspects
the delta and establishes that the behavior, assertions and relevant inputs
still match. Cite the original evidence and explain why it applies to the new
candidate. Leave an old candidate ID on any result whose applicability has not
been established.
<!-- Adapted from obra/superpowers receiving-code-review and subagent-driven-development (MIT). -->

Return:

```text
ORCHESTRATION REPORT
Workflow: <type>
Phases: <resolved sequence>
Phase results: <one line each>
Files changed: <paths>
Verification: <commands and results>
Acceptance results: <one row per ID with wording, status, observation, and evidence plus candidate or next check>
Review: <SHIP | NEEDS WORK | BLOCKED, with findings>
Open questions: <items or None>
Rulings: <every Ruling: line from the handoffs, in order, or None>
```
