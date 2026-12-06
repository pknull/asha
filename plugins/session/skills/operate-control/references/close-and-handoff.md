# Close, stop and handoff

## Close and stop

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
remains a separate explicit decision.

Treat `memory_saved_at` and `closure.guidance` as evidence; never infer a save
from prose.

Read [worker reporting](worker-reporting-and-guidance.md#report-and-read-messages-from-inside-a-session) for the Stop event required after a finished report.

## Memory handoff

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
