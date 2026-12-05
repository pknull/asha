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

```bash
asha control session launch --project PROJECT --prompt ASSIGNMENT --harness claude --json
asha control session launch --project PROJECT --prompt TOPIC --harness codex --profile room --json
asha control session launch --project PROJECT --prompt ASSIGNMENT --harness claude --transport terminal --json
```

With no `--transport`, a worker on Claude or Codex runs **structured**: no
pane, and its events, questions and result arrive on its row. A Room, and a
worker on Copilot, OpenCode or Pi, runs in a terminal pane; a Copilot worker is
one unattended prompt-mode run under a credit cap (see the fallback section).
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
"Structured Pi"); the backend owner exits between turns, and a finished
structured job leaves the default list once no helper it started runs. Its
result remains available with `list --all` and `show ID`. A denied call alone
does not fail a structured Claude job, and Control does not judge whether a
worker's report is correct: when a row notes `N calls denied` (`denied` in
`show --json`, latest turn), read the result for what was left undone. A
structured Pi turn in which Asha's guard denied a tool call ends failed:
`recovery.category` is `provider`, not a usage limit, and the reason names the
rule (`BLOCKED by Asha policy [RULE]`).

Worker launch, resume and send automatically select compatible active learnings
when no `--learning` is supplied: project scope, harness scope, source-session
evidence count descending, then rule ID; at most three rules and 3 KiB.
Repeated `--learning ID` selects explicitly; `--no-learning` supplies none.
Rooms retain their existing context. Supply does not establish use or benefit.

Retain the returned ID. For a lost-response launch retry, reuse
`--session-id UUID` and the original arguments. Never create a replacement
conversation just to deliver an answer. An interrupted launch is retained for
inspection; an error does not prove that no process ran.

## Fall back when Claude or Codex is out of usage

The Keeper's rule (2026-11-30, Copilot added 2026-12-01): try, then fall back.
Launch each assignment on the harness you would normally choose. When a Claude
or Codex job fails on a usage limit, relaunch the assignment on the other of
the two; if that one fails on a usage limit too, relaunch it on Copilot as an
unattended worker (`--harness copilot --model claude-sonnet-5.5 --max-credits
N`, the cap stated); if Copilot fails on a usage limit too, relaunch it on Pi
as a structured job (`--harness pi --transport structured`, no `--model`, so
Pi's local default applies). This is the only case in which you move a job to
another harness on your own. On the other harness keep to the table: with Claude out, a build goes to codex
`gpt-6.2-sol` and a review stays on `gpt-6-astra`; with Codex out, a build goes
to claude `claude-sonnet-5-5` and a review to a fresh `claude-opus-5-5` session,
reported as reduced assurance because builder and reviewer share a vendor.
High-consequence work waits for the Keeper when both are out.

**Recognise the limit from a typed record, never from prose.**

- A structured row: `session wait` returns `failed` and `session show ID
  --json` carries `recovery.category: "quota"`. Control writes that category
  only from a typed rejection with reason `rate_limit`
  (`lib/control/provider_recovery.py`): from Claude a rejected
  `rate_limit_event`, an assistant `rate_limit` error or API status 429; from
  Codex `usageLimitExceeded`, `rateLimitExceeded` or HTTP 429.
  `recovery.retry_not_before` is the reset the provider stated: Claude's
  `rate_limit_event`, or for Codex the latest reset of an
  `account/rateLimits/updated` window that was fully used in that turn. It is
  `null` when neither arrived. A structured Pi row gets `quota` from HTTP 429
  in Pi's own session record, with a reset only where the error body stated
  one.
- A terminal Claude row: `activity` reads `failed` and
  `native_failure.error` is `rate_limit` (Claude's `StopFailure` hook, live
  once the Keeper reinstalls Claude). It states no reset time.
- A Copilot worker row, once its run has exited: `activity` reads `failed`
  and `failure.category` is `quota`. Control writes it only from a typed
  `session.error` with `errorType: "rate_limit"` in Copilot's own session
  record (`lib/control/copilot_record.py`). It states no reset time.
- Any other category or error (`billing`, `authentication`,
  `native-budget`, `provider`, `transport`, `cancelled`; a terminal
  `model_not_found`, `overloaded` or `server_error`) is not a usage limit: tell
  the Keeper instead of falling back. For a Copilot worker that includes
  `billing` (its premium allowance is used up, HTTP 402) and `native-budget`
  (`budget-exhausted`: it reached its own credit cap). Codex, OpenCode and Pi
  terminal rows record no provider status.

**Read who is out before you launch.**

```bash
asha control session availability --json
asha control session availability --live --json
```

Per harness (Claude, Codex) it gives `quota_failure`, the newest recorded
usage-limit failure (`retry_not_before`, `reset_source`, age, session; a
terminal fact also says whether it is still `current`); `stated_reset_ahead`,
the latest reset a provider stated that is still ahead, even when a newer
failure stated none; and `warning`, the newest standing usage warning.
`--live` adds one Codex account read (`ordinary_usage_allowed` and each
window's reset, no model call). These are facts with their age and
provenance; it never says which harness to use. A row's `provider_warning` is
Claude's "approaching the limit" with its reset: a warning is not a failure
and never a reason to skip a harness.

Keep no "out" state between assignments. An earlier usage-limit failure does
not stop you trying that harness for the next assignment: try it, and fall
back only if that launch fails on a usage limit itself. The one exception is a
reset time the provider stated: while `availability` shows a
`stated_reset_ahead` for a harness, skip that harness, Claude or Codex, until
its `retry_not_before`, and start with the other. A failure that stated no
reset, which includes every terminal `StopFailure`, skips nothing. A live
Codex read does not skip Codex by itself; use it to tell the Keeper where
Codex stands.

Relaunch with the whole assignment restated, never "continue": no
conversation moves between harnesses. Include the failed job's `result` and
`last_said`, and tell the new job to inspect the working tree first, since the
failed one may have left partial edits. Leave the failed job as it is;
resuming it before its reset (`--quota-reset-override`) is the Keeper's.

```bash
asha control session launch --project PROJECT --prompt BRIEF --harness copilot --model claude-sonnet-5.5 --max-credits 100 --json
asha control session launch --project PROJECT --prompt BRIEF --harness pi --transport structured --json
```

Pi's terms (Keeper, 2026-11-30): unattended Pi has the user's full
permissions, Asha's deny guards and no sandbox. Give it low-stakes tasks only.
It works in a jj workspace, never the main working copy: the brief has it
create one (`jj workspace add`) and edit only there; a project without jj gets
no Pi fallback. The brief forbids installs, pushes and publishing. Review the
diff before anything lands. The fallback Pi job has no pane (Keeper,
2026-12-01): it has the turn deadline and turn budget of any structured job
(`--turn-timeout`, default 1800 s; `--max-turns`, default 12); the deadline
pauses while a request waits for you, and a request left 24 hours ends the
turn. Pi's own tools ask nothing; an
extension's yes-or-no confirm reaches you as a permission request, which
`--basis own` cannot allow, and its pick-one select as a question you answer
with `session answer-native`. A guard deny fails the turn. Pi runs there with
no terminal, so its project-trust prompt cannot arise: a project Pi has no
remembered trust for loads none of its `.pi` settings, MCP servers,
extensions, skills, prompts or themes, `SYSTEM.md`, `APPEND_SYSTEM.md` or
`.agents/skills`, while `AGENTS.md` and `CLAUDE.md` still load; a trust
decision Pi already remembers for the folder or a parent
(`~/.pi/agent/trust.json`), or a `defaultProjectTrust` of `always`, still
applies. When the Keeper wants to watch, a terminal Pi worker remains
available with `--transport terminal`: it runs in a pane with no turn deadline
or budget and launches with `--no-approve`. Never name or pass a hosted Pi
model; Pi's model choice is a later decision of the Keeper's.

Copilot's terms (Keeper, 2026-12-01) are Pi's: the user's full permissions, no
sandbox, Asha's deny guards as the only check, low-stakes tasks only, a jj
workspace and never the main working copy, a brief that forbids installs,
pushes and publishing, and your review of the diff before anything lands. Every
Copilot job also has a credit cap: state `--max-credits` (30 to 1000; Control
applies 100 when it is omitted). A Copilot worker is one prompt-mode run
(`copilot --prompt`) in a pane; checked live on Copilot CLI 1.0.118:

- It never waits at a prompt. Shell commands and file writes inside the
  project folder are approved. Anything else is refused and the run carries
  on: a path outside the folder other than the system temporary directory,
  whether given to a file tool or named in a shell command; a URL; an MCP
  tool (the built-in GitHub servers are off). So the brief has it create its jj
  workspace inside the project (`mkdir -p .workspaces && jj workspace add
  .workspaces/NAME`, globally ignored), never beside it, and use jj only
  there: git in a nested workspace acts on the main checkout.
- Asha's deny guards hold: a denied command is refused although the shell is
  approved, also among eight parallel calls. Copilot treats a guard that
  outlasts its 15-second timeout as no objection (upstream copilot-cli#2893),
  and the command then runs: another reason to keep these jobs low-stakes.
- It shows no folder-trust prompt and records no trust. In a folder Copilot
  does not trust it skips the repository's own hooks and MCP configuration;
  Asha's user-level hooks, `AGENTS.md` and `CLAUDE.md` still load. Never pass
  `--trust-folder` or change the live Copilot configuration for it.
- The pane exits when the run ends, so `session wait ID --until
  finished,failed,ended` returns. It reads `finished` with the worker's
  report; `failed` with `failure.category` from Copilot's record (`quota`,
  `billing`, `authentication`, `provider`, or `transport` when the run left no
  clean record and no report); `budget-exhausted` (`native-budget`) when the
  credits reached 90% of the cap, where Copilot's last call runs without tools
  and the work stops short; or `needs-input` with the worker's question when
  it reported one and stopped. One rule: any error in Copilot's record fails
  the run whatever follows it or the worker reported, so `--until finished`
  does not match one; otherwise the worker's own report decides, and a finished
  report reads `finished` even when the cap was nearly used; with no report the
  run is `failed` (`budget-exhausted` at 90% of the cap, else `transport`):
  read `last_said`. The failure survives a close or stop. The overview counts
  an asking worker among those needing input. While the pane lives the row
  reads `working`.
- Nothing can answer it mid-run, and it cannot be resumed (`session resume`
  is refused and changes nothing): a blocked worker reports needs-input and
  exits, and the row reads `needs-input` with its question. Answer by launching
  a new job whose brief carries the assignment, the question and your answer;
  a failed run's `retry_condition` says the same, never to resume.
  A close never types into its pane: an exited run closes at once, a running
  one is terminated, unsaved, after the close's bounded wait.
- The cap is Copilot's own: 30 credits at least, and the run stops near 90% of
  it.
- A run that hangs reads `working` with nothing to show it stalled: give
  `session wait` a `--timeout`, and attach when it passes.

Tell the Keeper that a fallback happened, why (the failed job's ID and its
`recovery`, `native_failure` or `failure`), and which harness and model ran.
When a reset is stated, say "Claude (or Codex) is out until T", with T from
`retry_not_before`. The structured Pi row reports the model Pi's session
stated (`selection.model`, `provenance: "reported"`): name that model. A Pi
job that hits a usage limit (HTTP 429 in Pi's own session record) reads
`quota` like the others. Only a terminal Pi row cannot attest its model
(`provenance: "unknown"`): for one, name the `defaultProvider` and
`defaultModel` in `~/.pi/agent/settings.json` and say it is the configured
default, not a reported one. For a Copilot job, name the model its record
reports (`selection.model`, `provenance: "reported"`; `requested` means no
model ran) and the credits it spent (`credits USED/CAP` in the `usage_line` of
`session show ID --json`). A chair running on Claude cannot apply this rule
while Claude itself is out.

## Inspect and communicate

```bash
asha control session list --json
asha control session show ID --json
asha control session read ID --json
asha control session wait ID --until needs-input,finished,failed,ended --timeout SECONDS --json
asha control session attach ID --json
asha control session send ID --text CONTEXT --key MESSAGE_UUID --json
```

After launching work, wait instead of polling with `session wait ID --until needs-input,finished,failed,ended --timeout SECONDS`.
Run it as a background command on Claude so the harness wakes you when it exits;
on Codex, run it in the foreground with a short timeout.
Exit 0 names the session and state; 3 is a timeout; 4 means every watched session
ended without reaching a requested state. Exit 2 is an error.
Read the row's `last_said` for what it last said and `session read ID` for the conversation.
A row's `helpers` shows what the session started: its subagents and direct
harness runs (`claude -p`, `codex exec` and the like), with what runs now and
since when, and starts by kind. Direct runs are read from the process table
when a row is shown, so a run that starts and ends between two looks is not
counted. A kind that cannot be read reads `running: null`, unknown rather than
none, and past 32 a total reads "32 or more". This is observation only: never
refuse, stop or steer a session for starting helpers. A close takes one look,
bounded to a second, and names any helper running in `helpers_at_close`
(docs/session-hub.md, "Helpers a session starts"). A session that finished or
whose process ended stays listed, in the current group, while a helper it
started runs, and leaves once the helper exits; unknown never keeps it.

Terminal attachment returns an exact verified tmux target. The dashboard opens
it on Enter. Never use screen text to decide permissions or type into native
prompts through tmux. The human can use the attached harness.

Terminal messages remain **queued** until the worker reads them
(`delivery: queued-until-read`); reading is not acknowledgement.
Never type into a pane yourself. Say when attachment is needed. Structured messages are retained for an eligible turn boundary;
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

Terminal workers may optionally report meaningful state:

```bash
asha control session report --state needs-input --text QUESTION
asha control session report --state finished --text RESULT
asha control session messages
asha control session ack-message MESSAGE_ID
```

These commands act for the session their environment names, in its current
generation only. Workers need not report each turn. A terminal row keeps two
axes: `observed` from native hooks (`launched` until the first event, then
`working`, `waiting`, `ended` or `unknown` when missing or stale) and `report`
from explicit reports (`needs-input` or `finished`). `idle` means a native turn
ended, and `finished` means an explicit worker report, or a completed
structured utility. A finished report whose observed turn still runs reads
`working` with `reported_activity: finished` (`Working: reported finished`). A
close terminates at once only when a clean Stop emitted after the report ended
that turn; otherwise it asks and waits (always for a Copilot Room, which has
no turn-end event; a Copilot worker's run exits instead). A later turn with no
new report (a background notification waking the worker) keeps the report and
reads finished again when it ends. Silence proves none of these. Read results
before conveying them as conclusions. Message pages expose `complete` and
`next_offset`; use `messages --offset N` to read subsequent pages.

## Close, stop and resume

`session stop ID` stops the owned process now and retains history. `session
close ID` is best-effort: it asks the session to save project Memory, waits a
bounded time (`--wait SECONDS`, default `control.close_wait_seconds`, 180), then
terminates it, attached terminal included. `close ID --force` is a zero wait.
A foreground `close` returns at the save, but one that never saves runs to its
deadline: give the call a timeout above the wait, or run it in the background.
The request reaches a working Claude session as its Stop-hook decision and an
idle or unobserved terminal as one typed pointer line to `session messages`; a
working Codex session gets the pointer once observed idle; a structured session
gets it as its next turn. The close ends at the first save after the request,
at process exit, or at the deadline; the row then reads `Closed, saved HH:MM
UTC` or `Closed, unsaved`. Once the request went out, only a save after it
counts: an earlier one reads `Closed, unsaved (last save MM-DD HH:MM UTC)`
(dated unless from today). A Claude Room idle with background work, a stale
working row or an open question gets no pointer, so `x`, `closure.guidance`
and a foreground `close` (stderr) say `Closing, likely unsaved: REASON; attach
before HH:MM UTC` (the row: `Closing, likely unsaved: attach`), and the
deadline reads `Closed, unsaved: the request never reached it (...); resume to
save` (#141). Recover with `session resume ID --text "save
project Memory"`, then close again once the row reads saved; attach before the
deadline instead if the background job is still wanted. A plain force close, a
close at once and stop keep the generation's newest save. Dashboard `x` records
the request and hands the wait to a detached
waiter; re-running `close` joins a pending request and finalizes an expired
one. A finished report that is still current and settled plus a save for the current
assignment closes at once. The handoff never commits or pushes; landing code
remains a separate explicit decision. Dashboard `q` only exits the UI; it does
not stop workers or structured session owners. `M` filters input requests; `A` includes
retained history.

Treat `memory_saved_at` and `closure.guidance` as evidence; never infer a save
from prose.

Worker assignments include the project-memory startup/completion contract across
harnesses without chair context. `report --state finished` is never gated; the
row reads finished, saved or unsaved. Publication blockers use `handoff
--outcome blocked`; silence or scope refusal is not a no-update attestation.
A session publishes the Memory of a v2 project nested inside its own project
(no hidden folder in its real path) with `handoff --component PATH` (`handoff --read
--component PATH` for its digests; the project-memory skill gives the steps,
including a copy of the pair it replaces); the row is that project's, so it never
makes the session read as saved or answers a close (docs/session-hub.md).
Structured paths bind to their managed turn; native delivery and permissions
remain separately qualified.

`session resume ID --text CONTINUATION` preserves a terminal session's hub
identity. Claude/Codex reuse a captured native conversation ID when available;
otherwise the response explicitly says it starts with fresh continuation
context. Never describe that fallback as recovered conversation memory.

For failed or stopped structured utilities, inspect `show ID` and use its
`recovery_digest` with `resume ID --digest DIGEST --text CONTINUATION`.
The digest prevents resuming different state than the one inspected. Uncertain
submissions are never automatically replayed. The dashboard shows retained
recovery state before accepting a continuation.

Structured work starts its owner when it is queued (launch, send, resume,
answer); no daemon runs. If an owner was lost to a crash or reboot, `session
show ID` or `session list` restarts it. A paused runtime retains the assignment
(`session admission status`); report that fact rather than silently resuming
it. Ordinary terminal sessions run independently of structured owners and the
dashboard. A failed telemetry hook must not block native work.

## Gotchas

- Launch, send and the operator verbs refuse a worker-profile session and a
  Codex Room ("cannot perform session operator actions"). The chair keeps them
  on every harness; on Codex they run through a sandbox escalation the Keeper
  approves.
- Launch refuses a project without initialized Memory v2 ("not exactly one
  initialized Memory v2 Asha project"). For a scratch probe, run `memory_v2.py
  init --project-dir DIR` and commit it before launching.
- A dropped hook report leaves a row stale (lost reports are logged in
  `~/.asha/state/control/hub-lost-events.jsonl`; none is delivered late). After
  a dropped `turn-stopped` a finished report reads `Working: reported finished`,
  then `Finished` once stale, and a close waits its bound instead of closing at
  once. Read the row's `last_said` and `session read ID` first; attach to the pane
  only for what no record holds, such as a dialog on screen or a command that
  has run silently for a long time.
- A Copilot Room has no turn-end hook: it stays working after its turn until
  the next event or the staleness rule, and its close always asks and waits.
  A Copilot worker's pane exits when its run ends.
- Codex and a Copilot Room ask to trust a new folder before their first turn;
  the row shows no activity (Codex: "Hooks not reporting") until someone
  answers in the pane. A Copilot worker never asks. Accepting Codex's
  "remember" choice writes to the live `~/.codex/config.toml`.
- A Pi worker launches with `--no-approve`, so Pi never asks to trust the
  project: it skips the project's `.pi` settings, extensions, skills and
  prompts and its `.agents/skills`, but still reads `AGENTS.md` and
  `CLAUDE.md`. A Pi Room passes no flag and asks in its pane.
- A worker running one long command (a full test suite) emits no events, so the
  row drifts to `unknown`/"Inspect session". Check the process before treating
  it as stuck.

## Retired initiatives

The legacy initiative engine and `asha task` were retired on 2026-10-05. Their
records are read-only evidence: `asha initiative list|show [--json]` reads
them and `asha initiative export` writes every Control record as JSON Lines.
Never migrate, resume or delete them; new staged work runs as workers and
Rooms.

## Selected guidance

Worker guidance is selected automatically from active learnings unless
`--learning ID[@DIGEST]` or `--no-learning` overrides selection, within the
three-rule and 3 KiB limits. `session show ID --json` lists each delivery's
manifest under `guidance`; check exclusions there. Queued context is not
supplied context and supplied guidance is not proof of use.
When `session messages` returns `delivery_digest`, acknowledge that exact body
with `session ack-message MESSAGE_ID --delivery-digest DIGEST`. Ordinary
acknowledgements without the optional digest leave guidance supply unknown.
Session experience capture was retired on 2026-10-07 (N2); records captured
before then stay in the Control database unread.
