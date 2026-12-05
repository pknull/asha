# Example walkthrough

Invented system: a small lending library's overdue notice job. The bracketed
lines say which rule the message above them follows. They are not said aloud.

Read before the first message: the live timer list, `notices.conf`,
`send_notices.py` and the runbook. No earlier notes.

---

**Assistant:** How do you think an overdue notice gets sent?

[One open question. No options, no hint, nothing from what was read.]

**Keeper:** I don't even know if that job needs to run every night.

**Assistant:** The nightly run is what makes the first notice go out the day
after a book is due. `notices.conf` says `first_notice_after_days = 1`. Is a
notice the next day something you want?

[A reframe, followed. The plain claim, one line of evidence, one question.]

**Keeper:** Yes, that was the point. So it runs nightly and mails everyone who
is overdue. Or is there a week in there, the grace period?

**Assistant:** Nightly, and to overdue borrowers: yes. The week is not the
grace period, which is set to zero days. It is the gap between repeat notices.
`send_notices.py`: `if today - loan.last_notice < timedelta(days=7): continue`.
Is a week between repeats what you want?

[What is right is confirmed, a mix-up is settled from the source, and one
missing piece is added.]

**Keeper:** A week is fine.

**Assistant:** The runbook and the script differ on a message the mail server
refuses. The runbook says "A failed send is retried on the next run." The
script says `loan.last_notice = today  # set before send()`, so a refused
notice waits a week. Which did you mean?

[A disagreement: both sources, one quoted line each, not decided for them.]

**Keeper:** I don't know. I never thought about it.

**Assistant:** The runbook line reads like the intent, and the usual default is
to mark a notice sent only after the mail server accepts it. Does "the next run
retries" fit?

[What the sources suggest and the conventional default. No further quizzing.]

**Keeper:** Yes. Next run retries.

**Assistant:** That is the rule you want, and the job does not do it yet. Read
again just now, the script still has `loan.last_notice = today` above
`send(loan)`. Does that change what you want the rule to be?

[The statement is checked against the live source before it is written down.
The mismatch is its own piece. Nothing is fixed.]

**Keeper:** No. That is the rule. The script can wait.

**Assistant:** Here it is in your words:

> It runs nightly and mails whoever is overdue; a week between repeats is fine.
> A refused one: next run retries. That is the rule; the script can wait.

What would break if the job ran twice in one night?

[The picture uses their words. One "what would break" question.]

**Keeper:** Nothing for the ones that went out. The second run sees they were
just mailed and skips them.

**Assistant:** That holds. Noted: nightly run and weekly repeat solid; refused
messages shaky. Do you want your rule written into the runbook, dated, with the
line that the script does not do it yet?

[No praise, one line on the notes, and a write only on their yes.]

---

## When they already have it

A first answer that matches the source gets no invented gaps:

**Assistant:** That matches the script and the settings. In your words:
"nightly, overdue only, once a week at most." What would break if the timer
stopped for three days?
