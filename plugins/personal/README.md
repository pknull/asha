# Personal Plugin

**Version**: 0.5.0

Skills that work with the Keeper's own life rather than a single service:
open conversation, walking through a system until the Keeper can state how it
works, tracking what needs doing or following up, setting reminders, and
sending a worker on an errand. They sit above the `admin` integrations and may
call them; `admin` stays service plumbing.

## How to use it

Personal contains skills, not slash commands or agents. Say what you want and
the harness selects the matching skill.

```text
I just feel like chatting.
Walk me through how the backup job works.
What's on my plate today?
Who am I waiting on?
Let's do the weekly review.
Remind me at 3 to call the bank.
On Friday, check my budget and tell me if it is over.
```

The same request form works on Claude, Codex, Copilot, and OpenCode.

## Skills

| Skill | Purpose | Requirement |
|---|---|---|
| `chat` | Open conversation about the Keeper, philosophy and current events, with a private OKF index of conversations, threads and observations | Asha identity files; `okf-bundle`; a grounded-search skill or web search for current events |
| `walkthrough` | One system or question: the live thing is read, the Keeper explains first, one missing piece per message, and the picture ends in their words with one "what would break" check. Offered or asked for, never automatic | Read access to the system in question; `chat`'s private bundle and `okf-bundle` for notes |
| `errand` | Send a Control worker to do one thing now or at a set time and show its result, failure or missed deadline as a desktop popup; read-only unless the assignment names the change | `admin-at`, `notify-send`, Asha Control, and whatever the errand itself uses |
| `remind` | Set, list and cancel reminders in the right place: appointments on the calendar, timed nudges as desktop popups, the rest as tasks | `admin-at` and `admin-notify` for popups; `gws` for Calendar; `admin-todoist` for tasks |
| `tracker` | On-demand views of what needs doing (today, close of day, weekly review) and follow-ups in both directions, ranked by time and importance; task, draft and invite changes only on the Keeper's word | `admin-todoist`; `gws` for Calendar and Gmail; optional `admin-proton-mail`; optional `PERSONAL_WEATHER_LOCATION` |

Each skill is self-contained under `skills/<name>/SKILL.md`.

## Private state

Per-user state lives under `$ASHA_HOME` (default `~/.asha`), never in this
repository. `chat` keeps an independent private OKF bundle in `$ASHA_HOME/chat/`,
with indexed conversation records, threads and observations. Source statements
and tentative interpretations remain distinct; corrections and original
migration evidence are retained. The bundle stays excluded from the parent
identity bundle, refuses writes inside a git work tree, and never copies its
contents into Memory. The chat skill uses the OKF writer to reindex, log and
strictly validate each update. `walkthrough` keeps one record per topic in the
same bundle, under `walkthroughs/`: what is solid and shaky for the Keeper,
dated, with the sources read, written under the same storage rules. `tracker`
keeps no state of its own: follow-ups it tracks, and ones the Keeper
dismisses, live as tasks in the task manager. `remind` keeps none either:
popups wait in the `at` queue, as do `errand`'s jobs. Files an errand writes go in
`$ASHA_HOME/errands/` (private) unless it was given a project.

## Configuration

`tracker` reads two optional variables from `~/.asha/secrets.env`:
`PERSONAL_TASKS` (task manager; default and only supported value `todoist`)
and `PERSONAL_WEATHER_LOCATION` (a wttr.in location for the today view).

## Installation

```bash
./install.sh --only personal --target claude
./install.sh --only personal --target codex
./install.sh --only personal --target copilot
./install.sh --only personal --target opencode
```

## License

MIT
