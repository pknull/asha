# Rooms and history

## Attach to a terminal and inspect Room activity

```bash
asha control session attach ID --json
```

Terminal attachment returns an exact verified tmux target. The dashboard opens
it on Enter. Never use screen text to decide permissions or type into native
prompts through tmux, except as the next section allows. The human can use the
attached harness.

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

Dashboard `q` only exits the UI; it does
not stop workers or structured session owners. `M` filters input requests; `A` includes
retained history.

## Answer a delegated Codex approval

A Codex terminal worker asks in its pane, and Control cannot answer. The chair
may answer only when chair Memory records the Keeper's delegation, and only for
a Codex worker it is responsible for; a Claude worker's prompt is the Keeper's.

1. Take the pane from `asha control session attach ID --json`: `pane_id`, with
   `detail` saying ownership was verified.
2. Read the whole command with `tmux capture-pane -p -t PANE -S -60`. The row's
   question is clipped at 300 characters, so never decide from it. If the start
   of the command or the one-time choice is not on screen, capture more; if it
   still is not, leave the prompt to the Keeper.
3. Approve a command that only tests, checks, reads, or commits in the worker's
   own workspace: check that the same prompt is still showing, then
   `tmux send-keys -t PANE y`. One prompt, one `y`; never a choice that
   covers the session or a command prefix.
4. Everything the skill's permission section brings to the Keeper stays theirs:
   installs, pushes, network writes, deletions, credentials, and anything
   outside the project or unclear. Quote the command and give
   `asha control session attach ID`.

Say what you approved when you report the job's result. If the harness running
the chair refuses the read or the keystroke, do not work around it: tell the
Keeper.

## Retired initiatives

The legacy initiative engine and `asha task` were retired on 2026-10-05. Their
records are read-only evidence: `asha initiative list|show [--json]` reads
them and `asha initiative export` writes every Control record as JSON Lines.
Never migrate, resume or delete them; new staged work runs as workers and
Rooms.
