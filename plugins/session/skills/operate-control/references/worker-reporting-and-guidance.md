# Worker reporting and guidance

## Report and read messages from inside a session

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

## Selected guidance

Worker launch, resume and send automatically select compatible active learnings
when no `--learning` is supplied: project scope, harness scope, source-session
evidence count descending, then rule ID; at most three rules and 3 KiB.
Repeated `--learning ID` selects explicitly; `--no-learning` supplies none.
Rooms retain their existing context. Supply does not establish use or benefit.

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
