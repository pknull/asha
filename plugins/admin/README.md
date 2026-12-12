# Admin Plugin

**Version**: 0.9.0

Skills for personal administration, grounded search, computation, and knowledge management.

## How to use it

Admin contains skills, not slash commands or agents. Ask for the operation
directly; the harness selects the matching skill. Name the skill when the task
could route to more than one integration.

```text
Use todoist to create a task due tomorrow.
Use gemini to find current primary sources for this claim.
Use wolfram to verify this calculation.
Use bookstack to find the deployment runbook.
Use proton-mail to search for the invoice, but do not send anything.
Use lunch-money to review last month's unreviewed transactions.
Use homeassistant to list which lights are on.
Use corkboard-create to make a sign-up page for the reading group.
Use corkboard-pin to publish that folder to the board.
Use at to run this script once tonight at 23:00.
Use notify to pop up a message when the build finishes.
```

The same request form works on Claude, Codex, Copilot, and OpenCode. Skill names may be
prefixed by the installer in the target catalogue, but their trigger descriptions
remain available to natural-language routing.

## Skills

| Skill | Purpose | Requirement |
|---|---|---|
| `at` | Run a command once at a set time through the `at` queue, and list and cancel pending jobs; schedules from a clean environment so no token is saved with the job | `at` with `atd` running |
| `bookstack` | Search and manage a BookStack instance through its REST API | `BOOKSTACK_BASE_URL`, `BOOKSTACK_API_TOKEN` |
| `corkboard-create` | Write a Corkboard pin (a small page in one folder, with a manifest for who may read, who may write and what it stores), check it with Corkboard's own checker and preview it locally | `CORKBOARD_HOME` |
| `corkboard-pin` | Publish or update a pin on a Corkboard board: check it, show what would be published, wait for the Keeper's word, place it with Corkboard's `put` | `CORKBOARD_HOME`, `CORKBOARD_BOARD`; optional `CORKBOARD_URL` |
| `admin-email-templates` | Draft common email replies for triage and follow-up | None |
| `gemini` | Single-shot Google-grounded search with citations | Gemini API credentials documented by the skill |
| `homeassistant` | Query Home Assistant state, areas, history and logs through its REST API; device control only on the Keeper's word, verified by reading the state back | `HOMEASSISTANT_URL`, `HOMEASSISTANT_TOKEN` |
| `keybase` | List, create, delete and gc Keybase encrypted git repos; Keybase vs GitHub | Keybase client logged in, service running |
| `lunch-money` | Review, categorize and analyse Lunch Money finances through its v2 REST API: suggestions, categorizing with new categories in one plan, pattern recategorizing, payee, date and recurring-item edits, splits, groups, categories, tags, budgets, Plaid fetch, subscription, missed-bill, duplicate, budget-burn and net-worth reads; every write a confirmed plan, drift-checked just before it is sent and verified after; only unsplit and ungroup delete rows, saving their attachments first | `LUNCH_MONEY_TOKEN`; optional `LUNCH_MONEY_CONVENTIONS` |
| `notify` | Show a desktop popup, from the session or from a background job | `notify-send` and a notification service such as dunst |
| `proton-mail` | Read and manage Proton Mail through localhost-only Proton Mail Bridge IMAP/SMTP | `PROTON_BRIDGE_USERNAME`, `PROTON_BRIDGE_PASSWORD`; optional CA certificate |
| `todoist` | Create, find, update, and complete Todoist tasks | `TODOIST_API_TOKEN` |
| `wolfram` | Computational and factual queries through Wolfram | Wolfram credentials documented by the skill |

Each skill is self-contained under `skills/<name>/SKILL.md`. Invoke it by name or describe a matching task and allow the harness to select it.

## Read and write boundaries

The matching skill owns authentication, request construction, and result
formatting. Read requests may execute immediately. Creating, sending, editing,
moving, completing, or deleting external data follows the skill's confirmation
and preview rules. Credentials remain in environment/configuration channels and
must not be copied into prompts, reports, or repository files.

## Installation

```bash
./install.sh --only admin --target claude
./install.sh --only admin --target codex
./install.sh --only admin --target copilot
```

## License

MIT
