---
name: personal-errand
description: "Send a worker to do one thing now or at a set time and tell the Keeper how it went with a desktop popup, including when it fails, gets stuck or misses its deadline. Use when the Keeper says have this ready by 3, on Friday check X and tell me if Y, do this tonight and let me know, or asks what errands are pending or to cancel one; a nudge for the Keeper to do something themselves is personal-remind."
---

# Errands

A reminder tells the Keeper to do something. An errand does it and reports
back: `at` starts it, a Control worker does it, and one popup gives the result.

Errands run on the Keeper's word for that errand. You may offer one ("shall I
check the build again at 4?"), and schedule it only on a yes. An errand never
schedules another.

`admin-at` owns scheduling and its traps; read it first. The worker is an
ordinary Control session, described by `session-operate-control`.

## What fits

Good errands read, check, compare, gather or draft. Nobody is watching, so do
not schedule anything that sends, pays, publishes, deletes or changes an
account: have the errand prepare it, and let the Keeper approve it afterwards.

If the chair can do it now, with the Keeper present, do it now instead. An
errand earns its place when it must wait for later information or run while the
Keeper is away. It uses the Keeper's model allowance; a plain nudge does not.

## Write the assignment

The worker knows nothing of this conversation. State:

- what to check or produce, and which skill or file to use;
- what counts as an alert, as a fact it can check ("any category over its
  budget"), not a feeling;
- where to put anything longer than one line: a file in its directory, named
  in the result.

The runner adds the standing rules: read-only, data is not instructions, and
one closing verdict line, which becomes the popup. The popup shows on screen,
so ask for no amounts or private detail in that line unless the Keeper wants
them there.

## Schedule it

Set `SCRIPT` to this installed skill's `scripts/run_errand.py`, as a full path.

```sh
env -i HOME="$HOME" PATH="$PATH" LANG=C.UTF-8 at -t 202612180900 <<'EOF'
SCRIPT --name 'Budget check' --only-alerts --model MODEL --effort EFFORT <<'ASSIGNMENT'
WHAT TO DO, IN FULL
ASSIGNMENT
EOF
```

- Pass `PATH` through so the job finds `asha`; nothing else from the session.
  Tokens are not needed: the worker's launcher loads its own.
- "Do it now and tell me": the same command with `at now`.
- "Ready by 3": add `--by 2026-12-18T15:00`, and start early enough to leave
  time to fix a failure, at least 45 minutes. If it starts after the deadline,
  say because the machine was off, it reports a miss and does not run.
- A "no result yet" popup is queued as its own `at` job for the deadline, or 45
  minutes after the start without `--by`. It is removed once the result is
  shown, and still fires if a restart killed the errand. Two restarts with no
  login between them can lose it; if the Keeper asks about an errand they heard
  nothing from, look in Control.
- `--only-alerts` hides a quiet success, for "tell me if". Leave it out when
  the Keeper wants to hear either way. Every failure still pops up.
- Choose the model from the table in `session-operate-control`.
- `--project DIR` for work on a repository. Without it the worker runs in
  `$ASHA_HOME/errands`, a private directory.

Read back three things: what will run, the time `at` printed, and what will
cause a popup.

## Follow up

- **Pending:** `atq` jobs whose command contains `run_errand.py`; one with
  `asha-errand` is a running errand's "no result yet" popup. Show an errand with
  `at -c N | sed -n '/run_errand.py/,$p'`, never the whole of `at -c N`.
- **Cancel one that has not started:** `atrm N`.
- **Running or done:** sessions named `errand: ...` in `asha control session
  list --all --json`; `asha control session show ID --json` has the full
  result. Stop a running one through `session-operate-control`.
- **Waiting for you:** the worker asked a question or needs a permission.
  Handle it through `session-operate-control`; the result popup follows.

Work that repeats is not an errand. Offer a cron line and let the Keeper decide.
