# Usage limits and fallback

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


## Read who is out before you launch

For the optional live read:

```bash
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


## Relaunch and report a fallback

Relaunch with the whole assignment restated, never "continue": no
conversation moves between harnesses. Include the failed job's `result` and
`last_said`, and tell the new job to inspect the working tree first, since the
failed one may have left partial edits. Leave the failed job as it is;
resuming it before its reset (`--quota-reset-override`) is the Keeper's.

```bash
asha control session launch --project PROJECT --prompt BRIEF --harness copilot --model claude-sonnet-5.5 --max-credits 100 --json
asha control session launch --project PROJECT --prompt BRIEF --harness pi --transport structured --json
```

Read [Pi and Copilot workers](pi-and-copilot.md) before launching either worker.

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
