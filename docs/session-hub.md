---
title: "Project sessions"
description: "Project sessions: the conversational chair, plain workers, Rooms, structured utilities, the session dashboard and delivery semantics"
type: guide
status: stable
---

# Project sessions

`asha codex` or `asha claude` opens Asha's conversational chair. Give it work,
discuss a project, or ask for a result. It can work directly, use native
subagents, or launch another project harness. Ordinary sessions create no
initiative and require no Asha plan approval.

| Use | Execution | Asha context |
| --- | --- | --- |
| Independent job | Structured on Claude/Codex; terminal on other harnesses; structured Pi when asked | Skills on demand; no persona or automatic memory |
| Project Room | Native interactive harness in the project | Asha personality and project memory |
| Short utility | Claude structured stdio, Codex app-server, or Pi through pi-acp (ACP) | Assignment and optional clarification tool |

```bash
asha control session launch --project sample-project --prompt 'Check the parser' --harness claude --json
asha control session launch --project sample-project --prompt 'Discuss the parser' --profile room --harness codex --json
asha control session launch --project sample-project --prompt 'Inspect the test output' --transport terminal --harness claude --json
asha control session list --json
asha control session show SESSION_ID --json
asha control session read SESSION_ID --json
asha control session wait SESSION_ID --until needs-input,finished --timeout 600 --json
asha control session availability --json
asha control session attach SESSION_ID
```

`show`, `read`, `wait`, `attach`, `close`, `stop`, `resume` and `send` accept a
full session ID
or a unique prefix of at least four characters, such as the eight that `list`
and the dashboard show. An unknown or ambiguous prefix fails naming the
session, and an ambiguous one lists the matching IDs; nothing acts on a guess.
Put the ID right after the verb.
`attach` and `close` still take an exact legacy Room name.

In a terminal, `attach` attaches: inside tmux on the Room's own server it
switches your client (`switch-client`), anywhere else it runs `attach-session`
(tmux itself refuses to nest inside another server). Both repeat the Room
ownership check first and attach nothing when it fails. `--json` keeps the
print-only result for scripts and the dashboard; `--print` prints the verified
tmux command instead of running it, as does any non-terminal caller.

`launch`, `send`, `stop`, `close`, `resume` and the other operator verbs, and
`asha room open|close`, refuse a worker-profile session on any harness and a
non-chair session on a sandboxed harness, such as a Codex Room (Keeper ruling
K4, 2026-10-05). Run outside the sandbox, they would let that session start
an unsandboxed one or type into another. The chair keeps them on every
harness: a Codex chair reaches them only through a sandbox escalation the
Keeper approves at the native prompt, which is consent. A Claude, Copilot or
OpenCode Room, which already runs with native permissions, and the operator's
own terminal keep them too. A session's own `report`, `handoff`, `messages`
and `ack-message` are unaffected. The refusal reads `ASHA_SESSION_PROFILE`
and `ASHA_HARNESS`, which every Asha launch sets; a plain `codex` started
outside the wrapper carries neither.

Project names resolve through Asha's existing index; canonical initialized
project paths also work. Ambiguous names require a choice. Ordinary jobs run
in that checkout, without a jj workspace requirement. The project's own
instructions and the user's native permission settings apply. A worker can
create its own worktree when its assignment calls for one.

### Freehand terminal sessions

`--harness freehand` selects Freehand 0.1.6 for a terminal worker or Room.
Model and effort use its native flags. There is no qualified structured
adapter or Control-native resume/rebinding path in this increment; launch a
new conversation rather than switching a managed Room's native conversation.
The observational post-turn hook does not deliver a blocking close request.
See [Freehand support](freehand.md).

### Transport and turn timeout

With no `--transport`, `session launch` runs a worker on Claude or Codex as a
structured session. A Room, or a worker on Copilot, OpenCode or Pi, runs in a
terminal pane. `--transport terminal|structured` selects explicitly; structured
execution accepts Claude, Codex and Pi workers, Pi only when asked (see
"Structured Pi"). Rooms always use a terminal. A Copilot worker's pane runs one
unattended prompt-mode run under a credit cap (see "Unattended Copilot
worker").
The dashboard's launch form always starts a terminal session. The Python
`Hub.launch` default remains `transport='terminal'`; the CLI chooses its default
before calling it.

`--turn-timeout SECONDS` accepts integers from 60 to 43200 for structured
sessions only; the default is 1,800 seconds. It applies to every turn, including
follow-ups and resumed turns. Time waiting for a native permission decision does
not count. A terminal session refuses this flag.

The structured turn budget defaults to 12: the opening assignment, each
follow-up, each queued answer and the close turn each use one; `--max-turns N`
(1 to 100) sets it at launch or raises it on `resume` with the reviewed digest.
A session at its budget reads `budget-exhausted` and cannot run its close turn
until resumed with a higher budget; terminal sessions refuse `--max-turns`.

Turn admission checks a limit of two working managed turns and six live turns.
A turn waiting on a native permission or native clarification request does not
count toward the two, but counts toward the six. Answering a waiting request
resumes its existing turn without another capacity check, so more than two can
then work at once. No more than six managed turns can be alive at once.

### Model and effort

`--model MODEL` and `--effort LEVEL` choose the native model and reasoning effort
for one session at launch (the dashboard's `n`/`o` launch form has optional Model
and Effort fields; blank means the harness default). Control never picks, routes or escalates a model itself; the chair chooses one per launch from the Keeper's table in the operate-control skill (2026-12-01); omitted
values pass nothing, so argv and app-server parameters stay exactly as before.
Values are validated before any record, pane or process exists: a model is one
printable argument without whitespace or a leading `-` (at most 256 bytes;
OpenCode needs `provider/model`), and the complete Room respawn argv must pass
the tmux transport check (no argument may be `;` or end with `;`); Claude effort is `low|medium|high|xhigh|max`,
Copilot adds `none|minimal`, Codex effort is model-dependent and checked by shape
only, and OpenCode's interactive TUI has no effort flag, so `--effort` is refused
there. The requested values join the session spec: relaunching the same
`--session-id` with a different selection is refused, and every resume passes
the same flags again.

| Harness | Terminal flags (before the prompt) | Structured seam | Reported back |
| --- | --- | --- | --- |
| Claude | `--model M --effort E` | same flags on `-p` stream-json | `system/init` model; effort not reported |
| Codex | `-m M -c model_reasoning_effort="E"` (after `resume ID` on resume) | `thread/start`/`thread/resume` model, `turn/start` effort | thread response `model`; its `reasoningEffort` only when no turn effort was requested (it is the thread default); `model/rerouted` updates the model |
| Copilot | `--model M --effort E` | none | a worker's session record: the model that answered and its effort (see "Unattended Copilot worker"); a Room: none |
| Pi | `--model M --thinking E` | none: structured Pi refuses both (local default only) | the `model` option's `currentValue`, attested every turn |
| OpenCode | `-m provider/model` | none | none |

Session rows (`show`, `list`) carry `selection.model`/`selection.effort` as
`{requested, effective, provenance}`. Provenance is `reported` when the native
stream stated the value, `requested` when Asha passed a flag that nothing
reported back (all terminal sessions), and `unknown` when neither applies. A
reroute or fallback is recorded, never refused. A close keeps the selection
snapshot taken when it was requested, and a guidance exposure keeps it in its
manifest.

### Structured Pi

`--harness pi --transport structured` runs a Pi worker with no pane, through
pi-acp 0.0.35 (Agent Client Protocol v1) found on `PATH` and launched by
absolute path, with Pi's offline switches set. A Pi launch with no transport
stays a terminal pane. Control's ACP client (`lib/control/acp_protocol.py`) is
hand-written with the standard library; the Pi profile is
`lib/control/acp_pi.py`. pi-acp starts without `bin/asha`, so Control gives it
the identity `bin/asha` gives a Pi launch (`ASHA_HARNESS=pi`, `ASHA_ROOT`,
`ASHA_HOME`) and removes the launching session's: every `CLAUDE*` variable,
`AI_AGENT`, `ASHA_SESSION_ID`, `CODEX_THREAD_ID`, `COPILOT_CLI`, `OPENCODE`,
`OPENCODE_SESSION_ID`, Pi's `PI_SESSION_ID`, `PI_SESSION_FILE`,
`PI_PROVIDER`, `PI_MODEL` and `PI_REASONING_LEVEL`, and Asha's role
variables (`ASHA_SEAT`, coordinator, orchestration and verification markers).

- **Model.** Only the Keeper's local Ollama default model runs (ruling,
  2026-12-01). `--model` and `--effort` are refused at launch. Every turn
  attests the `model` option's `currentValue`: outside the `ollama/` provider,
  the session response fails the turn before the prompt is written (input not
  submitted) and a later config change fails the turn. A model Pi changes
  itself (an extension's `setModel`) sends no config change, so Pi's session
  record is checked too: an assistant record or model change written during
  the turn that names another provider fails it ("a non-local model ran").
  Control never calls `set_config_option`.
- **Turns.** One pi-acp process per turn. The first turn calls `session/new`;
  later turns call `session/load` on the same ID in a fresh process, whose
  replayed history is suppressed and bounded at 4 MiB. Every prompt starts
  with one fixed non-slash line, so no assignment reads as a slash command.
  pi-acp's startup text is dropped by matching the `startupInfo` its session
  response announced. Pi needs its default session directory:
  `PI_CODING_AGENT_SESSION_DIR`, or `sessionDir` in Pi's `settings.json` or in
  the project's `.pi/settings.json` (Pi reads it even in an untrusted
  project), refuses the launch, naming which, and again before each prompt. A
  relative `PI_CODING_AGENT_DIR` is resolved from the session's directory, as
  Pi resolves it.
- **Failures.** pi-acp reports a failed Pi turn as `end_turn`. After every
  turn Control reads the entries Pi appended to its own session file: the last
  message decides. `error` fails the turn with a `pi`/`session_record`
  observation whose reason comes from the recorded HTTP status only (429 is a
  rate limit, so recovery reads `quota`), with a reset only where the error
  body states one (Google `RetryInfo`; malformed retry details are ignored);
  `aborted` reads cancelled; a missing, malformed or unfinished record, a
  record over 16 MiB, or a session file shorter than it was at the prompt
  fails as unverified. That shrink is the only rewrite Control detects: a
  record rewritten in place, or a file replaced by one at least as long, is
  read as if Pi wrote it. The turn's entries are read forward from the
  prompt's offset, one record at a time, whatever volume lies between.
  An unknown agent request is answered method-not-found and fails the turn.
- **Requests.** Pi's own tools ask nothing. An extension `confirm` dialog
  reaches the chair as a native permission request; allow selects its single
  `allow_once` option and deny its `reject_once` option, never
  `allow_always`. ACP requests carry no scope Control can check, so they are
  the owner's decision (`--basis own` refuses). An extension `select` dialog
  reaches the chair as a native question (`native-clarification`, Keeper
  2026-12-01), told from a confirm by pi-acp 0.0.35's shape: `rawInput.method`
  `select` and options `choice-0` ... `choice-N`, all `allow_once`, labelled
  in order. Its question shows the dialog's `id`, title and every label; it is
  answered with `session answer-native` as a Codex question is
  (`{"answers":{"ID":{"answers":["LABEL"]}}}`), the label naming exactly one
  offered option, and Control sends that option's ID. Any other answer is
  refused with nothing sent; `session permission` refuses a question. The
  chair answers a select only when the choice is within its limits; otherwise
  it is the Keeper's. Cancel, the decision deadline, a turn that ends and
  close answer a pending select cancelled exactly as a pending permission,
  and nothing is replayed. A dialog that is neither is answered cancelled at
  once, and its `acp-permission-unanswerable` event says so. So is a select
  the dashboard could not answer exactly, its event naming why: a label with
  a control character, a label longer than the 4,000-character answer
  prompt, or labels not distinct as the dashboard shows them. Questions from
  the model use `asha control session ask` from its shell, as for Claude.
- **Guard denies.** A failed tool call whose text holds an Asha guard deny (a
  line anywhere in it that starts with `BLOCKED by Asha policy`, with or
  without a `[RULE]`, or with block-secrets' `BLOCKED: Secrets file access
  denied`, or that is the extension's bare `Blocked by Asha policy`; a bash
  call's text arrives as terminal output, checked as received, before it is
  cut for display) fails the turn (Keeper, 2026-12-01), unlike a denied call
  on structured Claude ("Denied calls", below): recovery `provider`, delivery
  `terminal-failure`, the reason the first deny line (up to 1,000
  characters), such as `BLOCKED by Asha policy [memory-protection]: ...`.
  The denial is recognised from the tool call's text, so a failed command
  that prints the marker itself also fails the turn. This errs toward
  failing, since a turn failed wrongly is visible and a denial read as
  success is not. The turn's work and final text stay on
  the result, and named rules are listed (`guard_denied` on the tool event,
  `guard_denials` on the result). A warning does not fail the turn. A stop,
  deadline or cancel, a rejected prompt or another stop reason, and any
  failure read from Pi's session record (a non-local model, a provider error,
  an aborted or unverified turn) outrank the deny.
- **Stop.** A deadline, stop or permission deadline sends `session/cancel`,
  answers pending requests cancelled (a chair decision not yet begun on the
  wire is withdrawn, never sent), waits up to 5 seconds for the cancelled
  response, closes the agent's input, lets its process group exit for up to 3
  seconds, then sends SIGTERM to each member by pidfd before the group
  SIGKILL; the stop keeps its reason even if the agent is already gone. The
  same settle runs at a normal turn end. An adapter that reports the turn
  ended but ignores end of input keeps its owner until the turn deadline, and
  the turn is then recorded as a transport failure; pi-acp 0.0.35 exited on
  end of input in every live run. Pi stops its detached shell commands on
  cancel and on a SIGTERM it can handle; an owner that dies outright leaves
  them running.
- **Not reported.** Usage and spend stay unknown, and `session read` does not
  read Pi conversations. pi-acp keeps `~/.pi/pi-acp/session-map.json` and
  runs `npm` once per `session/new`, which writes a log under `~/.npm/_logs`.

### Usage-limit fallback (chair rule)

Control still picks no harness or model. The chair's operate-control skill
carries the Keeper's rule (2026-11-30, Copilot added 2026-12-01): when a
Claude or Codex job fails on a usage limit, the chair relaunches the
assignment on the other of the two; if that one fails on a usage limit too, on
an unattended Copilot worker (`--harness copilot --model claude-sonnet-5.5
--max-credits N`); and if Copilot fails on a usage limit as well, on Pi as a
structured job (`--transport structured`, no `--model`; Pi's local default;
Keeper, 2026-12-01). It tells the Keeper each time. The chair keeps no "out"
state between
assignments: each new one is tried on its usual harness first, except that a
harness is skipped while the reset its provider stated is still ahead, that is
while [`session availability`](#session-availability) shows a
`stated_reset_ahead` for it. A failure with no stated reset skips nothing, and
neither a warning nor a live read skips a harness by itself.

Control records a usage limit from typed provider fields only, never from
display text:

- **Structured rows.** `recovery.category` is `quota`, which
  `provider_recovery.record_failure` writes only from a typed rejection with
  reason `rate_limit` (Claude `rate_limit_event`, assistant error or API
  status 429; Codex `usageLimitExceeded`, `rateLimitExceeded` or HTTP 429).
  `retry_not_before` holds the reset the provider stated: Claude's
  `rate_limit_event`, or Codex's `account/rateLimits/updated` (below); `null`
  when neither arrived.
- **Codex snapshots.** Codex sends `account/rateLimits/updated` with one
  bucket's (`limitId`) `primary` and `secondary` window, each with
  `usedPercent` and `resetsAt`. Each well-formed window becomes a
  provider-status observation (source `rate_limits_updated`, window such as
  `codex-primary`), `rejected` only at 100 percent used. A window repeated
  unchanged is not recorded again, a later update with a null reset keeps
  the reset already stated, and a turn keeps at most 32 windows. These are
  reset-only: they supply `retry_not_before` (the latest reset among the
  fully used windows) when the same turn has a typed Codex `rate_limit`
  rejection, whether the snapshot arrives before or after the failed
  `turn/completed`, and only then stay in the recovery's
  `provider_observations`. They never fail a completed turn, choose the
  recovery category, gate another failure or open a quota reset override. A
  malformed snapshot is skipped. Which bucket a usage failure hit is not
  stated; when several buckets are fully used, the latest reset applies.
- **Claude warnings.** A `rate_limit_event` with status `allowed_warning`
  ("approaching the limit") appears as `provider_warning` on a structured row
  in `show` and `list` (window, `reset_at`, turn, the turn's time). It stands
  while that window's newest status across the session's recent turns is
  still `allowed_warning`: a later `allowed` or `rejected` status for the
  window ends it, and a turn with no limit status or about another window
  leaves it. The dashboard's fact line names it while its reset is ahead. It
  is never a failure.
- **Terminal Claude rows.** Claude ends a turn that an API error stopped with
  `StopFailure`, not `Stop` (Claude Code 2.1.333). The `StopFailure` bridge
  records `native_failure` (`error`, `at`, `generation`) and the message as
  `last_said`; the row reads [failed](#status-and-input). The payload states
  no reset time. The hub takes `turn-failed` only on a Claude row; other
  terminal harnesses record no provider status, except a Copilot worker.
- **Copilot workers.** Once an unattended Copilot worker's run has exited, the
  hub reads its own session record: a typed `session.error` with `errorType`
  `rate_limit` reads `failed` with `failure.category` `quota`. It states no
  reset time.

The fallback Copilot job is an unattended Copilot worker (below): one
prompt-mode run in a pane, under a credit cap, with no prompt to wait at.

The fallback Pi job is a [structured Pi](#structured-pi) job, with no pane: it
has the turn deadline and turn budget of any structured job, its confirm
dialogs reach the chair as permission requests and its select dialogs as
questions, a guard deny fails the turn, a usage limit reads `quota` from Pi's
own session record, and its row reports the model Pi's session stated
(`provenance: "reported"`). pi-acp runs Pi in RPC mode, where Pi has no
terminal for its project-trust prompt (Pi 1.7.0, `resolveProjectTrusted`): a
project Pi has no remembered trust for is untrusted, so the run skips the
project's `.pi` settings, MCP servers, extensions, skills, prompts, themes and
`SYSTEM.md`/`APPEND_SYSTEM.md`, and `.agents/skills`; `AGENTS.md` and
`CLAUDE.md` still load. A trust decision Pi remembers for the folder or a
parent (`~/.pi/agent/trust.json`), or a `defaultProjectTrust` of `always`,
still applies.

A terminal Pi worker remains available with `--transport terminal` when the
Keeper wants to watch. It launches with `--no-approve` (Pi 1.7.0), so Pi's
startup project-trust prompt cannot hold an unattended pane, and it skips the
same project files whatever Pi remembers. Asha's Pi extension and skills are
installed at user level (`~/.pi/agent`) and load either way. A Pi Room passes
neither flag, so Pi asks in the pane when the project carries such files.
`--approve` is not used: it would load and execute project extensions and
install missing project packages.

### Unattended Copilot worker

A Copilot worker (`--harness copilot`, worker profile, terminal transport) runs
one non-interactive prompt-mode session (Keeper, 2026-12-01), and is never resumed.
Its pane runs `copilot [--model M] [--effort E] --allow-tool=shell
--allow-tool=write --no-ask-user --disable-builtin-mcps --max-ai-credits N
--session-id ID --prompt=BRIEF`; `--prompt=` keeps a brief that starts with
`-` from reading as an option. A Copilot Room is unchanged: it starts
`--interactive` and keeps every native prompt.

- **Credit cap.** `session launch --max-credits N` (30, Copilot's own minimum,
  to 1000; default 100) becomes Copilot's `--max-ai-credits`. It is refused for
  any other harness and for a Room.
- **Session ID.** The run gets a fresh UUID, passed as `--session-id`, stored as
  `copilot_session_id` and added to `native_ids`, so the hub reads that run's
  own record: `$COPILOT_HOME` (default `~/.copilot`)
  `/session-state/<id>/events.jsonl`. The launch resolves that home once,
  stores it as `copilot_home` and passes it to the pane as `COPILOT_HOME`; every
  later read (outcome, usage) uses the stored value, never the reader's
  environment. A relative `COPILOT_HOME` is refused at launch.
- **Brief.** The hub appends a short note to the assignment: this is one
  non-interactive run under a credit cap, what is approved and what is
  refused, and that a blocked worker reports needs-input and stops.
- **Permissions.** Checked live on Copilot CLI 1.0.118 (2026-12-02): shell
  commands and file writes inside the working folder run without asking. A
  path outside it other than the system temporary directory, whether given to
  a file tool or named in a shell command, a URL, and an MCP tool are refused
  at once (no one is there to approve them) and the run carries on. A jj
  workspace for the job therefore belongs under the system temporary
  directory.
- **Guards.** Asha's `preToolUse` guard still denies under these approvals,
  sequentially and for eight parallel shell calls, whose hooks Copilot
  dispatched within 30 ms. Copilot treats a hook that outlasts its timeout (15
  seconds for the guard) as no objection (upstream copilot-cli#2893); with the
  shell approved, such a command runs.
- **Folder trust.** Prompt mode shows no folder-trust prompt and records no
  trust. In a folder Copilot does not trust it skips the repository's own hooks
  and MCP configuration; user-level hooks (Asha's), `AGENTS.md` and `CLAUDE.md`
  still load. Control never passes `--trust-folder`.
- **Status.** While the pane lives the row reads `working` (reason `Copilot
  prompt-mode run in progress`), with no hook needed. The pane ends with the
  run, so `session wait ID --until finished,failed,ended` returns. The hub then
  reads the record, from typed fields only, and shows the run's last assistant
  message as `last_said` (redacted like a Stop's). Nothing is read while the
  run is starting. One rule decides the outcome:

  1. **An error is never forgiven.** Any `session.error`, an `error`
     shutdown, or any error or shutdown event that cannot be decoded (wrong
     type, missing fields, a torn line) reads `failed`, whatever follows it (a
     later model call, a replayed event, a routine shutdown) and whatever the
     worker reported, so `session wait --until finished` does not match it. The
     category is the first error that decodes: `rate_limit` is `quota`; `quota`
     (HTTP 402, the premium allowance) is `billing`; `authentication` and
     `authorization` are `authentication`; `session_limits` is `native-budget`;
     any other (a refused model is a `query` error) is `provider`; an `error`
     shutdown alone is `provider`; none that decodes is `transport`.
  2. **Otherwise the worker's report decides** (the Keeper, 2026-12-02: "if the
     report signifies it was finished it can turn that over as finished"): a
     finished report reads `finished`, even when the credit cap was nearly or
     fully used, and a needs-input report reads `needs-input` with its question
     (next step `Ended asking: launch a new job to answer`). A missing,
     unfinished or unreadable record says nothing against a report.
  3. **With no report the run failed.** `budget-exhausted` (`native-budget`)
     when the unrounded credits used reach 90% of the cap (compared in exact
     units; the display rounds), else `failed` `transport`: no record, an
     unreadable record, no shutdown, or a clean shutdown with nothing reported.
     At 90% Copilot runs its next call without tools and stops, so that work
     stops short.

  `failure` carries `kind`, `category`, `reason` and `retry_condition`. Because
  these workers are never resumed, `retry_condition` ends in launching a new
  job that carries the retained context, never in resuming. The outcome is
  stored once, on the row, only when the hub reads the process as ended and the
  record is complete (it holds its shutdown), by a write that does nothing if an
  outcome is already stored: two readers, or a reader that read earlier, cannot
  change it. A record that never completes (killed, no shutdown) is shown on
  every read and never stored. The outcome survives close and stop: a closed or
  stopped row keeps `failed` or `budget-exhausted`, its category, and the
  `failed` that `session wait` matches. A stopped or closed row whose run ended
  without a report reads `stopped` or `closed` instead (the stop accounts for
  it); errors and a reached cap still show.
- **No resume.** `session resume ID` on a Copilot worker is refused with
  `an unattended Copilot worker cannot be resumed; launch a new job instead`,
  and nothing about the session changes. A worker that stops to ask reads
  `needs-input` with its question; the operator answers by launching a new
  job.
- **Model and credits.** The record's `usage.model` enters
  `selection_reported` (provenance `reported`); a run in which no model
  answered, such as a refused model, stays `requested`. `usage.credits` holds
  `used` and `cap`, and `usage_line` shows `credits USED/CAP`.
- **Close.** A close never types into the pane: an exited run closes at once,
  and a running one is terminated, unsaved, when the close's wait ends.
- **Limits.** A hung run reads `working` with nothing to show it stalled, and
  nothing but the credit cap bounds it: give `session wait` a `--timeout`. The
  `quota` mapping follows Copilot's typed error schema; no live usage limit was
  observed.

### Token use (#111)

`session show` and every stop or close read the worker's native records,
read-only, and store `usage` on the session row: token totals (`input`
uncached, `cache_read`, `cache_write`, `output`, and `reasoning`, which is part
of output), `cache_hit_ratio` (cache reads over all input), and the effective
`model` and `effort` where the record states them. Those also enter
`selection_reported` with source `native-record`, so terminal sessions stop
reading `requested`/`unknown` once a record exists. `show` adds a compact
`usage_line`; `list` and the dashboard present the stored value without
reading records (a `tokens` field, and a tokens column while any listed session
has known usage). Tokens only, never prices.

| Harness | Record | Notes |
| --- | --- | --- |
| Claude | `~/.claude/projects/*/<native_id>.jsonl` (`CLAUDE_CONFIG_DIR`) | `message.usage` counted once per `message.id` (one line per content block repeats it); top-level `effort`; `<native_id>/subagents/` transcripts are added to the totals |
| Codex | `~/.codex/sessions/*/*/*/rollout-*-<thread>.jsonl` or `archived_sessions/` (`CODEX_HOME`) | cumulative `token_count` totals restart when a thread is resumed into the same file, so each run's final total is summed; `input_tokens` includes cached input; `turn_context` model and effort; spawned subagent threads are not counted |
| Copilot | `$COPILOT_HOME/session-state/<id>/events.jsonl` (default `~/.copilot`) | `session.usage_record` per model call: `inputTokens` include cache reads and writes, `usage.model` is the model that answered, with its `reasoningEffort` (else `session.start`'s); the credit cap from `session.start`; AI credits from `totalNanoAiu` (10^9 per credit), the shutdown total when present; checked live for prompt-mode workers |
| OpenCode | not checked yet | always `unknown` |

Every native conversation a session bound (`native_ids`, across resumes and
`/clear`) is summed. Records are reread only when their size or mtime changed.
A missing, oversized (over 256 MiB) or unparsable record leaves usage `unknown`
with a reason and never blocks a show, stop or close.

Plain workers do not trigger Asha's first-run configuration. Existing native
skills and hooks remain available; a harness without the Asha hooks can still
run its assignment, with activity shown as unknown until explicitly reported.

`asha control` opens the session dashboard. Enter attaches to a terminal or
opens a structured conversation; it is offered only where the hub would accept
it, so a closed or stopped terminal session offers `r` resume instead, and an
ended legacy Room offers no attach. `a` handles the selected input request;
terminal requests open the native harness. `n` starts a job and `o` a Room
through the project launch form (Project, Harness, Assignment or Topic, then
optional Model and Effort); `m` sends context, `s` stops, `x` closes gracefully,
`X` force-closes, and `r` resumes. `M` filters input requests and `A` includes
history. `q` exits the dashboard and leaves work
running. The footer is one line naming the keys that matter for the selected
row; `?` opens the full key sheet, which Up/Down pages through on a terminal too
short to show it whole. A resize while the sheet is open keeps it open at its
place, clamped to the new height.

Layout (#102 phase 2). The first line names the view and its grouping; the
second is the observation summary, or an attention banner (`▲ 1 needs input
— press ! to jump`) while a session that needs you is scrolled off
screen or inside a folded group. `!` selects the next such session, unfolding
its group. From 120 columns the list shares the screen with a side panel
showing the selected session's identity, next step, reason and facts; `Space`
hides or shows it. Narrower, the list takes the full width with a short detail
under it, and `Space` swaps to a full-width detail of the selected row (`Esc`
or `Space` returns). Each row shows a state glyph (`● working`, `▲ needs
input`, `◆ approval`, `✓ finished`, `… closing`, `○ idle`, `✗ failed`, `· ended`,
`? unknown`; ASCII `* ! # + ~ o x . ?` when the locale is not UTF-8), the
session name, the harness (from 60 columns), the next step and the time since it
last changed. That time never reorders rows. The model and effort selection is
shown in the detail and side panel, not on the row. A line under the row carries
close-request (requested time and deadline), background-task and staleness
facts when there are any. Names are clipped by terminal cells, so wide or
combining project names cannot overrun a column. The selected row is always on
screen: on a short terminal the narrow detail lends the list lines, and the
selected row's group heading, then its fact line, give way before the row does.

The side panel and the narrow full-width detail show the selected session's
facts only. The live preview of a session's screen (#102 phase 3) was removed
(Keeper ruling N9, 2026-10-07): the dashboard never captures a pane or shows a
session's output; attach (`Enter`) to see it.

Rows are grouped by project by default; `g` switches to grouping by state
(`Needs you`, `Working`, `Closing`, `Ready to close`, `Idle`), which follows the
presented next step, so a row's words and its group agree. Project names that
differ only in case form one group, titled by one spelling chosen from all its
rows, so the heading reads the same whether or not its finished rows are folded;
a row spelled otherwise names its project. Ended and retained history rows have their
own groups after the others and name their project. Left folds the selected
row's group to one heading that shows its count and how many of its sessions
need you; Right, or Enter on the heading, unfolds it. Row actions do nothing on
a folded heading.

When the list is taller than the screen, the dashboard folds automatically:
History, then Ended, then each group's finished rows (ready to close) into one
`… N more` line, from the bottom up, until it fits. A fold that would save no
line, such as a group's single one-line finished row, is skipped, so many small
finished projects keep their rows instead of trading each for `… 1 more`. Rows
that are working or need you are never folded, nor is the group holding the selected row; when a
refresh or an action moves the selected row into an automatically folded group
(it finished, stopped or left for history), that fold opens and the selection
stays on the row. Automatic folds are recomputed on every paint, so a taller
terminal opens them again; Right or Enter opens one for good (opening a whole
project group also keeps its finished rows open), and a group folded with Left
stays folded, hiding even the selected row.

The terminal title shows `N awaiting input · asha control` (input requests plus
approvals). Outside tmux it is on for terminals known to take a title escape
(xterm-compatible, VTE, kitty, foot, alacritty and similar, or a terminfo OSC
status line). Inside tmux the terminal must still qualify, and the title is off
unless `set-titles` is on for the dashboard's own tmux session (the effective
value, so a session override beats the global one; unreadable means off),
because the escape renames the dashboard's pane. That session is the one tmux
session holding the dashboard's pane (`TMUX_PANE`); when the pane is in several
sessions, as grouped sessions and linked windows make it, or its session cannot
be found, the title is off. It is always off in a Control-managed
session, whose pane title is Control's own evidence, and with
`ASHA_CONTROL_TITLE=0`. On exit the previous title is restored (the pane's
previous title inside tmux, the xterm title stack elsewhere).

The dashboard keeps its rows between refreshes (#102). It orders them itself by
group (current, ended, history), then by project (or by state section with
`g`), then rows needing input or approval, then creation time;
activity never reorders the list, and the selection follows its session. When the selected session leaves, the nearest
surviving row in the previous order is selected (the following one on a tie).
The selected row keeps its screen line, group headings and fact lines included.
`session list --json` keeps the hub's
recency order. A row missing from an incomplete observation stays, marked
`stale since HH:MM:SS UTC`, until a complete page shows it has gone. Keys do not
re-read the whole list: an action re-reads only its own row (a legacy Room or a
structured session the hub does not own waits for the next page), and `A`
re-reads because it changes the query. The re-read row obeys the same query as
the list: closing a session while history is off removes it, and a page that
started before the close cannot bring it back.

<a id="dashboard-refresh"></a>

Refresh is change-driven (#102 phase 4, `session_refresh.py`):

- *Fast tick, every 250 ms.* The dashboard keeps one read-only connection to
  `control.sqlite3` open and reads `PRAGMA data_version`. If no other connection
  committed, it does nothing more: no query, no row read. After a commit it
  lists the sessions written since its cursors (hub rows by `updated_at`,
  read through a covering index; structured sessions by
  `session_events.sequence` and `managed_sessions.updated_at`) and re-shows
  only those rows, reusing the last terminal inventory (a row new to the view
  takes a fresh one).
- *Slow tick, every 5 s.* Some facts change because time passed or a process
  died, and nothing writes a row: liveness, `Hooks not reporting` (90 s after
  launch without a native event), staleness windows, legacy Rooms. The slow tick takes one bounded tmux
  inventory and re-reads the whole page, so these appear within 5 s plus one
  page read. Pages start 5 s apart, measured from each start; a page that
  outlasts the interval is followed at once, never overlapped.
- One worker thread does every read, one at a time, and returns row deltas. A
  failed row read marks that row `stale since …` and keeps it; the next page
  clears the marker. A change the dashboard cannot read as a single row (a
  managed session the hub does not own, a pruned row) brings the page
  forward, at most once every 2 s (the old refresh period).
- `A` pressed while a page is being read is no longer lost: the next page uses
  the new query (Q17-F6).
- The view writes nothing. Its cursors live only in the dashboard process: it
  consumes no event queue and acknowledges nothing.

Limits: the page summary counts (`N current; …`) change with the page, so they
can trail a row delta by up to 5 s; the title count and rows are current. The
optional `hub_events` timeline table from the design is not built.

The backend retains session identity and message records in SQLite. Terminal
ownership uses the existing verified Room/tmux adapter. There is no Redis
service, background terminal scraping, or initiative lifecycle on this path.
Launch, stop and resume serialize by session; a reused pane cannot be killed
or attached as though it were the old session. Existing Room, task and
initiative records remain intact; the retired task and initiative records are
read-only evidence ([Control](control.md)).

## Status and input

Claude and Codex hooks provide best-effort observations. OpenCode's generated
plugin reports session start, tool start/end and idle (as a guarded Stop)
through the same bridge; it is not live-proven, and OpenCode has no Stop block
seam, so its close requests are queued-only. Copilot's recovery hook file
reports session start, prompt submission, tool completion and session end the
same way; Copilot has no turn-end hook, so a Copilot Room's finished turn
reads working until the next event or the staleness rules, and explicit reports
remain the reliable activity signal. Neither bridge is live-proven. A Copilot
worker reads working until its run exits (see "Unattended Copilot worker").
Missing or stale telemetry shows `unknown`; it never stops a worker. An idle
native turn is not a completed assignment. An explicit finished report or
successful structured utility yields `finished`.

**Denied calls (#4).** A denied call alone does not fail a job, and Control
does not judge whether a worker's report is correct. A structured Claude turn
whose result lists denied calls (`permission_denials`; an Asha guard deny was
seen to land there on Claude Code 2.1.334, 2026-12-02) ends as it would with
none: completed, unless the result is errored, reports a non-success subtype or
carries a provider failure, which then gives the reason. The denial is kept as
a note for the latest turn. `show --json` and list rows carry `denied`, its
`count` and up to eight distinct `tools`, never their input, and the next step
ends with it, as in `Finished, unsaved, 2 calls denied` or `Failed: check
work, 1 call denied`. A later turn drops the note. So a finished row can stand
over work a denied call left undone: read the result. Structured Pi still fails
on a guard deny, the unattended Copilot worker keeps its own outcome rule, and
a declined Codex call never failed its turn.

A structured row carries `pending_request`, either null or the oldest pending
request's `request_id`, `kind` and `digest`. Read the full request before acting.
Its `session_decisions` counts `own_allowed`, `own_denied` and `relayed` native
permission decisions from sessions; operator decisions are excluded. These
counts come from retained requests, even after display events are pruned. When
any count is nonzero, the dashboard detail shows `Decided by chair: N allowed,
N denied`, with `; relayed N` when there are relayed decisions.

A terminal row keeps two separate axes, and neither writes the other:

- **Observed** (`observed` in `show --json`), from native hooks and tmux
  liveness only: `launched` until the first native event, then `working`,
  `waiting` (a turn ended, or a permission prompt is open), `ended`, or
  `unknown` (tmux unreadable, or a working observation with nothing newer for
  five minutes). A Claude turn that an API error ended (`StopFailure`, such
  as a usage limit) reads `waiting` with `activity: "failed"` and reason
  `Turn failed: ERROR` until the next hook event; `native_failure` keeps the
  typed error as history. A finished report standing from before the failure
  stays as `reported_activity: "finished"`; the row still reads failed. The
  pane itself is idle, so a close treats it as idle, and a failed turn never
  settles a finished report.
- **Report** (`report`), from explicit reports and structured completion only:
  none, `needs-input` with its text, or `finished` with its text and time. A
  new report replaces it and `report --state working` withdraws it; a Control
  `send`, launch, resume and a new generation clear it. A native prompt clears
  only a needs-input report.

The dashboard words combine the two. A finished report reads `Finished, saved
HH:MM UTC` (or `Finished, unsaved`) as soon as it lands, unless the observed
turn still runs: a worker sends its report from inside its last turn and may
keep working after it (save, final test). While the observation is `working`,
or a `waiting` one older than the report, the row shows `activity: "working"`
with `reported_activity: "finished"` and the next step `Working: reported
finished` (#109). The report is **settled** only by a turn-ending Stop (one
that lists no background work) emitted after the report; a Stop emitted
before it, however late it applies, does not count. Only a settled report lets
a close terminate at once (D7, below). Harnesses without a turn-end event
never settle: a Copilot Room (no turn-end hook) reads finished once its
observation is stale, and a close asks and waits. A Copilot worker reads
finished once its run exits, and a close then finalizes at once. Structured sessions report finished at
their managed turn boundary and settle at once. Completed structured utilities
leave the current list, unless a helper they started still runs ("Helpers a
session starts"); their results remain under `show ID` and `list --all`.

A finished worker can start another turn without new work: Claude wakes for a
background Monitor or task notification, and that turn reaches the hub as
`prompt-submitted` or starts with a tool call (#114). Such a turn leaves the
report standing but unsettled (`Working: reported finished`, a close asks) and
settles again at its own clean Stop. A prompt after a finished report only
marks `prompt_since_report`, so the assignment does not change and an earlier
save still counts. If the worker reports in that turn (working, needs-input or
finished), the prompt becomes a new assignment and the report replaces the old
one. A Control assignment (`send`) or a resume clears the report.

Hook identity is inherited environment, so every Codex TUI launch that Asha
owns (Rooms, native resume, and the `bin/asha` chair, coordinator and Control
paths) passes `--no-daemon` when the installed Codex documents it (0.157 and
later). Codex's shared `app-server --managed-daemon` otherwise runs hooks with
the environment of whichever process first spawned it, and every later
session's events report under that frozen `ASHA_HUB_SESSION_ID` (#100). A
remote TUI (`--remote`) and non-interactive subcommands are left alone, and a
Codex that does not document the flag never receives it. The wrapper follows
Codex's own grammar (value-taking options, variadic `-i`, `--`, and the first
positional), so a profile, conversation name or prompt that spells a subcommand
is still a TUI launch. As defence in depth the hub binds each generation to its
first native conversation ID: an ordinary tool, Stop or permission event from a
different conversation is refused whatever its cwd, including events without a
cwd. Only a SessionStart rebinds (F6), and only from inside the project: one
whose payload source is `clear` (`/clear` on Claude, and on Codex 0.120 and
later), or any SessionStart once the bound conversation has sent SessionEnd. A
nested `claude -p` run inside the pane starts with source `startup` and is
refused, as are its other events. Resume is a new generation and binds afresh.
The bound conversation may report from anywhere, because Claude's hook cwd
follows a Bash `cd` or EnterWorktree. A missed SessionStart after `/clear`
leaves the new conversation's events, and on Claude its actor commands below,
refused for the rest of that generation, and a native subagent reporting
under its own thread ID is refused too; both are logged. Codex `/new` is not verified to report source `clear`; if it does
not, its new conversation is refused the same way. Claude Code (seen on 2.1.303
and 2.1.312) can move a conversation to a background session, which continues
it under a new ID with SessionStart source `fork`; unless the bound
conversation ended first, that is refused too, so the row keeps its last
observation while the session works on (#147). The one host seen kept the
environment of the Room that first moved a conversation to it, so a
conversation moved there later carried that Room's session. Claude Code sets
`CLAUDE_CODE_SESSION_ID` in every Bash tool and hook process to the
conversation's hook `session_id` (2.1.132 and later), so on a Claude session
an actor command (report, handoff, `handoff --read`, `messages` without an ID,
ack-message, an explicit save) whose `CLAUDE_CODE_SESSION_ID` names another
conversation than the generation's binding is refused before it writes
anything (#149): a moved conversation can neither report nor publish Memory as
the Room, not even its own continuation, until the binding rules change. A
plain shell in a Claude Room's tmux session that inherited another
conversation's value (a tmux server started from a Claude Bash tool) is
refused the same way. Without the variable, before the generation's first
binding, and on other harnesses (whose panes may inherit a Claude value), the
environment alone decides, as before. A foreign conversation that starts
inside the project before the session's own first event can still
bind. Refused hook events
are appended to `~/.asha/state/control/hub-rejected-events.jsonl` (mode 0600,
locked, trimmed in place to the newest half past 64 KiB) instead of being
discarded. A live terminal session reads `Starting` until its first native
hook event (observed `launched`). A live Claude or Codex session still without
one 90 seconds after launch reads `Hooks not reporting: attach`, with the
silent minutes in its reason; worker reports do not count as hook evidence.
A Copilot Room and an OpenCode session, whose bridges are not live-proven,
read `unknown` instead; a Copilot worker reads `working` while its pane
lives.
A terminal PermissionRequest makes the session `needs-input` (observed
`waiting`) with a one-line, 300-character summary of the request (tool and
command, path or URL) as its question, so Control shows what is being asked;
the next step is `Answer in terminal (attach)`. The next hook event clears it. Answering a terminal approval through `session permission`
is not supported: it would mean typing into the pane.
`asha doctor codex` fails when a running Codex daemon or its updater carries
`ASHA_HUB_SESSION_ID` (the executable must be Codex), or when a Codex that has
the flag would be launched without `--no-daemon`; it runs the real `bin/asha
codex` wrapper against a stub Codex in a scratch home with profile and resume
arguments, and notes recent refused events (a pane dying during
close also refuses its last hook, so the count is informational).

The dashboard derives a next step from these facts: `Finished, saved HH:MM UTC`
or `Finished, unsaved` for a finished live session (a finished report is never
gated on a save), `Done: close record` after its process exits, and `Ended
unreported: check work` for an exit without a current finished report. Idle Rooms say
`Waiting for you`; idle workers say `Stopped mid-task?`. A Room is an ongoing
conversation, so its Memory saves are checkpoints, not completion (#105): an
open Room with a save in its current assignment (an explicit save, or a
handoff that published Memory) says `Saved HH:MM UTC: waiting for you` and is
listed as idle, never as finished or under `Ready to close`. A Room that reports `finished` anyway is presented the same way while
it is open: JSON shows `activity: "idle"` with the added field
`reported_activity: "finished"`, and `saved_label` carries `saved HH:MM UTC`.
A Room that is closing or has ended keeps the close and ended hints below.
Input requests direct you to the terminal or Control, and a pending close says
`Closing: waiting for a save`, `Closing, likely unsaved: attach` or `Closing: saved`. Ended sessions occupy a separate group below current sessions until
closed. Raw activity, lifecycle, and observed process state remain in JSON.

### What a session last said

The native Stop payload's whole `last_assistant_message` travels on standard
input on the bridge's one controller call with `ASHA_HOOK_SAID_STDIN=1`, never
in argv; an older controller can ignore it without blocking the bridge.
The bridge requires one whole JSON object with nonblank string text within its
262,144-byte payload bound. Other calls explicitly empty the flag and read from
`/dev/null`; the CLI reads at most 262,144 bytes only on a flagged Stop.
The shared text rule deletes NUL and U+E000 and strips whitespace; other
controls are blanked only after redaction and shortened-run replacement. It
redacts the whole text before taking an excerpt; above 72,000 characters it
instead redacts the first 8,000 and last 64,000 characters as separate sources.
Before redaction, each maximal non-whitespace token (`\S+`) containing a
stretch of more than 128 consecutive printable, non-space ASCII characters
becomes a private marker plus the last 64 characters of the whole token; tokens
without such a stretch remain untouched. A source is dropped if shortening
discards a quote delimiter, redaction changes its marker count or leaves
`-----BEGIN`, `-----END` or `PRIVATE KEY-----` in any letter case. Surviving
shortened runs and any following `:` or `=` assignment value are omitted,
repeating until stable for at most eight passes, then shown as
`[long-token-omitted]`; a source still changing after eight passes is dropped.
Up to 407 redacted characters are kept whole; longer text keeps up to 160 head
and 240 tail characters, discards possibly cut ASCII tokens and joins with
` [...] ` (at most 407 characters). In two-source mode a side is dropped if
redaction leaves fewer than its excerpt allowance plus 256 characters.
Each accepted Stop replaces `last_said = {text, at}`, using the hub's receipt
time. A Stop without usable text, including redaction failure, clears it;
resume and a SessionStart that rebinds the conversation clear it too.
Other events retain it: this is the last reply, one turn old while a session
works. It never writes the report axis or the result.
`show` and `list` include it; the dashboard side panel shows it after the facts
as `Last said HH:MM UTC: ...`, adding `MM-DD` for an older date and clipping to
six display lines.
Claude Code 2.1.332's schema establishes `last_assistant_message` as an
optional string; Codex 0.172.0's `stop.command.input` schema requires it as a
string or null.
Repository tests exercise forwarding with a stub controller. Two live
observations exist, both on 2026-11-29: a Claude Code 2.1.332 terminal Room's
Stop and a Codex 0.172.0 terminal worker's Stop each stored the reply as
`last_said`.
Copilot has no turn-end hook; the OpenCode plugin bridge and Pi extension send
no such field. Those harnesses never carry a last reply, except a Copilot
worker, whose last assistant message is read from its own record once its run
has exited.

### Background work and reporting

A Claude turn can end while its own background work is still running: a
`run_in_background` shell, a Monitor, a background agent. Claude's Stop payload
lists that work in `background_tasks` (running or pending, backgrounded; an
empty array when nothing is in flight; verified on Claude Code 2.1.283). The
hook bridge forwards only the count, leaving out WebSocket monitors (#151):
entries labelled `monitor` without an MCP `server` or `tool`, or raw
`monitor_ws`. An Artifact live watch is one, with no timeout, so every Stop
after a publish or a resume listed it and the session never read idle
(labels, watch registration and Claude's own "not activity" rule for a
live-update watcher read from the Claude Code 2.1.319-2.1.325 binaries; the
live payload was not captured). It is a standing subscription, like a session
cron; a turn a comment wakes reports like any other. An agent's WebSocket
Monitor is left out too: the payload cannot tell it from a watch. An MCP
monitor and the Monitor tool's command form (labelled `shell`) still count.
The hub records such a Stop as
`working` with `background_tasks: N`, reason `Turn ended; waiting on N
background task(s)` and next step `Working: background tasks` (#99). It is not
an idle boundary: a close does not type its pointer there, and the five-minute
staleness rules wait instead. A pending Stop-hook close request is still
emitted at such a Stop, because a Stop block only continues the turn and never
interrupts the background job. The next hook event clears the count (a worker
report is the other axis and leaves it); the Stop that follows the wake-up
decides idle. The
wait is bounded: four hours after that Stop with no newer native event, the
usual staleness rules apply again (the row reads `unknown`).
Limits: only Claude reports this (Codex, Copilot and OpenCode Stops carry no
such field, so their turn end stays idle); a truncated or unparsed Stop payload
forwards no count and reads as the plain idle Stop; a process detached from a
foreground command (`cmd &`, `nohup`) is not Claude background work and is not
seen; if Claude exits without waking, process exit ends the session as usual.
A close still ends at its deadline. The wake-up Stop itself has not been
probed natively; the headless probe showed the field on the turn-ending Stop
only.

`Memory saved HH:MM UTC` requires a publication row (an explicit save, a
handoff or a `no-durable-update` attestation) in this generation; a later
assignment does not erase it. Worker result text does not establish a save or
code landing. Force-close keeps an existing save visible; it does not publish
another save.

Terminal messages sent with `session send ID --text TEXT --key UUID` are
retained until read (`delivery: queued-until-read`); nothing is typed into the
pane. Attach to provide interactive input, or let the worker read `session
messages` and acknowledge processed context with `session ack-message
MESSAGE_ID`. Pages expose
completeness and a continuation offset.

Worker launch, resume and send automatically supply up to three compatible active
learnings (3 KiB), ordered by project scope, harness scope, source-session evidence
count and rule ID. Repeated `--learning ID` selects explicitly; `--no-learning`
supplies none. Rooms keep their existing context behavior. Queued guidance becomes
supplied only through the existing delivery acknowledgement; supply is not use.
Candidate, retired, stale-version and incompatible selections are excluded with
their reasons. `show ID --json` lists each delivery's manifest under `guidance`
(selection, supplied rule versions, exclusions, delivery state). Terminal
`session messages` returns a `delivery_digest` for a retained emitted body;
acknowledge that exact body with `session ack-message MESSAGE_ID
--delivery-digest DIGEST`. An acknowledgement without a digest keeps ordinary
message handling and leaves guidance supply unknown; an unknown or evicted
digest is refused, so read again before retrying.

Structured utilities retain messages for eligible turn boundaries and expose
native permission/clarification requests through Control. They inherit the
harness's permission settings; Asha does not choose an automatic bypass.
Native prompts require an explicit decision as described below. There is no
advertised mid-turn steering or consumption receipt.

### Helpers a session starts

Control shows what a session starts; it never limits it (#3). A session may
start two kinds of helper:

- a **subagent**, the harness's own helper (Claude Code's Agent tool);
- a **direct run**, a non-interactive harness process: `claude -p` or
  `--print`, `codex exec` (or `codex e`), `copilot -p` or `--prompt`,
  `opencode run`, `pi -p` or `--print`. The process itself is read, so it does
  not matter what started it: a shell, a script, `env`, `nohup`, `setsid`,
  `timeout` or `npx`, in the foreground or the background.

`session list --json` and `session show --json` carry the row's `helpers`:

| Field | Meaning |
| --- | --- |
| `label` | What runs now, such as `2 helpers (1 subagent, 1 claude run)`; empty when nothing runs |
| `running` | Each running helper: a subagent's `id` and `type`, or a run's `harness` and `pid`, with `started_at` |
| `started`, `started_more`, `by_kind` | Helpers started so far, by subagent type or by run harness; `started_more` is true past the cap |
| `subagents`, `runs` | Each kind's `running` count, `null` when it cannot be known, and a `detail` naming the seam or saying why it is unknown |

The list and the dashboard add the label to a row only while something runs,
and the overview summary adds `N helpers running`; a session with none looks
as before. The session view (`show`, and the dashboard's session panel) lists
up to eight running helpers with their start times, then the starts by kind,
any kind that reads unknown, and the close note below.

A session that finished, or whose process ended, stays in the default list
and the dashboard's current group while a helper it started still runs. It
shows its helper label and counts toward `N helpers running`, then leaves by
the usual rule once the helper exits. Only a running count keeps it there. A
kind that reads unknown does not, and nor does a subagent still open in a
finished structured worker's record, since that worker's provider has exited.
A terminal session held this way carries `kept_by_helpers: true` and keeps an
ended session's keys, glyph and `session wait` states. A closed session leaves
the list as before.

**Subagents.** Claude Code's SubagentStart and SubagentStop hooks forward a
subagent's id and type, never its prompt or reply; both carry the parent
conversation's ID, so the binding above applies. Each Stop's
`background_tasks` lists the subagents still running, and that list replaces
the running set, so a missed stop corrects itself at the next turn end; a Stop
without the list changes nothing. Seen on Claude Code 2.1.334 payloads, in a
Room and from a structured worker.

Hooks can arrive late or out of order, so each one is applied as of the time
its hook fired, not the time it arrived:

- An id is counted once. Claude fires SubagentStart again when a subagent is
  resumed and each time a teammate takes a message; a start newer than the
  id's last stop makes it run again, uncounted.
- A stop is remembered (the newest 64), so a start for that id that fired
  before it but arrives after it cannot bring it back. Claude also fires
  SubagentStop for internal agents it never started; those are remembered and
  change nothing else.
- A Stop's list keeps a subagent started after the Stop fired, and does not
  bring back one stopped after it.
- A harness process starting afresh or ending clears the running set as of
  that moment: SessionStart `startup` or `resume` and SessionEnd, from a Room
  or from a structured worker (whose provider, restarted by its owner, fires
  them), and Control's own resume of the session, terminal or structured. A
  subagent started after that moment stays. The totals are kept.

**Direct runs** come from the process table (`/proc`) alone. No shell command
is forwarded or parsed, and nothing from a run's arguments is stored, logged
or shown: a run's record holds its harness, pid, process start time and when
Control first saw it.

- A run is the session's when its environment carries the session's marker
  (`ASHA_HUB_SESSION_ID` in a Room, `ASHA_MANAGED_SESSION_ID` from a
  structured worker), or, carrying no session's marker, when it runs under
  the Room's pane; another session's marker outranks the pane. Only the
  topmost run in a chain counts, and a session's own harness is never one of
  its runs, even in prompt mode: a structured worker's provider, or the
  harness in a Room's pane (under the pane with no harness between).
- A run counts as started the first time a look sees it, once, by its pid
  and start time; a pid reused by another process is another run. The table
  is sampled at most once a second, and a sampled process is checked again,
  by pid and start time, before it is attributed.
- Control looks when a row is shown: `session list`, `show`, the dashboard's
  refresh, the overview, and once at stop or close. A run that starts and
  ends between two looks is never seen and never counted, so a session no one
  is watching can show fewer starts than it made.
- Running comes from the process table, not the turn, so a run that outlives
  its turn, or its session (by its marker), stays on the row until it exits.

Running runs read unknown, never zero or a guess, when the process table
cannot be read, when a Room that may still be open has a pane that cannot be
read (its own harness cannot then be told from a run it started), or when a
process under the Room's pane has an environment that cannot be read (it may
carry another session's marker). A process outside the pane whose environment
cannot be read is left out.

Each look has one second of wall time in all, the process table and every
tmux read (at most half a second each) included; a slower look reads unknown,
and while it is still stuck, later looks answer unknown at once rather than
wait behind it.

Caps limit detail and never distort a total; seeing the same thing again
never changes one:

- 32 subagent ids and 32 run identities are counted; past either the total
  stops and reads `32 or more`, and so does each kind of that seam in the
  session view's started breakdown, such as `2 or more Explore subagents`.
- 32 running subagents are kept by id; past that the running count reads
  `32 or more`.
- The newest 64 subagent stops are remembered, and at most 64 subagents are
  read from one Stop.

A structured worker has no pane, so only runs carrying its marker count. A
run inside a container or on another host is not seen, and neither is one
that both dropped the marker (`env -i`) and left the pane's process tree.

| Harness | Subagents | Direct runs |
| --- | --- | --- |
| Claude (Room and structured) | Reported: SubagentStart, SubagentStop and the Stop list | Process table |
| Codex | Unknown: Codex 0.172 has subagent hooks, but Asha has not proven or registered them | Process table |
| Copilot CLI | Unknown: no subagent start or end reaches Asha | Process table |
| OpenCode | Unknown: no subagent start or end reaches Asha | Process table |
| Pi | None of its own (reads unknown, with that reason) | Process table |

A stop or close takes one look within that one-second budget before the
session is stopped, and never waits for a run to end. With a helper running
it records `helpers_at_close` in its result and on the row: `Closed with 2
helpers (1 subagent, 1 claude run) running`. When the look runs out of time
the close goes ahead and the line says so: `Closed; its helpers could not be
read in time`, or `Closed with 1 helper (1 subagent) running; its direct runs
could not be read in time`. When the look finishes but the direct runs cannot
be read (see above), the line ends `its direct runs could not be read`. It is
a line, never a refusal, and a resumed generation drops it.

### Native permission decisions

The owner's ruling of 2026-11-30: the chair may allow in-project work on its
own judgment. Anything that leaves the machine, installs software, touches
credentials, deletes outside the project or costs money is the owner's
decision. Every chair decision is recorded with its reason and listed.

Read `session request REQUEST_ID --json`, then use its digest:

```bash
asha control session permission REQUEST_ID --decision allow|deny --digest DIGEST [--basis own|keeper] [--reason TEXT]
```

A caller with neither `ASHA_SESSION_PROFILE` nor `ASHA_HARNESS` is the operator
and must omit `--basis`. A session caller must supply it. `own` requires the
chair profile and an explicit, nonblank reason of at most 300 characters; the
trimmed reason cannot be `Operator decision`. `keeper` relays a decision the
owner made about this request; its default reason is `Relayed owner decision`.
The existing CLI restrictions still refuse managed actors, workers and non-chair
sessions on sandboxed harnesses.

An own-basis allow passes only these request and path checks:

- Claude accepts `Write`, `Edit`, `MultiEdit`, `Read`, `NotebookEdit`, `Glob`,
  `Grep`, `LS` and `Bash`. `Write`, `Edit`, `MultiEdit` and `Read` require
  `file_path`; `NotebookEdit` requires `notebook_path`. `Glob`, `Grep` and `LS`
  check `path` when supplied and otherwise use the project directory. Every
  string `file_path`, `notebook_path` and `path` on a non-Bash request is
  checked. `Glob` also
  requires a string pattern that starts with neither `/` nor `~` and has no
  `..` path segment. `Bash` refuses `dangerouslyDisableSandbox` unless absent,
  null or false.
- A checked path must be an absolute string of at most 4096 characters in NFC
  form, equal to both its `normpath` and `realpath`, and equal to or below the
  project root. The recorded project directory must still equal its real path.
  No prefix rewrite is performed. Repeated slashes, `/./`, trailing slashes,
  `..` segments, trailing spaces, Unicode category C characters, line/paragraph
  separators and spaces other than ordinary ASCII space are refused. Each
  component below the root is examined with `lstat`: a missing component ends
  the walk, allowing new files and directories; any other error or symlink
  refuses the request. Real-path equality is checked as well.
- Checked paths refuse any component below the root named `.git`, `.claude`,
  `.codex` or `.asha`, or a final component named `.mcp.json`, `.env`, `.netrc`
  or starting with `.env.`. This includes `Read`. Names such as `git` and
  `environment.txt` are allowed. `Read` also refuses a final filename matching
  `^.+[ \u202f](AM|PM)\.png$`, case-sensitive: the space before AM/PM may be
  ASCII space or a narrow no-break space. The ASCII-space name remains allowed
  for `Write`; the general unusual-space rule still refuses U+202F paths.
- A Claude frame's top-level `blocked_path`, when a string, passes the same
  path check. A non-string value other than null refuses the request.
- Codex command approvals (`item/commandExecution/requestApproval`) need a
  `command` key, `kind` absent or equal to `command`, and a `cwd` passing the
  path check. Non-null parameters are limited to `threadId`, `turnId`,
  `itemId`, `approvalId`, `startedAtMs`, `command`, `commandActions`, `cwd`,
  `reason`, `kind` and the five fields Codex 0.172.0 adds (#12), each with its
  own rule: `environmentId` absent or `local`; `availableDecisions` absent or a
  list that offers a plain `accept`; `proposedExecpolicyAmendment` absent or a
  list of strings; `networkApprovalContext` absent; and
  `proposedNetworkPolicyAmendments` absent or empty. Control replies with one
  plain accept, never the offered amendment, so the proposed exec policy is
  shown, not granted. Input to a running terminal (`kind: writeStdin`) is the
  owner's.
- Codex file changes (`item/fileChange/requestApproval`) require a retained full
  file item for any approval. The chair may allow them when every
  change is an `add`, `delete` or `update` whose `path`, and any update's
  `move_path`, passes the path check. Non-null parameters are limited to
  `threadId`, `turnId`, `itemId`, `startedAtMs` and `reason`; a `grantRoot`
  is refused. The 0.172.0 schema leaves patch-update completeness unspecified.
  A changed update before review invalidates the cached scope until a new full
  item arrives.
  A full item notification or patch update that differs from the open review
  withdraws the pending approval and fails the turn ("Codex changed file
  changes under review").
- Permission-profile grants and other methods are refused on own basis.
  Native clarification uses `session answer-native`.

A refusal names the rule that matched, for example `This kind of request is
the owner's decision (--basis keeper): network access to example.invalid`.
A Codex request's question opens with the same verdict, before any decision:
`Own basis: the owner's decision (RULE); relay it with --basis keeper`, or
`Own basis: the chair may decide ...; read the command first`. The verdict is
informative; the decision reruns every check. Malformed frames and path
inspection errors produce the plain refusal with no rule.
A refused own-basis allow leaves the request pending. These path checks do not
apply to keeper decisions, operator decisions or own-basis denials. On Claude,
a denied request does not stop the job: it carries on without that call, and
the denial is noted on the row ("Denied calls" under "Status and input"). Leave
a request pending while asking the owner. This check is not a security boundary against the local user: caller
labels come from the environment. It cannot judge a shell command's effects;
for Bash and Codex command requests the chair must read the command and apply
the in-project limit. A Codex command approval may run outside its sandbox.

The record's `decided_by` is `operator:uid:UID` for the operator, or
`session:PROFILE:HARNESS:SESSION_ID:own|keeper` for a session. Session labels
accept ASCII letters, digits, `.`, `_` and `-`, truncated to 64 characters;
invalid labels become `invalid`, missing profile/harness become `unknown`,
and a missing session ID becomes `unbound`.

`session current --kind decisions --json` lists session-made native permission
decisions, newest first, with `session_id`, `request_id`, `decision`, `basis`,
`decided_by`, `reason`, `at` and a clipped `question`. It includes own decisions
and relayed owner decisions, and excludes operator decisions. Page with
`--limit` and `--after` until `complete` is true.

Optional terminal reporting:

```bash
asha control session report --state needs-input --text 'Which chapter?'
asha control session report --state finished --text 'Updated the scanner; checks passed.'
```

Reports, handoffs and message reads take their session from the environment
only (`ASHA_HUB_SESSION_ID` and `ASHA_HUB_GENERATION`): no session argument
selects it, and no Room marker or process-ancestry check proves it. The
generation and lifecycle fences stop a stale actor: a reporter from an earlier
generation, or of a closed or stopped session, is refused. On a Claude session
a caller whose `CLAUDE_CODE_SESSION_ID` names another conversation than the
generation's binding is refused too (#149, above). Inside the Codex
sandbox Control state is read-only, so a report still succeeds only as the one
plain command its rules run outside the sandbox. Native hooks bound reporting
time and fail open when the hub is unavailable. A report is the report axis
alone, so the report command's own hooks never change it.

## Reading and waiting

### session read

`asha control session read SESSION_ID --turns 3 --json` reads the main native
records without writing anything. `--turns` defaults to 3 and accepts 1 through
20.
An exchange is one user prompt and the assistant replies and tool names after
it, up to the next user prompt in that record; returned exchanges and replies
are chronological.
The response fields are `contract` (`asha.session-read.v1`), `status`,
`reason`, `harness`, `native_ids`, `exchanges`, `truncated`, `complete` and
`skipped_lines`.
The CLI adds `session_id`, `project_name`, `name`, `profile` and `last_said`
when present on the row; [last_said](#what-a-session-last-said) has its own
bounds.
Each exchange has `prompt`, `prompt_at`, `prompt_truncated`, `replies`,
`replies_omitted`, `tools` and `system_inputs`; each reply has `text`, `at` and
`truncated`.
It keeps at most 8 latest replies and 32 distinct tool names per exchange. Tool
inputs, commands, results and file contents from tool payloads are never
returned; conversation text can itself quote them.
Redacted text over 4,007 characters keeps up to 1,600 head and 2,400 tail
characters, discarding boundary tokens and joining with ` [...] ` (up to 4,007
characters). Oldest exchanges are dropped above 200,000 total prompt/reply
characters.
The reader scans backwards in 1 MiB blocks with a 64 MiB scan budget and a
2-second deadline; hitting either leaves `complete: false`. Lines over 2 MiB
and malformed JSON lines are skipped and counted in `skipped_lines`.
The reader uses the same whole-text redaction rule as `last_said`, including
the 128-character long-run limit, the 72,000-character two-source threshold and
the PEM poison rule, while preserving newlines and tabs. A poisoned text
becomes `[omitted]` with `truncated: true`; an expired deadline stops assembly
with `complete: false`. Tool names that need redaction are omitted.
Empty or whitespace-only prompts and Claude user records with `promptSource:
system` count as `system_inputs`, with no returned text. Individual blocks
beginning with `[Request interrupted by user` or these harness tags are
filtered:
`task-notification`, `local-command-stdout`, `local-command-stderr`,
`system-reminder`, `bash-input`, `bash-stdout`, `bash-stderr`,
`user-prompt-submit-hook`, `new-diagnostics` and `ide_*`.
A record left with no text after that filtering counts as one `system_inputs`;
mixed records retain only their other text. Claude sidechains and user
metadata, compact-summary or tool-result records are skipped, not counted.
Supported records are Claude Code conversations and Codex `event_msg` /
`item_completed` conversations (`UserMessage`, `AgentMessage`), seen on Codex
0.171.0 and 0.172.0 records.
Other harnesses, absent native IDs or no recovered exchanges return `status:
unknown` with a reason, including missing/unreadable records or an unrecognised
conversation shape. Partial reads can still return known exchanges with
`complete: false`.
With an ID, `read` is an operator verb for hub-owned sessions and applies the
[operator refusal](#project-sessions), including managed actors and
coordinators.
Without an ID, a Control session reads its own record through its bound actor
identity, subject to the generation, lifecycle and native-conversation checks
described under [Status and input](#status-and-input).
Any operator caller may read any hub session's record, on any harness, and
reading a Room on another harness sends its conversation to the reader's model
provider (ruled acceptable by the owner on 2026-11-29).
The operator refusal reads environment labels and is not a security boundary
(native records are readable by any local process); it only keeps Asha from
carrying one session's conversation into another's by default.

### session wait

`asha control session wait SESSION_ID --until needs-input,finished --timeout
600 --json` watches one or more hub-owned sessions; IDs and prefixes follow the
[command rules](#project-sessions).
It accepts 1 through 32 selectors. `--timeout` defaults to 600 seconds and
accepts 1 through 43,200; `--until` defaults to
`needs-input,finished,failed,ended`. States come from the presented row:

- `needs-input`: `activity` is `needs-input` or `waiting-input`.
- `finished`: `activity` is `finished`; or `activity` is `idle` with
  `reported_activity` `finished` (an open Room that
  reported finished); or the session is in group `ended` or `history` and its
  last report was finished. A standing
  finished report on a session that is still working does not match.
- `failed`: `activity` is `failed`, `uncertain` or `budget-exhausted`, or
  `lifecycle` is `interrupted`. A terminal Claude row whose turn ended in
  `StopFailure` reads `failed`.
- `ended`: `group` is `ended` or `history`; a record pruned during the wait is
  presented as ended.
- `idle`: `activity` is `idle`.

States can overlap; each matching row names the first requested state in the
order above. The wait evaluates once before sleeping, so an earlier transition
still holding is not missed: it is level-triggered and can match the state from
before a send.
The fast tick polls changes every 250 ms; the slow tick refreshes all watched
rows and terminal facts every 5 seconds, using the [dashboard change
feed](#dashboard-refresh). The deadline gets a final fresh evaluation.
Exit 0 means `matched` and names matching sessions and states; 3 means
`timeout`; 4 means `unreachable`, all watched sessions ended without a
requested state holding; 2 means an error.
The wait is read-only: it never restarts an owner, refreshes usage or finalizes
a close. It holds no durable waiter state and leaves nothing behind when
killed.
After launching work, a Claude chair runs the wait as a background command
(`run_in_background: true`); its exit wakes the chair through Claude's
[task-notification behavior](#status-and-input) (#114).
A Codex chair has no background-command wake and must run the wait in the
foreground with a short timeout.
A Pi chair is not woken by a finished shell command either, but the installed
subagent package starts a new turn when a background subagent finishes. The
chair runs the wait inside one. The wake-up is lost if the chair closes; the
job is not.

### session availability

`asha control session availability --json` is read-only. For Claude and Codex
it reports, each with its age and provenance:

- `quota_failure`: the newest recorded usage-limit failure, from a structured
  recovery (`provenance: "structured turn recovery"`) or a terminal Claude
  `StopFailure` with error `rate_limit` (`"terminal StopFailure hook"`),
  whichever is newer. It carries `session_id`, `turn_id`, `recorded_at`,
  `age_seconds`, `reason`, `retry_not_before`, `reset_ahead` (`null` when no
  reset was stated), `reset_source` (`rate_limit_event` or
  `rate_limits_updated`) and `recovery_state`; a terminal fact adds `current`,
  false once any later hook event has applied in that pane.
- `stated_reset_ahead`: apart from that, the latest reset a provider stated
  that is still ahead (`retry_not_before`, `session_id`, `reset_source`,
  age), from any structured recovery, so a newer failure that stated no reset
  does not hide it. A recovery the Keeper resumed with
  `--quota-reset-override` no longer counts.
- `warning`: per limit window, the newest status across the 50 most recently
  updated structured sessions (limits are account-wide); of the windows still
  at `allowed_warning`, the one with the latest reset, with `session_id`,
  `age_seconds` and `reset_ahead`.

`--live` adds `codex.live`: one Codex app-server start that sends
`initialize` and `account/rateLimits/read`, then exits, with no thread and no
model call (about one second on Codex 0.172.0). It reports
`ordinary_usage_allowed` (the schema's own words: null means unavailable, and
recovery is never inferred from percentages or reset times) and each limit
bucket's windows (`used_percent`, `window_minutes`, `resets_at`) and
`limit_reached`. The account ID, plan, credits and banners are left out. The
child gets the structured owner's environment scrub. Any failure reads
`status: "unavailable"` with a reason; it never raises.

No field says which harness to use: Control reports and the chair decides
([fallback rule](#usage-limit-fallback-chair-rule)).

## Recovery and operation

`session stop ID` ends the owned execution now and retains history for
resume. `session close ID` is the best-effort close below. `session close ID
--force` is the same close with a zero wait: it terminates now without asking
for a save. Native harness exit is observed as exit, without guessing that the
assignment succeeded.

After a host reboot the tmux server is gone, and a new server numbers panes
and sessions from zero again, so a Room's recorded IDs can name someone else's
pane (#140). A tmux server never reuses a pane ID and none survives a reboot,
so for a Room created before the host's current boot (`/proc/stat` `btime`
against the Room's `created_at`) a pane at the recorded ID without the Room's
pane marker, or an absent socket file (`error connecting to PATH (No such file
or directory)`), reads as an absent pane: `session stop ID` records the row
stopped with `nothing was killed` and the observed reason, and `session resume
ID` continues the captured native conversation. A Room created in the current
boot keeps the old refusals (`mismatch`, `unavailable`), because a deleted
socket or another `TMUX_TMPDIR` can hide a live server while a newer one reuses
its IDs; a same-boot tmux server restart therefore still needs a manual check.
A pane that carries the Room's marker in another session is the Room's own pane
and stays a refused mismatch.

## Best-effort close

Control observes native sessions from outside (tmux panes plus hook reports),
so close does not try to prove that a session is quiet. It asks the session to
save project Memory, waits a bounded time, then terminates:

1. `close ID` records `closure = {request_id, generation, requested_at,
   deadline}` and moves the session to lifecycle `closing`. The wait is
   `--wait SECONDS`, defaulting to `control.close_wait_seconds` (180, at most
   600); `--force` is a zero wait and cannot be combined with `--wait`. Of 21
   Claude closes since 2026-10-01 that got their request and still closed
   unsaved, 16 were still saving when the earlier 60 s default ran out (#148).
2. The request goes out through the seams that exist. A terminal session gets
   a queued hub message (read with `session messages`). A working Claude
   session also gets it as the harness's own Stop-hook block decision when its
   turn ends. An idle session, or one never observed (no hook report yet, or a
   harness without hooks), gets one bounded pointer line typed into its pane
   naming `session messages`; the line holds no digit, `j` or `k`, which act on
   a Claude Code dialog (#146), and the queued message names the request. Any
   other working session (Codex) gets that pointer once it is observed idle
   within the wait. In a Codex pane the Enter follows the text after 0.25 s:
   Codex 0.162.1 reads fast typed text as a paste and takes an Enter within
   8 ms of it as a newline in that paste (it keeps a 120 ms Enter window on
   other paths), so the line sat unsubmitted (#150). At most one pointer is
   typed per request, and only by the close's own waiter after it verified
   Room ownership; a refresh never types. An unattended Copilot worker gets
   no pointer: its prompt-mode run reads no typed input.
   Before it checks Room ownership and types, the waiter re-reads the row under
   the session's lock: a request whose Stop decision delivery is already
   recorded, or a question reported by then, gets no pointer (#148). A Stop
   hook observes idle, decides and records delivery within tens of
   milliseconds; a waiter reading inside that span can still type, so the
   pointer and the Stop decision both arrive at the turn boundary. A session
   waiting at a native question or permission prompt is not typed into, nor is
   a working row that has gone stale: it shows `unknown` but keeps its last
   observation, so its pane may be mid-turn or at a dialog (#147). A structured
   session gets the request as its next structured turn. The reason the pointer
   is withheld is also what the close
   reports (#141): `idle with N background tasks since HH:MM UTC` (a Claude
   turn ended with its own background work still running, however long ago),
   `working, last event HH:MM UTC`, or `needs input`. When nothing is on its
   way to the session (nothing delivered or typed, no save since the request,
   and no turn seen running in the last five minutes, whose end would carry
   it), dashboard `x` and `closure.guidance` say `Closing, likely unsaved:
   REASON; attach before HH:MM UTC`, the row reads `Closing, likely unsaved:
   attach` (a row with an open question keeps `Answer in terminal (attach)`),
   presented closures carry `likely_unsaved: REASON`, and a foreground `close`
   prints the line to stderr before it waits. It is only likely: the
   background work can still wake the session, and that turn's Stop delivers
   the request. Nothing more is typed, and resume is refused while the close is
   pending.
3. The close ends at the first publication or attestation recorded after the
   request (a handoff that names the request or not, or an explicit save), when
   the process ends, or at the deadline. A publication still in flight at the
   deadline gets 10 more seconds, then the session is terminated anyway.
4. Termination kills the Room even when a terminal is attached (the operator's
   close authorizes it; `--wait` extends it). A structured session is asked to
   stop; its store's own cleanup reconciles the provider, and the closed record
   does not claim a confirmed process exit. A helper still running is named
   in the result, never a reason to refuse (see
   [Helpers a session starts](#helpers-a-session-starts)).
5. The row reads `Closed, saved HH:MM UTC` or `Closed, unsaved`. Once the
   request went out (`closure.delivery.channel` is set), only a publication at
   or after the request is this close's save, and `closure.saved_at` reports
   only that one; an earlier save is named instead, dated `MM-DD` unless it is
   from today: `Closed, unsaved (last save 11-04 19:27 UTC)`. A terminal close
   that nothing delivered or typed reads `Closed, unsaved: the request never
   reached it (REASON; last save ...); resume to save` (#141). `--force` on a
   pending request follows the same rule, because its request went out. A
   plain force close, a close at once (D7) and a stop keep the generation's
   newest save as `HH:MM UTC`; `unsaved` there means the generation has none.
   The detail line's `Memory saved` time is dated unless from today too.

After an unsaved close, `session resume ID --text "save project Memory"`
continues the session with that prompt (the captured native conversation for
Claude and Codex); close it again once its row reads saved. If the background
job is still wanted, attach before the deadline instead: the deadline kill
ends it, and the kill is not held back.

A session whose finished report is settled (a turn-ending Stop emitted after
the report, above; #109, #114) and whose current assignment already has a
publication, in either order, closes at once without a request (D7). Any other
finished report gets an ordinary close request, so a close never kills the
turn that is finishing. The documented worker
sequence is save, then `report --state finished`.

The request text asks the agent to save and end its turn:

```bash
asha control session handoff --read --json                       # live destination facts
asha control session handoff --request ID --active-file A --decisions-file D \
    --expected-active DIGEST --expected-decisions DIGEST --json   # publish
asha control session handoff --request ID --outcome no-durable-update --detail WHY --json
asha control session handoff --request ID --outcome blocked --detail REASON --json
```

Publication runs through the shared Memory v2 validator with a compare-and-swap
on both files: a digest that changed since the agent took it refuses the write,
and the agent takes the digests again, rereads, merges and retries.

The compare-and-swap protects a draft only when its writer takes the digests
first and then rereads the pair it drafts from; a draft built from an earlier
read would replace the other writer's save, and both would report published.
The close request, the Room contract, the project-memory skill (own and nested
steps) and both stale-save refusals say so: digests first, then reread, and on
a refusal digests again, reread and merge, never only refresh the digests. The
worker contract's fallback names the same order (Keeper, 2026-11-09, #136:
text only, no code).
Scope, identity and silence are checked before any write. A `no-durable-update`
attestation passes the same checks and counts as saved; `failed` or `blocked`
save nothing. Nothing on this path commits, pushes or integrates code; Git
publication remains the chair's separate, explicit decision. The handoff need
not be a standalone tool call, and `--attempt` is accepted and ignored for one
release.

A kill during a publication is recoverable, not pair-atomic: publication is two
file replacements under a recovery journal, and readers refuse with a recovery
command until `memory_v2.py recover` (or the next publication) restores the
pair.

The wait never blocks the dashboard: `x` records the request and starts a
detached `asha control session close ID --await-request REQUEST_ID` waiter,
then returns; `X` is `close --force`. The CLI waits in the foreground and also
starts that detached waiter for a new request first, so a foreground close
killed mid-wait (by `timeout`, Ctrl-C or a closed terminal) still ends by its
deadline (#128). A waiter only waits out its own request: it never opens a
request, and a stop, resume or newer request leaves it nothing to do. Starting
one appends a stamped line naming the session and request to
`close-waiters.log` in the Control state directory (emptied once past 64 KiB),
and the waiter's stderr goes to the same file, so a waiter that fails says why;
a log that cannot be written never stops the waiter. Re-running `close` joins
the pending request (no second request, pointer or waiter) and finalizes it
once it has expired. If no waiter is left, any later `close` or `stop`, and
every launch, send or resume, finalizes expired closes; the cached dashboard
refresh never does, so a close is recovered when a command runs again, not
terminated while nothing runs. Finalization names its request and generation,
so a stale waiter cannot end a newer request. `stop ID` on a pending close ends
it as stopped.

Every successful publication path records one `hub_memory_publications` row
naming its source: `explicit-save`, `close` (a handoff naming the request),
`handoff` (an ordinary handoff) or `attestation` (`no-durable-update`, with its
detail). "Saved" is read from these rows only. A nested project's handoff
row carries that project's `project_id`, so it never counts (below).

### Nested project Memory (#130)

A session can publish the Memory of a Memory v2 project nested inside its own
project, without a session per project. The folder structure decides; no
`.asha/workspace.json` is read, and the acting project need not be a workspace:

```bash
asha control session handoff --read --component PATH --json      # the nested project's live digests
asha control session handoff --component PATH --active-file A --decisions-file D \
    --expected-active DIGEST --expected-decisions DIGEST --json   # publish it
```

A nested project often keeps its `Memory/` gitignored by design, and a handoff
never commits, so nothing else keeps the pair a publication replaces. The writer
therefore takes the digests, rereads the pair, and before publishing copies both
files byte for byte to a new directory
`Work/component-preimage-YYYYMMDD-HHMMSS/<component.path>/` under the read's
`component.acting_root`, then names that directory in its report. A retry after
a refusal copies the pair it rereads to a new directory too, and no copy
overwrites an earlier one. The writer never commits a copy, though a parent's
`Work/` may be tracked. Control neither makes nor checks the copy (#136's
observed trial, 2026-11-09: the four Foundry children's earlier pairs survived
only in a session transcript; text only, per the Keeper's #136 ruling).

PATH is relative to the session's own project root, or absolute. Control
resolves it as the OS does, following links and `..`, and judges only the
resulting real path, never the spelling. It refuses unless all of these hold:

- The real path lies strictly inside the session's own project root (itself
  a real path), at any depth. The root itself, an ancestor, a sibling and
  anything a link carries out of the root are refused, so a session started in
  a child project can write to projects beneath it but never up or across.
- No folder of the real path below the root, the project's own folder
  included, is hidden (its name starts with `.`). Copies under `.trash/`,
  `.git/`, `.claude/` and similar never qualify, and neither does a plain-named
  link to one. A hidden name that only appears in the spelling does not
  refuse: `.hidden/../egregore`, `.alias/../egregore`, a hidden link `.alias`
  to `egregore`, and a visible link to `.alias` all resolve to `egregore` and
  publish there.
- It is its own Memory v2 project (`memory_version` 2 and a `project_id`, the
  same test every handoff applies) and its own plane, with a `project_id`
  different from the session's, ignoring surrounding spaces.
- Neither plane is silenced. `--read` reports a silenced plane as unavailable
  instead of refusing.

Control checks these at `--read` and at publication. Publication then opens
the project's directory once, walking down from the session's root without
following a link, and does everything else through that open directory: the
lock, the recovery of a journal left by a crashed save, the journal and both
Memory writes. The same checks, plus the project keeping the `project_id` first
authorized and its name still leading to the open directory, run before
anything is created, under the lock, and once both files are written. A
refusal at that last check (the commit check) restores the directory from its
journal: nothing is published and no row is recorded. So if the project's
directory is renamed, moved under a hidden folder, replaced by a link or by
another directory, or re-initialized with another `project_id` while it is
being published, no write lands anywhere but that directory. `asha control
session` runs outside a Codex sandbox, so a sandboxed agent cannot use such a
swap to write into a project, or the session's own root, that the save did not
authorize. A rename after the commit check is a rename after the save: the
receipt names where the project was when the publication committed.

The publication uses the nested project's own lock file, recovery journal and
compare-and-swap digests, the same ones that project's own saves use, so a
stale draft never overwrites a newer save, given the read order above (digests
first, then reread). Four limits qualify this and the
restore above:

- The restore is complete only while the project's `Memory/` folder is not
  replaced. If it is replaced and the process dies during the restore, the
  project's next ordinary save or recovery can restore the old pair into the
  replacement and remove the journal, leaving the held folder a mixed pair.
- The two publishers serialize only while `Work/session-state/` and its lock
  file keep their identity. If either is replaced during a publication, an
  ordinary save can be undone by the component's rollback, or both can report
  success for a mixed pair.
- The receipt records the hashes of the drafted bytes. If a temporary file is
  replaced before its final rename, the installed file can differ from the
  receipt.
- The commit check is several reads, not one snapshot. Its last read of the
  `project_id` and of both planes' silence is Control's `component_scope`
  call; the directory re-walk follows it. A `project_id` change or silence set
  after that read is not detected.

Each limit needs a process running as the user that changes the project's
own files during a publication: its `Memory/`, `Work/session-state/`, lock or
temporary files, its config, or a silence marker. Nothing is written outside
the authorized directory, and such a process could already overwrite that
project's Memory directly, so the Keeper accepted these limits (2026-11-04)
rather than defending them.

A session's save of its own project has one more accepted limit (Keeper,
2026-11-08, #136): a Codex Room can run `handoff` unprompted, since
`asha.rules` allows it outside the sandbox, and that save follows a `Memory/`
swapped for a link mid-save. A Codex Room's own-plane save therefore trusts
the Room's own agent; this is a known limit, and no code defends it.

A nested project's row is recorded under that project's `project_id`, the receipt
adds `acting_project_id`, `destination_project_id` and `component` (its real
path relative to the session's root), and the response says
`counts_as_session_save: false`: it never makes the session read as saved and
never answers a close.
`--component` refuses `--request`, `--outcome` and a missing draft file, and
`--read --component` also refuses `--detail`, the draft files and the expected
digests; each is checked before anything is read or written. Nothing on this
path invokes Git, and the session stays open. The single-plane handoff and
explicit save still write by path, unchanged.

Compatibility for one release: the retired `control.idle_delivery`,
`control.no_handoff_close` and `control.session_preview` settings are accepted
and ignored; hooks in live
Rooms that still pass `--order`, `--attempts`, `--tool-kind`, `--tool-token`,
`--sequence` or `--sequence-pane` are accepted and ignored; `report` and
`handoff` from workers briefed before session experience was retired accept and
ignore `--experience-file`, `--experience-ref`, `--supersedes` and `--key`; stale
`hub-event-order/` directories and `ASHA_HUB_EVENT_ORDER` in a Room's
environment are ignored. Close records from earlier versions (states such as
`acknowledged` or `closed-no-save-claimed`, attempts, `attention`) are read
only: they present through the same saved/unsaved label, a verified save they
recorded still counts, and `attention` no longer keeps a closed row on the
default page. A `closing` row from an earlier version has no deadline; run
`close` again to give it a request.

### Late hook reports

Hooks run as separate processes, so their reports can arrive out of order.
Each hook stamps when it fired (`--emitted-at`, from `date +%s.%N` on its
first line). The hub stores the newest applied stamp and skips a report whose
stamp is older by at most 30 seconds: none of its effects apply (activity,
background tasks, question, lifecycle), and a skipped Stop returns no close
decision. An equal stamp applies. A report more than 30 seconds older applies,
so a backward clock step cannot reject every event until time catches up. An
unstamped report (an older hook) applies. A new generation starts without a
stamp. Explicit `session report` calls are authoritative and bypass the check.

Reports that change nothing without being refused are counted, not discarded.
A skipped late report, and a bridge call that ran out of its budget (0.6 s on
tool, prompt and permission events; 3 s at the session-start, Stop and
session-end lifecycle boundaries), each append one line to
`~/.asha/state/control/hub-lost-events.jsonl` (reason `stale-skip` or
`bridge-timeout`, with event, session, generation, native ID and stamps; same
bound, mode and trimming as the rejection log). The bridge records a timeout
through a detached `session event-lost` call bounded at 20 s, so the hook
itself still returns within its budget; a timeout whose record also fails is
not counted. It is a loss metric only: nothing reorders, retries, waits on or
late-delivers a lost report. A lost Stop leaves a finished report unsettled:
the row reads `Working: reported finished`, then `Finished` once the
observation is stale, and a close asks and waits its bound instead of closing
at once. A pending close request is re-emitted at the next Stop.

## Retired: session experience capture

Session experience capture, review, adoption, dispositions, statistics, the
`session experience` command, the structured `--result-contract` envelope and
the native review gate were retired on 2026-10-07 (subtraction N2). Briefs and
close requests no longer ask for an assessment, and a `session_experience`
default in the user config is ignored. Records captured before then stay in
the Control database (`hub_experience*` tables); nothing reads or writes them.
Selected guidance (above) and the learnings it draws on are unchanged.
