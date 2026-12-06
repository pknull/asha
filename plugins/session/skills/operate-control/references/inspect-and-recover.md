# Inspect and recover sessions

## Structured outcomes and helpers

The backend owner exits between turns.

A denied call alone does not fail a structured Claude job, and Control does not
judge whether a worker's report is correct: when a row notes `N calls denied` (`denied` in
`show --json`, latest turn), read the result for what was left undone. A
structured Pi turn in which Asha's guard denied a tool call ends failed:
`recovery.category` is `provider`, not a usage limit, and the reason names the
rule (`BLOCKED by Asha policy [RULE]`).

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

## Resume and recover

For a lost-response launch retry, reuse `--session-id UUID` and the original
arguments. An interrupted launch is retained for inspection; an error does not
prove that no process ran.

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

## Troubleshoot launches and observations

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
- A worker running one long command (a full test suite) emits no events, so the
  row drifts to `unknown`/"Inspect session". Check the process before treating
  it as stuck.
