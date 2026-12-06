# Rooms and history

## Attach to a terminal and inspect Room activity

```bash
asha control session attach ID --json
```

Terminal attachment returns an exact verified tmux target. The dashboard opens
it on Enter. Never use screen text to decide permissions or type into native
prompts through tmux. The human can use the attached harness.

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

## Retired initiatives

The legacy initiative engine and `asha task` were retired on 2026-10-05. Their
records are read-only evidence: `asha initiative list|show [--json]` reads
them and `asha initiative export` writes every Control record as JSON Lines.
Never migrate, resume or delete them; new staged work runs as workers and
Rooms.
