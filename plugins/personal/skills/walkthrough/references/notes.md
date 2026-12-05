# Walkthrough notes

Walkthrough notes live in `personal-chat`'s private OKF bundle, as their own
area and record type: `${ASHA_HOME:-$HOME/.asha}/chat/walkthroughs/<topic>.md`.
There is one record per topic, updated in place. `<topic>` is a short
lowercase, hyphenated name for the system or question.

## Read

Follow the bundle's root `index.md` to `walkthroughs/index.md`, then open only
the record for this topic. Check the descriptions for the same topic under
another name before starting a new record. No directory means no notes yet.

A record says what held on its dates. Read the live system again regardless. A
point marked solid about something that has since changed is shaky again.

## Write

Load `personal-chat` and follow its Notes section for storage: the check that
the destination is not inside a git work tree before every write, private
permissions, first-write setup of the bundle (including any legacy flat notes),
and the writer and gates. Take only those storage rules from it, not its
conversation stance. Run its writer and index check on the changed record, and
fix a failed gate before saying the notes are saved.

## Record

Resolve `by` with `okf_update.py --plugin personal --print-actor` and `at` from
the system clock. The `description` is what a later walkthrough sees in the
index: name the system and what is still shaky.

```markdown
---
type: walkthrough-topic
title: Overdue notice job
description: "Walkthrough notes on the overdue notice job; handling of a refused message is shaky as of 2027-03-04."
status: stable
generated:
  by: "asha/0.0.0"
  at: "2027-03-04T18:20:00Z"
---

# Overdue notice job

## Picture

2027-03-04, in the Keeper's words, checked against the live source: "It runs
nightly and mails whoever is overdue, not again within seven days."

## Solid

- 2027-03-04: runs nightly, so a first notice goes the day after the due date.
- 2027-03-04: no second notice within seven days, also if the job runs twice.

## Shaky

- 2027-03-04: a refused message. Answered "I don't know", accepted "next run
  retries" as the rule. The script does not do that yet.

## Sources read

- 2027-03-04: `notices.conf`, `send_notices.py`, the runbook; the live timer
  list.

## History

- 2027-03-04: first walkthrough. Mixed up the grace period with the repeat gap,
  checked and separated. Rule written into the runbook on request.
```

- **Solid:** they said it in their own words and it matched the source, or
  their "what would break" answer held. Hearing a piece and agreeing is not
  enough.
- **Shaky:** mistaken, unknown (including an accepted default), told but not
  yet said back, not reached, or a check answer that did not hold. Say which.
- Date every line. When a point changes sides, move it, date it and add a
  history line; do not erase what was recorded before.
- **Picture** holds only wording they used or accepted. Label it unchecked if
  the source could not be read.
- **Sources read** names what was actually read, and what could not be.

## Never stored

Credentials, tokens, keys, or command output that carries them; copies of
configuration or records beyond a short quoted line; a transcript of the
exchange; names of other people (use their role). Nothing here is copied into a
project repository, project Memory or a published surface.
