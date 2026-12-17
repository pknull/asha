---
name: session-operate-control
description: "Launch, inspect and steer project harness sessions from Asha's conversational chair. Use for independent jobs, ongoing project Rooms, short result-returning utilities, or session status and input handling."
---

# Operate project sessions

The chair handles conversation, memory and project knowledge. A worker handles
its assignment using its native harness and project instructions. The hub
retains identity, status, messages and results. Ordinary work needs no
initiative, plan, approval summary, or per-turn report.

## Choose the useful scope

Work directly in the chair for small tasks and questions. Read source and use
native subagents when helpful. Launch another harness when independent work,
another project context, or a persistent conversation benefits the Keeper.

First read `asha control session list --json`. Summarize work and requests
briefly; qualify `complete: false`. No record means no observed work, not proof
that no unmanaged harness exists. Resolve a project through
`asha control projects --match NAME --json`, or its known canonical path. Ask
once for ambiguous projects; ordinary sessions do not require jj.

**Read who is out before you launch** with `asha control session availability --json`. If `stated_reset_ahead` is non-null, read the [availability rules](references/usage-limits.md#read-who-is-out-before-you-launch).

```bash
asha control session launch --project PROJECT --prompt ASSIGNMENT --harness claude --json
asha control session launch --project PROJECT --prompt TOPIC --harness codex --profile room --json
asha control session launch --project PROJECT --prompt ASSIGNMENT --harness claude --transport terminal --json
```

With no `--transport`, a worker on Claude or Codex runs **structured**: no
pane, and its events, questions and result arrive on its row. A Room, and a
worker on Copilot, OpenCode or Pi, runs in a terminal pane; a Copilot worker is
one unattended prompt-mode run under a credit cap.
Pass `--transport terminal` when the Keeper wants to watch or steer a job
himself. A structured turn is cancelled after 1,800 seconds of work; for a long
build or test run add `--turn-timeout SECONDS` (60 to 43200). A structured job cannot be steered
mid-turn. It also has a budget of 12 turns: the assignment, each follow-up,
each answer and the close each use one. Launch with `--max-turns N` (up to
100) for work that needs more; a job at its budget reads `budget-exhausted`
and cannot save Memory at close until `session resume ID --max-turns N` raises
it.

Choose the model for each launch from the Keeper's table (ruled 2026-12-01)
and pass it with `--model` and `--effort`. The table came from a two-vendor
panel over independent benchmarks. Its Sonnet rows are unproven on the Keeper's
own work; the cross-vendor review is what catches a cheaper model's mistakes.

| Work | Harness, model, effort |
| --- | --- |
| Lookup or live probe whose answer you check against the source | claude `claude-haiku-5-5` medium |
| One-line administrative job | claude `claude-haiku-5-5` low |
| Personal or life Room | claude `claude-sonnet-5-5` high |
| Development Room, scope clear | claude `claude-sonnet-5-5` high |
| Development Room, still exploring | claude `claude-opus-5-5` high |
| Bounded build with a failing test | claude `claude-sonnet-5-5` high |
| Open-ended or cross-cutting build | claude `claude-opus-5-5` xhigh |
| Build sent to Codex | codex `gpt-6.2-sol` high |
| Plan, research or panel | claude `claude-opus-5-5` xhigh |
| Review of a Claude build | codex `gpt-6-astra` xhigh, fresh session |
| Review of a Codex build | claude `claude-opus-5-5` xhigh, fresh session |
| Fiction, weighted or continuity-sensitive | claude `claude-opus-5-5` |
| Fiction, routine and revisable | claude `claude-sonnet-5-5` |
| High consequence: auth or secrets, guards or permissions, Memory publication, money, a push, a delete, a history rewrite | claude `claude-opus-5-5` xhigh |

Between two rows, take the stronger. A review is always a separate session on
the other vendor. Never use a Fable model unless the Keeper names it, Copilot's
`auto` for a build, a Haiku or Luna model for anything that writes or judges,
or a builder (or its subagent) to review its own work. A model the Keeper
names for a job overrides the table. If a named model is refused or retired,
launch on the harness default and tell him; do not substitute another. Name
the model that ran when you report a job. `show` reports the requested and
effective values with their provenance (docs/session-hub.md, "Model and
effort").

The default **worker** omits Asha's persona, operational injection and automatic
memory work, preserving native permissions, project instructions and installed
skill discovery. **Room** is an interactive Asha project conversation and
always has a pane. Structured execution supports Claude and Codex, and Pi
only when you pass `--harness pi --transport structured` (pi-acp, the local
default model only, no `--model` or `--effort`; docs/session-hub.md,
"Structured Pi"). A finished structured job leaves the default list once no
helper it started runs. Its result remains available with `list --all` and
`show ID`. Retain the returned ID.

Launch, send and the operator verbs refuse a worker-profile session and a
Codex Room ("cannot perform session operator actions"). The chair keeps them
on every harness; on Codex they run through a sandbox escalation the Keeper
approves.

## Inspect and communicate

```bash
asha control session list --json
asha control session show ID --json
asha control session read ID --json
asha control session wait ID --until needs-input,finished,failed,ended --timeout SECONDS --json
asha control session send ID --text CONTEXT --key MESSAGE_UUID --json
```

After launching work, wait instead of polling with `session wait ID --until needs-input,finished,failed,ended --timeout SECONDS`.
Run it as a background command on Claude so the harness wakes you when it exits;
on Codex, run it in the foreground with a short timeout.
On Pi a finished command does not wake you but a finished background subagent
does: start the `reviewer` agent with `run_in_background: true` and
`model: "anthropic/claude-haiku-5-5"`, have it run only that wait, with a bash
timeout longer than SECONDS, and return the output. Then end your turn. With no
Agent tool, wait as on Codex.
Exit 0 names the session and state; 3 is a timeout; 4 means every watched session
ended without reaching a requested state. Exit 2 is an error.
A worker that stops without reporting matches nothing, so after a timeout read
`session show ID` before waiting again.
Read the row's `last_said` for what it last said and `session read ID` for the conversation.

Terminal messages remain **queued** until the worker reads them
(`delivery: queued-until-read`); reading is not acknowledgement.
Never type into a pane yourself, except for a [delegated Codex
approval](references/rooms-and-history.md#answer-a-delegated-codex-approval).
Otherwise say when attachment is needed. Structured messages are retained for an eligible turn boundary;
do not promise mid-turn steering or consumption. Reuse a message key and
identical body when retrying a send.

Structured questions use the request interface: `session current --kind
requests --json`, then `session request REQUEST_ID --json`. Answer the
inspected question with `session answer REQUEST_ID --digest DIGEST --text
ANSWER --json`. Do not substitute an assignment or a clarification answer for
a native tool decision. Dashboard `a` opens the selected session's input
request. A native question (`kind: native-clarification`: a Codex question, or
a structured Pi `select` dialog, Keeper 2026-12-01) takes `session
answer-native REQUEST_ID --digest DIGEST --answers
'{"answers":{"ID":{"answers":["LABEL"]}}}' --json`; for a Pi select, ID is the
dialog's `id` and LABEL exactly one of its listed `options`, and any other
answer is refused with nothing sent. `--basis own` is for permissions, not
questions: answer a Pi select yourself only when the choice stays within the
limits below; otherwise it is the Keeper's.
Never create a replacement conversation just to deliver an answer.

## Decide a structured job's permission requests

A structured job has no pane, so nobody sees its native prompts but you. When
`session wait` returns `needs-input`, `session show ID --json` carries
`pending_request` with the `request_id`, `kind` and `digest`. Read the whole
invocation with `session request REQUEST_ID --json` before deciding; never
decide from the row's clipped question.

The Keeper's limit (2026-11-30): on your own judgment you may allow work that
stays inside the job's project and serves its assignment. That covers reading,
writing and editing files there, and commands whose effects stay there, such
as a build, a test run, a linter or a local version-control read.

```bash
asha control session permission REQUEST_ID --digest DIGEST --decision allow --basis own --reason 'WHY' --json
```

Bring to the Keeper, quoting the request, anything that:

- leaves the machine: network access, a fetch, a push, publishing, a deploy,
  sending a message;
- installs or upgrades software, or changes system or user configuration;
- reads or writes credentials, keys, tokens, `.env` files or a password store,
  inside the project or not;
- writes or deletes outside the project, or rewrites version-control history;
- costs money or cannot be undone;
- the assignment did not ask for.

When in doubt it is the Keeper's. Relay his answer with `--basis keeper`, and
use that basis only for a decision he made about that request.

Control refuses an own-basis allow it cannot confirm is in-project: a path
that is outside the project, relative, not in plain normal form, reached
through a symlink or written with unusual characters; the project's `.git`,
`.claude`, `.codex` and `.asha` directories and its `.env`, `.netrc` and
`.mcp.json` files; a tool other than the file tools and Bash; a Codex
permission profile or input to a running Codex terminal; a Codex request that
carries network access, a network policy change, another environment or a
field Control does not know. A Codex file change inside the project is yours
to decide; read its changes as you would a command. A refusal names the rule
that matched, and a Codex request's question opens with the same verdict
(`Own basis: ...`). A refusal means the decision is the Keeper's, not that the
request needs rewording.
Those protected names are checked on path arguments only: a `Grep` or `Glob`
search, like a shell command, can still reach such files, so read the pattern
as you would read a command. Control cannot
judge a shell command: for Bash and for a Codex command request the limit is
yours to apply by reading the command. A Codex command approval may run the
command outside Codex's sandbox.

Leave a request pending while you ask; a waiting turn holds no working slot,
though at most six turns may be alive at once. Do not deny a request because
it is the Keeper's to decide: on Claude a deny does not stop the job, which
carries on without that call and may finish without it. Deny, with
`--basis own` and a reason, only what the assignment plainly forbids or what he
has refused.

Every decision you make is recorded as yours with its reason, and `session
current --kind decisions --json` lists them. Tell the Keeper what you allowed
when you report the job's result.

## References

- [Usage limits and fallback](references/usage-limits.md) — read to interpret provider usage, verify a typed quota failure, or fall back to another harness.
- [Pi and Copilot workers](references/pi-and-copilot.md) — read before launching a Pi or Copilot worker, including a fallback, or when inspecting its result.
- [Inspect and recover sessions](references/inspect-and-recover.md) — read for denied calls, helper activity, lost launches, paused admission, stale rows, or resume.
- [Close, stop and handoff](references/close-and-handoff.md) — read before stopping or closing a session or handling its Memory handoff.
- [Rooms and history](references/rooms-and-history.md) — read for terminal attachment, Room trust or activity, dashboard history, or retired initiative records.
- [Worker reporting and guidance](references/worker-reporting-and-guidance.md) — read to distinguish observed and reported state, report from inside a session, acknowledge messages, or select or inspect learning delivery.
