# Changelog

## Unreleased — Freehand, session 3.12.6

- Add Freehand 0.1.6 as a sixth native target: skills, hyphenated commands,
  launch-scoped identity/Memory, terminal chair/Rooms/workers, native Bash and
  turn hooks, owned settings and search MCP registration, doctor and uninstall.
- Startup refreshes one owned prompt block on native resume/fork. Plain and
  worker starts remove that block, not historical conversation text. Wrapped
  injection failure ends the native startup instead of silently losing identity.
- Native subagents, structured ACP workers, blocking Stop nudges and managed
  native-conversation switching are explicitly unsupported. Freehand Bash is
  unsandboxed; the shared guards remain soft deterrents.
- Add offline lifecycle and installer coverage; no live install is changed or
  provider call authorized by this feature.

## Unreleased — Control

- A status message that a new Claude Code release adds no longer fails
  structured Claude workers. Before the handshake and after the result, Control
  ignores any message it does not know, as the Codex adapter does. Model work,
  background tasks and control requests at those points still fail the turn.

## Unreleased — code 1.12.1, write 1.16.1

- Pi commands now keep what you type after them. Pi fills an argument
  placeholder in a prompt but never adds the arguments itself, so every command
  whose source has no placeholder (`/code-orchestrate`, `/code-issue-loop`,
  `/session-save`, `/rp-turn` and others) lost them. `asha install pi` now adds
  a "Command arguments" section to each such prompt; with nothing typed it says
  "No arguments typed." Commands that already take arguments are unchanged, and
  so is every other harness. Reinstall Pi to pick it up.
- `code-orchestrate` no longer empties or replaces an acceptance ledger: a
  malformed brief leaves none behind, and a rerun over an existing one stops.
  The fingerprint step prints the candidate ID so a later shell can pass it to
  the check, and accepts `run_dir` with a leading `./` or as an absolute path.
- `code:review --guide` cleans up its temporary index without `rm -rf`, which
  the policy guard can refuse, and says that reading a split index updates the
  timestamp of Git's shared index file.
- `write-pdf-export` prints three things correctly that it could get wrong
  without a warning: an image whose `sizes` gives a different width on the page
  than in the browser window, an embedded `data:` font first used at the page
  width, and a responsive picture in an open shadow root. It warns about an
  embedded font that cannot be read there, and about a closed shadow root, whose
  pictures it cannot check.
- A long document no longer fails because its page previews took over 60 seconds.
  The limit now grows by 2 seconds for each page.

## Unreleased — session 3.12.5, code 1.12.0, write 1.16.0

- The standard chair brief (not OpenCode's opt-in compact one) now says two
  things that lived only in one harness's memory: the chair closes a worker
  whose result is saved and read, and where chair Memory records the Keeper's
  delegation it answers a Codex terminal worker's routine in-project prompt in
  the pane. Installs, pushes, deletions, credentials and anything unclear stay
  the Keeper's. It also no longer claims that a close always waits for an
  acknowledged handoff.
- `code-orchestrate` carries stable acceptance criterion IDs from preflight
  through implementation and final review. The same checker gates delegated
  and inline reviews on current evidence for every criterion and a passing
  quality review.
- `code:verify` and `code:review` take `--audit TARGET` to check which regressions
  a named test, fix or bounded diff actually catches. The audit uses the
  project's runner in isolation and reports the evidence and gaps.
- `code:review --guide` writes a human reading guide for a large or mixed diff:
  the scope, risk questions with hunk references, the tests tied to each
  behavior, and what to skim. It reads only and gives no verdict.
- New opt-in checklist for reviewing adaptive UI behavior:
  `plugins/code/references/adaptive-ui-review.md`.
- `write-pdf-export` prints local HTML or Markdown and uses the rendered PDF to
  verify sheet dimensions and produce numbered page previews for visual review.

## Unreleased — session 3.12.4

- The Control guide tells a Pi chair how to wait for a job without blocking: run
  `session wait` in a background subagent, whose finish starts a new turn. It
  also says to read the session after a timeout, since a worker that stops
  without reporting matches no state.

## Unreleased — rp 0.9.3, session 3.12.3, Pi chair

- `asha install pi` sets up the Pi chair: Asha's agents, the recovery and
  completion hooks, two pinned packages that run them, and the `asha-search`
  server. Agents and hooks stay in the chair folder; an unattended Pi worker
  skips them. `asha doctor pi` checks each part and `asha uninstall pi` removes
  what Asha added.
- Commands installed for Pi no longer say that agents are unavailable; they say
  to use the Agent tool when there is one.
- A shell wrapped by sandbox-runtime (the `pi-sandbox` package) cannot see other
  processes, so Control took every running structured session for dead there.
  `session list` could start a second owner and mark a running turn uncertain.
  Control now treats an owner it cannot see as running. From such a shell it
  refuses a new structured launch before storing it, and records a stop for the
  owner to act on.
- Structured Pi refuses the chair folder, whose agents name hosted models.

## Unreleased — personal 0.5.0

- New skill `personal-errand`: send a worker to do one thing now or at a set
  time and hear how it went in a desktop popup. `run_errand.py`, started by an
  `at` job, launches the worker, waits, and shows its verdict; a failure, a
  stuck worker, a missed deadline, a missing verdict or a restart midway always
  shows a popup.
- Control ignores the plugin interface frames (`ui_invalidate`, `ui_log`) that
  Claude 2.1.346 sends before the handshake ends; they failed every structured
  Claude worker.

## Unreleased — admin 0.9.0, personal 0.4.0

- New skill `admin-at`: run a command once at a set time through the `at`
  queue, and list and cancel jobs. It schedules from a clean environment,
  because `at` saves the caller's environment, tokens included, with the job.
- New skill `admin-notify`: show a desktop popup, from the session or from a
  background job that has no desktop session of its own.
- New skill `personal-remind`: "remind me" goes to the calendar for an
  appointment, a desktop popup for a timed nudge, and a task otherwise.

## Unreleased — search 0.2.1, rp 0.9.2

- A search `read` over a campaign range now accepts the `before` cutoff and
  ends the range just before it, as `search` and `recent` already did; the
  cutoff also rides in the continuation. It used to refuse the cutoff, which
  the `timeline-search` prompt tells agents to pass on every call.
- The `world-lookup` and `timeline-search` prompts say to pass a hit's
  relative `path` (not its absolute `file`) and to resend a cursor unchanged.

## Unreleased — admin 0.8.0, asha 3.3.0, code 1.11.0, devops 0.2.0, session 3.12.2

- New skills: `code-release-check` (base-relative version and evidence checks
  for a release candidate), `code-workspace-cleanup` (retire a Git worktree or
  jj workspace only after its work is verified retained), `devops-asdf`
  (version pins, shim diagnostics, authorized installs of missing pinned
  tools) and `asha-skill-hygiene` (compare overlapping local and installed
  skills).
- `admin-bookstack` edits one page in the requested scope, rereads before
  the write and stops on drift, and verifies by read-back. A client-side
  reread still leaves a window before the write; the skill says so.
- `code-github-cli` checks outgoing commits and CI effects before an
  authorized push.
- `session-skill-creator` asks a skill to name the skills it depends on,
  what each owns and when to read it.

## Unreleased — pre-push gate

- The pre-push hook runs the Python suite (scrubbed, stopping at the first
  failure) after the private-names check, so a red master cannot reach origin
  unnoticed. Bypass once with `git push --no-verify`. Reinstall the copy:
  `cp tests/hooks/pre-push .git/hooks/pre-push`.

## Unreleased — rp 0.9.1, doctor

- `asha doctor` compares the live search index's schema with the installed
  reader's and fails on a mismatch, naming both versions and the restart
  command. After an update, a writer left running on the old schema made
  every MCP lookup fail while the lookup agents fell back silently (#16).
- `world-lookup` and `timeline-search` name `Search unavailable: <error>` in
  their digest before any fallback evidence.

## Unreleased — search MCP registration

- Ownership of the search MCP entry is decided on the fields Asha sets (Codex
  enabled, transport type, command and args; Claude type, command and args),
  so a CLI that reports one more field no longer makes Asha disown its own
  entry (#13, N1).
- With the native CLI off `PATH` and a receipt on disk, the drift check and
  uninstall now fail instead of reporting "not registered"; uninstall leaves
  the entry and receipt in place (#13, N2).

## Unreleased — agent frontmatter

- Agent `tools` accept MCP names with leading, trailing or repeated
  underscores in the server or tool segment (`mcp__my__server__search`), as
  Claude Code allows (#15). `mcp__bad` and `mcp____x` still fail Test 2c.

## Unreleased — test suite and Control config

- Fix the Python suite's collection error (#14): `test_rp_scene_files.py`
  imported `test_rp_rotation` by bare name, so pytest stopped at collection
  and ran no Python test since c2f6840a.
- Control refuses an `ASHA_CONFIG` nested deeper than 64 levels before
  parsing it. Python 3.14's decoder no longer raises `RecursionError` on deep
  input, so the old guard never fired.
- Clear five shellcheck SC2329 notes on functions called indirectly.

## Unreleased — session 3.12.1

- The learnings writer reads its `asha/<version>` actor from the session README
  instead of holding a copy, which had drifted to 3.11.0 (records written since
  3.11.2 named the wrong version). A test now refuses a literal copy.
- The skill-creator test copies `tests/check-references.py` into its scratch
  repository, so validate-plugins Test 8 runs there instead of failing.

## Unreleased — session 3.12.0

- Remove the policy guard's `override_env` escape hatch. No environment
  variable lifts a rule any more: the five `ASHA_ALLOW_*` variables worked only
  when exported before launch, lifted the rule for the whole session and had to
  be tracked across projects. A denial now asks the agent to give the user the
  exact command to run themselves. An `override_env` field in
  `~/.asha/policies.json` is ignored.

## Unreleased — search 0.2.0

- Serve read-only search, recent scene parts and source reads over stdio
  MCP. Claude Code and Codex register the server through their native CLIs.
- Keep an ownership receipt before registration and preserve user-managed
  entries. The writer waits briefly for an active reader at startup.

## Unreleased — rp 0.9.0

- Delegate mid-turn canon and timeline lookups to agents that return bounded
  digests with absolute source paths and verbatim quotes.
- Batch independent lookups and character agents in one message. The GM
  waits for every result before drafting.

## Unreleased — code 1.10.1, rp 0.8.2, write 1.15.1

- validate-plugins Test 8 (`tests/check-references.py`) fails when an agent, command or skill names a bundled file that will not resolve where it is installed. Skills resolve inside themselves; agents and commands use `$ASHA_ROOT/plugins/...` or a skill's name.
- Fix the paths it found: the debugger states its stop rule inline (its standalone component no longer ships `modules/orchestration.md`); `extract-invariants` and `review-section` name their template and recipe under `$ASHA_ROOT`; write agents and commands name `write-novel-state` and `write-inline-review` by skill.

## Unreleased — session 3.11.2

- `/session:save` and `memory-maintenance` name their tools under `$ASHA_ROOT/plugins/session/tools/`.
- Skill creator asks, for each tool a skill would use, whether the tool should be its own skill.
- Skill creator stacks skills in two layers: foundation skills own a tool, workflow skills own a process and list what they build on in a `## Required Foundation Skills` section.

## Unreleased — rpg 0.3.1

- `rpg-character-build` names `rounds_until.py` as `rpg-mechanic-analysis`'s.
- Skills that run `rpg-dice` or `rpg-mechanic-analysis` tools list them under `## Required Foundation Skills`, with what to do when one is missing; duplicated install steps removed.
- Add the `rpg-dice` skill for rolls, card draws and exact odds. It takes `roll.py` and `draw.py` from `rpg-rulings` and `dice_odds.py` from `rpg-mechanic-analysis`, and states the library requirement; the other skills hand off to it.
- Shorten the rpg skill descriptions so harness skill listings can hold them. Triggers and hand-offs between skills are kept.

## Unreleased — search 0.1.0, okf 0.4.2

- Add a single-writer inotify daemon and read-only SQLite FTS5 search for RP
  scene parts and OKF concepts, with JSON query, status and offline rebuild.
- Expose structured OKF link resolutions and original link targets for indexing.

## Unreleased — rp 0.8.1

- Continue a scene in another part when a soft review correction fills the current part. Apply the same beat-pointer rule in lint and ship and parse 12-hour clocks for scene boundaries.
- Report blocked scene journal recovery with the affected path and recovery steps. Respect the umask for new files and retain existing modes.
- Refuse migration with waiting struck drafts. Flag any historical condition or power entry that needs a Keeper-reviewed summary.

## Unreleased — rp 0.8.0

- Store the campaign's current state in one bounded header. Body and power-method changes replace their prior values and carry a beat pointer.
- Log each scene in bounded parts. A fixed room-level Place or a 30-minute fiction-time jump determines when a scene changes. Per-day summaries gather all parts that belong to that day.
- Recover interrupted scene writes and background settlement from a journal. Provide an offline day-log migration with byte verification, original-file archiving and an editable state proposal.

## Unreleased — code 1.10.0

- Add `code-plantuml` for diagram authoring from descriptions and code, with
  syntax references loaded by diagram type. Its local Python CLI discovers and
  installs PlantUML, renders PNG or SVG in batches, and validates or replaces
  PlantUML in Markdown.

## Unreleased — session 3.11.0: on-demand Control skill references

- `session-operate-control` keeps everyday chair operations in `SKILL.md` and
  links to topic references for usage limits, Pi and Copilot workers, recovery,
  close and handoff, Rooms and history, and worker reporting and guidance.

## Unreleased — session 3.10.0: tool-access order for skills

- `session-skill-creator` gains `references/tool-access.md`, read when a
  skill reaches a system outside the working tree. Routes go built-in or MCP,
  then CLI, then API. A CLI route checks for its tool without network access,
  installs by preference (the project's pin, a current package manager, else
  the official release verified against its published SHA-256 into a
  user-level location) and never pipes a script into a shell. Secrets come
  from the `asha` wrapper's environment, are named in the skill's
  description, and are never pasted, logged or passed as arguments.

## Unreleased — admin 0.7.0, write 1.15.0, asha 3.2.0

- `admin-email-templates` provides reusable email responses for triage and
  follow-up.
- `write-persuasion-integrity` reviews outbound copy for manipulation and
  includes a reference corpus of anti-dark-pattern constraints.
- `asha-prompt-patcher` generates rebalanced Claude Code system prompt files
  for review and use with tweakcc.

## Unreleased — private local skill source

- Install privately authored skills from `${ASHA_HOME:-~/.asha}/local-skills/`
  as `local-<dir>` on all five harnesses. Unscoped installs and `--only local`
  select the source. Doctor counts eligible skills and warns about mismatched
  names and links escaping the source root. Local edits need no lockfile or
  drift check, and uninstall preserves the source files.

## Unreleased — code 1.9.0: jj workspace skill

- New skill `code-jj-workspace` for creating and using an in-project jj
  workspace for isolated work. It covers choosing a base, keeping tools
  on the intended checkout, refreshing a stale working copy, and finishing
  the workspace.

## Unreleased — session 3.9.0: structured Codex keeps native subagents (#6), the chair decides in-project Codex requests (#12)

- A structured Codex utility no longer fails when its native subagents work.
  Control follows each subagent thread its session starts (a `thread/started`
  naming the session as parent, a `collabAgentToolCall` it sent, or a
  `subAgentActivity` item), up to 64 per turn. A subagent's frames never
  answer, fail or end the session's turn; its permission requests are reviewed
  like the session's own, with its thread named in the question. A frame from
  any other thread still fails the turn. Tracked launches still refuse native
  delegation.
- A Codex record may be up to 16 MiB, since a completed command carries its
  whole output on one line; past that the turn stops with a reason naming the
  limit. Other harnesses keep 1 MiB.
- A failed structured turn's row reads `Turn failed (CATEGORY): REASON`
  instead of `failed`, so the cause shows in `session list` and `session show`.
- Codex 0.172.0 command approvals are no longer refused for carrying
  `environmentId`, `availableDecisions` and `proposedExecpolicyAmendment`;
  each has its own rule, and Control still replies with one plain accept.
- In-project Codex file changes may be allowed on the chair's own basis, with
  every path and move checked. Patch updates before the request are merged in
  by path, so no path shown is dropped; one that alters the changes after
  their request opened fails the turn rather than apply unreviewed changes.
- Network access or policy changes, another environment, terminal input,
  permission profiles and unknown fields stay the Keeper's. A refusal names the
  rule that matched, and each Codex request's question opens with the own-basis
  verdict.

## Unreleased — launcher identity refusal and uninstall ownership (#9, #10)

- `asha claude`, `asha codex`, `asha copilot` and `asha opencode` no longer
  start the plain harness when the identity cannot be rendered (a missing
  `soul.md`, `voice.md` or `keeper.md`, an over-budget merge, a missing merge
  script) or delivered (a Codex render over the 120,000-byte launch argument,
  an unwritable Copilot instructions directory). They exit 1 and name the
  reason; `asha pi` already did. Workers, `ASHA_PERSONA=0` and native
  management subcommands render no identity and are unchanged, and a
  successful launch still execs the harness, so its exit status and signals
  reach the caller (#9; `tests/test-launch-identity.sh`). The `asha doctor`
  Codex daemon probe now gives its scratch home placeholder identity files,
  so it still exercises the wrapped launch rather than reporting a false
  failure.
- Uninstall no longer treats a broken link in a harness directory as Asha's
  because its target is spelled `asha` or `asha-*`. That rule served the
  relative bin shims, which left this sweep in 8ac87033; it deleted unrelated
  broken links. A broken link is removed only when its stored target lies in
  the checkout or the imported-skill store (#10; `tests/test-uninstall.sh`
  test 10, all five harnesses).

## Unreleased — personal 0.3.0: walkthrough skill

- New skill `personal-walkthrough`, for one system or one question the Keeper
  owns. It reads the live system, asks how the Keeper thinks it works, fills one
  missing piece per message with its evidence, and ends with the picture in
  their words and one "what would break if" question.
- It starts only on the Keeper's word; it may be offered in one line after a
  deploy or large change. Instructions only: no tool, hook or permission
  changes, and nothing enforces the offer or the start rule.
- Notes on what is solid and shaky are kept per topic in the private
  `personal-chat` bundle, under `chat/walkthroughs/`, with that skill's storage
  rules and the OKF writer.
- Reinstall each target for the skill to appear.

## Unreleased — image 2.3.0: headshots from a reference photo

- New `image-headshot` skill (`plugins/image/skills/headshot/`): professional
  headshots made from someone's photo that keep their face, age and
  proportions unchanged. It is a brief and a set of checks, not a backend:
  generation runs on a harness's own image tool when that tool takes an input
  image, or on a fal edit model through `image-fal` and its price gate. Local
  ComfyUI is ruled out because its workflows cannot keep a face.
- An identity block and identity constraints shared by every style, four
  per-job slots (`{subject}`, `{keep}`, `{expression}`, `{wardrobe}`) so no
  person is written into the skill, and one file per look under
  `references/`. The first is `editorial-mono.md`: a high-contrast
  black-and-white studio portrait, one large softbox, a graduated grey
  backdrop, a dark crew-neck, 4:5 vertical. It describes the look instead of
  naming a photographer or publication.
- Each result is checked against the reference photo: identity, AI-portrait
  tells, the style's own checks and the pixel aspect ratio. Only a failure a
  viewer would notice (not recognisably the subject, or an AI tell) sends a
  result back; the rest are reported as notes. Two to four candidates go in
  one job, since identity drift is the usual failure; on a paid route a
  regeneration needs its own go-ahead. An upload to fal makes the photo
  readable by URL, so the skill asks first.
- Tried live on Codex 0.172.0's built-in image tool, which takes a local
  reference photo as input; both candidates kept the subject recognisable.
- `tests/python/test_image_headshot.py` guards the route rule, the
  style-file section contract, that every slot is defined, and that no
  gendered subject or host path is written into the skill. Reinstall a target
  to pick up the new skill.

## Unreleased — code 1.8.0: game UX designer agent

- New agent `game-ux-designer`: a read-only seat for a panel or design review of
  a game's menus, prompts and input flow. It covers mouse, keyboard and gamepad
  parity, press counts, focus, Back, the cost of a stray press, cited precedent
  and ranked options with kill criteria and one question for the owner.
- It carries no game's rules. The caller or project names the rule documents and
  any skills; without them it says so and works from stated assumptions.
- Claude Code alone enforces its read-only tool allowlist; the boundary is
  advisory on other harnesses.
- Reinstall to render the new agent.

## Unreleased — session 3.8.0, rp 0.7.0, write 1.14.2, code 1.7.2: no tracked file in a tool folder, Memory ignored by default (#11)

- A project says where its mode manifests live: `"mode_manifest_dir"` in its
  local `.asha/config.json`, a directory relative to the project root, and
  `modes/` without the key. The `rp` gate and the `write` engines resolve it
  the same way (`plugins/rp/tools/mode_manifest.py`).
- `.claude/modes/` is still read for one release when the manifest is only
  there, and the gate prints one notice saying where to move it. With no
  manifest the gate's defaults apply, as before, without a notice.
- A configured location that is absolute, contains `..`, resolves outside the
  project or is not a directory is refused: the gate command exits 2 and
  writes nothing. So is a manifest directory that cannot be searched, or a
  manifest that cannot be read.
- `--config <file>` is loaded once and used for session resolution too, so
  `rotate`, `check`, `ship` and `brief` no longer consult the implicit location
  when a file is named.
- `/session:init` and workspace init ignore `.asha/` whole and write no line
  that re-includes it. They and `asha workspace doctor --fix` remove such lines
  and leave the others. Private visibility no longer keeps
  `.asha/config.json` visible. Files committed earlier stay tracked until they
  are removed from the index.
- A fresh clone is initialised again and gets a new project id. Instruction
  files that arrived with the clone are taken back when byte for byte what init
  would write.
- A project's root `Memory/` is never tracked unless the project says so.
  `/session:init`, workspace init and doctor repair ignore `/Memory/`. Without
  `memory_visibility` nothing else about the workspace block changes: the shared
  notes root stays trackable and `Work/` keeps its narrow rules. A block that is
  already private stays private. `"private"` still ignores the operational,
  shared and personal roots and all of `Work/`. `"tracked"` is the explicit
  opt-in to committing Memory.
- Workspace init and repair no longer delete a hand-written ignore line because
  the managed block has the same one. Only lines that re-include `.asha/`, or the
  Memory folder while it is ignored, are removed.
- `asha workspace doctor` names the rules a repair would add, remove or move the
  managed block below.
- A save whose Memory files Git ignores publishes them and makes no commit and
  no push, says so in one line and succeeds. A project that tracks Memory, or
  does not ignore it, commits and pushes as before, also when an ignore rule
  covers a tracked file. With no change to commit it makes no commit, still runs
  the push, and succeeds.
- `asha workspace doctor`, `asha workspace status`, `/session:status` and the
  drift check report Memory that is ignored yet still tracked, and change
  nothing. Untracked Memory is not drift. An existing workspace that never set
  `memory_visibility` shows `managed_ignore_drift` until repaired.
- `asha workspace status` no longer reports `manifest_tracked` or warns
  `manifest_untracked` and `manifest_outside_shared_git_root`.
- The issue loop's `.asha/issue-loop.json` is described as the checkout's local
  file, which is how it was already read.
- Reinstall for the changed command text; then run
  `asha workspace doctor --root . --fix` in an existing workspace.

## Unreleased — session 3.7.0: a denied call does not fail a job (#4)

- A structured Claude turn whose result lists denied calls ends as it would
  with none. An errored result, a non-success subtype or a provider failure
  still fails it, with that failure's own reason; the reason `native
  permission denied` is gone. A denied call alone does not fail a job, and
  Control does not judge whether a worker's report is correct.
- The denial is kept as a note. The turn's terminal event, list rows and
  `session show --json` carry `denied` (a `count` and up to eight distinct
  `tools`, never their input) for the latest turn, and the next step ends with
  it, as in `Finished, unsaved, 2 calls denied`. A later turn drops it.
- Structured Pi still fails on a guard deny. The unattended Copilot worker's
  outcome rule and Codex are unchanged.
- Follow-up to #3: a session that finished, or whose process ended, stays in
  the default `session list`, the dashboard's current group and the
  overview's `N helpers running` while a helper it started still runs. It
  leaves once the helper exits. Unknown never keeps it, nor does a subagent
  still open in a finished structured worker's record. A terminal session
  held this way carries `kept_by_helpers: true` and keeps an ended session's
  keys and `session wait` states. A closed session is unchanged.
- No new hooks: no reinstall is needed for these.

## Unreleased — session 3.6.0: Control shows the helpers a session starts (#3)

- A session row now carries `helpers`: the subagents and direct harness runs
  (`claude -p`, `codex exec`, `copilot -p`, `opencode run`, `pi -p`) the
  session started, what runs now with start times, and starts by kind.
  `session list` and `show --json` carry it; the dashboard adds a compact
  label such as `3 helpers (2 subagents, 1 claude run)` only while something
  runs, the overview summary adds `N helpers running`, and the session view
  lists the detail. Observation only: no rule refuses or limits a helper.
- Claude's own subagents come from new `SubagentStart` and `SubagentStop`
  bridge hooks (id and type only, never a prompt or reply), reconciled by each
  Stop's list of running subagents. Each hook is applied as of when it fired:
  a remembered stop keeps a late, older start from bringing a subagent back,
  and a Stop's list neither revives one stopped after it nor drops one started
  after it. A harness process starting afresh or ending, and Control's own
  resume of a session, terminal or structured, clear the running set and keep
  the totals. Codex, Copilot CLI and OpenCode read unknown, with the reason,
  and Pi has none of its own.
- Direct runs are read from the process table alone, by the session's marker
  or under its Room's pane, and count as started the first time a look sees
  them, by pid and start time. No shell command is forwarded or parsed, and a
  run's record holds only its harness, pid, start time and when it was first
  seen: nothing from its arguments is stored, logged or shown. A run that
  starts and ends between two looks is not seen. A run that outlives its turn
  or its session stays on the row until it exits. A process under the pane
  whose environment cannot be read makes running runs unknown rather than
  being counted as the Room's.
- Caps limit detail, never totals: past 32 subagents or 32 runs a total reads
  `32 or more`, and seeing the same thing again never changes one.
- A stop or close takes one look at what is running, within one second of
  wall time with every tmux read bounded, and records `helpers_at_close`
  naming it; a slower look, or runs that cannot be read, lets the close go
  ahead with a line saying so. It never refuses or waits for a run to end.
- A structured Claude worker's hooks report its subagents alone, with its own
  process starting or ending, proven by its managed-session anchor.
- Live on Claude Code 2.1.334 (2026-12-02), a structured Claude worker in a
  throwaway Control home started a detached `claude -p` and two subagents:
  its row read `3 helpers (2 subagents, 1 claude run)` while all three ran,
  `1 helper (1 claude run)` after its turn finished with the run still going,
  and nothing once the run exited, while `Started: 3` stayed. A terminal
  Room is covered by tests only. Reinstall Claude
  (`asha install claude`) to register the two hooks; `asha doctor` reports
  them until then.

## Unreleased — session 3.5.0: Copilot as an unattended fallback worker

- A Control Copilot worker runs one non-interactive `copilot --prompt=BRIEF`
  instead of an interactive session, so it never waits at a
  folder-trust or approval prompt: shell commands and file writes inside the
  folder are approved; paths outside it (other than the system temporary
  directory), URLs and MCP tools are refused and the run carries on. Asha's
  deny guards still deny. A Copilot Room is unchanged.
- Every Copilot worker runs under Copilot's own `--max-ai-credits`:
  `session launch --max-credits N` (30 to 1000, default 100), refused for other
  harnesses and for Rooms. The run gets a fresh `--session-id`, so the hub
  reads its own record.
- Once the run's pane has exited, the hub reads Copilot's session record, from
  typed fields only: the model that answered (`reported`, or `requested` when
  none did), tokens, credits spent against the cap, the last assistant message,
  and how the run ended, by one rule. An error in the record (a session error,
  an error shutdown, or an error or shutdown event that cannot be decoded) is
  never forgiven by what follows it or by a report: `failed` in the existing
  recovery categories (`rate_limit` is `quota`, HTTP 402 `billing`, a refused
  model `provider`, an undecodable one `transport`). Otherwise the worker's
  own report decides, so a finished report reads `finished` even at the credit
  cap, and a question reads `needs-input`. With no report the run is `failed`:
  `budget-exhausted` when the unrounded credits reach 90% of the cap, else
  `transport`. The outcome is stored once, only when the process has ended and
  the record shut down, by a write that cannot overwrite a stored outcome, and
  it survives close and stop. The record is read from the Copilot home the
  launch resolved, stored with the session and passed to the pane. A failed
  worker's guidance says to launch a new job carrying the retained context,
  never to resume. A close never types into the pane, and the overview counts
  an asking worker as needing input.
- An unattended Copilot worker cannot be resumed: `session resume` on one is
  refused with a message to launch a new job, and nothing about the session
  changes. A worker that stops to ask reads `needs-input` with its question.
- The operate-control skill's usage-limit fallback becomes: the other of Claude
  and Codex, then an unattended Copilot worker on `claude-sonnet-5.5` with a
  stated cap, then structured Pi (Keeper, 2026-12-01), on Pi's terms, and the
  chair tells the Keeper the model and credits spent. Checked live on Copilot
  CLI 1.0.118.

## Unreleased — session: the chair chooses a model per launch from the Keeper's table

- The operate-control skill replaces "never pick a model, except for a
  mechanical lookup" with a table the Keeper ruled on 2026-12-01: Haiku 5.5
  for lookups and one-line jobs; Sonnet 5.5 for personal Rooms, development
  Rooms with a clear scope and bounded builds with a failing test; Opus 5.5 for
  exploratory Rooms, open-ended builds, plans, panels and high-consequence
  work; GPT-6.2 Sol for builds sent to Codex; and a review always in a fresh
  session on the other vendor (GPT-6 Astra for Claude builds, Opus 5.5 for
  Codex builds). Fable models need the Keeper's word. The table came from a
  panel with a Claude seat and an OpenAI seat over independent benchmarks;
  its Sonnet rows are unproven on his own work. The usage-limit fallback keeps
  to the table on the other harness. Control itself still picks nothing.

## Unreleased — admin 0.6.1: a new pin takes the board's theme

- `corkboard-create` tells the writer to take the theme Corkboard now serves:
  an ordinary pin links `/_host/theme.css` before its own stylesheet and keeps
  that stylesheet to layout, with colours, sizes and fonts given through the
  theme's `--cb-*` variables; a sandboxed page, which cannot load the board's
  stylesheet, carries a copy of `theme.css` in a `<style>` element, and the
  report says the copy does not follow later theme changes. The checker's
  theme line is read, and an unthemed pin is reported as a choice. A Corkboard
  checkout without `corkboard/assets/theme.css` predates the theme.

## Unreleased — session: the worker contract forbids ending a turn with a background command running

- Every worker's contract, terminal and structured, now says "Do not end your
  turn while a command you started in the background is still running." A
  structured Claude worker that ended its turn that way was recorded failed
  (provider emitted work after its terminal result) and its report was never
  read. The Room contract is unchanged (Keeper's ruling on the 2026-12-01
  insights-review panel).

## Unreleased — session 3.4.0: structured Pi over the Agent Client Protocol (Stage 2)

- `asha control session launch --harness pi --transport structured` runs a Pi
  worker with no pane, through pi-acp 0.0.35. A Pi launch with no transport is
  still a terminal pane, and Control picks no harness or model itself. Only
  the Keeper's local Ollama default model runs: `--model` and `--effort` are
  refused, and every turn attests the session's model and refuses anything
  outside the `ollama/` provider before the prompt is written.
- Control's ACP v1 client is hand-written with the standard library (no new
  dependency); a thin per-agent profile names Pi, so another agent is a new
  profile, not a new client. Follow-up turns load the session in a fresh
  process (`session/load`, replay suppressed); notifications before the
  session response, request ID 0 and pi-acp's startup text are handled; an
  unknown agent request fails the turn; every prompt starts with a fixed
  non-slash line.
- pi-acp reports failed Pi turns as `end_turn`, so after every turn Control
  reads Pi's own session file: a recorded error fails the turn, HTTP 429 maps
  to the existing `quota` recovery category (with a reset only where the
  error body states one), an aborted turn reads cancelled, and a record that
  cannot confirm the turn fails it as unverified. An Asha guard deny in a
  failed tool call (a bash call's included, which arrives as terminal output)
  fails the turn as a denied native permission fails a structured Claude turn,
  with a reason naming the rule; a warning does not, and any failure Pi
  recorded, a cancel or a deadline outranks it (Keeper, 2026-12-01).
- Extension `confirm` dialogs reach the chair as native permission requests
  and answers return to Pi (allow once or reject once, never allow always,
  never on the chair's own basis). `select` dialogs reach the chair as native
  questions showing the title and every label in order, answered with
  `session answer-native` naming exactly one offered label; Control sends
  that option, refuses any other answer with nothing sent, and answers a
  pending select cancelled on cancel, deadline, turn end or close as it does
  a permission (Keeper, 2026-12-01). A dialog that is neither is still
  answered cancelled, and its event says why, as is a select whose labels the
  dashboard could not take as exact answers. The dashboard's question picker
  reads both.
- The usage-limit fallback relaunches on Pi pane-less (`--transport
  structured`, still no `--model`; Keeper, 2026-12-01), in the operate-control
  skill and docs/session-hub.md: the job gets a turn deadline and budget, its
  dialogs reach the chair, a guard deny or a Pi usage limit fails it, and its
  row reports the model. A terminal Pi worker stays available with
  `--transport terminal`.
- Stopping an ACP agent is graceful: a deadline, stop or permission deadline
  sends `session/cancel` and answers pending requests cancelled, waits a short
  grace, closes the agent's input, lets its process group exit, and sends
  SIGTERM to each member before the group SIGKILL; the same settle runs at a
  normal turn end. Before this, the group SIGTERM reached Control's process
  guardian, which turns it into an immediate SIGKILL, so Pi could not stop
  its detached shells. Claude and Codex keep their path.
- Review fixes before landing: a non-local model named in Pi's session record
  during the turn fails it (a model an extension sets sends no config
  update); the record is streamed from the prompt's offset, so no volume of
  tool output hides the turn's input or final message; malformed retry
  details no longer stop a 429 from classifying; `PI_CODING_AGENT_SESSION_DIR`
  or a `sessionDir` in either settings file refuses the launch, and a relative
  `PI_CODING_AGENT_DIR` resolves from the session's directory; a chair
  decision not yet begun on the wire is withdrawn at cancel; a broken pipe
  during a stop keeps the stop's reason; and the Pi child gets `bin/asha`'s
  Pi identity, none of the launching session's. The only rewrite of Pi's
  record Control detects is a file that shrank.
- Live on Pi 1.7.0, pi-acp 0.0.35 and the local Gemma model (2026-12-01,
  three model turns and one 429 stub prompt, scratch Control store): a tool
  turn, a follow-up recalling it, a deadline that cancelled `sleep 300` with
  nothing left running, a 429 that read `quota`, and a close that read
  closed, saved after the worker's own handoff from Pi's shell.
## Unreleased — admin 0.6.0: the Corkboard skills publish with `put`

- `corkboard-pin` publishes or updates a pin with Corkboard's own `put`
  command, which checks the folder, sends its `app.json` and `www/`, and
  renames it into place on the board, keeping the version it replaces. It
  needs `CORKBOARD_HOME` (a Corkboard checkout) and `CORKBOARD_BOARD` (where
  the board is, as `put` takes it), with `CORKBOARD_URL` optional;
  `CORKBOARD_APPS` and `CORKBOARD_DATA` are gone, and the skill never prints
  the board's location. It no longer takes pins down: removing a folder is a
  change on the board's own machine, which the Keeper makes or directs. A pin
  behind a code keeps the code the board holds, and the skill never fetches
  or asks for it.
- `corkboard-create` makes a pin readable only by named accounts (`"read":
  "people"`) where the request leaves who may read unsaid, and writes a page
  that only shows something (diagrams, findings) as a sandboxed pin, each
  page one self-contained file. A pin behind a code carries a stand-in: the
  board makes the real code when the pin is first published, so the skill no
  longer generates or reports one.
- `secrets.example` documents `CORKBOARD_HOME`, `CORKBOARD_BOARD` and
  `CORKBOARD_URL`.
- Live: Corkboard's `put` placed a public pin on a real board over ssh on
  2026-12-01 (UTC). The skills themselves have not run live.

## Unreleased — session 3.3.0: usage-limit facts for the chair (Stage F1)

- Codex states a reset time per window in `account/rateLimits/updated`;
  Control used to drop it, so a Codex quota recovery always had a null
  `retry_not_before`. Each well-formed window now becomes a reset-only
  provider observation, named by bucket and slot (`codex-primary`): it
  supplies `retry_not_before` (the latest reset of a fully used window) to a
  typed Codex `rate_limit` failure in the same turn, whether it arrives before
  or after the failed `turn/completed`, and never fails a completed turn,
  picks the recovery category, gates another failure or opens a quota reset
  override. Unchanged windows are not recorded again and a later null reset
  keeps a stated one. A malformed snapshot is skipped, so metadata still
  cannot fail a turn.
- Claude's "approaching the limit" (`rate_limit_event` status
  `allowed_warning`) appears as `provider_warning` on structured rows in
  `session show` and `list`, with its window and reset, while that window's
  newest status is still a warning, and on the dashboard's fact line while its
  reset is ahead. It is still never a failure.
- `asha control session availability --json` reports, for Claude and Codex,
  the newest recorded quota failure (`retry_not_before`, `reset_ahead`,
  `reset_source`, age, provenance), the latest stated reset still ahead
  (`stated_reset_ahead`, which a newer reset-less failure cannot hide) and the
  newest standing warning per window across sessions. `--live` adds one Codex
  app-server `account/rateLimits/read` with no thread and no model call,
  leaving out the account ID, plan, credits and Codex's own error text. Live on Codex
  0.172.0, 2026-12-01: answered in about one second. It reports facts only and
  never chooses a harness.
- Claude ends a turn that an API error stopped with `StopFailure`, not `Stop`
  (Claude Code 2.1.333, observed live with a rejected request on a
  nonexistent model: no tokens, no Stop). The session plugin registers it
  (Claude only); the bridge forwards the typed error and the last message, and
  a terminal Claude row reads `failed` instead of drifting to `unknown`, even
  after a finished report, while close still treats the pane as idle. `availability` counts a terminal
  `rate_limit` failure; its payload states no reset. `asha control doctor`
  now expects the hook. **Reinstall Claude (`asha install claude`) for it to
  take effect**; until then doctor and the drift check name it unregistered.
- The operate-control skill and `docs/session-hub.md` use these reads for the
  fallback rule, unchanged in substance: try, then fall back; skip Claude or
  Codex only while the reset its provider stated is still ahead
  (`stated_reset_ahead`).

## Unreleased — session: unattended Pi fallback rule and trust-prompt flag

- A Control worker on Pi launches with `--no-approve`. Pi 1.7.0 asks at
  startup whether to trust a project that carries `.pi` settings, extensions,
  skills, prompts or system-prompt files, or `.agents/skills`, and an
  unattended pane would wait there. The flag skips those project resources for
  the run; `AGENTS.md` and `CLAUDE.md` still load, and Asha's Pi extension and
  skills are user-level, so they load either way. Rooms are attended and pass
  no flag. Live on Pi 1.7.0 with the local Ollama default, 2026-11-30: without
  the flag the interactive trust prompt appeared at 1.2 s and the assignment
  had not started 45 s later; with `--no-approve` there was no prompt and the
  turn finished in 24 s, naming the `AGENTS.md` codeword but not the one in
  `.pi/APPEND_SYSTEM.md`, which `--approve` loaded.
- The operate-control skill and `docs/session-hub.md` carry the Keeper's
  usage-limit fallback rule (2026-11-30): when a Claude or Codex job fails on a
  usage limit, the chair relaunches the assignment on the other of the two,
  then on Pi with no `--model` if that one fails on a usage limit too, under
  the Keeper's terms for unattended Pi, and tells the Keeper. It keeps no "out"
  state between assignments: each new one is tried on its usual harness first,
  except while a reset time Claude stated is still ahead. The chair recognises
  the limit only from a structured row's `recovery.category: quota`; no
  detection code was added.

## Unreleased — session: the Copilot guard no longer suppresses native approval prompts

- `copilot-policy-adapter.sh` printed `{"permissionDecision":"allow"}` whenever
  the policy and secret guards did not object, and on its fail-open paths (jq
  missing, empty input, untranslatable input). Copilot's 1.0.18 changelog says
  an explicit `allow` from a `preToolUse` hook approves the call and skips its
  own approval prompt, so that `allow` suppressed Copilot's native approval
  prompt whenever the guard had no objection; the guard's own `ask` still
  prompted. Shown over ACP on Copilot 1.0.117 for one file write (A/B,
  2026-11-30): with the hook installed it ran unprompted, without hooks Copilot
  sent `session/request_permission`. The adapter now answers only `deny` or
  `ask`, unchanged; otherwise it exits 0 with empty output and Copilot's
  approval flow decides. Fail-open still never blocks a session: a handler's
  output counts only after a clean exit 0 and only when the whole of it is one
  JSON value, and a decision is printed only once its `jq` has finished. Live
  over ACP on Copilot 1.0.117, the fixed hook ran with no output and Copilot
  sent `session/request_permission` for a file write. `tests/test-hooks.sh`
  covers no objection; the empty-input, untranslatable-input, jq-missing,
  mktemp-failure and crashing- or missing-handler paths; handler output that
  is not one JSON value; a cut-off final `jq`; a source check that no
  executable line names an allow decision; and the deny and ask wire forms,
  byte for byte.

## Unreleased — admin 0.5.0, okf 0.4.1, panel 5.1.1, rp 0.6.0, write 1.13.1, session 3.2.0: asha is public; no private project names

- admin 0.5.0: two skills for Corkboard, a small host for many single-folder
  pages ("pins"). `corkboard-create` writes a pin, checks it with Corkboard's
  own checker and previews it locally. `corkboard-pin` pins, updates or unpins
  a folder on a board: it shows what would be published, waits for the
  Keeper's word, and confirms the page answers. Both point at Corkboard's own
  reference for the manifest and client, and name no server, address or path;
  where the board is comes from `CORKBOARD_*` variables or the Keeper.
- `session launch` defaults Claude/Codex workers to structured execution;
  Rooms and other harnesses use terminal panes. `--transport` overrides the
  choice; the dashboard keeps terminal launches. `--turn-timeout` sets every
  structured turn's work deadline (60 to 43200 seconds, default 1,800), with
  native permission waiting excluded. `--max-turns` sets the structured turn
  budget at launch (1 to 100, default 12) and raises it on `resume`.
- Chair permission decisions use `--basis own|keeper`: own-basis allows check
  known request kinds and clean in-project paths, refusing protected locations
  and Codex file changes. Attribution and reasons are retained and listed by
  `session current --kind decisions`; shell effects remain the chair's judgment.
- Turn admission excludes native permission and clarification waits from its
  limit of two working turns and counts them toward a bound of six live turns. A reply
  resumes an existing turn without another capacity check, so working turns
  can then exceed two.
- Codex ignores unknown app-server notifications outside the `item/` and `turn/`
  families while preserving thread checks and failing closed on unknown server
  requests, and rejects the ten known server-request methods arriving without an id;
  `thread/closed`, `thread/deleted`, `thread/archived` or `thread/reverted` for the
  session's own thread only while a turn id is known and no terminal event has been seen still fails the turn at once instead
  of waiting out the turn deadline.
  Regression coverage uses the Codex 0.172.0 schema fixture (87
  notifications, 10 requests); one native structured 0.172.0 turn (no tool use)
  completed through the adapter on 2026-11-29.
- Session rows carry a last reply in `last_said`, shown by `show`, `list` and the side panel. The whole Stop message travels on standard input with `ASHA_HOOK_SAID_STDIN=1`; shared whole-text redaction precedes the 160/240-character excerpt (at most 407 characters).
  The field is schema-established (Claude Code 2.1.332, optional string; Codex 0.172.0 `stop.command.input`, required string or null)
  and forwarding is stub-controller-tested; it was observed live on 2026-11-29 on a Claude Code 2.1.332 terminal Room and on a
  Codex 0.172.0 terminal worker. Copilot, OpenCode and Pi carry none.
- `session read` returns prompt/reply excerpts, timestamps, tool names, counts and truncation metadata; it never extracts tool inputs,
  commands, results or file contents from tool payloads. With an ID it is an operator verb; no ID reads the bound session's own record.
- `session wait` watches `needs-input`, `finished`, `failed`, `ended` or `idle`; exits are 0 matched, 3 timeout, 4 unreachable and 2 error.
  It is level-triggered, checking before sleeping, and read-only: no owner restart, usage refresh, close finalization or durable waiter state.
- The tree is scrubbed of the owner's private projects: campaign, vault,
  character, place, book and private-repository names, and the live play the
  RP gate's examples and fixtures were copied from. The agents' worked
  examples move to one invented setting, and the fixtures are rewritten as
  invented text with the shape each test needs (word count, case,
  punctuation, line positions, a narrative role over 200 characters with the
  same stats). Every invented proper name is absent from the owner's vault,
  its session archives included. Comments cite "a live log" instead of a live
  beat. Plain sequence numbers and session dates in fixtures stay: they name
  nothing. Tests the renaming had weakened are checked against mutants: the
  epithet rule's test fails when the rule is removed, a new canon-index test
  fails when bundle discovery stops climbing after one folder, and the
  projects test again tells a name's first word from the whole name.
- rp 0.6.0: the canon register's documented defaults are a neutral layout
  under `Canon/` (`Canon/Characters/*.md`, `Canon/Places/`, `Canon/Items/`,
  `Canon/Rules/`), where they mirrored one vault's tree, and the write
  reviewers' fallbacks name the project's own canon folders. A project whose
  `Memory/canon-layout.md` names its rows, as the register asks, is
  unaffected; one that relied on an older default adds the rows it needs, or
  the presence lint knows no cast.
- `tests/check-private-names.py` fails when a tracked file's text or path, or
  a commit being pushed, names a private project. Its names come from a local
  config that is never committed: `--config` or `$ASHA_PRIVATE_NAMES` (which
  must exist), else `private-names.conf` in `$ASHA_HOME`, `~/.asha`, or the
  account's own `~/.asha`, so a sandbox-HOME test run still finds it. `name:`
  matches in any case; `term:` (a name that is also a word) as written, in
  capitals or as a lowercase slug (`- name:`, `character:name`, `name.md`);
  `stems:` takes every note and folder name in a folder, `The X` also as `X`;
  `allow:` drops one. Matches extend to `-`, `_`, `%20` and no separator,
  identifiers and URL-encoded paths. A missing folder or dictionary is an
  error, never a smaller check; without any config, as in CI, it reports a
  skip. validate-plugins Test 7 runs it with `--locations` (file and line; a
  path can itself be the hit) and prints nothing of the config when it cannot
  run.
  `--pre-push`, run by the git pre-push hook `tests/hooks/pre-push` (install
  as a copy: `cp tests/hooks/pre-push .git/hooks/pre-push`), checks each pushed
  remote ref name (deletions allowed), annotated-tag messages, and every new
  commit's message, changed paths (renamed, binary and empty files included)
  and added text lines. A commit is new unless `git ls-remote` on the push URL
  lists it (tips not yet fetched fall back to the remote's tracking refs;
  offline, the tracking refs decide), so a new remote or mirror gets the whole
  history checked, and asha's early history refuses that push. The hook runs
  the guard from the checked-out working copy, else origin/master, so pushing
  a fetched branch that is not checked out runs none of its code. Push asha
  with `git push`; `jj git push` runs no git hooks. Day files (`day-NNNN`) and
  bare dates are not names. Not caught: plurals, spelling variants not listed,
  a name wrapped across lines, sentence-case multi-word names, note names that
  are dictionary words unless listed with `term:`, binary file content and the
  content of a tag of a tree or blob. History already pushed is not rewritten.
- `CLAUDE.md` and `AGENTS.md` state the rule.

## Unreleased — write 1.13.0, rp 0.5.8: the Material rules; intimacy-arbiter retired

- write: `intimacy-arbiter` is retired. Nothing called it (no recipe, command
  or agent named it), and its two checks belong to reviewers that judge every
  scene: whether a scene earns its place is the developmental editor's
  scene-necessity question, and heat held to the project's declared level is a
  voice finding in either direction (`prose-analysis` Phase 1b, register
  enforcement). A reinstall per target removes its installed copy: Claude
  prunes the broken link, and a full Codex, Copilot or OpenCode install
  deletes the generated file.
- write, rp: every agent that drafts or judges prose carries a Material
  section. The drafters (`roleplay-gm`, `character-template`, `prose-writer`,
  `outline-architect`) render the material at the register the project sets,
  never softening it to make it comfortable, without moralizing, with a
  world's norms held as its own, and without reading dark subject matter as the
  author's state. The reviewers (`developmental-editor`, `line-editor`,
  `prose-analysis`, `continuity-reviewer`) judge the work against the project's
  declared intent, never subject matter or a character's beliefs by
  themselves, and keep moral comment out of their reports. What a project
  holds (themes, heat level, limits) stays in its voice bible or Tone Anchors.

## Unreleased — session: a standing watch is not background work a close waits on (#151)

- Claude's Stop lists its running or pending background tasks in
  `background_tasks`, and an Artifact live watch is one: a `monitor_ws` task
  with no timeout, labelled `monitor`, armed by a publish and re-armed by
  `--resume` (read from the Claude Code 2.1.319-2.1.325 binaries). Room
  8b455929 published an artifact at 11:18 UTC; its Stops from then on, and
  the first after its resume, carried a count of 1, so Control read `idle
  with 1 background task` and both closes withheld the pointer and ended
  unsaved. The codex task the issue suspected had ended at 06:02 the day
  before. Room 3f92ec57 (2026-10-19) ended the same way with an armed watch
  and no background launch at all. The hook bridge now leaves WebSocket
  monitors (label `monitor` without an MCP `server` or `tool`, or raw
  `monitor_ws`) out of the forwarded count: Claude calls a live-update
  watcher "not activity", and it is a standing subscription, like a session
  cron. An agent's WebSocket Monitor is left out with it; the payload cannot
  tell them apart. Shells (the Monitor tool's command form among them),
  agents, workflows, MCP tasks, MCP monitors and unlabelled entries still
  count, so #141's withholding is unchanged for them. New
  `tests/python/test_session_background_watch.py` drives the real bridge into
  the hub; `tests/test-session-hub-hooks.sh` uses the labels Claude sends.

## Unreleased — skill audit fixes

- code 1.7.1: `verify.py --file PATH` alone kept the standard level, which never
  uses the file, so the file was silently ignored. `--file` now selects the
  quick level, and `--file` with `--full` or `--level standard|full` exits
  non-zero with an error naming the conflict. `/code:verify` and the code README
  say so. New `tests/python/test_code_verify_cli.py` drives the CLI against a
  fake checker.
- write 1.12.4: the novel-state skill's manual initialization block wrote its
  templates with shell redirects, replacing any bible or story file a project
  already had. It now runs `scripts/init_novel_state.py`, the helper
  `/write:init-novel` uses, which creates only missing files and honours its
  project-path argument (checked; no helper change). New
  `tests/python/test_write_novel_state.py` keeps existing files byte for byte,
  runs from another directory and pins the skill text.
- write 1.12.4: revision-pass step 7's old-value proof excluded all of `Work`,
  so a manuscript under `Work/novel` (the novel-state layout) was never
  searched, and it matched the `DECISIONS.md` that step 5 writes. The
  documented command now adds `Work/novel` when it exists, still skips the
  other `Work` notes, `.git` and `.jj`, and excludes every `DECISIONS.md`. New
  `tests/python/test_write_revision_pass.py` runs the documented block on a
  fixture.
- rp 0.5.7: the RP hand-off rule is the one the continuity reviewer's
  `profiled_npc_no_agent` category enforces. The GM writes routine
  profiled-NPC lines itself and spawns the character agent for voice-critical
  moments: confrontation, high-stakes interaction, revelation and first
  appearance in a scene. `/rp:start`'s Orchestration Mode and the
  `roleplay-gm` description, panel tree, authority table, parallel-spawn rule,
  input interpretation, failure table, quality check and reviewer summary
  asked for an agent on every profiled line; they now state the voice-critical
  rule. New `tests/python/test_rp_npc_handoff.py` checks the old wording is
  gone and the rule matches the reviewer's.
- rp 0.5.7: `/rp:end` without `Memory/invariants.md` skipped ratification and
  let canon-writer promote every proposal, against the rule that only
  Keeper-accepted items are promoted. It now still runs the rp-ratifier, which
  skips only the invariant-conflict check, labels each item `unchecked: no
  invariants`, asks the Keeper per item and recommends
  `/rp:extract-invariants`; canon-writer never runs without those decisions.
  New `tests/python/test_rp_end_ratification.py` pins both prompts.
- code 1.7.1: `/code:review` said in one line that its four lenses run in
  parallel or in sequence by harness, and in the next to launch four parallel
  Task agents. It now says the four lenses always run, as parallel Task agents
  where the harness supports subagents and otherwise in sequence. The red-flag
  rows say "all four lenses" with no weaker fallback, the multi-pass row cites
  the `reviewer` contract's "Multi-Pass Review" rule instead of a CLAUDE.md
  rule that does not exist, and the contract is named as the `reviewer` agent,
  the form other commands use, rather than a repository path that does not
  resolve in a user's project.
- session 3.0.1: the memory-maintenance skill said only an explicit
  `/session:save` publishes `activeContext.md` or `decisions.md`. It now names
  both supported routes, each through the same Memory v2 validator: explicit
  `/session:save`, and the Control handoff (`asha control session handoff`,
  used by the project-memory skill). The digest compare-and-swap and the rule
  never to write around the validator are unchanged.
  `learnings_manager.SESSION_PLUGIN_VERSION`, which mirrors the README version
  as the learnings writer's actor, moves with it.
- write 1.12.4: the languagetool skill listed two helper scripts that do not
  exist; its helper list now names only the two in `scripts/`, `check_text.py`
  and `check_file.py`.

## Unreleased — session: a component publisher keeps the pair it replaces (#136)

- #136's observed trial (2026-11-09, the first real `handoff --component` use:
  a workspace published its four nested children) found that nested
  projects often gitignore their Memory v2 pair by design, and a handoff never
  commits, so nothing could restore the pair a publication replaced; the four
  earlier pairs survived only in the session transcript. The project-memory
  skill's nested step and the nested-project section of `docs/session-hub.md`
  now have the publisher, after taking the digests and rereading the pair, copy
  both files byte for byte to a new directory
  `Work/component-preimage-YYYYMMDD-HHMMSS/<component.path>/` under the read's
  `component.acting_root` before publishing, and name every such directory in
  its report. A retry after a refused save copies the pair it rereads to a new
  directory too; no copy overwrites an earlier one, and the writer commits none
  (a parent's `Work/` may be tracked). The component stale-save refusal and the
  operate-control skill point to the step. Text only, per the Keeper's #136
  ruling: Control neither makes nor checks the copy.
- Two tests pin the skill step's order (digests, reread, copy, publish, retry
  copy) and the docs paragraph's; the component refusal test asks for the copy.

## Unreleased — session: Memory writers take the digests before they reread (#136)

- The compare-and-swap protects a Memory draft only when its writer takes the
  digests first and then rereads the pair; a draft built from an earlier read
  replaces another writer's save, and both report published. The skill's
  own-project steps had the order right. The close request read the files
  first and the digests second, the Room contract named `--read` and then the
  publish with no reread, and the skill's nested-project step read only the
  child's digests. Each now takes the digests first (a nested project's with
  `--read --component`), rereads the pair, carries its current content into the
  drafts and, when a save is refused, takes the digests again, rereads and
  merges, never only refreshing the digests. Both stale-save refusals now say
  to reread before retrying, and the worker contract's fallback names the same
  order. Text only, per the Keeper's ruling on the #136 panel; `handoff --read`
  still returns digests only. Sessions launched before this keep their old
  contract until resumed.
- A new test pins the parent-first direction: after a parent's `--component`
  save, the child's own stale save is refused, plain or answering its close;
  the close stays pending, and a retry with fresh digests lands as its close
  save. `docs/session-hub.md` records the Keeper's 2026-11-08 ruling that a
  Codex Room's own-plane save trusts the Room's own agent.

## Unreleased — control: a Codex pointer's Enter waits out Codex's paste detection (#150)

- No Codex terminal close since 2026-10-01 saved (0 of 13), and the chair's
  live probe on 0.162.1 showed the typed pointer sitting unsubmitted in the
  composer. `send_line` sends the text and the Enter as two `send-keys` calls,
  which reached a pty 2.6 ms apart (median of 40; max 12.8). Codex's TUI reads
  fast unbracketed text as a paste burst (`paste_burst.rs`), and an Enter it
  handles within 8 ms of the burst's last character joins the paste as a
  newline (`chat_composer.rs` `handle_submission_with_time`, `reconnect.rs`
  `handle_paste_enter`; 9 ms submits in `chat_composer_enter_tests.rs`; all at
  `rust-v0.162.1`). Applying the flushed paste clears Codex's 120 ms Enter
  window, so only 8 ms applies to this line; the window still holds on other
  paths. For a Codex pane the Enter now follows the text after 0.25 s, twice
  that window, because Codex times each key when it handles it, not when it
  arrives (252-254 ms at the pty, 40 of 40). The Enter is sent even when an interrupt cuts the pause short.
  Other harnesses are unchanged, and nothing more is typed. Not yet verified
  in a live Codex pane.

## Unreleased — control: a moved Claude conversation cannot act as the Room (#149)

- Claude Code can move a Room's conversation to a background session under a
  new ID, and the background host keeps the first Room's environment. Hook
  events from the moved conversation were already refused, but `report`,
  `handoff`, `handoff --read`, `messages` without an ID, `ack-message` and an
  explicit save found their session from the environment alone, so a moved
  conversation could report or publish Memory as another Room.
- Claude Code sets `CLAUDE_CODE_SESSION_ID` in every Bash tool and hook
  process to the conversation's hook `session_id` (changelog 2.1.132; 2.1.319
  computes it at each spawn from the running conversation, after inherited and
  settings variables). On a Claude session these verbs now refuse, before any
  write, when it names another conversation than the generation's binding.
  Without it, before the first binding, on Codex, Copilot and OpenCode, and
  for structured sessions, nothing changes. Hook events keep their own binding
  rules, so `/clear` still rebinds.
- Refused too, until the Keeper rules on rebinding at SessionStart `fork`: a
  moved continuation of the Room's own conversation, whose explicit saves into
  its own project now fail (two such saves recorded on 2026-10-24 would
  have); a `/clear` conversation whose SessionStart hook was lost; and a plain
  shell in the Room's tmux session that inherited another Claude value.

## Unreleased — admin: lunch-money's regex child names its signal and dies with its parent (#144)

- A `--match` search child killed by a signal used to fail as a bare `the
  pattern search failed:`. The message now names the signal, and says when
  the child's own CPU limit (#142) stopped it. The parent's 5 s deadline keeps
  its own message.
- On Linux the child asks for SIGKILL when its parent dies (`PR_SET_PDEATHSIG`
  via ctypes `prctl`) and exits if the parent died before that took hold, so
  an orphaned search ends at once instead of at its 6 s CPU limit. Without
  `prctl` it carries on silently under the CPU limit, which stays the portable
  fallback. Only Linux is tested; SKILL.md says so.

## Unreleased — docs: which closes get the pointer, and why hooks go silent (#147)

- `docs/session-hub.md` promised the pointer line to a session "whose
  activity is unknown". The gate reads the stored observation, so a working
  row with nothing newer for five minutes (shown `unknown`) gets none, and
  should not: its pane may be mid-turn or at a dialog. The text now says the
  pointer goes to an idle session or one never observed, and that a stale
  working row is not typed into; its close reports `working, last event`.
- A project Room (`3b100e2d`) was stored working (shown `unknown`) for 49 h because
  Claude Code moved its conversation to a background session on 2026-10-22
  (`continued-in` record, SessionStart source `fork`, new ID `a818b246`).
  Control binds a generation to its first conversation and rebinds only on
  `clear` or after that conversation ends, so every later hook event was
  refused while its Memory saves still recorded. The binding section now names
  this. The background host kept that Room's environment: an RP
  conversation moved there on 2026-10-28 reported as that Room and could not save
  at its close (#148).

## Unreleased — control: no pointer after the Stop decision delivered the close (#148)

- A close's waiter checked delivery on the row it read before taking the
  session's lock, then re-checked only for an earlier pointer. A Stop hook
  applies the idle observation before it prints and confirms its decision, so
  a waiter reading in between typed the pointer anyway: one stored close
  (`b50c17d8`, 2026-10-30) recorded its pointer 42 ms after the Stop decision
  went out, into a session starting its save turn. The locked re-check now also
  refuses a delivered request and reads the withheld reason (a question, a
  working turn) from the locked row. Left open: a waiter whose read falls
  inside the Stop hook's own tens of milliseconds between observing idle and
  recording delivery still types (a forked probe: 3 of 40 interleavings, from
  28 of 40 before), and a question reported during the tmux ownership check
  is still typed into.

## Unreleased — control: close waits 180 s for a save by default (#148)

- Since 2026-10-01, 21 Claude terminal closes delivered their request and
  still ended unsaved. In 16 the Room took up the request within a second (or,
  once, at its turn's end 55 s in) and was still verifying claims or writing
  drafts when the 60 s default ran out. Successful close saves that drafted
  took a median 17 s from first draft to publication, so those Rooms needed
  roughly 75-150 s. `control.close_wait_seconds` now defaults to 180 (the 600
  cap is unchanged). A close still ends at the first save after its request, so
  the longer default only lengthens closes that never save, which today
  includes every Codex terminal close (0 of 13 delivered since 10-01 saved).
  A foreground `close` that never saves now outlasts a two-minute tool
  timeout: give the call a longer timeout or run it in the background.

## Unreleased — session: the archive delete rule's .trash/ exemption stays in its rm (#145)

- `destructive-delete-archive` excluded any command containing `.trash/`, so
  `rm x.7z; ls ~/.trash/` and `rm x.7z && echo .trash/` deleted an archive
  unchallenged. The exemption now counts only inside the rm segment (an `rm`
  command word, up to the next `|`, `;` or `&`), as `destructive-delete`'s path
  exemptions do; `rm ~/.trash/2026-11-07/x.7z` stays allowed. Accepted
  residual, as for the sibling rule: an archive beside a `.trash/` target in
  the same rm, any other rm segment on the line naming `.trash/`, and
  `.trash/` in non-target text inside the rm segment (a comment, a
  redirection, a substitution) still suppress. The
  rule's reason no longer claims the arm has no path exemption at all.

## Unreleased — control: the close pointer line carries no digit, j or k (#146)

- The one line close types into an idle Claude pane named the request UUID
  (digits) and said "project" (a `j`). In a Claude Code 2.1.319 permission
  dialog a digit picks an option and `j`/`k` move its focus, so the line could
  answer a dialog that opened unseen. It now reads "Asha Control close request:
  read it with `asha control session messages`, save Memory as it says, then
  end your turn." The queued message still names the request, and the Stop
  decision text is unchanged.

## Unreleased — control: a close says when its request never reached the session (#141)

- A Claude Room idle at its prompt with background work still running reads
  working (#99), so close types no pointer and no Stop comes; the close used
  to wait out its deadline and still read `Closed, saved HH:MM UTC` from an
  earlier save. Three of the four stored closes of this kind read saved.
- One predicate (`session_closure.withheld`) names why the pointer is withheld
  (`idle with N background tasks since HH:MM UTC`, however old the Stop;
  `working, last event HH:MM UTC`; `needs input`); the pointer gate reads it
  with the same effect. Where nothing is on its way to the session, dashboard
  `x`, the row (`Closing, likely unsaved: attach`) and a foreground `close`
  (stderr, before it waits) say `Closing, likely unsaved: REASON; attach
  before HH:MM UTC`. Presented closures carry `likely_unsaved`.
- Once the request went out, only a save after it is the close's save, in the
  label and in `closure.saved_at`: `Closed, unsaved (last save MM-DD HH:MM
  UTC)`, or `Closed, unsaved: the request never reached it (REASON; last save
  ...); resume to save` when nothing was delivered or typed (`--force` on a
  pending request included). The save and background-Stop times in these
  labels, and the detail line's `Memory saved` time, are dated unless from
  today. A plain force close, a close at once (D7) and stop keep their labels;
  the deadline kill is unchanged, and nothing new is typed or stored (the
  stored `closure.saved_at` keeps its meaning; only the reported one changes).
- Recovery: `session resume ID --text "save project Memory"`, then close again
  once the row reads saved; attach before the deadline if the background job
  is still wanted.

## Unreleased — control: a Room orphaned by a host reboot stops and resumes (#140)

- A new tmux server numbers panes and sessions from zero, so a Room's recorded
  `$N`/`%N` could name a foreign pane, and stop refused with `room ownership
  mismatch` while resume demanded a stop. For a Room created before the host's
  current boot (`/proc/stat` `btime` against `created_at`), a pane at the
  recorded ID without the Room's pane marker now reads as absent, and so does
  an absent socket file (`error connecting to PATH (No such file or
  directory)`). No tmux server survives a reboot, and none reuses a pane ID.
- A Room created in the current boot keeps the old refusals (`mismatch`,
  `unavailable`): a deleted socket or another `TMUX_TMPDIR` can hide a live
  server while a newer one reuses its IDs, and resuming then would start a
  second harness on the same conversation. A same-boot tmux restart is still
  refused. A pane carrying the Room's marker in another session stays a
  refused mismatch.
- `has_session` and the Room classifier share one `tmux_server_absent`
  predicate.
- `room close --json` reports `killed` (true, false, or null when the kill
  failed and the pane then vanished), `observed_state` and `observed_detail`; a
  hub stop or close that attempted no kill records `Stopped: DETAIL; nothing
  was killed` (or `Closed: …`). No new kill path: every kill still revalidates
  all five ownership facts in one tmux `if-shell`.

## Unreleased — admin 0.4.0: lunch-money skill for review and categorization

- New `admin-lunch-money` skill (`plugins/admin/skills/lunch-money`) and a
  stdlib helper, `scripts/lunch_money.py`, for the Lunch Money v2 REST API
  (`https://api.lunchmoney.dev/v2`, token from `LUNCH_MONEY_TOKEN` exported by
  the secrets wrapper; `secrets.example` carries the placeholder). It reaches
  feature parity with the public pp-lunch-money CLI (Apache-2.0; ideas cited,
  no code vendored) without its local database: every read is live.
- Reads: user, categories, tags, manual and Plaid accounts, crypto,
  transactions (date range, status, category, uncategorized, account and tag
  filters, offset paging), one transaction with children and attachment
  metadata, attachment download URLs, recurring items, the budget summary,
  budget settings and balance history.
- Analyses: category suggestions from the Keeper's reviewed history of the same
  normalized payee; suspected subscriptions (regular cadence, not linked to a
  recurring item); missed bills from the API's missing recurring dates;
  near-duplicate clusters; linear budget burn; changes since a time; stale
  manual balances; net worth at a date by balance-history carry-forward.
- Writes, each a hash-bound, expiring, single-use plan of before and after rows
  bound to the budget account and user the token reaches, applied only after
  the Keeper confirms its hash, refused whole when any row or precondition
  drifted (a drift check immediately before the write; the API has no
  conditional write, so an edit landing between that read and the write is
  overwritten), then verified field by field by re-reading:
  transaction category, tags, review status, notes, payee and linked recurring
  item by id, changes file or payee/notes pattern, and the date by id or
  changes file only (a new payee is one line of at most 140 characters; a date
  more than a week ahead is flagged in the plan; a recurring item, reviewed or
  suggested, must exist at plan and at apply; amount, currency, account and
  metadata stay unchangeable); categorizing that creates any missing category first and
  assigns it in the same plan (a new name colliding with any existing or
  archived category is refused with its id; a failed creation stops before any
  assignment); category and group create and update; tag create and
  update; split and unsplit; group and ungroup; manual and cash transaction
  creation (never applying rules or updating balances); a category's budget
  for one period; a queued Plaid fetch. An uncertain outcome is never retried.
- The client refuses any method and path outside a fixed write allowlist before
  sending, so accounts, balances, balance history and crypto are never written
  and only two writes delete anything: unsplit deletes a split's children and
  ungroup deletes a group transaction. Transaction rules are not supported: the
  public v2 and v1 APIs expose none.
- Unsplit and ungroup plans list every row they delete with all its fields and
  attachments, refuse on any drift in those rows, the restored parent or the
  members, and save every attachment before the `DELETE` (on by default, to
  `${ASHA_HOME:-~/.asha}/lunch-money/attachments/`, created `0700`, or
  `--save-dir`; fetched through a fresh signed link by a separate client that
  sends no token, accepts https only, follows no redirect, times out and stops
  at 10 MiB; written new, 0600, synced). A failed save stops before the `DELETE`; `--no-save-attachments`
  names the files that will be lost in the plan's `attachments_lost`.
- Hardened after an independent review: redirects are never followed, so the
  token reaches only `api.lunchmoney.dev`; API errors are redacted before
  truncation; apply refuses a plan made for another budget account; assigned
  categories and tags are re-checked at apply; categorizing re-checks the
  transactions after creating categories and reports every category seen to
  exist; created transactions are matched one to one on every field; split
  children are sent and verified field by field; an all-account Plaid fetch
  refuses an added account; an incomplete duplicate scan refuses; the replay
  ledger's directory is synced; `--match` runs with a 5-second timeout; names
  compare after Unicode NFKC; subscriptions group by currency; budget burn
  counts spending only through `--as-of`; net worth uses today's balances and
  keeps closed accounts' history; `changed` converts offsets to UTC;
  duplicates compare only within the window; plans and errors carry the
  untrusted-data marker.
- A second review round: a created transaction in a Plaid or another manual
  account never satisfies a planned row; redaction removes the token in any
  case and every piece of it 8 or more characters long, before any truncation
  or lowercasing; categorizing re-checks the categories it just created
  before assigning them, and any failure after a creation returns the
  structured partial result; new ledger and attachment directories are made
  durable; duplicates cluster in near-linear time on dense same-day input
  (20,000 rows in well under a second) with unchanged results.
- A third review round: an attachment save counts only on HTTP 200 with no
  `Content-Range` and a body of exactly the size Lunch Money gives (never
  empty unless it says 0; without a size, a matching `Content-Length` is
  required), else the plan stops before its `DELETE`; every attachment field,
  notes included, is listed, hashed, checked for drift and saved in a
  `<file>.json` sidecar, and a failed save lists any file it left on disk in
  `failed.left_on_disk`; the ledger and attachment directories and all their
  ancestors are synced on every apply; removed rows are confirmed gone by id;
  redaction works inside the result before serialization, so output always
  parses.
- The optional conventions file (`LUNCH_MONEY_CONVENTIONS`, default
  `${ASHA_HOME:-~/.asha}/lunch-money/conventions.md`) is read, never written.
  Lunch Money text is untrusted data; the helper keeps no cache, and its
  replay ledger (`${ASHA_HOME:-~/.asha}/state/lunch-money/`) holds only
  nonces, hashes and timestamps. Its personal data lives under one
  `ASHA_HOME` like the other skills', and a source test keeps the Keeper's
  private tree out of the skill and `secrets.example`.
- The `--match` search child caps its own CPU time (`RLIMIT_CPU`, one second
  past the timeout and never looser than an inherited limit; SIGKILL at the
  limit on Linux) (#142). The parent's timeout stops it only while the parent
  lives: a child whose parent died mid-search had been adopted by init and
  spun at 100% CPU until a restart.
- An attachment's `size` is accepted in either unit (#137). The schema says
  kilobytes and its example reads as bytes, and the Keeper's account has no
  attachment to settle it, so reading bytes alone would make every save, and
  so every unsplit or ungroup of a row with a file, fail if Lunch Money means
  kilobytes. A download now matches exactly as bytes, or as kilobytes (1000 or
  1024 bytes, rounded down or up, never a size between those roundings) only
  when the reply's `Content-Length` matched the body. An empty body now also
  needs a `Content-Length: 0`, since a size of 0 can be a file under 1 KB and a
  cut close-delimited reply arrives empty. HTTP 200 and no `Content-Range` are
  unchanged, so the coarser reading never vouches for a partial body.
- A failed sync of an ancestor directory that is not the Keeper's own now stops
  the plan (#138). Every error there had been passed over, `EIO` included, so
  with a failing `/tmp` sync an unsplit still applied and sent its `DELETE`.
  Only an ancestor that cannot be synced at all is passed over, on `EACCES`,
  `EPERM`, `EINVAL`, `EROFS`, `EBADF` or `ENOTSUP` from opening or syncing it
  (not readable by the Keeper, or a filesystem without directory sync).
- `failed.left_on_disk` lists only the files this save created (#139). It had
  been built from existence checks after the failure, so another save that
  took both names between this one's checks and its exclusive create had its
  sidecar reported as this save's leftover. Each successful exclusive create
  is now recorded as it happens.

## Unreleased — a session publishes a nested project's Memory (#130)

- `asha control session handoff --component PATH` publishes, and
  `handoff --read --component PATH` reads, the Memory of a Memory v2 project
  nested inside the session's own project, so a workspace Room no longer needs
  a session per component (Keeper ruling 2026-11-03, revised the same day: the
  folder structure decides; no `.asha/workspace.json` is read). PATH's real
  path must lie strictly inside the session's own root, at any depth, with no
  hidden folder (name starting with `.`) in that real path below the root, so
  copies under `.trash/` or `.git/` never qualify; only the real path is
  judged, never the spelling. PATH must be its own v2 project and plane with a
  different `project_id`. The root, an ancestor, a sibling and a link out of
  the root are refused, so a child project may write to projects beneath it
  but never up or across; either plane silenced refuses. Publication holds the
  project's directory open (walked from the session's root without following a
  link) and does its lock, journal recovery, journal and both writes through
  it, rechecking authority, the first-authorized `project_id` and that the name
  still leads there before anything is created, under the lock and after both
  writes; a refusal at that commit check restores the directory from its
  journal and publishes nothing, so a rename or replacement mid-publication
  never carries a write out of that directory (`memory_v2.publish_bound`).
  Four accepted limits need a same-user process changing the project's own
  files mid-publication: an interrupted restore into a replaced `Memory/`, a
  replaced lock or `Work/session-state/`, a replaced temporary file, and a
  change after the commit check's last read (docs/session-hub.md). The row is
  recorded under the nested project's `project_id` with `acting_project_id`
  and `destination_project_id` in the receipt, so it never makes the session
  read as saved or answers a close. `--component` refuses `--request` and
  `--outcome`, `--read --component` also refuses the publication options, and
  a bad `--detail` is refused before the write. The explicit-save publisher
  and the single-plane handoff are unchanged. No Git.

## Unreleased — panel 5.1.0, docs bundle: repository docs and panel decisions are OKF concepts (phase three)

- `docs/` is an OKF v0.2 bundle. Every guide carries `title`, `description`,
  `type: guide`, `status: stable`; every proposal carries `type` (proposal,
  study or audit) and `status: deprecated`, delivered proposals being
  historical records; the five that already had frontmatter keep their old
  free-text status as a quoted `outcome`, and the five that had none get an
  `outcome` from their body's Status line. `docs/index.md` declares `okf_version`; the two indexes are
  generated and committed; `docs/log.md` opens the record. validate-plugins
  Test 6 runs the strict gate and `okf_index.py --check` over the committed
  tree, so a document without a description or a stale index fails CI. The
  one broken link (the retired `control-contracts.md`) now points at
  `control.md`. `CLAUDE.md` sends readers to the index first.
- Panel decisions are concepts: `decision.md` opens with `title`,
  `description` (the verdict), `type: panel-decision`, `status: draft`,
  `generated` and `sources`; the new `--ratify <id> ["ruling"]` verb records
  the Keeper's ruling as `status: stable` plus a `verified` entry
  (`human:keeper`) and an optional ruling section, never at completion and
  never derived. A project whose `Work/panels/index.md` declares
  `okf_version` gets `okf_update.py --plugin panel` after each decision and
  ratification.

## Unreleased — rp 0.5.6: the RP readers walk the canon indexes first

- The GM brief carries a canon index: the entries of the vault's generated OKF
  `index.md` files whose titles the Keeper's input or the last three beats
  name, each with its note's path and one-line description, the input's
  matches first, at most twelve. The bundle is the register's `canon_index`
  row (its root `index.md`), else the nearest directory above the entity
  globs holding `.okfconfig`, `.okfignore`, `.okf-0.2.json` or an `index.md`
  declaring `okf_version` (the default character glob's root by default; a live
  register with no entity rows runs discovery). A multi-word title matches in any case; a
  single word only as written (a possessive, "Tobb's", names Tobb); under four
  characters never. The section is an optional piece like a keyed entry,
  admitted after them and before the optional beats, so the older beats fall
  to the budget first and the index after them, never the last beat; dropped,
  it is listed under Not carried. The walk skips hidden directories and the
  bundle's `.okfignore` exclusions, and an entry pointing outside the bundle;
  a `canon_index` row naming no bundle warns; a bundle at the project root
  works. Its lines are left out of the brief's own lines for `via: brief`, so
  a description equal to a note's body line never counts as the GM having
  opened the note. Report: `canon` (`bundle`, `indexes`, `entries`, `matched`,
  `carried`). On a project without a bundle nothing changes. Cost on the live
  vault: the walk and parse of 85 indexes plus matching 1,200 titles against
  the input and three beats adds about 200 ms to a 270 ms brief, a substring
  check running before any regex.
- The GM reads the note a canon index entry names instead of spawning
  world-lookup, which it keeps for a noun the index does not list.
  world-lookup reads each register directory's `index.md` (titles, then
  descriptions, child indexes whose names fit) before any Glob or Grep and
  names the indexes it read in `searched`; timeline-search does the same for
  its vault-side secondary sources (its `Work/rp/` primary sources carry no
  indexes). The canon-layout template gains the optional `canon_index` row.

## Unreleased — okf 0.4.0, rp 0.5.5: the RP writers keep the canon bundle indexed, logged and gated

- `okf_update.py`: a writer hands over the exact paths it created or edited.
  Each path's bundle is the nearest ancestor holding `.okfconfig`, `.okfignore`,
  the learnings marker or an `index.md` that declares `okf_version` (a nested
  directory's generated index marks nothing). Per bundle the tool rewrites the
  generated indexes, appends one `log.md` entry naming the concepts, and runs
  the strict gate; `--json` reports `bundles[].changed` (the index and log
  files to stage), `unbundled`, `excluded`, `reserved`, `other` (attachments
  and notes under hidden directories, which the walker never visits),
  `missing` and `errors`. A missing path, a directory or a malformed `--date`
  refuses the run before anything is written; a malformed concept fails the
  gate by name after the index and log are written, so the record reflects
  what is on disk; an OS or decode error while writing one bundle is reported
  under `errors` with exit 2 and the other bundles still run (indexes written
  before the error stay; a rerun repairs the rest). `--plugin NAME` derives the `asha/<version>` actor from that
  plugin's README (the sole version authority); `--print-actor` exposes it to
  commands.
- `/rp:end` Step 6 resolves `ACTOR` and `NOW` before spawning the canon-writer,
  passes them in the prompt, and hands the promotion report's paths to
  `okf_update.py --plugin rp --verb Canon`; Step 7 stages the changed index and
  log files beside the promoted ones. `--canon-only` includes the record.
- The canon-writer writes `title`, `description`, `type`, `generated {by, at}`
  and `sources` (entries are `resource` mappings, the v0.2 shape) on every
  concept it creates, leaves `description`, `generated`
  and `verified` alone on an edit (ratification confirms a fact, not the
  agent's rendering of it; descriptions are the Keeper's to revise under
  Taxonomy Decision 004), and returns `descriptions_to_review` for notes whose
  subject an edit widened.
- Rotation and the summaries write under `Work/rp/`, outside the canon bundle,
  and `novel-state-updater` writes a book's excluded state directory; neither
  changes. The `okf-bundle` skill gains a "Record a writer's changes" section.

## Unreleased — okf 0.3.0: Obsidian link grammar for vault bundles (phase two tooling)

- `okf_links.py` resolves links in two grammars: standard markdown with
  percent-decoding, and Obsidian wikilinks (`[[Note]]`, `[[Note|alias]]`,
  `[[Note#heading]]`, partial paths, same-directory twins first, attachments
  skipped by a known extension set, code and comments stripped first). A
  basename two notes share is reported as ambiguous unless one twin sits in
  the linking note's own directory, Asha's tie-break; Obsidian's rule for
  duplicate names is undocumented, so the gate reports rather than guesses.
  Links resolve against every note on disk (a path into an excluded note is
  not broken), while only admitted notes are concepts, earn inbound credit or
  can be orphans; excluded twins never make an admitted target ambiguous.
  Reachability is keyed on realpath, so an aliased file (`~/.asha/keeper-voice.md`
  links to `reference/keeper-voice.md`) is reachable through either name.
- `okf_validate.py --links obsidian`, or `.okfconfig` `{"links": "obsidian"}`:
  upstream checks the three conformance errors only and Asha runs the strict
  set itself (field lints through the upstream functions, links and orphans
  through okf_links). The spec's link grammar stops a target at whitespace, so
  a vault whose 1,071 notes carry spaces in their names cannot pass upstream
  strict and this is how it is gated instead. `.okfconfig` may also waive a
  field lint the bundle's own taxonomy owns (`"waive": ["status"]`); the
  verdict names every waiver and the grammar in use.
- Under the obsidian grammar, generated index entries percent-encode their
  targets, so space-named notes are addressable without renaming, and
  `UNLINKABLE` names only `]`; under the standard grammar nothing is encoded
  (the upstream validator decodes nothing) and `UNLINKABLE` keeps naming the
  characters that grammar cannot address. Declare the grammar in `.okfconfig`
  before indexing; a standard-grammar index of a space-named vault cannot be
  followed by either validator.

## Unreleased — okf 0.2.0, asha 3.1.3: ~/.asha becomes one OKF bundle (phase one-b)

- The okf walker follows directory symlinks once each and skips hidden
  directories; `Path.rglob` skipped `~/.asha/reference` and `~/.asha/learnings`
  entirely (a validator run from `~/.asha` saw 182 files and none of the 121
  learnings). A `.okfignore` at the bundle root, one `--exclude` pattern per
  line, scopes every tool; trailing-slash patterns may carry a glob (the first
  draft matched them literally and wrote indexes into the learnings backup,
  repaired and verified against a pre-migration copy). `okf_validate.py` prints
  the excluded set with its verdict and takes `--no-ignore`. The indexer keeps
  the root heading and `okf_version` across bare reruns and declares a version
  with `--okf-version`.
- `~/.asha` is declared a bundle: `title` and `description` frontmatter on the
  six hot identity files and the five reference files (hot identity 15,681 of
  24,576 bytes; operation.md 3,066 of 4,000), `.okfignore` for the runtime
  trees, generated `index.md` at the root and under `reference/`; the module
  validates strict at 138 files, 0 lints. `asha doctor` gains the "OKF bundle
  (~/.asha)" section: strict validate plus index drift, FAIL on either, INFO
  while the root index is not linked yet.
- `asha-reference` walks `~/.asha/index.md` and `reference/index.md` and reads
  one file by its description instead of a hand-maintained table.

## Unreleased — okf 0.1.0, session 3.0.0: the learnings store becomes an OKF v0.2 bundle

Decided in the OKF Room and its panel (2026-10-31,
`Work/panels/2026-10-31--okf-phase-one/decision.md`); mechanism in
`docs/okf.md`.

- New `okf` plugin. `tools/okf_common.py`, `validate.py` and `visualize.py` are
  re-vendored from sniperunder123/okf-knowledge at the full commit
  `cbfb00bc42be73c0756b243029c783ad31406f60` (OKF v0.2) with each upstream
  body's sha256 in its header and asserted by test; the v0.1 copies under
  `plugins/session/tools/` (pin `4d4a0f2` by abbreviated sha, no call site
  since 2026-08-13) are removed. `okf_validate.py` gates the upstream validator:
  an exclude list for harness-owned files, the validated file count checked
  against the admitted set (`0 file(s)` never passes), three Asha lints the
  upstream misses (reachability from the root index, log order, non-mapping
  `verified` entries), and exit 2 reported as "validator unavailable", never a
  pass. `okf_index.py` generates every directory's `index.md` from concept
  descriptions (`--check` reports drift); `okf_log.py` appends newest-first,
  date-grouped entries; `okf_viz.py` runs the visualizer with `</` escaped in
  its inline JSON, which the vendored template did not do. The `okf-bundle`
  skill teaches validate, reindex, log, index-first query and viz; every tool
  takes the bundle root as an argument, with no `okf/` convention.
- **Breaking (on-disk, session 3.0.0):** learnings records gain the OKF v0.2
  families once `tools/migrate_learnings_okf.py` has written `.okf-0.2.json`:
  `title` (the id), `description` (the trigger), `status` mirroring `state`
  (draft, stable, deprecated), `generated {by: asha/<version>, at}`,
  `stale_after` on candidates (last corroboration plus 90 days, so
  corroboration bumps it), and `verified` only after the Keeper's `verify`.
  `evidence`, `state`, `applicability`, `retirement_reason`, `created` and
  `updated` stay as private keys: evidence drives activation, dedup and
  Control's rule order, and OKF's `verified` cannot carry it. Frontmatter stays
  JSON-in-YAML; a record carrying a code point PyYAML or UTF-8 refuses is
  refused before any write, and the legacy writer is byte-for-byte unchanged,
  so the SessionStart render path still needs no PyYAML. Until the marker exists the
  writer keeps the legacy shape, so SessionStart maintenance cannot migrate the
  store a record at a time. Older asha versions read the new records (the
  private keys are unchanged) but rewrite them in the legacy shape; land and
  reinstall together.
- The migration is the Keeper's step, once, after rehearsing on a copy
  (`--root COPY --yes`): it renders and checks every record before touching
  anything, copies the resolved bundle to `<name>.pre-okf-v02-YYYYMMDD` beside
  it and verifies the copy, refuses a pending transition journal, a second
  run, an already-migrated record, an existing backup or symlinked state
  directories, keeps every filename, writes no `verified`, regenerates the
  indexes, starts `log.md`, writes `.stale.json`, and ends by proving the
  SessionStart render byte-identical. Rollback is `mv`. Rehearsed on a copy of
  the live store on 2026-10-31: 120 records, filenames identical, render
  identical, strict validation at zero lints.
- `expire` no longer retires anything (it has not been a lifecycle decision
  since the Keeper's 2026-10-31 ruling): the SessionStart entries call
  `maintain`, which replays a pending journal exactly as before and lists
  candidates stale 90 days after their last corroboration in `.stale.json`.
  `extend --id` gives a stale candidate another 90 days; `retire` is the other
  ruling. `/session:status` shows the stale list.
- The gate is layered strict. Inside the writer, before the transition journal
  is written, a dependency-free per-record check plus a check that the index
  entry parses as one link under the spec's link grammar; a failure writes
  nothing, so journal replay cannot land an unchecked record. The derived
  indexes and `log.md` are written after the journal is cleared and a failure
  there is reported, never a wedge: master refused a bad proposal and so does
  this, where an earlier draft of this change left a journal behind. At `/session:save` (once the marker
  exists) and in `tests/validate-plugins.sh` Test 5 over committed fixture
  twins, the bundle-wide strict run through `okf_validate.py`; Memory
  publication stays independent and the save reports both results.
- `active/index.md` is now a generated OKF index with real links whose
  descriptions carry each learning's trigger; `render-active` is unchanged
  byte for byte (goldens in `tests/python/golden/learnings-v2/`).
  `codebase-historian` reads the root index first.
- Corrections: v2.0.0's "warn-only validate-on-`/save`" lapsed on 2026-08-13
  (b99863b removed the three call sites) and `requirements.txt` claimed a
  PyYAML fallback the manager never had; both now describe the live state.

## Unreleased — rp 0.5.4: the GM waits for its agents; the Room never waits on a GM it has heard from

- `roleplay-gm` gets every character agent's result inside its own run before
  it reports, and its one report is the block set (DRAFT, GM_SPAWN_LOG,
  SOURCE_LOG, SCENE_STATE_DELTA), never a status note; a character agent that
  fails is written in GM voice with the failure on its GM_SPAWN_LOG line. On
  Claude Code a spawn from the GM starts in the background whether or not it
  asks (every GM run of 2026-10-30 shows "Async agent launched" with no
  `run_in_background`), so the GM holds for the result by ending its model
  turn with a line of text, as the GM did on ten live beats; on the next it spent
  its one `SubagentHandback` on "the agent is still running", drafted when
  messaged, and could not deliver.
- `/rp:turn` 3b runs the `turn` command as soon as the GM has reported,
  whatever it says. A report with no blocks is refused and the GM is spawned
  once more with the error; the Room never messages, resumes or re-invokes a
  GM that has reported, and never ends the turn waiting on a second report
  (one Room waited four hours on a notification that never came).
- `rp_gate.py turn` reads a block header with a colon or alone on its line: the
  GM writes `DRAFT` bare, and a sentence before it went into the
  draft, where the lint and the Keeper would have read "my second hand-back
  was rejected" as the beat. Against a live GM transcript (a status handback,
  a refused second handback and a final text carrying the blocks), `--format
  claude-jsonl` takes the final draft with that sentence dropped; a transcript
  that ends on the status note, or on a note with no blocks, is refused.

## Unreleased — rp 0.5.3: two gate fixes that cut turn time

- `/rp:turn` takes the GM's model from `gate.models.gm` on every turn and from
  nowhere else: a header, ruling or memory naming a model, or "the default
  model", no longer overrides it. One live RP Room drafted 49 of a day's 50
  beats on opus from a ruling's "weighted beats keep the default model" while the
  gate said sonnet; sonnet drafts run about 1 min against opus's 8.5.
- The presence lint reads the page: the prose after the beat's heading, not
  the GM's working before it (a PRE-COMMIT block's notes and STATE lines put
  "SABE (offstage)" on a beat Sabe is not in), not a heading, and not the
  Keeper's input echoed as the PC's move. An epithet among the character files
  ("Duke of Salt Herons", "New PC - Tower Novice") matches only whole, so
  its single words ("by the salt", "PC move") are no longer people; role labels (PC, NPC, GM,
  DM) are never names; a common-word name in capitals is skipped where the
  draft also writes it lowercase. Two live beats now lint clean of
  presence (they had 2 and 3 flags; a flagged beat loses its background review,
  about 2.3 min of the Keeper's wait each).
- `rp_gate.py turn` writes the gate's turn file from the GM's final message
  (`/rp:turn` 3b): the five headed blocks in order, each once, KEEPER_INPUT
  from Step 2's input file; a message may open with the draft itself, and a
  sentence before the first header is dropped. It refuses a message with no GM
  block, a block twice or blocks out of order, and writes nothing. `--format
  claude-jsonl` (Claude Code only) reads a task's JSONL output for the GM's
  handback, the last message carrying its blocks (in one live turn a late alert woke the
  GM after its handback, so its final text was not the beat); on Claude Code, 3b passes the GM task's output file this way,
  so the Room never re-emits the message. The Room no longer extracts the
  blocks by hand (once: its own prompt grabbed, then the whole file in a
  heredoc, 1.2 min).

## Unreleased — rp 0.5.2, write 1.12.3: follow-ups to the GM brief

- The continuity reviewer reads the brief as the GM does: `/rp:turn` 3c
  passes `BRIEF_READS`, and a provisional ship keeps the review brief's report
  beside it, so `ship` prints `review_brief_reads` and `pending` each entry's
  `brief_reads` for the background review and its synchronous rerun.
- The quote check takes a plural decision line (`GM DECISIONS / RULINGS`, the
  live logs' own form) as a source, as the brief's decision list does, so a
  quote found on one in a beat is no longer marked `history`; a STATE line or
  source record naming rulings only in the plural stays `history`.
- The Keeper's input gives no quote: a line it repeats whole, or a
  `quote (verified, ...)` line written in it, no longer makes `via: brief`.

## Unreleased — rp 0.5.1, write 1.12.2: the GM brief fits its budget

- The GM brief fits its budget with its keyed entries (a live brief: 107,696 bytes of
  80,000 and none of 13 keyed entries; now 79,098 and 13). A carried beat leaves
  out STATE lines the governing one supersedes; the decision list of beats not
  carried takes `GM DECISIONS / RULINGS` and drops STATE lines and source
  records (`SOURCED`, `SOURCE_LOG`), which cite rulings; a header section below
  the title marked `(history:`, `;`, `,` or `(superseded` is a pointer; only the
  last beat is always carried, the keyed entries go in before the two before it.
  The report's `reads` cuts the brief into parts of at most 40,000 bytes (one
  Read is refused past 25,000 tokens; a brief at the budget is about 33k), which
  `/rp:turn` passes as `BRIEF_READS`; the GM reads them in one message, batches
  independent Reads and Greps, and spawns character agents together when neither
  answers the other. A quote the governing STATE line carries is `via: brief`
  even where it first appears in an earlier STATE line, and only when the line
  that gives it is carried whole, in order, and is not play.
- Tests: 17 new in `test_rp_brief.py` (539 to 556 in the rp suites).

## Unreleased — rp 0.5.0, write 1.12.1, session 2.12.3: faster RP turns

- `pc_change` fires on a real change in the PC (a GM `pc_changed` declaration,
  a label-role change, or a stat moving inside a narrative role), not on every
  rewritten role string. Participant roles are short labels; the STATE line
  carries the ledger. SOURCE_LOG quotes are checked in code against their files
  (`source_quotes`) and carry no line numbers.
- `priced_stake` is declared only when a beat decides, applies, tests or
  changes a price. A beat that rests on a price still cites it, and the
  reviewer treats an uncited price as hard whatever the flag says.
- Background review: a lint-clean consequential first draft ships at once as a
  provisional beat, its review runs on a frozen copy, and the next turn settles
  the verdict before drafting (`ship --provisional`, `settle`, `pending`,
  turn.md Step 1b). A struck beat is replaced by a struck record and its state
  restored under compare-and-swap; state findings are corrected at settle,
  prose findings carry into the next draft. `ship`, `rotate`, `state --refresh`
  and the summaries refuse over a provisional beat. Claude Code only
  (`ASHA_HARNESS=claude`); other harnesses keep synchronous review;
  `turnGate.background: false` turns it off.
- `rp_gate.py brief` builds the GM brief from disk within `turnGate.briefBytes`
  (80000): LIVE_STATE, the header, the Day Plan, the governing STATE line, the
  GM DECISION and RULING lines of beats it drops, recent beats, carried
  findings, and project keyed entries (`keyed-entries.md` beside `log_dir`, or
  the canon register's `keyed_entries` row) whose quotes are verified. A quote
  the brief carried whole counts as opened (`via: brief`). The session plugin's
  RP routing reminder no longer asks for a hand-written scene state, and the
  continuity reviewer reads BRIEF and echoes `review_key`.
- `rp_gate.py session` reports `resume` readiness; `/rp:start resume`
  continues an open session in a fresh Room, which the chair starts at a Day
  Plan boundary (rp README, "Fresh Room at each Day Plan").
- Tests: `test_rp_turn_records.py`, `test_rp_background.py`,
  `test_rp_brief.py`, `test_rp_fresh_room.py` (2260 to 2345 Python tests).

## Unreleased — image 2.2.0: Blender 5.2 tool layer and 3D craft layer

- New `image-blender` skill (`plugins/image/skills/blender/`): the tool layer
  for driving Blender 5.2 LTS from scripts. It covers headless invocation
  (`-b`, `--factory-startup`, `--python-exit-code 1`, options after `--`, the
  `RESULT {json}` line), etiquette (no GUI window, one Blender at a time,
  absolute paths, idempotent scripts, saved copies instead of overwritten
  inputs), render setup
  for Cycles, EEVEE and Workbench, colour management, glTF, FBX, OBJ, USD and
  STL import and export (PLY in the reference), and the checks that prove a run
  worked.
  Modelling and art judgement stay with a craft skill; installing Blender
  stays with the packages layer.
- `scripts/cycles_devices.py` probes the Cycles backends and enables the first
  with a GPU (OptiX, CUDA, HIP, oneAPI, Metal) in the running process, or falls
  back to the CPU; `--require-gpu` makes a missing GPU fail. Under
  `--factory-startup` no compute device is enabled, so a scene set to GPU
  renders on the CPU and exits 0; the skill proves the device from the
  `Path tracing on:` line Cycles logs under `--debug-cycles`.
- `scripts/smoke.py` renders a tiny scene, exports glb, fbx, obj, usd and stl,
  and reads each back, printing one result line and exiting 1 on a failed
  check. It refuses an output directory holding files it did not write. Both
  scripts report a bad option on the result line instead of argparse's exit 2,
  and never match another script's option by prefix.
- Every snippet and script ran headless on 5.2.3. The version-trap table was
  run on 4.5.14 and 5.2.3. The colour table records decoded 8-bit values per
  view transform; both versions gave the same pixels, though no PNG matched
  byte for byte (date and render-time metadata; 5.2 adds colour chunks). Credit: headless conventions
  adapted from scenario-labs/skills `scenario-blender-expert` (MIT, commit
  72b763c).
- `tests/python/test_image_blender.py` covers the scripts' device choice,
  fallback, `--require-gpu` and `--probe-only` paths, option errors, result
  lines and exit codes through a stand-in `bpy`, guards the skill text against
  host paths and one machine's GPU, and runs the smoke test when
  `ASHA_TEST_BLENDER` names a Blender executable. Reinstall a target to pick up
  the new skill.
- New `image-3d-craft` skill (`plugins/image/skills/3d-craft/`): the craft
  layer between `image-blender` and a project's style, for real-time and game
  assets in any style. A lean `SKILL.md` (the brief, stage gates, everyday
  rules, done checks) and six references: modelling (routes, topology, when
  triangles and n-gons are fine, scale, pivots, multi-part assets, measuring
  against a reference), UVs (seams, texel density from the camera, padding,
  overlap, UV2), materials (choosing flat, palette, vertex-colour, PBR or
  unlit; glTF channels and colour spaces; sidedness), lighting and baking,
  budgets (polycount, materials, texture memory, LODs, collision) and Godot
  (export hygiene, import defaults, report, first capture). It loads
  `image-blender` for mechanics and leaves style to the project.
- `scripts/godot_report.gd` reports what Godot imported: surfaces, primitive
  types, LODs, vertex colours, UV2, tangents, materials and overrides,
  collision and bounds.
- Every Blender claim ran on 5.2.3 and every Godot claim on 4.7.2, or cites
  the Godot 4.7 docs, the Blender manual or the glTF 2.0 spec. Findings worth
  knowing: Godot 4.7.2 refuses Draco-compressed glTF, imports `COLOR_0`
  without enabling vertex colour as albedo (the `-vcol` material suffix
  does), and maps Blender's default double-sided materials to Cull Disabled.
  Credit: UV, baking and export checklists adapted from
  omer-metin/skills-for-antigravity `3d-modeling` (Apache-2.0, commit
  e8dcf4e), rewritten.
- `tests/python/test_image_3d_craft.py` guards the skill text (no Blender
  trigger, links and anchors resolve, no persona or host paths) and runs the
  Godot report live when `ASHA_TEST_GODOT` is set.

## Unreleased — struck RP drafts, typed run state and day summaries (rp 0.4.0, write 1.12.0)

- A draft the gate rejects (each draft a rewrite replaces, and a surrender's
  final draft) is kept as a record, never as story. `/rp:turn` runs the new
  `rp_gate.py strike`, which stashes it under `Work/rp/.gate/struck/`; `rotate`
  writes it once, before the beat, into the file that beat goes to, as a folded
  `> [!struck]` callout. Every read range skips it (one with a block inside
  lists `parts`), and the ratifier, canon-writer, `/rp:end` and the search
  agents leave it out. No model call.
- A surrendered draft is struck, no longer appended under
  `## VALIDATOR SURRENDER`; accept-anyway ships it as a beat of its own through
  the ship step. A legacy surrender block is still honoured.
- A session may keep its run state typed, in an optional `run:` block of its
  frontmatter (stats, body, workings, clocks). The GM's delta changes it as
  `run.<section>.<name>` entries, which the lint checks without a model call;
  a clock past its day is a note, never a finding. A campaign without the
  block is unchanged.
- The new `rp_gate.py ship` replaces the GM's hand append and frontmatter edit:
  one replace appends the beat (the new day's Day Plan first) and applies its
  gated delta, so state never lands without its beat. A retry ships once, a
  closed file is refused, and only the frontmatter lines the delta changes are
  rewritten. `state --refresh` copies `run:` into the run state file's
  generated block after a rotation and at `/rp:end`.
- When rotation closes a fiction day, one haiku `timeline-search` call writes
  that day's summary, and `summary --publish` checks it (its `## Day N`
  heading, no beat after the day, a line cited only in a closed file and never
  in a struck draft) and writes `Work/rp/summaries/<campaign>/day-NNNN.md`
  once. `/rp:end` writes only the open day and the session's notes, and
  `summary --stitch` assembles the session summary, with the state at close
  copied from `run:`.

## Unreleased — one RP log file per fiction day (rp 0.4.0, write 1.12.0)

- A campaign whose session frontmatter counts fiction days and names a
  `log_dir` keeps one log file per fiction day, `<log_dir>/day-NNNN.md`.
  Before a beat ships, `/rp:turn` runs the new `rp_gate.py rotate`: when the
  beat ends on a later day it publishes the next day's file with the
  frontmatter and header copied as written, swaps the marker atomically, then
  closes the old file with a footer. Each step is safe to repeat after a crash;
  a closed file is never edited again; a beat on an earlier day stays put,
  flagged. Campaigns without a fiction day, or without `log_dir`, are unchanged.
- The GM and the continuity reviewer read the header, the day's Day Plan and
  the last 20 beats, wherever they fall (`sessionLog.previousBeats`): a day
  that holds 20 beats is read from its last ones only, and a short day tops up
  from the days before. Line ranges come from
  `rp_gate.py session` (`continuity`). `/rp:start` opens or continues the right
  day file through `rotate --start`; `/rp:end` reads `session_files` so its
  summary and ratification cover every day file the session wrote.
- The lint checks the delta's `currentDate` against the anchor's `Scene: Day N`
  (`delta_day_missing`, `delta_day_mismatch`), since that day now picks the
  file, and sends to review a day move the anchor does not confirm or a jump of
  more than 7 days (`delta_day_unanchored`, `delta_day_jump`).
- `rp_gate.py split` plans, read-only, how existing logs would cut into day
  files, lists step-backs, and reports where each old citation would land.
- With no marker, the fallback offers only the newest legacy log. When
  nothing is open but `/rp:end` closed a legacy log that can still rotate,
  `session`'s warning names it, and `/rp:start` loads it with the opening day
  rather than writing that run's first day file by hand.
- Citations name a line only in a closed file (an open file's lines move with
  every frontmatter delta); while a file is open they cite the beat. A run
  reset moves the old run out of `Work/rp/` and starts a fresh `log_dir`.

## Unreleased — RP live state leaves the invariants (rp 0.4.0, write 1.12.0)

- `Memory/invariants.md` now holds static canon only. `/rp:extract-invariants`
  writes no Timeline State, run state, clocks or positions; keeps locked static
  sections verbatim as before; stops before writing when the tool finds live
  state inside KEEPER-LOCKED content (the Keeper retires it), and never edits
  locked text; and checks its own output with `rp_gate.py invariants --strict`.
- The GM and the continuity reviewer read current state from a `LIVE_STATE`
  block: line ranges in the session file's frontmatter and header and in the
  run's state file. `rp_gate.py session` resolves them through the session (the
  marker, then the session's `run_state:` frontmatter or its header's
  ``State: `<path>` § <section>`` line), with no model call and no campaign
  names. `/rp:start` writes `run_state:`.
- `rp_gate.py session` and `check` warn when the invariants carry live state
  or `last_extraction` predates the run's state; the lint line records
  `invariants_warnings`. The new `invariants` subcommand reports both.

## Unreleased — a lighter per-beat RP continuity gate (rp 0.4.0, write 1.12.0)

- `/rp:turn` now lints every draft with `plugins/rp/tools/rp_gate.py`, a
  standard-library check with no model call: one closing Scene/Location/Present
  anchor; named speakers and actors against the scene, the anchor's Present
  list, an arrival on the page or word sent; SCENE_STATE_DELTA keys, and the
  delta's participants and time against the anchor. The continuity reviewer
  runs only when the lint flags something or the beat is consequential
  (priced stake, proposed canon, a PC change, an arrival or departure, a fight
  or capture, `[validate]`). Its routine pass uses haiku; sonnet adjudicates a
  hard violation before a rewrite is spent and reviews the rewrites. Soft
  findings are fixed in the edit pass instead of a rewrite. A routine beat gets
  one rewrite, a consequential one three. A routine, lint-clean beat now costs
  one model call (the GM) instead of two. Policy, caps and models come from an
  optional `turnGate` block in the project's rp mode file; old mode files keep
  working on the defaults.
- `/rp:turn` and `/rp:end` resolve the session file from the `rp-active`
  marker, which `/rp:start` now writes (`session_file:`), instead of from
  `date +%Y-%m-%d`: one session ran seven real days and the date named a new
  file each day. An old empty marker falls back to the newest open session with
  a warning.
- Every gate step appends one line to `Work/rp/_validator_log.jsonl` (`lint`,
  `skipped`, `review`, `adjudicate`, `turn`); the lint writes its own line, so
  a gated beat can no longer go unlogged.
- The continuity reviewer's `live_roleplay` mode gains `pc_authored` (a PC
  action, line or decision beyond the Keeper's input, which it now receives for
  that purpose alone) and `presence` (a character speaking or acting while not
  present), and an `ADJUDICATE` input for the adjudication pass. The GM's
  SOURCE_LOG gains `canon_proposed` and `pc_changed`.

## Unreleased — a killed foreground close no longer orphans its request (#128)

- `asha control session close ID` now starts the dashboard's detached waiter
  before it waits in the foreground. On 2026-10-17 the chair ran the close
  under `timeout 30` with the default 60 s wait: the request was recorded at
  07:20:48 and its only waiter was killed at 07:21:18, before the 07:21:48
  deadline. The worker saved and acknowledged at 07:21:42, but nothing was left
  to finalize, and read-only `show` never reconciles (D6), so the session sat
  `closing` and live until `close --force` at 07:24:55. The detached waiter
  runs `close ID --await-request REQUEST_ID` and only waits out that request,
  so it never opens a request on a stopped, resumed or re-requested session
  (the dashboard's `x` waiter could before). A repeated close joins the pending
  request without a second waiter. A detached waiter's stderr, which went to
  `/dev/null`, now goes to `close-waiters.log` in the Control state directory
  (0600, emptied once past 64 KiB) after a stamped line naming the session and
  request; a log that cannot be written never stops the waiter.

## Unreleased — legacy Room rows leave the ended group (#127)

- A legacy Room row (`transport: room`) whose lifecycle is `ended` and whose
  pane is gone or dead now groups as history instead of ended. Such a row has
  no state past ended and nothing left running, yet it sat in the dashboard's
  ended group with "Ended unreported: check work" indefinitely. `asha control
  session show` now resolves the legacy Rooms `list --all` shows, read-only and
  as the same row, instead of answering "managed session not found"; a hub
  session's own Room stays unlisted and unresolved. `close` is unchanged.

## Unreleased — OpenCode context inside the first system entry

- The OpenCode bridge now appends its context to the first system entry instead
  of pushing a separate one. With an Ollama provider, OpenCode 1.18.34 forwards
  only the first system entry to the model: a sentinel inside it was reported
  and one in a pushed entry was not, with the positions swapped as well. So
  after the previous fix Memory was in every request yet still unseen.
  Reinstall OpenCode to regenerate the bridge.

## Unreleased — OpenCode startup context reaches every request

- The generated OpenCode bridge (`plugins/asha.js`) handed its queued context to
  the first system transform of a session and then dropped it. In OpenCode that
  first transform is an auxiliary request (the session title), so Memory,
  workspace context and recovery hints never reached the agent's own requests,
  and OpenCode rebuilds the system prompt for every request anyway. Startup
  context now rides every request of its session. Turn items (prompt hints,
  policy notes, the idle verification nudge) ride every request until the next
  user message, and are dropped then only once delivered, so a nudge queued at
  idle still reaches the next turn. Diagnosed with a project-level probe plugin
  (first transform: 2 entries with Memory; agent request: 1 entry without).
  Reinstall OpenCode to regenerate the bridge.

## Unreleased — the active learnings budget holds the live set (session 2.12.1)

- The active learnings render budget rises from 3,000 to 4,500 bytes, one
  constant shared by the hook budget and `learnings_manager.py`. The five live
  active learnings total 4,298 bytes; at 3,000 the render had been dropping two
  of them on every harness, silently until the previous change named the
  omission. Claude's operational entry with the live `operation.md` and all five
  learnings is 7,358 bytes, under the 9,500-byte ceiling.

## Unreleased — Claude's operational layer on its own SessionStart entry (session 2.12.0)

- Claude receives `operation.md` and active learnings from a Claude-only
  SessionStart entry, `operational-context.sh`, instead of sharing one hook
  output string with project Memory. Claude Code caps each hook output string at
  10,000 characters, so a mature project's Memory and operational layer together
  no longer fit one entry; separately, each fits under the 9,500-byte ceiling and
  both arrive in full. Codex, Copilot and OpenCode are unchanged: their wrapper
  file carries the layer, and the entry is not rendered for them. Rerun
  `asha install claude` to register the entry; until then the Memory entry
  carries `operation.md` and learnings as separate blocks under the same
  ceiling, naming whichever it has no room for, and `asha doctor` reports the
  unregistered hook. The operational entry runs candidate expiry before it
  renders, so a pending learnings journal is replayed whichever entry Claude
  starts first.

## Unreleased — SessionStart within the hook output cap, visible learnings loss, Codex developer instructions (session 2.11.0)

- SessionStart stays within the hook output cap. Claude Code replaces any hook
  output string over 10,000 characters with a file path and a 2,000-character
  preview it never asks the model to read (since Claude Code 2.1.89). Asha emitted
  Memory, `operation.md` and active learnings as one string, which in mature
  projects passed the cap, so the operational layer and learnings never reached
  Claude. The handler now admits labelled blocks in order within 9,500 bytes
  (which also stays under Codex's 2,500-token hook spill) and names any omitted
  block, with where to read it, at the start of its output.
- Active learnings are never lost silently. A render that drops learnings past
  the 3,000-byte budget names how many it omitted and where they live, and the
  active index uses the same selection. A learnings set that cannot be rendered
  (an invalid record, a pending transition journal) is reported in SessionStart
  and in the file-based operational layer instead of arriving empty. The dead
  re-truncation of rendered learnings in `operational-merge.sh` is gone.
- `asha codex` passes its identity and operational render as
  `-c developer_instructions=...` (a TOML string) instead of
  `model_instructions_file`. The latter replaces Codex's built-in instructions,
  and upstream marks it "STRONGLY DISCOURAGED"; `developer_instructions` adds a
  developer message and keeps them. The cache files under `~/.asha/cache/` are
  unchanged. The value is encoded with `jq --rawfile`, because jq 1.7's raw
  reader (`-Rs`) mangles a multibyte character split across a 4 KiB read. It
  rides a launch argument, so `/proc/PID/cmdline` shows the identity and
  operational text to other local users while the session runs.
- `validate-plugins` Test 2c checks that every `subagent_type` in plugin sources
  names a shipped agent, a harness built-in or a vault-local `character:<name>`
  agent. It flags the dangling `rp-invariants-extractor` spawn that 13ae833
  fixed.
- Docs: the persona seam rows in `CLAUDE.md`, `INSTALLER.md`, `README.md` and
  `docs/harness-enforcement.md` (whose Persona row was stale for all four
  harnesses), the capability registry, and the learnings section of
  `docs/memory-architecture.md` ("activation measures recurrence, not effect").

## Unreleased — bulk-owner walk indexes, dependency plans, GitHub CLI foundation, standalone reuse (session 2.10.0, code 1.7.0)

- Bulk owner start and stop (#122): `session list` and `session admission
  resume` walk sessions through one partial index each, in global
  `(created_at, session_id)` order: `managed_session_runnable` (not stopped,
  failed, uncertain or budget-exhausted) and `managed_session_stopping`
  (pending stop intent). Each page resumes with one row-value range seek,
  `(created_at, session_id) > (?, ?)`, so query work grows linearly with the
  rows in that walk's index and settled history is never read; the old OR
  keyset re-sorted the remaining rows on every page (173k / 645k / 2.49M
  SQLite VM steps for 1k / 2k / 4k tied running rows). Each walk's predicate
  repeats its index's WHERE, and a unary plus keeps the state terms off
  `managed_session_state`. An existing database gains both indexes on its next
  write open (a structured launch, `asha control session create` or `session
  init`); no schema migration.
- Memory architecture guide (#123): Codex renders the shared hooks to an
  installer-owned `hooks.json`, recorded in the generated-artifact ledger; its
  native `config.toml` keeps only the hooks feature flag and hash-bound hook
  trust, which install reads and never writes.

- `asha capabilities plan <id>` (#124): a read-only dependency plan for one
  explicitly named broker capability (`asha.capability-plan.v1`). The broker
  registry is the only dependency authority: `process.capability_ids` plus an
  optional typed `dependencies` list (`requires`/`optional`, conditions
  `always` or `command-missing`). Loading fails closed on unknown targets,
  duplicates and cycles, inactive edges included; overrides cannot change
  edges. The plan reports declared support apart from unverified availability,
  configuration presence (never values; presence is not authentication),
  prerequisites, missing items, approvals, blockers and fallback, with each
  aggregated item labelled required, conditional or optional exactly as the
  blocker lists are. `--probe` looks at most 16 commands up on `PATH`,
  root-first (edges below an inactive node read `skipped`), and never runs
  them; a missing required command reads `needs-foundation`. The plan writes nothing,
  telemetry included. `process route` is unchanged and `capabilities match`
  changes only for tasks naming GitHub, which now also select `github-cli`
  (a fixture pins 18 tasks on four harnesses against 562869a0). Broker error
  JSON gains an optional `details` object.
- `code-github-cli` (#125): a portable, MCP-free GitHub CLI foundation skill.
  Bounded repository, issue, PR, review, Actions and release reads; explicit
  draft PRs, comments and review requests; merge, approval, ready-for-review
  and release creation need separate authorization. It checks authentication
  without displaying credentials, pins every authentication check to the
  target host (`gh auth status --hostname HOST`, never unscoped), takes hosts
  only from the user, limits pushes to the pull request's own branch, and
  leaves setup, login and persistent configuration to explicit approval
  (`references/setup.md`). Body, comment, review and asset reads apply `--jq`
  budgets (bodies 4,000 characters, the last 20 comments at 2,000, the last 10
  reviews at 1,000, 30 line comments per page for at most three pages, 20
  asset names) and report totals so cuts are visible; the tests run every
  budget through jq against oversized fixtures. Every documented
  command, flag and JSON field is checked against a gh 2.45.0 fixture
  (`tests/fixtures/record-gh-cli-fixture.py` regenerates it).
  `/code:issue-loop` cites it only for gh discovery, setup and authentication;
  the loop stays draft-only and never merges. The broker registry gains
  `github-cli` and its conditional `github-cli-setup` foundation.
- `asha standalone list|export|validate` (#126) and
  [docs/standalone-reuse.md](docs/standalone-reuse.md): a component matrix
  (`lib/standalone-components.json`) of standalone-safe (`verify-tool`,
  `github-cli-skill`, `find-skills-inspector`), adapter-required
  (`debugger-guidance`, `code-verify-command`) and Asha-runtime components.
  Export reads Git objects at an explicit revision, keeps repository-relative
  paths and modes, refuses runtime components, links, directories, submodules,
  `.git` or control-character paths, partial clones and non-empty outputs, and
  writes `PROVENANCE.json` (commit, blob ids, SHA-256) and `STANDALONE.md`
  (dependencies, approvals, limitations, licence and the obra/superpowers MIT
  attribution). Validation checks integrity and dependencies without running
  exported code, refuses records with unexpected fields, never follows links
  and turns I/O errors into problems. `--source` with a required
  `--trusted-ref` makes the commit prove reachability from that ref (replace
  refs ignored) and binds every file, the component records (closure, order,
  flags) and the notice to it.
  `--smoke` requires that check, then runs the source's verified Git bytes,
  not the export's files, with this checkout's smoke commands under
  `python3 -I -B` in a throwaway directory with only `PATH`, `HOME`, `TMPDIR`
  and `LANG`. That isolates the working directory, HOME and environment only,
  not operating-system containment: run `--smoke` only when you trust the
  exported Python. A hollow record (no requested component or no files) is
  refused rather than verified with nothing tested.
- `/code:verify` and the Code README no longer claim a `verify.yaml`: the
  engine reads no configuration file.
- After landing: run `asha control session init` (or any structured launch)
  once so an existing Control database gains the two walk indexes, and check
  `sqlite_master`; reinstall each harness (`asha install <target>`) to mount
  `code-github-cli` and refresh the rendered capability-broker agent and
  issue-loop/verify command skills.

## Unreleased — post-subtraction parity fixes (session 2.9.3)

- Structured owners start in an isolated interpreter (parity P1): `python3 -B
  -I -c` with a bootstrap that imports Control only from the checkout's
  `lib/`, the router's pattern, instead of `python -m lib.control.sessions`.
  The caller's `PYTHON*` startup variables are scrubbed from the owner's
  environment, and so from its harness. A `PYTHONPATH` pointing into a
  project a sandboxed agent can write no longer runs that project's code in
  the owner, which holds the operator's authority outside the sandbox.
  `tests/test-control.sh` (router import isolation) now runs in
  `tests/run-tests.sh` as Suite 26.
- A bulk owner start (`session list`, `session admission resume`) walks
  every eligible session in bounded keyset pages instead of the first 100,
  so sessions behind a page of live owners or launch backoffs are started,
  and stop intent completes for every ownerless session (parity P2).
- `harnesses/capabilities.json`, `CLAUDE.md` and `README.md` name Codex's
  owned `hooks.json` as its hook surface; native `config.toml` keeps only the
  hooks feature flag and hook trust (parity P3). A new install contract test
  fails when a declared hook or guardrail surface is not a file the adapter
  writes.
- Current guidance no longer offers retired workflows (parity P4):
  `INSTALLER.md` drops `asha task`, its `jj` requirement and `--pr`/`--issue`
  modes; the Session README drops legacy-store migration and the migration
  completion marker; `session quiesce` no longer claims to stop a scheduler;
  Control doctor's `gh` probe no longer names task source modes.
- After landing: restart any long-running `asha control` dashboard so its
  owner starts use the new bootstrap. No harness reinstall is needed; no
  installed primitive changed.

## Unreleased — subtraction N1: structured owners start on demand; the supervisor retires (session 2.9.2)

- The `asha-supervisor` daemon is gone (Keeper value call N1, 2026-10-07): its
  five-second sweep, flock, `supervisor.json` status, systemd unit renderer and
  installer, and `asha control supervisor ...` (now a refusal that prints how to
  remove an installed unit; `supervisor run` exits 0 so an installed unit stops
  instead of restarting). Session tracking (hub records, Room tmux identity and
  markers, hook-driven status) is unchanged.
- A structured owner starts, detached, where work is queued: a structured
  launch, `session create|send|answer|resume`, a structured close request, the
  dashboard's send, answer and resume, and `session admission resume`. It
  inherits the caller's environment (so its `PATH` finds the harness) without
  tmux, Room, hub-session and managed-actor fields.
- The launch reservation admits one of racing starts. An owner keeps custody
  while its input is runnable, waits for the managed turn limit instead of
  exiting, and gives custody back in the same transaction that finds no input,
  so input queued as it retires is never stranded.
- An owner lost to a crash or reboot restarts on the next operator `session
  show` of that session or `session list`; the new owner reconciles a turn left
  running to `uncertain`. Worker and managed-actor reads never start owners, nor
  does the dashboard refresh. A session waiting for its owner reads
  `waiting_on: owner` (was `supervisor`).
- Runtime admission moved to `asha control session admission
  {status|pause|drain|resume|stop}`. Control's doctor keeps its advisory
  `supervisor-service` probe, which now only reports a leftover unit.
- After landing: remove the installed unit (`systemctl --user disable --now
  asha-supervisor.service`, delete the unit file, `systemctl --user
  daemon-reload`); optionally delete `supervisor.lock`, `supervisor.json` and
  any `supervisor.log` beneath `~/.asha/state/control/`. Reinstall harness
  targets for the skill text.

## Unreleased — subtraction B6a: plugin tools trust the local user (session 2.9.1, asha 3.1.2, admin 0.3.2)

- Plugin tools no longer defend Asha's files against same-user tampering
  (Keeper threat model, 2026-10-05). A project reached through a symlinked
  directory (for example `~/Code` on another disk) now publishes Memory,
  saves and recovers in its real tree instead of refusing every write.
  Memory and draft reads ignore link counts and the file owner.
- Opt-in broker telemetry appends through a symlinked events file.
- The find-skills store and the installer follow links you made for the
  imported lockfile, a skill directory, the backup root and the `.mounts`
  adapters. A symlink inside an imported skill's own tree still blocks its
  mount, and upstream symlinks still block an import.
- The Proton Mail replay ledger is created private (0700 directory, 0600
  files) and an existing ledger with broader modes no longer blocks a send,
  move or delete.
- `verify-pass-complete.sh` honours a symlinked pass declaration; an empty
  proof removes the link and never its target.
- Kept: `secure_path`'s refusal of symlinks below a project root, home as a
  refused project root, and the FIFO and size guards on every read.

## Unreleased — subtraction B5: the managed-session runtime trusts the local user

- The actor-to-owner request socket no longer reads peer credentials, a peer
  pidfd or process ancestry on either end, and the client no longer re-checks
  the endpoint's mode and owner (Keeper threat model, 2026-10-05). The owner
  still creates the endpoint 0600 in a private directory, never replaces an
  existing listener, accepts only `ask`, and binds each request to its session,
  generation and running turn. Managed sessions no longer need kernel
  `SO_PEERPIDFD` support; `asha control session doctor` drops its `actor_ipc`
  probe and Control's doctor no longer reports it.
- The session operator refusal decides by environment label alone: managed
  actor labels, the worker profile and non-chair sessions on a sandboxed
  harness. The walk that refused any caller descending from a live managed
  owner, and failed closed when a process tree could not be read, is gone; so
  is the experience refusal that walked every open worker pane and refused all
  experience operator actions when one pane's ownership was unreadable.
- Managed-owner anchors rest on the retained process identity; the `/proc` uid
  comparison is gone. Experience report and evidence reads keep their
  no-follow walk, size bound and secret exclusion and drop the owner and
  link-count checks.
- A test pins the Codex actor tool's operation set to exactly `ask`.
- After landing: restart the supervisor once; it loads `session_ipc`,
  `sessions` and `session_store`.

## Unreleased — subtraction N3: workspace knowledge, promotion, work-item and worktree tools removed (session 2.9.0)

- `asha workspace knowledge|promote|work-item|worktree` and their cores
  (`workspace_knowledge.py`, `workspace_workitems.py`, `workspace_worktree.py`)
  are removed with their tests (Keeper value call N3, 2026-10-07): about 3,700
  production and 1,700 test lines. The old nouns refuse by name with exit 2;
  `asha workspace status|init|discover|doctor` remain.
- Existing `knowledge/` folders are untouched and stay ordinary Markdown.
  Workspace init still creates the manifest's shared root, now empty (no
  README, index or `.asha-owned.json`), and keeps it in the ignore policy; the
  generated `AGENTS.md` no longer names a knowledge index or promotion. Doctor
  no longer lints or repairs that folder and its report drops
  `promotion_available`. The manifest's `shared_root`, `docs` and
  `promotion_mode` fields still parse.
- Workspace init and `doctor --fix` now roll back their writes when the
  private-root ignore probe fails; the rollback called a helper that did not
  exist and raised instead.
- The shared credential patterns (`secret_patterns.py`, #118) stay; recovery
  snapshots are now their only caller.

## Unreleased — subtraction N2: session experience capture retires (session 2.8.0)

- Session experience capture, review, adoption, dispositions and statistics are
  deleted with their CLI, `asha control session experience`, which now refuses
  by name (Keeper ruling, 2026-10-07: 68 captures, 1 review, 0 adoptions).
  About 2,000 production and 2,100 test lines are removed.
- Worker briefs and close requests no longer carry the assessment instruction,
  a finished report no longer issues an assessment request, and a
  `session_experience` default in `~/.asha/config.json` is ignored. The
  structured `--result-contract asha.session-result.v1` envelope, the native
  review gate, the supervisor's review sweep, the `session-experience` doctor
  probe and capabilities, and the five Codex rules that allowed experience reads
  outside the sandbox are gone.
- For one release `session report` and `session handoff` accept and ignore
  `--experience-file`, `--experience-ref`, `--supersedes` and `--key`, so
  workers briefed before this change still report.
- Records already captured stay in the Control database's `hub_experience*`
  tables; nothing reads, writes or deletes them.
- Selected guidance (`session_guidance`, its `hub_guidance_exposures` table and
  `--learning`/`--no-learning`) and the learnings system are unchanged.
- `/session:save` drops its experience steps; `docs/session-experience.md` is
  removed; the session hub, harness enforcement and memory architecture guides
  record the retirement.
- After landing: run `asha install codex` to re-render the Codex rules without
  the experience allows, and restart the supervisor to unload the review sweep.

## Unreleased — subtraction B7: one Room backend, one-shot migrations retire (session 2.7.0)

- SQLite is the only Room registry. A fresh home no longer starts on JSON Room
  files: `asha control session init` or the first `asha room open` creates the
  Control database, and a home without one lists no Rooms. Backend selection
  (`registry_backend.py`), the registry writer guards (`registry_guards.py`:
  `mutation_guard`, `legacy_mutation_guard` and the migration flock taken on
  every hub write) and the separate SQLite Room subclass are deleted. A
  database activated by the retired staging keeps its guard triggers, inert
  while its active marker row stays; nothing deletes that row.
- `asha migrate`, the one-shot move to the single `~/.asha` root, is retired
  and refuses by name with exit 2. Its load_config gate (the refusal of a
  pre-consolidation `~/.local/state/asha` layout) and the doctor's `migration`
  probe go with it. `asha control session migrate`, the SQLite schema upgrade,
  is unchanged.
- The reviewed v1-to-v2 Memory migration is retired: `/session:consolidate`
  and the learning manager's `migrate-plan`, `migrate-amend` and
  `migrate-apply` verbs, journals, receipts and marker. Initialization still
  refuses a published file that is not valid v2; rewrite it in the v2 format
  first. Legacy files and `Work/memory-migration/` reviews and backups stay in
  place, and that directory stays ignored. The installer no longer inventories
  v1 learning stores, and the doctor's oversized-decisions warning now says to
  trim the file before `/session:save`.
- The learning manager follows links inside the learnings bundle and no longer
  checks a symlinked bundle target's owner (threat model, 2026-10-05); a
  symlinked bundle root such as a dotfiles link keeps working.
- After landing: run `asha install <target>` for each installed harness to
  prune the retired command, and restart the supervisor once
  (`systemctl --user restart asha-supervisor`), which has `registry_guards`
  loaded.

## Unreleased — subtraction B3 and N9: the session preview goes, the socket reaper moves to the tests

- The dashboard's live session preview is deleted (Keeper ruling N9,
  2026-10-07): the side panel and the narrow full-width detail show the
  selected session's facts only, `PgUp`/`PgDn` scroll nothing, and Control
  never captures a pane or reads tmux hooks for display.
  `control.session_preview` is accepted and ignored for one release.
- `asha control doctor`'s tmux probe runs on a private socket in a temporary
  directory, so it leaves no socket file behind; the tmux socket reaper is now
  a test fixture.

## Unreleased — subtraction B6b: the Codex installer trusts the local user

- The Codex installer no longer defends `~/.codex` and `~/.asha` against
  same-user tampering (Keeper threat model, 2026-10-05): its ancestor-owner,
  writable-ancestor, link-count and inode-identity checks are gone, with the
  `umask go-w` they needed. A 0775 directory above Codex's files no longer
  refuses install, the doctor or the drift check, and a symlinked or
  hard-linked `config.toml` (dotfiles) is read instead of refused.
- `config.toml` is still never written. Install still refuses one that is not
  a regular file, does not parse, or gives `features`, `hooks` or
  `features.hooks` the wrong type; uninstall no longer reads it.
- The legacy inline-hook classifier is gone. Inline hooks that installs before
  the JSON form fenced between `asha:start` and `asha:end` lines are no longer
  detected: delete such a block from `config.toml` by hand, or Codex registers
  those hooks as well as `hooks.json`.
- Codex `hooks.json` is owned through the generated-artifact ledger like every
  other generated file: identical bytes are adopted, `--force` replaces a
  foreign, modified or symlinked file, and uninstall keeps a modified one with
  a warning instead of failing.
- `install --bin` and `--default` no longer run the launcher routing
  preflight. The dispatcher, the shims and the default are written whether or
  not an adapter in the same run failed and whatever other links point at the
  dispatcher; the run still exits nonzero for a failed adapter. Retargeting a
  symlink still needs `--force`, and a foreign real file is never replaced.
- Generated-artifact staging (Codex, Copilot, OpenCode) uses a `mktemp` file
  instead of the guessable `${TMPDIR:-/tmp}/asha-artifacts-<h>-<pid>.jsonl`,
  and the ledger's write steps return their failure to conditional callers.
- No reinstall is needed: the rendered `hooks.json` bytes and their ledger
  rows are unchanged.

## Unreleased — subtraction L-b: the initiative engine, asha task and L3 staging retire (session 2.6.0)

- The legacy initiative engine (`lib/control/orchestration/`), the `asha task`
  substrate (jj task workspaces, tmux task runs, creation journals, the legacy
  TUI) and the one-shot SQLite staging, activation and rollback machinery are
  deleted (Keeper ruling K1, 2026-10-05): about 53,900 production and 61,300
  test lines. Nothing migrates, deletes or resumes their records.
- Their evidence stays in place. `asha initiative list|show [--json]` reads the
  retired initiatives read-only, and `asha initiative export` writes every row
  of the Control database's `records` table as JSON Lines with its stored
  payload and digest. Every other `asha initiative` verb is refused.
- `asha task` and `asha trigger` refuse by name; `asha control event`,
  `asha control --initiatives`, `asha control registry` and the dashboard's `G`
  key are gone. Control's doctor moves to `asha control doctor` without the
  task-plane probes. The cockpit opens the chair beside the session dashboard.
- The supervisor no longer runs an initiative tick: every 5 s it starts owners
  for structured sessions with work, and it ignores the `orchestration` config
  block. The Codex actor tool exposes only `ask`. Structured sessions no longer
  bind to initiatives; one still bound is stopped. The `danger-full-access`
  coordinator posture, the hub bridge's legacy `control event` branch and the
  two coordinator policy rules are gone.
- A dashboard prompt now repaints the dashboard's own live view behind it
  instead of the retired legacy tree.
- `control.workspace_trust` and `control.workspace_root` still parse; a
  group-writable `ASHA_HOME` no longer refuses `asha migrate`.
- The `orchestrate-initiative` skill, the operate-control advanced-workflow
  reference, `docs/orchestration.md` and `docs/control-contracts.md` are
  removed; `docs/control.md` now covers Rooms, the doctor, the cockpit, the
  state layout and the retired evidence.
- After landing: restart the supervisor once to unload the engine, and run
  `asha install <target>` for each installed harness to prune the retired
  skill's link.

## Unreleased — subtraction L-a1: live infrastructure leaves the engine (session 2.5.1)

- The supervisor, the project index and the helpers live Control uses moved
  out of `lib/control/orchestration/` (`supervisor_service.py`, `projects.py`,
  `text.py`, `tmux.py`, `session_store.py`), so the dashboard, Rooms, sessions
  and `supervisor status` no longer load the initiative engine. The unit's
  `asha control supervisor run` is unchanged and needs no reinstall; restart
  the supervisor once to load the moved code.
- The supervisor lock follows a symlink and no longer re-checks its inode
  during observation (Keeper threat model, 2026-10-05). The flock and the
  process-identity checks before any signal still decide.
- A malformed `orchestration` block in `~/.asha/config.json` now refuses only
  `supervisor run`, which still reads its tick interval there (and `start`,
  which reports that run's exit). The other supervisor verbs, session launch
  and `session quiesce` no longer parse it.
- `asha control projects [--root DIR]... [--depth N] [--match TEXT] [--json]`
  lists the projects a session can launch in, with the same JSON as `asha
  initiative projects`; the `operate-control` skill now resolves projects
  through it.

## Unreleased — subtraction B1: storage core trusts the local user

- Control's shared storage helpers in `config.py`, `store.py` and
  `database.py` no longer defend Asha's private state against same-user
  tampering (Keeper threat model, 2026-10-05): the writable-ancestor,
  owner, mode, link-count and symlink-swap checks and `_inspect_file`,
  `_inspect_sidecars` and `_verify_identity` are gone, removing the #115 and
  #116 failure class from every config load and database open. Regular-file
  and FIFO guards and private 0700 creation remain.

## Unreleased — supervisor restart replaces the supervisor (#121)

- `systemctl --user restart asha-supervisor` left the old supervisor running
  and the unit inactive. `bin/asha` forked the Python supervisor beneath its
  shell, so the unit's main process was the shell, and `KillMode=process`
  signals only that process. The old supervisor kept the lock, the new start
  printed "already running" and exited 0. `asha control supervisor run` now
  replaces the launcher shell with the supervisor. `KillMode=process` stays,
  so session owners still survive a restart. The unit is unchanged and needs
  no reinstall, but a supervisor started before this change still runs under
  the old shell: stop it once with `systemctl --user kill asha-supervisor`,
  then `systemctl --user start asha-supervisor`.

## Unreleased — subtraction B2: two-axis session status (session 2.5.0)

- A hub session row keeps two separate axes: `observed` (native hooks and tmux
  liveness: `launched`, `working`, `waiting`, `ended`, `unknown`) and `report`
  (explicit reports: `needs-input` or `finished`). Neither writes the other, so
  a hook can no longer erase a report and a report no longer changes what the
  hooks saw. The dashboard words are unchanged: a finished report whose turn
  still runs reads `Working: reported finished`.
- A close terminates at once (D7) only when a turn-ending Stop emitted after
  the finished report shows the turn ended. A Stop from before the report that
  arrives late, and a turn woken without a prompt (a background notification),
  no longer let a close kill the running turn. Copilot, which has no turn-end
  hook, always asks and waits; its finished report reads finished once quiet.
- A new session reads `Starting` until its first native event instead of
  `Inspect session`; a Claude or Codex session still silent after 90 s reads
  `Hooks not reporting: attach` with the silent minutes.
- Reports, handoffs and message reads take their session from the environment
  only; the Room-marker and process-ancestry proof is gone (it refused
  legitimate Stops and Codex reports, #112). Generation and lifecycle fences
  still refuse a stale or closed session.
- A SessionStart rebinds a session's native conversation only when its payload
  source is `clear`, or after the bound conversation ended, so a nested
  `claude -p` in the pane cannot take it over. The hook bridge forwards the
  source.
- A bridge timeout is recorded in the loss log only; the late Stop delivery
  (#110) is retired. Removed the unreachable approval glyph and count.
- Codex's rendered `rules/asha.rules` explains the report/handoff allow rule
  differently; run `asha install codex` to refresh it. Other targets need no
  reinstall: hooks run the same handlers.

## Unreleased — subtraction B0: hazards and sandbox holes (session 2.4.0)

- Hooks no longer execute files inside the project tree, which a sandboxed
  agent can write and which hooks then ran outside its sandbox. Removed the
  project `.asha/.venv/bin/python3` preference (handlers use the system
  `python3`) and the project-local `.asha/style-audit` post-tool nudge with
  its Copilot next-prompt queue and four capability entries. No project used
  either. No reinstall is needed: every installed hook calls the same
  handlers as before.
- `asha control session launch`, `send`, `stop`, `close`, `resume` and the
  other operator verbs refuse a worker-profile session on any harness and a
  non-chair session on a sandboxed harness, such as a Codex Room (Keeper
  ruling K4). The chair keeps them on every harness; a Codex chair reaches
  them through a sandbox escalation the Keeper approves. Claude, Copilot and
  OpenCode Rooms and the operator's own terminal keep them too. `asha room
  open|close`, initiative operator actions, chair messages and authority
  grants share the refusal.
- The ambiguous-colocation refusal in `asha task start` no longer tells the
  operator to delete `control.sqlite3`. Under the SQLite backend the intent's
  path was the whole Control database; the message now names the
  `repository-inits` record and says no Control command clears it.
- Doctor and drift-check name the remaining `PostToolUse` seam "recovery"
  rather than "style".

## Unreleased — structured Codex workers start, finish and report (#120)

- Structured Codex sessions failed in a tenth of a second: their owners run
  under the supervisor service, whose fixed `PATH` has no asdf or npm `codex`,
  so the launcher exited 127 before app-server started. `asha control
  supervisor install` now pins `ASHA_CLAUDE_CMD` and `ASHA_CODEX_CMD` beside
  `ASHA_JJ`, resolved in the installing shell. Rerun it to rewrite the unit;
  existing units keep failing until then.
- A finished Codex session's result is its final answer. Codex streams text as
  per-token deltas and its completion had no summary, so the result read as
  the last token (often ".") and hid the worker's own report.
- A provider that exits without a terminal result now names its exit status or
  signal in the session's failure and recovery record. stderr is still never
  retained.
- Probed on Codex 0.160.0 with the installer's pinned `asha` allow rules: a
  structured Codex worker's plain `asha control session report`, `handoff
  --read`, `handoff` publication and `handoff --outcome no-durable-update` all
  reach Control from inside the sandbox, so `asha_control` gains no handoff.

## Unreleased — skill authoring hygiene (security 1.0.1, session 2.3.2, write 1.11.1; #119)

- Every asha skill description now says when to use the skill. Eight of the
  24 lacked a "Use ..." sentence and gained one drawn from the description or
  the skill's own "When to Use" list: `security-security-review`,
  `session-skill-creator`, `session-project-memory`, `write-book-export`,
  `write-inline-review`, `write-languagetool`, `write-novel-state` and
  `write-style-analyzer`. No description changes meaning.
- `security-security-review` moves its triggers from `metadata.triggers`,
  which nothing reads, into its description.
- `./tests/validate-plugins.sh` Test 2h rejects a skill whose description is
  not a string or has no sentence starting "Use" or "Triggers on"; Test 2f
  proves it fails closed.
- `session-skill-creator` keeps its vendored Apache-2.0 body as written and
  records asha practice in paragraphs marked "asha addition", which win where
  they conflict: descriptions use "Use when ..."; second person is acceptable;
  plugin skill names are `<namespace>-<directory>`; and asha installs skills by
  symlink, so the zip-packaging step does not apply.
- `init_skill.py --path plugins/<plugin>/skills` declares
  `name: <namespace>-<skill-name>` from `namespaces.json`, and its template
  description is a quoted string with a "Use when" placeholder (it was a YAML
  flow sequence), so a new plugin skill passes `./tests/validate-plugins.sh`.
  Outside a plugin it keeps the directory name, as before.

## Unreleased — orchestration goals name no home path (#117)

- An orchestration dispatch now passes Control the goal `orch <slug>
  <attempt-id> $ASHA_HOME/<path-below-ASHA_HOME>` instead of the absolute
  assignment path. The goal becomes the Control task label and the description
  of the worker's change, so the operator's home path reached commit subjects.
  Every Control worker's environment sets `ASHA_HOME`, which resolves the
  reference, and the goal's length no longer depends on where `ASHA_HOME` is.
- Existing records are not migrated and pushed history is not rewritten. A
  dispatch left indeterminate before this change reissues its Control task's
  stored absolute-path label on replay, because Control refuses a replay whose
  label differs.

## Unreleased — one secret-pattern set for session redaction (session 2.3.2, #118)

- `plugins/session/tools/secret_patterns.py` holds the credential patterns
  that recovery snapshots, workspace knowledge and workspace work items now all
  use. Before, the two workspace modules recognised only `gh[opusr]_`, `sk-`
  and `AKIA` tokens and Bearer credentials, so `github_pat_`, `glpat-`, `npm_`,
  Slack `xox[abprs]-` and Google `AIza` tokens, JWTs, `Basic` credentials and
  encrypted PEM keys passed their scrubbers and knowledge lint.
- The set is the union of the three modules' old patterns, with two shapes
  tightened so prose passes. A Bearer or Basic credential (which may now
  contain `~`, per RFC 6750) needs a digit, one of `+ ~ =`, two lower-to-upper
  case changes as base64 has, or 24 characters. "Basic configuration", "basic
  JavaScript" and "Bearer authentication" no longer redact, in recovery
  snapshots either. An `npm_` token needs 32 or more alphanumerics (real ones
  have 36), so `npm_package_version` and `npm_config_*` names pass. A PEM
  block matches its markers in any case and runs to the end of the text when
  it has no END line.
- Each module keeps its replacement text and codes. Recovery labels are
  unchanged. The workspace modules write `[REDACTED_TOKEN]` for every bare
  token family, `Bearer [REDACTED]` as before, and `Basic [REDACTED]` for the
  newly covered scheme; knowledge still refuses to promote private-key
  material.

## Unreleased — image 2.1.0: paid fal.ai generation beside local ComfyUI

- New `image-fal` skill (`plugins/image/skills/fal/`) for hosted fal.ai
  generation: finished-quality images, transparent sprites, seamless and PBR
  textures, image-to-3D, rigging, sound effects, music, voice and video. The
  image plugin now owns the backend choice: local ComfyUI (`image-generation`)
  first for placeholder art and iteration; fal only on demand, for finished
  quality and for what ComfyUI here cannot do. Every paid job needs a price
  lookup, a stated estimate and the user's go-ahead.
- `scripts/fal_api.py` is a stdlib REST helper (no SDK, no MCP server). It
  re-prices each job by billing unit or by fal's historical per-call average
  and refuses an estimate above the approved amount; an unlisted or zero price
  and a zero-history estimate refuse rather than pass as free. It sends
  `FAL_KEY` only over https to `queue.fal.run`, `api.fal.ai` and `rest.fal.ai`,
  including the status and result URLs fal returns, with redirects refused;
  downloads and presigned uploads carry no key. It uploads only files named
  with `--file` (an input value that is a local path is sent verbatim), never
  retries a paid submission, and logs model, request id, price and outputs to
  `Work/fal/generations.jsonl` before waiting; `spend` totals the log.
- `secrets.example` documents `FAL_KEY`. Reinstall a target to pick up the new
  skill.

## Unreleased — Copilot build ships only source-controlled files

- `asha build copilot` from a git checkout copies only the files `git
  ls-files` lists, at both copy sites (plugin skills and other plugin content).
  Before, ignored and untracked files such as `plugins/code/tools/__pycache__/`
  reached the dist while its README named a clean source commit. Skills whose
  `SKILL.md` is untracked and plugin entries with no tracked files are skipped,
  and `--dry-run` no longer lists them.
- A non-git source (tarball export), or one unpacked inside an unrelated git
  repository, is copied as it stands, as before.
- Command and agent sources are still read from the filesystem, so an untracked
  `commands/*.md` or `agents/*.md` is still converted into the dist.

## Unreleased — find-skills flags more installers and publishers (asha 3.1.1)

- Inspection evidence now flags, under `package_installation`: `uv tool
  install`, `uvx`, `pipx install`, `dotnet tool install`, `cargo install`,
  `go install <module>@<version>` (case-sensitive and anchored on the `@`, so
  the prose "Go install the mod manager" stays clean), `winget`/`choco`/`scoop
  install`, `asdf install`, `asdf plugin add`, `brew tap`, and `apt`/`apt-get`,
  `brew`, `dnf` or `yum` installs with flags before `install` (`sudo apt-get -y
  install jq`). Under `shell_out`: `.ps1` scripts and `powershell` followed by
  a flag. Under `network_calls`: `gh pr create` and `gh repo fork`.
- `brew install the deps first` remains flagged: no pattern can drop that prose
  without also dropping `brew install jq` written in a sentence.
- Findings stay evidence for the Keeper and never block an import.

## Unreleased — harness-neutral skill wording (admin 0.3.1, session 2.3.1)

- The `admin-gemini` skill no longer says "Claude already has WebSearch" to
  every harness that mounts it. It now prefers the running harness's built-in
  web search where one exists, naming Claude Code's `WebSearch` as the example,
  and makes no claim about the other harnesses.
- `session-skill-creator` gains one marked sentence beside its metadata
  guidance: read "Claude" in the vendored text as the running agent, and name a
  harness in a skill only where behaviour differs, with the tested qualifier.
  The vendored Apache-2.0 body is otherwise unchanged.

## Unreleased — a later turn without a report keeps finished (#114)

- A finished worker woken for another turn without new work (a background
  Monitor expiry or task notification, which Claude delivers as a prompt) no
  longer reads `Stopped mid-task?`. A prompt that arrives while a current
  finished report stands keeps the report and its assignment; the row reads
  `Working: reported finished` while that turn runs (a close asks) and
  `Finished` again once it ends with no new report (clean Stop on Claude and
  Codex, five quiet minutes on Copilot). This also settles a report whose
  reporting turn ended with background work still running, at the turn that
  work wakes.
- A report in that later turn still makes its prompt a new assignment, as
  before; a Control `send`, a resume, or a prompt after a report that is no
  longer current replace the report as before.

## Unreleased — session verbs take short IDs; attach attaches (#113)

- `asha control session show|attach|close|stop|resume|send` accept a unique
  prefix (four characters or more) of an ID that `session list` shows, such as
  the eight-character form. An unknown prefix reads `session 'e154c8af' was not
  found` instead of naming a room; an ambiguous one lists the matching IDs and
  acts on none. Full UUIDs and exact legacy Room names behave as before.
- In a terminal, `session attach` attaches: `switch-client` for the caller's own
  client inside tmux on the Room's server, `attach-session` elsewhere. Both keep
  the `if-shell` ownership guard and attach nothing when it refuses (exit 2).
  `--json` stays print-only for scripts and the dashboard; `--print` prints the
  command, as does a non-terminal caller.

## Unreleased — Codex Rooms can report and save from the sandbox (#112)

- The installer-owned `~/.codex/rules/asha.rules` pins `asha` to
  `$HOME/.local/bin/asha` with `host_executable` and allows exactly
  `asha control session report` and `handoff`, so Codex runs those two outside
  the sandbox, where Control can prove the caller. Reinstall the Codex target to
  take it. Reverses e9ebb12's "report stays native" for these two verbs; every
  other session verb stays sandboxed or prompted.
- Security: before the pin, the bare-name experience read allows also matched
  a planted `./asha`, `Work/asha` or `/tmp/x/asha`, which then ran outside the
  sandbox. Pinned, they no longer match. No allow rule renders when `HOME` is
  empty or `/`.
- `session ownership unavailable` now carries its cause (for example
  `error connecting to /tmp/tmux-1000/default (Operation not permitted)`), and a
  tmux connect refusal, or a failed ancestry check while `/proc` cannot see the
  pane, adds a hint to run the asha command on its own with literal arguments.
- The project-memory skill and the worker and Room contracts ask for each
  `asha control session` command on its own (no `&&`, pipes, redirection,
  `$VAR` or heredoc), drafts written with the edit tool, and the save digests
  from `handoff --read`. Verified with `codex execpolicy check` on Codex
  0.160.0; the live Room probe is pending.

## Unreleased — Copilot live-verified range to 1.0.91

- `asha doctor` stops warning on Copilot CLI 1.0.79-1.0.91. Verified live on
  1.0.91 (2026-10-03): `tests/test-copilot-live.sh` passes, and a Control
  worker's hook events (activity, tool completion, finished report) reach the
  hub. The `preToolUse` deny path was not re-tested on this version.

## Unreleased — per-worker model, effort and token use (#111)

- `session show` and every stop or close read the worker's native record
  (Claude transcript, Codex rollout) read-only and store `usage` on the row:
  input, cache read, cache write, output and reasoning tokens, the cache-hit
  ratio, and the effective model and effort, which also fill
  `selection_reported` (source `native-record`). Every conversation the
  session bound across resumes is summed. Tokens only, no prices.
- `show` adds `usage_line`; `list` rows carry `tokens`, and the dashboard
  gains a tokens column while any listed session has known usage.
- Copilot and OpenCode read `unknown` until their records are checked; a
  missing or unparsable record also reads `unknown` and never blocks a close.

## Unreleased — a dropped Stop no longer strands a finished report (#110)

- The hook bridge gives SessionStart and SessionEnd the same 3 s lifecycle
  budget as Stop; tool, prompt and permission events keep 0.6 s. Measured: the
  CLI call takes about 0.16 s idle and is CPU-bound under load (p50 0.5 s at
  2x CPU oversubscription, p99 1.6 s with 16 concurrent writers), with SQLite
  and the session lock under 50 ms.
- A Stop the bridge times out on is delivered late by its detached loss call,
  so a #109 report settles instead of reading `Working: reported finished`
  until the next prompt. The late Stop must name the native conversation the
  generation bound and applies only if no newer hook report was applied; it
  carries the Stop's background task count and returns no close decision.
  The loss call's bound rises from 5 s to 20 s.

## Unreleased — finished waits for the reporting turn to end (#109)

- A worker's finished report and its turn end no longer share one activity
  field. A terminal row reads `finished` only when the report has landed and
  that turn has stopped; between the two it reads `Working: reported
  finished` (`activity: working`, `reported_activity: finished`), is not ready
  to close, and a close sends an ordinary request instead of closing at once.
  This stops closes from killing a Codex turn still finishing after its report,
  and a report followed by more work and a Stop no longer reads `Stopped
  mid-task?`. Harnesses without a turn-end event (Copilot; OpenCode until its
  idle Stop is live-proven) settle the report after five quiet minutes.

## Unreleased — dashboard follow-ups from #102 QA (#106)

- Automatic short-screen folding skips a fold that saves no line (a group's
  lone one-line finished row) and computes every fold's saving from one pass
  instead of rebuilding the view per candidate; a folded heading's count no
  longer rescans the list. QA measured 2.4 s at 201 rows; 400 singleton
  projects now fit in milliseconds (Q16-F1/Q17-F7).
- Quitting the dashboard now cancels a live-preview read in progress instead
  of only discarding its result: a queued read never starts, a pane read
  issues no further tmux command, and a structured read stops before its
  next page. A tmux command already running still ends at its 2 s deadline
  (QA18 follow-up).
- With `control.session_preview` on, `PgUp`/`PgDn` scroll the live preview
  back through its bounded 200-line capture, as design §4.2 specified
  (Q17-F5). The `A` history toggle's in-flight reload (Q16-F2/Q17-F6),
  listed with these, was already fixed by #102 phase 4.

## Unreleased — one operational budget for every harness

- Claude's SessionStart hook cut `operation.md` at 4000 bytes with no notice,
  which could split a UTF-8 character, while `operational-merge.sh` capped it
  at 4000 characters with a notice. Claude and the file-based harnesses
  therefore received different text. Both now source
  `plugins/session/hooks/handlers/operational-budget.sh`: a UTF-8 byte budget
  (operation 4000, learnings 3000), a character-safe cut and a truncation
  notice.
- `asha doctor` fails when `operation.md` exceeds its budget, since anything
  past it never reaches a session.

## Unreleased — code v1.6.0: superpowers ideas folded in, recipes dropped

- `debugger`, `tdd`, `reviewer`, `codebase-historian` and `/code:orchestrate`
  adopt ideas from obra/superpowers (MIT): a root-cause process, tests that
  catch breaks, a named review range with **Declined to judge**, rulings
  instead of stalls, and verifying review findings before fixing them.
- Removed the unused code `recipes/` directory. Reinstall Codex, Copilot and
  OpenCode to refresh generated agents.

## Unreleased — best-effort close (supersedes the unreleased #92, #96, #101, #103 and #104 entries)

- Close asks the session to save project Memory, waits a bounded time, then
  terminates, and the row reads `Closed, saved HH:MM UTC` or `Closed,
  unsaved`. The wait is `--wait SECONDS`, defaulting to the new
  `control.close_wait_seconds` (60, at most 600); `--force` is a zero wait and
  cannot be combined with `--wait`. An attached terminal is killed at the
  deadline. A publication still in flight at the deadline gets 10 more
  seconds; a kill mid-publication leaves the recovery journal, which the next
  read or publication recovers.
- Delivery: a queued hub message; a working Claude session's Stop-hook block
  decision; and one bounded pointer line typed into an idle or unobserved
  terminal pane after Room ownership is verified (a working Codex session gets
  it once observed idle). At most one pointer per request, typed only by the
  close's own waiter. Structured sessions get the request as their next turn,
  then a stop request.
- The dashboard's `x` records the request and starts a detached `asha control
  session close ID` waiter; it no longer blocks. A repeated close joins the
  pending request; any later close, stop, launch, send or resume finalizes an
  expired one. A current finished report plus a save for the current
  assignment closes at once.
- Every successful save path records a `hub_memory_publications` row naming its
  source (`explicit-save`, `close`, `handoff`, or `attestation` for
  `no-durable-update`, detail retained); "saved" reads only those rows, and
  the label shows the newest save in the generation. `report --state
  finished` is no longer gated on a receipt and reads `Finished, saved HH:MM
  UTC` or `Finished, unsaved`. A handoff no longer has to be a standalone tool
  call.
- Late hook reports: each hook forwards when it fired (`--emitted-at`), and the
  hub skips a report up to 30 s older than the newest one it applied, with all
  of its effects; older than that still applies (clock steps), and unstamped
  reports apply.
- Removed: completion receipts and `completion_readiness`, hook event ordering
  and attempt logs (`ASHA_HUB_EVENT_ORDER`), tool identity and finalizer
  classification, `close --no-handoff` and the dashboard `c` key, idle-pane
  typing with its tmux fence (`control.idle_delivery`, typed `send` delivery),
  the Codex native-resume close restart, the multi-state close machine
  (attempts, re-arming, `close-failed` and its attention flag) and
  detached-only kills.
- Compatibility for one release: `control.idle_delivery` and
  `control.no_handoff_close` are accepted and ignored; hooks passing
  `--order`, `--attempts`, `--tool-kind`, `--tool-token`, `--sequence` or
  `--sequence-pane`, and `handoff --attempt`, are accepted and ignored. Close
  records from earlier versions are read-only and present through the same
  label; their `attention` flag no longer keeps a closed row listed.
- Kept from those entries: the project-memory skill and compact
  startup/completion contract in hub assignments (#92); Claude
  `PostToolUseFailure` ends a tool for the activity line (#96); `asha doctor
  claude` fails when a source hook is not registered in `settings.json` (`asha
  install claude` repairs it) (#104); Room ownership format conditions no
  longer carry a stray closing brace (#96); CAS publication, native
  permissions and the no-Git handoff.

## Unreleased — Rooms show saves, not completion (#105)

- A Room is an ongoing conversation, so its Memory saves are checkpoints. The
  Room contract (`--profile room`) no longer tells the agent to report
  `finished` after a handoff; it says to keep the conversation going and leaves
  completion to the close request. The worker contract is unchanged.
- An open Room with a save (explicit save or ordinary handoff publication in
  its current assignment) reads `Saved HH:MM UTC: waiting for you` with
  activity `idle`, never finished or the `Ready to close` state section. A `finished` report sent anyway is shown the same way;
  JSON keeps it as the added field `reported_activity: "finished"`, and the new
  `saved_label` field carries `saved HH:MM UTC`. Closes, ended Rooms and
  workers keep their existing presentation.
- The same holds during the turn that continues after a save: the Room shows
  its working activity with the saved label. A later `blocked` handoff keeps
  the last save time; the save time is read from the generation's publication
  rows (best-effort close), so a later assignment or handoff never erases it.

## Unreleased — read-only session preview, off by default (#102 phase 3)

- Opt-in, **off by default**: `{"control": {"session_preview": true}}` in the
  Asha config shows the selected session's recent pane output (or structured
  events) under the dashboard's side panel and in the narrow full-width detail.
  Off, the dashboard shows no preview and issues no preview tmux read.
- The capture is fixed-argv `capture-pane`, bracketed by exact Room ownership
  checks, refused when a guarded tmux hook is configured at any scope (QA17
  Q17-F1), paced at 500 ms after the previous read, bounded by a 2 s deadline
  and sanitized before painting. Structured reads acknowledge nothing.
- Documented limits, not guarantees: tmux `command-alias` entries configured by
  the operator can turn any preview read, the hook check included, into input
  (QA18 Q18-F1); a hook set between the check and the capture still runs. That
  is why the preview is opt-in. History paging, cancel-on-close and the
  inherited Q17-F6/F7 items remain follow-ups (docs/session-hub.md).

## Unreleased — session dashboard layout and grouping (#102 phase 2)

- `asha control` groups sessions by project (default) or, with `g`, by state
  (Needs you, Working, Closing, Ready to close, Idle), with Ended and History
  after. Groups fold (Left) and unfold (Right or Enter on the heading).
- From 120 columns the list shares the screen with a side panel for the
  selected session; narrower, `Space` shows a full-width detail. Rows carry a
  state glyph (ASCII fallback), harness, next step and time since the last
  change, with close, background and staleness facts on a line under the row. Text clips by terminal cells.
- An attention banner and `!` reach sessions that need you when they are off
  screen or folded. The terminal title shows `N awaiting input` outside tmux,
  and inside tmux only when `set-titles` is on for the dashboard's own tmux
  session and the terminal takes a title (`ASHA_CONTROL_TITLE=0` opts out); a
  pane shared by grouped sessions or a linked window gets no title.
- A list taller than the screen folds History, then Ended, then finished rows
  into `… N more`; working and attention rows never fold, and explicit folds
  and unfolds win (opening a project keeps its finished rows open). The
  selected row stays on screen at every height and through refreshes.
- Case-equivalent project names form one group. Enter is offered only where
  the hub would accept the attach (not on closed or stopped terminals).
- `n`/`o` use the project launch form with optional Model and Effort fields.
- A resize keeps the paged key sheet open at its clamped place (QA13 Q13-F1).

## Unreleased — launch-time model and effort (#95)

- `asha control session launch --model/--effort` (and the dashboard launch form)
  pass native flags for all four terminal harnesses and the Claude/Codex
  structured seams. Omitted values pass nothing; invalid or unsupported values
  (OpenCode effort, or a value the tmux transport cannot carry such as a model
  ending in `;`) are refused before any record, pane or process exists; the
  complete Room respawn argv is validated first.
- Requested values join the session spec and are re-applied on every resume.
- Session rows, experience envelopes and guidance manifests record
  `{requested, effective, provenance}` for model and effort; Claude `system/init`
  and Codex thread responses report effective values and `model/rerouted` updates
  them. A Codex turn effort override stays requested-only: the thread response
  predates it and reports only the thread default. `experience stats --model`
  now matches real models (it previously skipped every session) and attributes
  each close, report and completion to the selection retained with it (close
  snapshot, report envelope), never to the session's later model; the live
  selection appears separately as `current_sessions`.

## Unreleased — exited Room finalization (#97)

- tmux 3.4 answers `display-message` for a vanished pane id with exit 0 and empty
  fields. The adapter now reports that as `can't find pane`, so an exited Room
  whose pane is gone reads `missing` and `session close`/`stop` finalize it with
  history retained. Real tmux failures still read `unavailable`.

## Unreleased — private component Memory

- Private mode keeps `!.asha/` and `!.asha/config.json` so the project contract stays
  visible; only the workspace-manifest negations are dropped.
- Workspace init and doctor repair honor project-local `memory_visibility: "private"`
  in `.asha/config.json`, keeping Memory, Work, knowledge, local memory and workspace
  metadata ignored. Omitted or `"tracked"` retains the existing tracked Memory behavior.
- Doctor detects managed ignore drift; invalid privacy settings fail before repair.
  This changes ignore rules only: already tracked files and Git history require a
  separately authorized cleanup.

## Unreleased — session experience

- Add dormant project experience policy, bounded immutable reports, independent
  close capture, one-turn review custody and inspection/coverage commands.
- Require pre-draft Memory digests on ordinary/scope-none publication and retain
  committed receipts across later publications.
- Add reviewed explicit-save dispositions with original observation provenance,
  candidate limits and contradiction protection, plus explicitly selected active
  guidance in worker assignments.
- Automatic native review remains gated off; paid native acceptance is outstanding.
- Doctor no longer audits the Asha home as a project when run from `$HOME`
  (scheduled units without `WorkingDirectory`), and resolves PATH entries before
  the `~/.local/bin` check.

This file preserves the release records formerly embedded in the active README
and engineering guide. Historical entries describe the implementation at the
time of release; they are not current operating instructions. For current
behavior, use README.md, CLAUDE.md, and the owning plugin documentation.

The two source histories are retained separately below so moving them out of
the active instruction surface loses no release detail.

## Public release history

### Unreleased

#### Graceful project-session closure with a verified memory handoff

- `asha control session close ID` now requests one final agent turn, lets the
  current step reach a safe boundary, and terminates only after a verified
  project-memory handoff acknowledged through `session handoff`. Publication
  reuses the Memory v2 validator with a compare-and-swap on both digests, so a
  concurrent save is never overwritten; an explicit `no-durable-update` also
  satisfies the handoff. Failed, blocked, unanswered and undeliverable results
  stay visible and never become a successful closure. `--force` (dashboard
  `X`) terminates without claiming a save; `--wait` polls for the
  acknowledgement. Nothing on this path commits, pushes or integrates code.
- Delivery uses supported seams only: a queued message plus, for Claude
  terminals, one Stop-hook block decision at the turn boundary (printed before
  delivery is recorded, so a hook killed at its budget re-asks rather than
  blaming the agent); a structured turn for structured utilities. Codex,
  Copilot and OpenCode terminals are queued-only until their Stop return
  channel is live-proven. An idle terminal is reported as unreachable rather
  than poked with keystrokes. Acknowledgements bind to the session incarnation
  and request ID; a resume moves the old closure record into history. A
  close that ended without a verified save stays listed as `close-failed`
  until the operator acknowledges it with a stop or force-close, and a
  needs-input state during the final turn is never hidden behind the closing
  label. Stop-hook delivery receipts bind to the exact request and attempt,
  and an unparsed or over-bound Stop payload never permits a repeat block.

#### Inline manuscript review (write 1.11.0)

- Added `write-inline-review` and the versioned `asha-inline-review/v1` grammar,
  a shared strict parser/CLI, prose-preserving thread edits, explicit archival
  with retired IDs, and clean projection with source-line mapping.
- Added opt-in `--manuscript` / `--clean` to LanguageTool, style-analyzer and
  book-export, retaining default behavior and one symlink-safe shared parser.
  All three consumers discover the parser lazily with layout-aware lookup for
  source and packaged skill layouts.
- Added opt-in `project --no-headings` and fence-aware projection: comments and
  marker examples inside parser-recognized fences survive byte-for-byte,
  including fence info strings; only comments outside fenced code are removed.
- Added compact editorial-contract pointers, synthetic source-view examples,
  migration guidance, offline consumer tests and static harness exposure checks.
  No live Claude, Codex or Copilot behavioral smoke was run.

#### Harness-neutral revision and walkthrough corrections

- Added a declared revision-pass tool and fail-open completion handler. Claude
  and Codex use the native Stop JSON retry seam, Copilot checks at the next
  submitted prompt, and OpenCode queues the idle result into pending context.
- Added executable project-local `.asha/style-audit` delivery after file edits,
  bounded to ten seconds and rendered through each harness's verified context
  seam. Copilot deliberately delays delivery to the next prompt because its
  post-tool additional context is dropped.
- Recorded the 2026-09-02 Codex documentation finding that PreToolUse `ask` is
  parsed but unsupported and PermissionRequest accepts only allow/deny; the
  existing conservative ask-to-deny policy is unchanged.
- Added `write-revision-pass`, default one-agent-per-section fan-out for
  multi-section reviews, and the RP one-complete-beat walkthrough contract with
  a final Scene/Location/Present anchor.
- Both nudges are one handler pair under `plugins/session`
  (`verify-pass-complete.sh`, `style-audit.sh`); the Claude hooks registry,
  the Codex config, Copilot's `asha-recovery.json`, and the generated OpenCode
  plugin only select the delivery seam. `asha doctor` now fails when a source
  seam or an installed Claude, Codex, Copilot, or OpenCode seam is missing.
  Session plugin 2.3.0.
- Review fixes on that landing: the declared-pass search is binary-safe
  (NUL-containing files are searched, not skipped); the marker is cleared
  under a `flock` on `Work/markers` and only when it is still the marker that
  was proved; OpenCode ignores `session.idle` from known child sessions and
  reads `apply_patch` paths from its native `patchText`; `/rp:start` replaces
  the rule of three with the one-complete-beat rule and the closing
  `Scene | Location | Present` anchor.
- Follow-ups from the independent review: marker clearing compares the
  re-read `old` value, not the inode (ext4 reuses freed inode numbers, so a
  marker re-declared during the search could inherit the proved marker's
  identity); a missing `Work/markers` directory is a silent `{}` no-op instead
  of a stderr message; `declare-pass.sh` waits at most five seconds for the
  marker lock and refuses with a clear error; OpenCode records a session as
  latest only after the child-idle check; and `flock(1)` is recorded as
  Linux-only until `lib/portable.sh` gains a BSD fallback — without it the
  declare tool refuses and the handler is a `{}` no-op.

#### Control docs: goal limit, unknown-state stalls, pane titles, socket reaping

- `docs/orchestration.md` now states that the node goal is the only plan text
  a worker reads; goals render at most 3000 characters (`MAX_GOAL_BYTES`
  accepts 4096 bytes) and are marked `[truncated by Orchestration Core 2a]`
  beyond that, so keep goals under 3000 and check the delivered brief. It also
  records that `unknown` is not terminal — it neither ingests nor fails, and a
  staged candidate is grace-exempt, so an attempt can park in awaiting-exit —
  and how attention's stalled-coordinator signal, doctor's coordinator-cursor
  live-watch comparison, and the reaped-wait `armed_watch` lease fit together
  (arm waits at 300 s or less).
- `docs/control.md` gained "Pane title and exit detection" — how a worker's
  own output corrupts the controller-set title, why one bad field voids both
  tmux and process evidence, the `tmux select-pane -T` recovery, and the fix
  direction (#90) — and "Socket reaping": the fail-closed reaper's name rule,
  proof-of-death before unlink, procfs same-user exact-owner signalling,
  retryable close, where it is armed, and why no prefix-keyed sweep exists.

#### Fail-closed tmux socket reaper

- Every short-lived Asha tmux helper and test harness that creates a
  dedicated server on its own `-L` socket now reaps that socket on every exit
  path, including error and signal paths (`lib/control/socket_reaper.py`).
  The reaper kills the server, proves it is dead before unlinking, refuses
  non-asha socket names (including `default`), refuses to unlink a live
  socket, and stays armed and retryable after a failed close instead of
  unregistering its atexit hook. Wired into `lib/control/doctor.py` on every
  exit path and into the isolated-socket test harnesses, including the
  `asha-room-*` fixtures. Motivation: 1,584 leaked sockets found in
  `/tmp/tmux-1000` on 2026-09-02.
- Review fix (TOCTOU): ownership was checked through `/proc` and then reduced
  to a bare PID that was signalled later without re-verification, leaving a
  PID-reuse window. The owner is now re-verified as the same user and exact
  socket holder at signal time.

#### Observability: delivery preflight, projects index, stalled coordinators

- The pre-enable preflight reports untracked remote bookmarks with the
  `jj bookmark track NAME --remote=origin` remediation (detect only).
- `asha initiative projects` enumerates every repository that `create --repo`
  accepts, or states per path why it is excluded; each entry carries an
  additive `relative_path` that can be passed exactly to `--match` when
  nested projects share a directory name.
- `attention` surfaces a node parked in `ready` with no attempt and no
  coordinator activity past a threshold, distinguishing a dead watch from a
  healthy one. Ported from 0241a226 onto the moved master with three hunks
  hand-merged against the operator-surface landing below.
- Review fixes: the scheduler surfaces delivery-preflight stderr on a
  successful dispatch; the advisory bookmark probe runs outside the `JjError`
  refusal boundary; the projects index honours `relative_path`; the
  coordinator's `_begin_wait` re-arm no longer lets two waits overlap; doctor
  reports cursor lag for expired waiting records and reads a bounded event
  tail instead of the full journal per initiative; `docs/control.md` now
  describes the three-level default project search instead of the stale
  depth-1 one.

#### Operator-surface fixes in `asha initiative`

- Seven defects found driving the plane from the operator chair on
  2026-09-02: `attention` prints the full 64-hex approve digest (with a test
  that every resolution string the CLI prints as runnable actually parses),
  and `attention --json` carries untruncated detail/resolution with elision
  only in the human renderer; `finalize` names the non-terminal nodes and
  offers `--cancel-pending`, and on needs-input names `resume` as the
  prerequisite; `show` and `snapshot` expose bundle ids; `snapshot` renders a
  human summary without `--json`; `coordinator release` works from outside
  the anchor pane for a terminal initiative, reaping its pane through the
  Control tmux seam; and doctor's coordinator-cursor check compares live watch
  state, not the stale durable cursor.

#### Keeper-approved third-party skills

- Added the bundled `find-skills` workflow. Its Skills.sh search transport uses
  the Python standard library; PyYAML parses candidate frontmatter during
  inspection and produces a clear no-write failure when absent. Skills.sh
  supplies discovery metadata only; inspection resolves public
  upstream content to an immutable revision, hashes every skill file, reports
  dependencies, permissions, licence evidence, and unsafe shapes, and executes
  nothing. Imports require explicit approval and keep provenance solely in the
  user store's `imported.lock.json`.
- The existing installer, uninstall ownership sweep, retired-link prune, and
  doctor now include lock-recorded `$ASHA_HOME/skills/` sources under the
  `imported-` namespace across Claude, Codex, Copilot, and OpenCode. There is no
  Node dependency, package-manager path, telemetry, publication, automatic
  update, or duplicated harness installer in the skill. Imported mount names
  are checked against the Agent Skills 64-character cap before adapter writes.
- Hardened candidate and lockfile validation: metadata keys, YAML-native scalar
  evidence, malformed GitHub tree entries, and incomplete lock records now fail
  clearly without suppressing JSON or doctor output. Extensionless Python
  support files with Python shebangs receive the same AST alias analysis as
  `.py` files, and all YAML-disallowed control characters have regressions.
- Extracted the shared imported-skill enumeration and mount adapter into
  `lib/imported-skills.sh`; quoted YAML `name` keys are rewritten in derived
  adapters without changing canonical imported bytes.
- Closed the accepted find-skills review findings: derived YAML adapters now
  handle flow and indented merge mappings and verify their output; drift is
  isolated with its real store path; unmountable names, deeply nested locks,
  and symlinked backup roots fail before unsafe writes; and every PyYAML
  boundary now reports the dependency and remedy.

#### Project Rooms

- Added `asha room open NAME --project PROJECT --harness H --prompt TEXT`,
  plus `list`, `attach`, and confirmed `close`. Rooms are detached,
  persona-bearing tmux sessions working directly in one exactly resolved
  Memory v2 project; they create no workspace and have no reopen, archive,
  prune, TTL, or integration lifecycle.
- Room records retain UUID/project/tmux identity and a prompt digest (never the
  prompt text). Session and pane ownership markers are revalidated before
  attach or close; foreign collisions are reported and never killed. Launches
  force persona on, chair stance off, scrub inherited Control roles in the
  actual child process, and preserve uncertain post-respawn residue for an
  explicit close.
- The unified `asha control` tree now has an expanded Rooms branch whenever
  durable Room records exist. `o` opens
  the project/name/harness/prompt form, `Enter` attaches through the caller-
  bound popup seam, and `X` requires exact `yes` before close. Multiple live
  Rooms in one project are allowed and carry a shared-checkout warning.

#### Bare `asha` opens the seat

- Every wrapped no-argument launch now opens the seat: the harness word in
  `asha [HARNESS]` selects only the tool, and the session launches from
  `$ASHA_HOME/chair` — a stable, neutral seat directory — instead of
  wherever the shell happened to be, so the chair stops asking whether you
  trust your own home directory and accumulates one `/resume` lineage. The
  chair stance now injects for all four harnesses (Copilot via a third
  instructions file, OpenCode via a role-distinct combined file).
  Arguments keep the caller's cwd; Control-managed coordinator and worker
  launches always keep their own start directories. Codex seat launches
  carry the chair-directory trust override; the unattended coordinator
  posture never applies at the seat.

#### Codex coordinators run unattended

- `coordinator launch --harness codex` is now viable without a human
  answering Codex's prompts, verified by a live probe that ran the full
  coordinator arc (create, claim, propose-plan) on Codex. The launcher keys
  the per-launch trust override on `ASHA_COORDINATOR_LAUNCH` as well as
  `ASHA_CONTROL_MANAGED`, and coordinator launches add `-a never
  --sandbox danger-full-access`: every Codex sandbox mode short of full
  access runs commands in a PID namespace and refuses the tmux socket,
  which breaks the coordinator's own pane and server proofs — proven by a
  live probe whose claim succeeded only when its command escaped the
  sandbox. Coordinators are the operator's persona-trusted agents; workers
  keep their full sandbox. The probe also confirmed a known gap now recorded
  for ruling: a never-activated initiative has no wind-down route
  (`finalize` and `archive` refuse from `planning`).

#### The orchestrator's chair: wrapped launches coordinate by default

- `asha claude` and `asha codex` now start in the orchestrator stance: the
  wrapped session is the Keeper's chair for the Control plane — it launches
  one fenced coordinator per piece of work, monitors by reading, performs
  operator writes only on the Keeper's explicit word, and prepares but never
  performs integration. The stance is a small launch-time brief
  (`identity/orchestrator-brief.md`) pointing at the new session-plugin
  skill `operate-control` (session 2.2.0), the operator-side twin of
  `orchestrate-initiative`.
- Suppression is structural where it must be: Control-launched coordinator
  sessions (`ASHA_COORDINATOR_LAUNCH`) and Control-managed workers
  (`ASHA_PERSONA=0`) never receive the chair brief, so a coordinator is
  never told it must not be one. `"orchestrator_stance": false` in
  `~/.asha/config.json` turns the default off; `ASHA_ORCHESTRATOR_STANCE`
  overrides per launch. Plain `claude`/`codex` remain persona- and
  stance-free with full tooling, unchanged. Existing installs need a
  reinstall or `asha doctor --fix` to symlink the new skill; until then
  the brief names a skill that is not yet installed.

#### One asha root (`ASHA_HOME`), with a one-shot migration

- Every durable location now derives from a single root — default `~/.asha`,
  overridden only by `ASHA_HOME` — holding `config.json`, `state/control/`
  (tasks, initiatives, authorities, transactions, repository-inits, prunes,
  trust.jsonl), `workspaces/`, and `cache/` (the rendered persona files,
  formerly `~/.cache/asha`). `XDG_STATE_HOME`/`XDG_DATA_HOME` are no longer
  consumed; the ephemeral runtime dir stays under `XDG_RUNTIME_DIR`.
  `bin/asha` exports `ASHA_HOME` once so hooks, harnesses and worker panes
  agree; nineteen independent `~/.asha` spellings across shell and Python now
  honor it, including the learnings store (import-time constant became a
  call-time function) and the proton-mail replay ledger.
- **Behavior changes:** a group-writable `~/.asha` (umask-002 dotfiles
  setups) now refuses every command, with `chmod g-w,o-w ~/.asha` named in
  the refusal — the state tree lives beneath it. Creation journals stop
  binding `runtime_dir` (an ephemeral path was never a sound durable
  identity; a live audit found 42/67 journals unreadable from
  `XDG_RUNTIME_DIR` flapping between `/run/user` and `/tmp/user`).
- `asha migrate` performs the fail-closed, one-shot relocation: read-only
  preflight (live sessions, non-archived work, cross-device, symlinks, a
  foreign new root all refuse), one atomic rename verified by a per-file
  sha256 manifest, husk retirement into `retired-<date>/` with a
  review-digested manifest (never rewritten — their digests are frozen into
  archived initiative evidence), regenerable materializations forgotten
  by name through their source repos and deleted, supersession banners at
  both legacy roots, a marker for idempotence, and a phase journal for
  resume. Until it runs, commands refuse under default resolution with the
  command named; an explicit `ASHA_HOME` bypasses. The doctor gains a
  `migration` probe, including a resurrected-decoy mismatch.

#### Project roots and friendly names

- `asha initiative projects` indexes several roots. `--root` repeats, and with
  none given the roots come from `project_roots` in `~/.asha/config.json`,
  then `ASHA_PROJECTS_ROOT`, then the working directory. Output groups by root
  and leads with the jj-colocated projects, since only those can run an
  initiative; a root that cannot be indexed is reported rather than failing
  the listing.
- A project may state a friendly `name` in its own `.asha/config.json`. The
  index shows it and keeps the directory in the additive `directory` label,
  falling back to the directory name when the stated one is unbounded,
  unprintable or absent. `--match` stays exact and now answers to the friendly
  name as well.

#### Colour and the pipeline rail in the control tree

- The control TUI never asked curses for colour at all (no `init_pair`,
  `A_BOLD` or `attron` anywhere), and its 10-wide `STATE` column truncated
  `awaiting-plan-approval` and `ready-for-integration` — the two states meaning
  the operator is the blocker — into near-identical stubs. `lib/control/
  tui_style.py` now maps all 56 record states to five semantic tiers coloured
  by whose turn it is, gives every initiative a six-stage pipeline rail
  (plan · approve · build · review · verify · integrate), shows short labels
  that never truncate, and puts auditable counts in the title. Rendered lines
  are a `str` subclass carrying tier spans, so the renderer stays
  terminal-independent and every existing caller keeps treating them as text;
  only the painter reads spans. Monochrome terminals keep bold on the two loud
  tiers, 8-colour terminals get ANSI approximations, and a CJK locale selects
  an exact-width ASCII rail. A stage is ticked only on the evidence of its
  record, so an initiative cancelled at draft claims nothing; the title's
  counts come from the rendered rows, so a filter narrows them together; and
  every cell keeps the `safe_text` sanitisation and the column clearance the
  retired renderer applied.
- `a` in the control tree now performs whichever operator act the selected row
  waits for — approve or reject a plan, activate an approved initiative, or
  archive a terminal one — so an approved initiative no longer sends the
  operator to the CLI to start it. A live run also fixed: refused actions
  reported as successes (the outcome key is `status`, not `state`), `draft` and
  `approved` initiatives counted as "settled", amber rows with no stated
  demand, and `ready` and `partial` silently falling through to the inert tier.

#### Standing authorities

- `asha initiative authority add|list|revoke` records the operator's
  pre-signed approval for a narrow plan shape
  (`asha.orchestration-standing-authority.v1`: pinned repository identity,
  scope prefixes, node/harness/attempt ceilings, optional headless
  requirement). A deterministic fail-closed matcher runs at proposal time;
  matched plans are approved as the operator by proxy
  (`standing-authority:<id8>`) with an `approval-decided` journal event, and
  optionally activated. Mismatches wait for the operator; grant and revoke are
  refused from coordinator sessions and panes (with a matching
  `coordinator-no-authority-grant` policy-guard belt); integration, salvage,
  decisions, and needs-input stay live operator acts. With a time trigger this
  closes the bounded autonomous loop while keeping gates and integration
  manual.

#### Time triggers

- `asha trigger add|list|remove` schedules coordinator launches via systemd
  user timers (marked owned units; foreign units refused; Persistent
  catch-up). Fired runs stop at plan approval — triggers schedule proposals,
  never unattended execution. Webhooks deliberately deferred.

#### Headless nodes

- A plan node may declare `interactive: false` (work/review on Claude or
  Codex): Control launches the worker headless in its pane (`claude -p
  --permission-mode bypassPermissions`, `codex exec`), the turn's end is the
  normal exit, and the seal follows without a human closing the session.
  Interactive briefs now say honestly that the worker cannot exit itself and
  must ask the operator to close it (`X` in the control tree).

#### One control tree

- `asha control` is now a single tree: initiatives expand to nodes and
  attempts with their workers' live states inline (prompt-stuck and
  published-awaiting-exit workers are visible where the work is), unbound
  tasks sit under one branch (flat when no initiatives exist), and `Tab`'s
  mode split is retired. New keys: `!` filters to rows waiting on a human,
  `X` sends a published worker its quit command as the operator's keystroke,
  `N` opens the ad-hoc task form (`n` remains new-intent). `asha initiative
  attention [--json]` is the CLI twin of `!`, sharing one assembler. Narrow
  terminals keep the attention column and drop the middle ones.

#### Repair assignments carry their findings

- A repair dispatch now embeds the accepted review findings bound to the exact
  upstream seal into the worker assignment ("Accepted review findings to
  fix") — the first live repair showed the worker otherwise repairs blind,
  the gap the original evidence-gate review predicted.

#### Workspace trust and waiting workers

- Control now inherits harness trust for the workspace it creates: when a
  task's source repository is trusted in any harness store, the new workspace
  is trusted in all of them (Claude, Codex, Copilot; OpenCode has no gate), so
  no run is blocked at a trust prompt again. A source trusted nowhere grants
  nothing. Every grant is reported as a `workspace-trust` source mutation, on
  `attempt-started` and the dispatch outcome, and in the
  `asha.control-workspace-trust.v1` ledger; `asha task trust [PATH] [--grant]`
  reports or performs one, and `control.workspace_trust: "never"` disables it.
- Claude's trust dialog and permission prompts are recognized, so a waiting
  Claude worker reconciles as `needs-input` instead of `running`.
- Assignments state that a worker must end its session after publishing: the
  seal needs a normal exit, and a killed attempt seals as a failure.

#### Coordinator sessions from the monitor

- `n` in `asha control` Initiatives mode asks for an intent and starts the
  coordinator as a Control-owned tmux session (`<prefix>coord-<token>`, full
  persona `asha claude` at the projects root, intent as the first message),
  opening its popup; `Enter` on an initiative row reattaches to its
  coordinator. `asha initiative coordinator launch|sessions|attach` are the
  CLI forms. The cockpit remains as a two-pane alternative.

#### Cockpit and project index

- `asha cockpit [DIR]` opens the coordinator's `asha claude` pane beside
  `asha control --initiatives` in one tmux window (new window inside tmux,
  named session outside; `--dry-run` prints the plan). `asha initiative
  projects [--root DIR] [--match TEXT]` is the coordinator's read-only project
  index: the declared workspace manifest when present, otherwise jj-colocated
  Asha projects found at and below the root (bounded). The
  `orchestrate-initiative` skill resolves intents through it (session plugin
  2.1.2). The cockpit preflights `asha doctor claude`, `asha initiative
  doctor`, and the project index; `asha doctor <harness>` now names source
  skills missing from an install (and `--fix` links them).

#### Dogfood fixes

- `orchestrate-initiative` ships `plan-template.json` plus a fill recipe so the
  coordinator proposes a plan instead of re-deriving the schema from the
  reference document (session plugin 2.1.1).

#### Orchestration Increment 7: workspace-scoped initiatives

- `create --workspace PATH` binds a declared `.asha/workspace.json` workspace;
  new initiatives persist `asha.orchestration-initiative.v2` with
  `scope.kind` `repository` or `workspace` (v1 records unchanged). Workspace
  plans name exactly the members, one terminal candidate producer and one
  required review gate per member, and one verification gate over all
  reviews. Dispatch targets each node's member root; activation refuses
  member identity or manifest membership drift. Verification
  materializes one fresh workspace per member at its exact terminal seal with
  `verification-member` evidence; the bundle digest binds the ordered member
  seal set; readiness binds one multi-member bundle; storage reports merge
  member roots with `repository_id` labels. Archive retains every member
  materialization.

#### Orchestration Increment 6: Initiatives mode in `asha control`

- `Tab` switches the Control TUI between Tasks and a text-only Initiatives view
  with per-mode key tables: expand/collapse the initiative tree, open a node's
  linked task popup, reconcile, jj diff, events/candidates/verification/storage
  panes, operator plan approval or rejection (typed `approve`/`reject`),
  confirmed pause/resume and stop-attempt. The view reads through the same
  typed controller functions as the CLI (`snapshot`, `show_payload`,
  `approve_plan`, `reject_plan`, `reconcile_one_initiative`, `submit_action`),
  loads orchestration lazily so a malformed configuration degrades this view
  only, and exposes no forbidden action path.

#### Orchestration Increment 5: the bounded active coordinator; persona-free workers

- The coordinator actor may now submit exactly `dispatch-node`, `repair-node`,
  `request-salvage` (request only), `stop-attempt`, `pause`, `continue-node`,
  and the new `request-decision`, `propose-outcome`, and `directive` classes;
  `dispatch|pause|stop --as-coordinator` from the anchored pane. Its expected
  revision may be behind the current one (ahead is refused; executors re-check
  the bound records under the lock); operators keep exact matching. Links
  carry the coordinator generation. `checkpoint --file` replaces the
  generation's CAS-guarded `asha.orchestration-coordinator-checkpoint.v1`.
  `resume` also returns a `needs-input` initiative to running. Directives are
  recorded as pending with deterministic fallbacks; the controller never types
  into a pane. Control-launched workers receive `ASHA_PERSONA=0` and the
  launcher skips the identity render for them (operational layer and Codex
  trust injection kept).

#### Orchestration Increment 4: Asha claims the coordinator role

- `asha initiative coordinator claim|release|show`, `wait`, and `propose-plan`.
  The operator's Asha session claims one coordinator generation per initiative
  from its own tmux pane; the pane's pid and process identity anchor the
  generation, a newer claim fences the predecessor, and every coordinator-actor
  verb re-proves the anchor. Coordinator action documents carry the generation,
  are fenced in the action journal, and are refused for every class until
  Increment 5. `approve`, `reject`, `approve-salvage`, and `decide` refuse the
  coordinator actor and pane; the policy guard gained `require_env` and a
  matching deny rule. Reconcile marks a vanished anchor stale; the doctor's
  `coordinator-seam` probe is advisory. Session plugin 2.1.0 adds the
  `orchestrate-initiative` skill (Asha as the front door).

#### Orchestration: exact retained-plan observation compatibility

- Digest-valid Increment 1 `asha.orchestration-plan.v1` records whose
  verification gates have exactly `{kind,node_id,required}` can again be read
  through `plan --show`, `show`, and `snapshot` without rewriting their bytes,
  changing their digest, or extending the closed output contracts. They remain
  observation-only: current plan creation, save, approval, activation,
  dispatch, resume, repair, continuation, and controller verification require
  immutable commands and the minimal environment policy and refuse before any
  execution effect. Ordinary terminal containment remains available.

#### Control: popup attachment keeps child tmux outside nesting state

- Popup argv now clears `TMUX` only in the `display-popup` child before its
  inner `tmux attach-session`. A fixed `sys.executable` wrapper clears the
  child variable and immediately `exec`s the unchanged tmux argv, avoiding the
  newer `display-popup -e` option so tmux 3.2/3.2a popup support remains valid.
  The Control process, caller client binding, socket selection, and
  `TMUX_PANE` handling remain unchanged. A failed popup
  attach returns one actionable manual-attach diagnostic to CLI or TUI callers
  instead of being reported as a normal popup close. Successful operator
  detach remains a normal close and never stops the task.

#### Control: omitted bases follow the current local branch

- Omitted task bases and initiative baselines now share one read-only exact-Git
  resolver: the current attached local branch wins, followed by remote symbolic
  `*/HEAD` targets that agree on one OID, then conventional local
  `main`/`master`/`trunk` refs that agree on one OID. Different fallback OIDs
  refuse before mutation. This prevents a stale packed remote branch from
  overriding the operator's current loose local branch. Explicit bases remain
  verbatim, while the legacy default revset string remains only the durable v1
  omitted-request/replay identity.
- The TUI resolves the empty Base row after repository selection, displays
  bounded ref name(s) and an abbreviated OID, and passes the full OID only as a
  freshness assertion. Controller re-resolution remains authoritative and a
  preview race refuses before launch. A failed preview cannot submit an empty
  Base, and resizing while editing Base refreshes the preview. Successful
  CLI/TUI starts name the full authoritative base OID. Retry omits `--base` only
  for the stored legacy default sentinel.
- Exact Git now disables promisor-object lazy fetching for every sanitized and
  bound read, preventing partial-clone configuration from turning default or
  baseline inspection into network access. Default refs use a bounded complete
  Git-ref grammar validator, and commit output must be one unpadded ASCII line.

#### Control: verified colocation survives device renumbering

- Strict v1 `verified` colocation records now recover from coherent filesystem
  device-number changes after reboot or remount. Control requires exact
  non-device root/Git-marker/target/`.jj` facts and an injective device map,
  then runs the existing path, Memory, base, destination, strict jj/sync,
  stable all-ref semantic, and stable-operation authentication chain before a
  source-locked exact-record rewrite refreshes only the stored device values.
  Doctor reports safe candidates read-only. Intent records, partial or
  collapsing maps, mixed permission/device drift, and all other mismatches
  still fail closed. The refresh mutates neither Git nor jj state; device and
  inode remain exact authority within each live transaction.

#### Control: immutable context preflight and retained-creation adoption

- A missing committed `/.asha/control-task.json` ignore now produces typed
  immutable-base evidence before every Git-backed start mutation, including
  existing-jj Git import. The TUI offers an explicit source-only `.gitignore`
  patch, instructions, or cancel without parsing stderr or losing its form;
  apply revalidates repository/base/project/proof/preimage facts, creates no
  task or jj state, never commits or retries, and keeps the old base refused.
  `/session:init`, drift, and `task doctor` now install or diagnose the rule.
  PR heads already local use the same early proof; remote-only heads are proved
  in a disposable object plane before any source fetch, colocation, or jj
  import, then re-proved in source before import. Apply rejects oversized or
  nested-negated intended patches before rename, creates its temporary with
  authenticated dirfd-relative operations, and classifies every ordinary
  rename-attempt exception as indeterminate. Apply/default/worker refusals retain the iterative
  five-field TUI draft and render a bounded form-local result before the next
  key can acknowledge it; blank-default changes require a second acceptance.
  SIGTERM/SIGHUP still exit with their signal status and warning across the
  rename boundary, while KeyboardInterrupt/SystemExit propagate unchanged.

- Task start now proves context compatibility from the immutable selected base
  before colocation, task state, destination parents, or workspace registration.
  Regular tracked `.asha`/Memory context files are schema-checked and reused
  without an ignore requirement; every path Control will create requires
  positive selected-tree ignore coverage. The proof binds each exact generated
  plan path and the complete fixed `Work/session-state/` private subtree rather
  than one sentinel filename. Nested rules, negations, spaces, and Unicode are
  evaluated in a private synthetic Git namespace with mutable worktree, info,
  global, and default excludes disabled.
- Immediately after a successful workspace add, Control persists the exact
  private root, change/commit, registration, public add/checkout operation
  ancestry, streamed materialization, and ownership sidecar before later
  context work. The same observation is attempted when jj reports an error
  after exact registration, without claiming an unregistered collision.
- The one historical failed/runless v2 `preserved`/`add-intent`/no-launch shape
  can be completed forward only through `task recover --adopt --yes` with an
  explicitly reauthorized harness, role, and exact durable goal. Adoption
  binds raw task/journal and verified-colocation digests, exact repository,
  immutable tree, private root, registration, empty change, and operation
  evidence before recording ownership and provisioning context. Its durable
  phases resume with the same command, then use the ordinary launch controller.
  Adoption takes task, source, and repository locks in ordinary creation order
  and rechecks its exploratory records under all three. It never forgets or
  deletes. Ordinary failed tasks remain terminal; doctor
  and the TUI distinguish the exact candidate from manual-inspection residue.
- Control task, source, and repository transactions now use domain-separated
  deterministic physical lock keys with enforced task/source/repository
  nesting. A caller-chosen task UUID cannot alias an internal repository or
  source lock.

#### Control: terminal task lifecycle actions

- The TUI defaults to an explicit active scope; `A` toggles all history, where
  archived records retain an `archived` lifecycle projection even after prune.
  Default refresh no longer reads archived live resources.
- `x` opens a controller-revalidated context menu for inspect, archive, retry,
  owning-initiative reconciliation, and archived-task prune. Archive and prune
  are separate exact-confirmation operations; prune uses the shared dry-run and
  real `prune_task` assembly. No menu action implicitly dispatches, merges,
  integrates, or pushes.
- Ordinary terminal retry creates a fresh task UUID and bounded retry slug while
  preserving the recorded request and exact label. The slug encodes the full
  fresh UUID so distinct retry identities cannot alias. PR retries intentionally
  resolve the current PR head. Initiative-owned or ambiguous tasks refuse this
  retry and instead expose the shared single-initiative reconciliation order.
- Archived lifecycle is rechecked under the task lock before every live
  reconciliation; mismatched reservation/link scans and unreadable prune
  history now fail closed with bounded operator-visible errors.
- Active unowned task actions now expose only the evidence-valid signal matrix:
  SIGINT Interrupt plus SIGTERM Terminate while active, SIGTERM Finish while
  idle, and SIGTERM Terminate for unknown state. Exact confirmation and a
  second task/run/ownership read precede the shared `stop_task` controller.
  Initiative-owned active tasks instead journal one `stop-attempt` action with
  actor `tui`; action state, freshly read attempt state/refusal, and observed
  exit are reported separately. Signal confirmation states that it does not
  archive or remove the retained workspace/change.
- Exact confirmations now render safety-critical action/task/run identity,
  signal, preservation consequences, and exact-`yes` authorization as wrapped
  modal context above a short active input. Ordinary 24x80 and 24x120 views no
  longer crop that context; tiny views retain input and mark omitted detail.
- The task-start surface is now one resize-safe, grapheme/cell-aware stateful
  editor with frozen bounded repository, repository-base, closed harness, and
  observed-role candidates. Shift-Tab preserves earlier values, Escape starts
  no worker, and candidates remain suggestions subject to the existing
  controller authorization.
- Modal input now uses curses wide-character reads. Candidate raw identity is
  never replaced by sanitized display text, harness matching rejects any
  non-ASCII typed value, and one aggregate entry/UTF-8 budget bounds the frozen
  snapshot. Tiny frames reserve the active input before decorative rows.
- Exact owned `pane_dead` evidence now persists a terminal run even when tmux
  retained no exit status, overriding an older idle event. Missing, foreign,
  or unavailable pane evidence remains fail-closed.
- Initiative reconcile status now reports the actual reconciled action IDs and
  states instead of claiming that no dispatch occurred; recovery may replay an
  already-authorized indeterminate dispatch.
- `asha task start --slug SLUG` now separates workspace path identity from the
  unchanged task label. Its validated value participates in caller-ID replay
  identity and adds no record field.

#### Control: large-tree materialization and cell-aware task goals

- Task-start prompts now render the active logical suffix by terminal cell
  width, keep the cursor inside the reserved final column across narrow resizes,
  and preserve exact ASCII, CJK, combining, variation-selector/keycap,
  modifier, flag, and ZWJ-cluster goal text.
- New creation journals use a compact metadata-only Git tree plan plus a
  private atomic digest-bound inode sidecar. Workspace verification streams
  Git-object hashes without per-blob subprocesses or the legacy 1,024-entry
  and 16/64 MiB content ceilings. V2 automatic recovery now fails closed once
  any workspace/root filesystem mutation may exist: it retains the jj
  registration as well as workspace/root/created-parent state, performs no
  name-based forget or filesystem deletion, marks the task failed and journal
  preserved, and requires exact registration/path inspection. It names archive
  plus explicit confirmed prune only when existing prune preconditions are
  durably proven; partial-add and created-parent residue require manual cleanup.
  V1 journals retain their frozen 64-entry-checkpoint
  recovery behavior. Controller materialization and orchestration review
  consume the same metadata plan.
- Prompt cluster handling covers the complete bundled Emoji_Modifier_Base set,
  preserves supported person/man/woman laptop profession sequences, rejects
  unsupported typed ZWJ sequences and duplicate/standalone modifiers, and
  measures preloaded unknown ZWJ text conservatively. Solitary regional
  indicators occupy one cell and complete pairs occupy two.
- Terminal-text validation now rejects every nonprintable ordinary code point,
  including line/paragraph separators and Unicode noncharacters, consistently
  across editor, durable task, harness argv, and tmux argv boundaries. The
  narrow valid ZWJ/selector/keycap/modifier/flag clusters remain exact.

#### Control: cancellable TUI creation and automatic plain-Git colocation

- Plain-Git task start now runs every feasible read-only refusal before the
  durable colocation intent: shared source/workspace ancestry policy, published
  Memory, explicit Git base, prospective destination, and bounded capacity.
  Exact Git reads bind the inspected git-dir/work-tree and discard inherited
  repository-selection/config environment. The trusted absolute Git executable
  receives a minimal explicit exec environment, with read-time helpers such as
  `core.fsmonitor` disabled. Explicit ad-hoc/issue bases carry one immutable Git
  OID without jj reinterpretation. Omitted plain-Git bases choose an exact
  unambiguous remote default or local `main`/`master`/`trunk` before mutation;
  `requested_base` retains the caller's unchanged default expression while the
  selected ref remains preflight evidence and its immutable OID is carried.
  Existing jj revsets remain unchanged. PR metadata and one exact
  repository-matching HTTPS/SSH URL are also carried across colocation instead
  of rereading a named remote. Execution-capable transport/helper config and
  config drift fail closed; private-PR credentials requiring a helper must be
  fetched and verified manually. Split `extensions.worktreeConfig` local
  configuration also refuses automatic fetch because it is outside the carried
  single-file config digest.
- Semantic colocation authentication no longer runs Git status or diff, closing
  repository `.gitattributes` filter execution. It compares plumbing
  HEAD/branch/index/all-ref evidence, including normalized per-stage index
  flags and symbolic-ref targets, with descriptor-checked raw hashes for changed
  tracked and bounded untracked paths, while clean tracked content stays bound
  by exact index-cache facts without a whole-vault content walk.
- A verified colocation record hardened only by removing group/other write bits
  can be reauthenticated on task start after strict root/backend/sync checks,
  stable two-pass Git semantics including all refs, stable jj operation identity,
  and an exact-byte/digest comparison under the exclusive Control source lock.
  Only `root_fact` changes. Doctor reports safe candidates read-only; all wider
  changes and cooperative Control races refuse without rewriting the record.
  A noncooperating same-UID process able to rename private source/state paths is
  outside this lock-based enforcement boundary.

- After the five-field TUI start form, creation runs as detached JSON in one
  signal-owned Python child while curses remains active. The modal shows
  `Esc cancel`, polls at 200 ms, sends at most one SIGTERM to the worker group,
  and classifies the result from the preallocated task ID's record/journal.
  Cancellation before any possible workspace/root mutation rolls back cleanly;
  later v2 pre-launch cancellation retains the registration and filesystem
  state and reports manual inspection (plus archive/prune only when already
  eligible). Possible process execution preserves resources and
  reports attach/recovery; normal completion wins over a late buffered Escape.
- New tasks accept an exact canonical plain Git root. After caller-ID replay
  checks and under a deterministic source lock, Control runs command-scoped
  no-auto-track `jj git init --colocate`, strict-preflights it, and reports a
  `jj-operation`. HEAD/branch, semantic index and staged/unstaged state,
  non-jj refs, dirty tracked content, every tracked path's lstat POSIX mode,
  and untracked bytes/modes are verified without reading clean tracked
  content. A durable root binding records `.git` directory identity or the
  exact `gitdir:` marker digest, canonical target, and target identity; verified
  state also binds a real `.jj` directory. It prevents waiters or retries from
  adopting an interrupted or retargeted repository. Linked Git worktrees are
  refused before intent creation, while submodule gitdir roots remain
  supported. Interruptions retain status 130 after their retained-state
  diagnostic. Raw index bookkeeping
  may change. Verified or ambiguous repository
  enablement is retained across later failure/cancellation and never removed
  by task rollback.
- Doctor remains read-only, probes `jj git init` capability, and tells supported
  plain-Git operators that task start will auto-colocate. It applies linked-
  worktree classification and the same ambiguous/stale intent refusal as task
  start without creating state. The historical no-auto-init proposal policy is
  preserved with an explicit superseding note.

#### Control: live Codex permission/Stop state and observation-driven TUI refresh

- Wired the live-proven Codex 0.147.0 `PermissionRequest` and `Stop` hooks to
  Control's existing `permission-requested -> needs-input` and
  `turn-stopped -> idle` event bridge without changing Codex trust or fence
  handling. The permission hook fired before the operator answered a real
  network escalation; the same turn subsequently delivered `tool-completed`
  and production `turn-stopped`.
- A verified Stop-derived `idle` now outranks approval text left visible from
  the completed turn. Missing, stale, malformed, or unreadable semantic
  evidence projects `unknown` rather than presenting an old active state as a
  current live observation; durable terminal evidence remains terminal.
- A verified process plus an actual missing/SessionStart semantic event may
  remain `starting`; an unavailable event adapter reports `unknown` rather
  than treating unsupported observation as proof of startup state.
- State and winning provenance are selected in one reconciliation pass while
  the frozen v1 evidence shape remains unchanged. The TUI names source,
  observation time, and freshness; running-task AGE uses observation time
  rather than task mutation time.
- The TUI schedules reconciliation on a five-second monotonic local cadence
  and immediately after popup closure. Already-read input wins before a due
  refresh; a synchronous pass can still delay later keys by its bounded
  external adapter calls and task count. Modal prompts pause automatic
  reconciliation. Automatic refresh adds no daemon, thread, subprocess worker,
  or runtime supervisor; the task-start modal's bounded cancellation worker is
  separate. Refresh failures remain visible without ending the TUI.
- The bounded last-event server summary applies the same active-event age
  window as reconciliation, counting stale `working` or `needs-input` as
  `unknown` while preserving durable idle and terminal facts. Successful live
  list/show/reconcile/TUI passes mirror the derived primary state to an
  exactly owned pane/session and refresh the server summary once per batch, so
  cached tmux presentation cannot retain a stale positive after Control derives
  unknown. Each pass shares one sampled time across evidence and summary aging.
  Summary ingestion consumes a filesystem-order sample of at most 257
  directory entries and reports when the scan cap is reached; UUID snapshot
  names support neither a globally deterministic selection nor a newest-run
  claim.

#### Control: visible-pane needs-input fallback

- Reconciliation reads the last twelve visible lines of the owned, live Codex
  pane and reports `needs-input` when a known input-prompt marker is on screen
  (tmux evidence names the prompt). This remains the fallback when a
  `PermissionRequest` hook is missed or unavailable; a screen observation
  outranks an older working event but never a fresh permission event, a
  terminal event, or a dead pane.

#### Control: failed creations can be archived

- `asha task archive` accepts a `failed` task with no run or only terminal
  runs (a rolled-back or recovered creation), so it leaves the working list;
  `unarchive` restores `failed` for a task that never had a run. Contract
  amendment recorded: `archived` admits an empty `runs` list; no key changed.

#### Control: repositories that track `.asha/` or `Memory/`; fast rollback

- Workspace context provisioning reuses a tracked `.asha/` or `Memory/`
  directory and leaves tracked `Memory/*.md` or `.asha/*.json` files exactly
  as checked out (only the task marker, symlinks, and non-regular entries
  collide), so repositories that commit those paths can start tasks.
- Pre-launch rollback checkpoints its removal journal every 64 entries and
  fsyncs touched directories per checkpoint instead of per unlink (a 450-entry
  rollback on a spinning disk went from 312 s to 8 s), and abandons the empty
  described working-copy commit it created so a failed start leaves no dead
  head in the operator's `jj log`.
- `asha task start` prints terminal-only progress lines around workspace
  preparation and launch, so a long checkout is not silence.

#### Control: refusals read cause-first and the TUI wraps them

- Preparation refusals now lead with the cause and its remedy and end with
  what Control did (`(preflight refused; no task state was created)`,
  `(workspace preparation rolled back; nothing to recover)`, or the partial
  rollback with the exact `asha task recover` command) instead of burying the
  reason behind "durable recovery state".
- The TUI wraps a long status message over up to six lines (footer kept)
  rather than clipping it at the terminal edge, and no longer truncates
  controller errors at 300 characters.

#### Control: default base works in local-only repositories

- `asha task start` without `--base`, the TUI `n` form with an empty base,
  and `asha initiative baseline` without `--revision` now use
  `coalesce(trunk() ~ root(), present(main), present(master), present(trunk))`:
  jj's remote `trunk()` when the repository has one, otherwise the local
  `main`/`master`/`trunk` bookmark. A repository with neither is refused
  with the remedy (`--base main`). Explicit bases are used verbatim.

#### Control: `asha task prune`

- Added `asha task prune (<selector>... | --all) [--keep-workspace] [--dry-run]
  [--yes] [--json]`, the only route that reclaims what an archived task leaves
  behind: it kills the dead, owned tmux session, runs `jj workspace forget`
  through the source repository, and removes the journaled workspace root by
  descriptor-anchored non-following deletion; the archived record, its digest,
  and the jj change are untouched. Workspaces bound to a non-terminal
  orchestration attempt (linked or reserved), without a journaled root inode,
  whose own marker names another task, claimed by another live task record,
  outside `control.workspace_root`, or with a live pane are refused with the
  reason. Removal is journaled (`asha.control-prune-record.v1`, intent then
  completion) so an interrupted pass finishes on re-run and a same-slug
  successor reusing the directory inode is never mistaken for the pruned task.
- Added the `prunable` doctor probe (informational), `asha.control-task-prune.v1`,
  and `TmuxAdapter.session_names`/`session_pane_states`.
- The orchestration seal-drift reconciler treats a pruned archived workspace
  (prune record present) as reclaimed rather than as drift.

#### Orchestration Core complete: Increments 1-3

- Added the read-only `asha initiative baseline` authoring helper and
  plan-time visible-commit/tree-digest validation for approved baselines.
- Added ordered exact-seal composition, independent mutation-free review,
  controller-owned approved-argv verification in fresh retained
  materializations, exact-seal candidate bundles, readiness/finalization, and
  retained archive and unarchive operations.
- Added composition, review, verification, readiness, archive, and real-jj
  materialization coverage, including verification denial and failure paths.
- Closed the worker launch-to-link publication race with a bounded link grace
  period, and documented the narrow live-worker jj mid-snapshot reconciliation
  downgrade that applies only while process ownership still matches.

#### Orchestration Core Increment 2b

- Added managed worker result publication with durable restartable phases,
  immutable accepted results, Control-exit reconciliation, write-once jj seals,
  cumulative hard-scope enforcement, advisory path evidence, and seal-drift
  detection.
- Added autonomous sealed-failure retry, success-seal repair with stale
  downstream evidence, approval-bound read-only failure salvage, paused-seal
  decisions and continuation, and cancellation that preserves task workspaces.
- Added task result and seal inspection, publication/seal/salvage unit suites,
  and disposable real-Control execution coverage for success, scope violation,
  and completed-claim/nonzero-exit failure.

#### Orchestration Core Increment 2a

- Added effect-once operator action journals, immutable Control task links,
  bounded worker assignments, deterministic readiness and dispatch through
  Control's create-by-ID seam, live attempt reconciliation, autonomous
  original-base retry, activation handshake, and deadline, task, storage,
  repeated-failure, and nested-workflow breakers.

#### Orchestration Core Increment 1

- Added durable initiative, graph, node, approval, and immutable event records;
  exact-digest plan approval/rejection; read-only Control reconciliation and
  retained-storage reports; a pure initiative tree presentation model; and
  orchestration doctor probes.
- Routed `asha initiative` through the trusted Control Python entry while
  keeping orchestration configuration lazy. Dispatch, harness launch, tmux
  mutation, jj workspace creation, and Control record writes remain absent
  until later increments.

#### Instruction and workflow cleanup

- Collapsed the repository guide to project-specific invariants and made each
  plugin README the sole authority for that plugin's version.
- Removed unreachable session guidance, unused loop and harness templates, the
  retired Claude output-style mount, and a duplicate Claude hook installer.
- Replaced model-tiered code orchestration with harness-neutral risk gates and
  removed its unused append-only calibration log.
- Reduced panel persistence to one resumable state file plus its final decision
  artifact; panel transcripts, per-phase files, and the separate index are no
  longer produced.

### Asha Control — Soak fixes, contract freeze, create-by-id (2026-08-17)

- Ran the control->orchestration runway's Phase 3 soak on real work (nine
  Codex tasks across two colocated repositories, four concurrent) and fixed
  every Control defect it found in Control: Codex trust prompt skipped per
  launch for managed workspaces; a dead or absent harness reconciles to a
  terminal state (signal deaths, absent panes, archived tasks no longer read
  `stale`); popups bind to the caller's own tmux client; task start guards
  git HEAD/jj `@-` divergence in colocated sources and imports refs before
  resolving a base; `--json` payloads carry an `existing` flag.
- Added the orchestration prerequisite: idempotent
  `asha task start --task-id UUID` (create-if-absent / return-existing under
  the task lock, no record extension).
- Documented the TUI surface, and froze the Control v1 contract set
  orchestration binds to in `docs/control-contracts.md` (runway Phase 4).
- Closed cold-review issues #52, #53, #55, #56, #57, #59, and #61 as soak
  work: event snapshots are authorized against the owned task record through
  a lock-free store peek; the namespace predicate now judges writable
  ancestry by mode (pre-existing `0775` task workspaces need one
  `chmod g-w,o-w`, printed by every refusal); explicit repo/workspace saves
  bypass Control marker discovery; doctor no longer reports false negatives.

### Asha Control — Persistent jj and tmux task supervision (2026-08-15)

- Added persistent task records, explicit-base jj workspaces, isolated tmux
  sessions, process-safe stop/archive operations, live reconciliation, and the
  terminal Control TUI.
- Added bounded Claude/Codex status events with process-liveness fallback for
  Copilot and OpenCode.
- Added read-only GitHub PR and issue sources: transient bounded metadata,
  non-checkout PR-head fetches, and no GitHub write path.
- Published the current operating contract in `docs/control.md`.
- Made archive reachable through reconciled terminal evidence, added reversible
  unarchive, and added journal-driven interrupted-creation recovery and doctor
  reporting.

### Asha identity v3.0.0 — Compact identity split (2026-08-13)

- Reduced the automatic persona corpus to compact `soul.md`, `voice.md`, and
  `keeper.md` files behind a 24 KiB fail-closed merge budget.
- Moved extended identity, user profile, and writing-voice material into
  task-selected cold references exposed by the `asha-reference` skill.
- Repaired fresh identity provisioning across all four harnesses and removed
  live `communicationStyle.md` and retired memory-search instructions.

Entries below v2.7.0 describe the mechanisms shipped by those historical
releases. Where they name transcript synthesis, retrieval, generic nudges,
operational catalogues, or curator/steward agents, v2.7.0 has retired those
surfaces; they are not current usage instructions.

### v2.7.0 / Session v2.0.0 — Memory System v2 (2026-08-13)

- Made explicit `/session:save` the sole semantic publisher, with a validated
  four-section 4 KiB handoff and current-decisions file.
- Replaced transcript/event/automatic-save machinery with ignored, atomic,
  per-session 2 KiB recovery snapshots and seal-only SessionEnd behavior.
- Added candidate/active/retired learnings with three-session/two-project
  activation; removed confidence tiers, retrieval/nudges, context brokerage,
  operational catalogues, and the memory curator/steward agents.

### v2.6.0 / Session v1.21.0 — OpenCode stable-v1 support (2026-08-11)

- Reinstated OpenCode as a fourth harness against stable v1 (`>=1.15.11`):
  native plural `skills/`, `commands/`, `agents/`, and `plugins/` surfaces;
  wrapper-scoped identity; native JavaScript plugin hooks; installer,
  uninstaller, doctor, dispatcher, capability registry, and brokerage wiring.
- Added exact-session SQLite transcript synthesis from
  `${XDG_DATA_HOME:-~/.local/share}/opencode/opencode.db`, including child to
  root session resolution and project-directory validation.
- Added `tool.execute.before` policy translation, buffered guidance through
  `experimental.chat.system.transform`, manual save, and best-effort clean-exit
  save through plugin `dispose`. No idle checkpointing is claimed.

### Documentation architecture sync (2026-08-08)

- Recast the root README as the installation, capability, plugin, and workspace
  map; detailed invocation and workflow instructions now live with each plugin.
- Replaced the pre-workspace memory model with explicit global, repository,
  workspace-operational, private-local, canonical-knowledge, and harness-native
  stores, including launch-point and save-scope examples.
- Synchronized command examples with installed namespaces and current
  Claude/Codex/Copilot/OpenCode save behavior.

### Session v1.20.0 — workspace management and evidence brokerage (2026-08-08)

Issues #23-#27 and #45-#50: bounded cross-harness workspace context,
source-aware retrieval, workspace bootstrap/doctor, reviewed canonical
knowledge promotion, coordinated multi-repository worktrees, private work-item
registry/adapters, and evidence-backed context/process/capability brokerage.

### Session v1.19.0 — copilot commit gate chained (2026-08-08)

Issue #40 (attended): `copilot-policy-adapter.sh` now carries the Copilot
payload's `cwd` through the Claude-shape translation (previously dropped —
the gate is cwd-sensitive, so without it the chain could not resolve the
project) and chains `save-commit-gate.sh` after policy-guard +
block-secrets. Deny (staged Memory, no proof), allow (hash-bound marker),
and self-filter (non-commit git) pinned through the translated payload in
Test 105. Live in-session deny probe deferred to the post-merge smoke —
the auto-mode classifier correctly refused a temporary live-hook redirect,
and the merged install needs no redirect at all. Copilot `workspace`
capability entry updated; upstream concurrency caveat (#2893) retained:
the gate is a deterrent layer, the writer-side proof remains primary.

### Workspace v1 complete — three-harness parity attested (2026-08-08, session v1.18.0)

Delivery issue 6 of 6 (issue #39) closes the ratified ship gate (decision 3,
PR #28). The first attestation attempt was **held in pass-2 review** (14th
consecutive batch): env-shaped probes are not harness-integration evidence,
the rendered codex/copilot save skills predated `--scope`, and the copilot
auto-save hole was unattested. The re-attestation runs everything under each
harness's REAL runtime (`codex exec` / `copilot -p` executing the probe
commands through their own shell tools in a fixture workspace):

- **Codex 0.147**: detection, save_scope proof round-trip, staged-set
  isolation, AND the commit-gate deny all verified live — the gate blocked an
  unproven Memory commit and consumed the proof on the allowed one. This
  **overturns the 0.142 "shell PreToolUse doesn't fire" verdict** (the
  re-probe the enforcement doc's version caveat demanded).
- **Copilot 1.0.75**: detection + proof + isolation verified live; the gate
  confirmed absent (ungated commit succeeded; proof survived unconsumed) —
  issue #40, attended.
- **Copilot auto-save hole closed** (the #36 deferral): a real sessionEnd
  auto-save was shown committing the workspace plane ungated; the automatic
  path now routes through a plane-aware writer seam
  (`tools/auto-commit-memory.sh`, Test 9d) — legacy no-manifest behavior
  preserved, workspace commits proof-bound + scope-staged + consume-on-use,
  manifest-present-but-unvalidatable fails closed. The gate cannot see
  hook-context commits on ANY harness, so the writer seam is the auto path's
  protection everywhere.
- `asha doctor` now prints each harness's `workspace` capability limitations
  inside its workspace section (Tests WS-12..14); `capabilities.json` entries
  rewritten from the probe verdicts (schema stays v3 per the proposal
  amendment recorded under issue #39); rendered codex/copilot `session-save`
  skills regenerated so `--scope` is reachable on their surfaces.

The workspace-memory proposal's v1 scope is now fully shipped: manifest
validator, detection consolidation + walk, status/doctor, save scopes +
plane gate, destructive-git cross-repo arm, auto-save writer seam, parity
attestation.

### Session v1.17.0 — save scopes + state-based commit gate (2026-08-08)

Workspace v1 delivery issue 4 (issue #36), design ratified via adversarial
consult. `/save` gains `--scope repo|workspace|none`; the writer-side seam
(`tools/save_scope.py`) resolves a scope into its plane mapping —
`plane_base` / `memory_root` / `commit_repo` as three distinct values —
writes a **versioned structured proof** at the plane, and verifies it
immediately before commit. `save-commit-gate.sh` becomes plane-aware by
**repository state, never command parsing** (a spoofed `-C` is irrelevant
when staged sets decide): a pure-bash existence walk keeps the no-manifest
path byte-identical at zero python cost (12-case golden corpus pins it);
manifest-present-but-unvalidatable **fails closed**; both-planes-staged
denies as ambiguous; each plane's proof satisfies only itself. The
Stop-hook net routes v2 locators to the plane's structural proof (the
session-transcript gates stay project-scoped by design). 17 save_scope
unit tests + Test 9c (19 gate pins), tests-first.

### Workspace v2 read side — bounded context + retrieval source (2026-08-08)

Sessions launched inside a valid workspace now receive one bounded background
block naming the workspace/root/active child and the first `##` section of the
workspace operational `Memory/activeContext.md`. The internal renderer is
`workspace_status.py --context`: no git enrichment, strict UTF-8, canonical
containment, delimiter sanitization, 2048-byte excerpt budget by default, and
zero output outside workspaces. `ASHA_WS_CONTEXT_MAX` changes the excerpt cap
(values below 256 or invalid values revert to 2048). `ASHA_WS_INJECT=0`,
`Work/markers/workspace-context-off`, and `Work/markers/silence` disable delivery.

The shared SessionStart handler delivers this block directly at the native hook
seam for Claude, Codex, Copilot, and OpenCode; Copilot receives its verified
top-level `additionalContext` response. The former first-prompt fallback and
cooldown are removed. Canonical workspace `knowledge/` indexes remain intact,
but the v1 retrieval service and operational catalogue were retired by Memory
v2.

### Workspace v3-v6 management CLI — explicit writes, no implicit Git (2026-08-08)

The harness-independent dispatcher exposes the remaining workspace cores:

```text
asha workspace init|discover|doctor
asha workspace knowledge init|lint
asha workspace promote plan|apply|publish
asha workspace worktree create|status|remove
asha workspace work-item create|list|show|link|import|preview|lint|index|promote-plan|worktree-seed
```

The shell layer only routes arguments; each Python core remains the authority
for its exact flags (`--help`) and validation. Knowledge `plan` writes an
explicit review artifact bound to source, evidence, target preimage, and
digest. Pull-request plans also bind the shared Git root, base commit, and
credential-free GitHub repository identity. `apply` accepts only that artifact plus its digest and explicit
confirmation, then revalidates every preimage before writing. In
`pull-request` mode, `publish` requires the same artifact, digest, and explicit
confirmation; it refuses a dirty or ambiguous shared Git root, creates a
digest-named branch, stages only the reviewed knowledge write-set, commits,
pushes that branch, and opens a draft pull request. It never merges or
direct-pushes the base branch.
The shipped review adapter is GitHub CLI; other forges fail closed rather than
being treated as equivalent review infrastructure.
Repository commit/push hooks are disabled by default because they execute
project-local programs. `publish --run-git-hooks` is the separate explicit
authorization to run configured local governance hooks; the draft PR's remote
CI remains the external review boundary either way.
Worktree commands are explicit operations, branch deletion requires its
dedicated flag, and squash-merge cleanup requires review evidence. Work-item
import is offline and requires a scrubbed preview token; `worktree-seed` emits
data only and performs no Git operation.

### Session v1.16.0 + `asha workspace status` — first workspace consumer (2026-08-08)

Workspace v1 delivery issue 3 (issue #35). New dispatcher verb
`asha workspace status [--json] [--start DIR]` (thin `lib/workspace.sh`
shim; no new fallback chain — detection stays with the shared resolver) over
new `plugins/session/tools/workspace_status.py`: manifest validity with
typed errors verbatim, active child repository (cwd-resolved), per-repo
presence/branch/dirty state (reported, never assumed), `shared_git_root`
health, manifest trackedness. `asha doctor` gains the same as a section —
silent outside workspaces, fail-closed on an invalid manifest. Implements
the ratified open-question-1 decision: **manifest committed in
`shared_git_root` by convention**; untracked warns, invalid prints guided
repair (never auto-fix). Suite 15 (10 dispatcher/doctor cases) + 12 python
unit tests, tests-first.

### Session v1.15.0 — project-root consolidation + workspace walk (2026-08-07)

Workspace v1 delivery issue 2 (issue #33). The layered Memory-root detection
algorithm previously existed in **six divergent copies** (three bash, three
Python — no two byte-identical, five distinct layer orders); workspace
detection added to one would not have propagated. It now exists exactly once
per language: `tools/project-root.sh` and `tools/project_root.py`, with each
historical caller declaring its exact layer set, so per-consumer behavior is
byte-identical — pinned by the new Test 9b (12 detector-semantics pins,
green before AND after the rewire) and the existing Python suites. New
`detect_workspace()` primitive walks upward for `.asha/workspace.json`
(stopping exclusively before `$HOME` and `/`, canonical comparison, invalid
manifest = typed verdict, never silent fallthrough) — deliberately consumed
by NOTHING yet; issues 3–4 wire it. Audit: no independent layered fallback
chain remains; exempt-by-design sites (build-root detector in verify.py,
issue-loop's git-only refuse, thin command-MD one-liners, payload-cwd
hooks) are catalogued in PR #34.

### Session v1.14.0 — workspace manifest validator (2026-08-07)

Workspace v1, second of the six increments to land (proposal delivery
item 1, issue #31): `plugins/session/tools/workspace_manifest.py`, a pure lexical
parse/validate layer for `.asha/workspace.json` — typed collected errors,
fail-closed, schema defaults, traversal/absolute-path rejection, the
containment and disjointness rules, and the v1 `operational_root == Memory`
pin, with unknown keys preserved at every level. Deliberately
filesystem-free: worktree existence and symlink canonicalization land with
detection/status (issues 2–3). 38 table-driven tests in
`tests/python/test_workspace_manifest.py`, written RED-first.

### Session v1.13.0 — destructive-git cross-repo arm (2026-08-07)

First build increment of the ratified workspace-memory proposal
(`docs/proposals/2026-08-06--workspace-memory.md`, delivery issue 5 — landed
first because it is independent and closes a live gap): `git -C <dir> push
--force` and the other `-C`/`--git-dir`/`--work-tree` forms previously
evaded `destructive-git`, because the rule required the destructive verb to
directly follow `git` (one accident excepted: a path containing a `.git`
segment re-exposed a matching substring and denied by fluke). The rule now
consumes optional cross-repo global flags (quoted, attached, `=`, repeated,
and mixed-quoted forms); plain cross-repo commit/push stays allowed by
design (workspace saves depend on it). Pass-2 codex review hardened its own
fix batch (9th consecutive fix batch with confirmed defects): mixed-quoted
path tokens (`-C "$ROOT"/shared`) evaded the first arm, exclusions could be
laundered (`… push --force && echo --force-with-lease` allowed — exclusions
are now segment-scoped, the destructive-delete v2.4.0 fix class), and
backslash-newline continuations dodged per-line matching (the evaluator now
normalizes them). The issue-loop preflight gained a cross-repo `MUST_DENY`
probe so a user overlay carrying the pre-1.13.0 rule refuses dispatch. 21
Test 104 pins (`xr_*` + `multiline_ok`). Known residuals documented in the
rule: other global flags (`-c`, `--no-pager`) still bypass — widening is a
separate decision — commit messages quoting a guarded command false-positive
safe-side, and env-prefixed forms were already caught by unanchored
matching.

### v2.5.0 — Overnight issue-to-merge loop (2026-08-05)

Builds the deferred spec in `docs/proposals/2026-08-04--issue-to-merge-loop.md`: a dispatcher that triages open GitHub issues, fixes each safe one test-first in an isolated worktree, cold-reviews the diff, and opens **draft PRs only** — the human merges over coffee, the machine never merges. Code plugin v1.5.0.

- **Safety rails before features, and rails first in the build**: `issue-loop-preflight.sh` enforces a **dual opt-in** (the target repo commits `.asha/issue-loop.json` AND the repo path is allowlisted in `~/.asha/config.json` — a cloned repo cannot self-authorize, a local allowlist cannot enable a repo that never opted in), probes `gh` auth with clean surrender, requires `.asha/worktrees/` git-ignored, and — rail 6 made *runtime* — pipes the loop's own command set through the live policy guard (user overlay merged) before every dispatch: an allow-side deny **or a gutted deny-side protection** refuses to run. 20 cases in `tests/test-issue-loop.sh` (Suite 14).
- **"Never push main / never merge" is structural, not policy**: plain `git push origin main` stays intentionally allowed for humans (pinned in Test 104), so the loop's only push path is `issue-loop-publish.sh` — refuses main/master, foreign prefixes, unregistered worktrees, and dirty trees; hardcodes `--draft`. Worktree cleanup is `git worktree remove` only; the `rm -rf` form stays denied and is now pinned as such (7 new issue-loop cases in Test 104).
- **Engine** (`plugins/code/engines/issue-loop.js`, first engine in the code plugin — write/engines precedent): Triage → Iterate → Review → Publish → Report with commission-loop's verdict discipline — uncertainty fails, a dead agent fails its item, findings outrank the verdict label (the five-criterion triage conjunction is recomputed engine-side), silence is never success (thrown stages become indexed failure envelopes; the run report is mandatory, with a caller-side fallback duty). Worker contract: failing test FIRST or report "no-failing-test"; attempt cap then surrender with diagnosis; worktree evidence checked by the engine, not trusted from the label. The reviewer is **cold** — diff + issue text only, worker reasoning structurally withheld — and judges scope against the Change Budget rule. Wiring test: `tests/js/issue-loop.test.mjs` (13 scenarios).
- **v1 has no outward-write path to the tracker** (triage comments deliberately not built — rejections and needed clarifications live in the run report at `Work/loops/<run-id>/`, manual pruning), no auto-merge ever, and the loop does not run against asha itself until it has a track record on lower-stakes repos.

### v2.4.0 — Usage-insights remediation (2026-08-04)

Five repairs driven by a `/insights` review of 145 sessions. Each maps a recurring real-world failure to the mechanism that should already have carried it.

- **`destructive-delete` policy rule** (session v1.12.0) — `rm -r/-f`, `rm` of a glob or archive, `shred`, `gh repo delete` now deny by default; `destructive-git` gains `filter-repo`/`filter-branch`. Motivating incident: two `.7z` archives deleted before extraction, forcing re-download. Exemptions are deliberate and tested — `docker rm`, `git rm`, `npm rm`, `node_modules`, `.venv`, `/tmp` — because an over-broad rule gets disabled and then protects nothing. Override: `ASHA_ALLOW_DESTRUCTIVE_DELETE=1`. 19 new cases in Test 104.
- **Negative claims require an evidence trail** (`modules/research.md`) — the severity markers only ever covered *hedged* claims; confident assertions of absence ("no update exists", "no such file", "not version-controlled") attracted no marker and were the highest-frequency correction in the review. Negative findings now carry a `Checked:` line, with an authoritative-source table. Two rules generalize the specific incidents: **a pin is a claim, not evidence** (a branch/tag in config says what was selected, never what is available) and **a cache is not its source** (absence from an index means *not indexed*).
- **`roleplay-gm` made structurally read-only** (rp v0.2.0) — was `Task, Edit, Write, Bash`, now `Task, Read, Grep, Glob`. It had write access it was never instructed to use, and lacked the `Read` its own instructions required ("Read `Memory/invariants.md` at session start"). It drafted blind against the continuity contract while able to bypass it: the turn loop has the *calling command* append only on a clean verdict, so a GM that writes its own draft skips the gate entirely. Follows the `claim-verifier` allowlist-as-enforcement pattern. Also fixed a stale `rp-validator` reference (renamed to `continuity-reviewer` in v2.1.0).
- **Decline-once directive** in the per-turn RP routing fragment — a session was abandoned after refusals oscillated mid-scene and poisoned the context. Oscillation, not refusal, is the expensive failure: state the boundary once and hold it. Paired with an explicit ban on authoring PC actions.
- **RP portability** (rp v0.2.0) — the plugin's README promised the *nouns* stay in the project; the implementation contradicted it. Canon paths now resolve through a project-owned `Memory/canon-layout.md` register (template shipped, historical defaults preserved so existing projects need no edit). Campaign proper nouns removed from shipped primitives: the `rp-priced-stakes` `match_regex` carried one campaign's vocabulary (`doorman`, `mystic door`, `dollhouse`) and so fired only there, and `roleplay-gm`/`canon-writer` hardcoded a specific setting.

**Core de-personalization.** The same rule applied to the layer every project installs, where a foreign proper noun costs the most:

- **`no-broad-home-scans` was username-hardcoded** — its regex matched `/home(/pknull)?`, so on any other machine a full scan of `/home/<someone-else>` was **allowed**. The guard protected exactly one account. Now `/home(/[^/[:space:]]+)?`, denying for any user while leaving scoped paths (`/home/<user>/code`) allowed. Regression cases added to Test 104.
- **`recall_fixtures.yaml` shipped the maintainer's benchmark to every install** — `lib/install.sh` seeds it into each new `~/.asha/`, so a fresh user received twelve fixtures expecting memories (`project_egregore_setup`, `reference_home_network`) that could never exist for them. They score 0 forever, and the file's own comment explains the cost: *"A permanently impossible fixture would conceal real score regressions."* It then shipped twelve of them. Four also referenced the retired marketplace flow. Replaced with a documented, empty starter — `recall_bench` handles zero fixtures cleanly (`score … if cases else 0.0`), and existing `~/.asha/recall_fixtures.yaml` files are untouched because install only seeds when absent.
- **Personal names removed from core prose** — a named-vault aside in `pattern_analyzer.py`'s RP calibration guard, and a personal memory id used as the worked example in the memory-maintenance skill.
- **`vault-structure` content root widened** — was anchored on the literal `Vault/`; now matches any of `Vault|Lore|Wiki|Codex|Compendium|Archive`, with the same bucket taxonomy as the exclude. The root stays a *named* anchor deliberately: it is what scopes the rule, and a bare wildcard degenerates the trigger into "every write not in a bucket" — measured at 129/129 markdown files in this repo, `CLAUDE.md` and every doc included. Test 104c pins that blast radius while leaving the root list extensible. Projects whose content lives elsewhere redefine the row in `~/.asha/policies.json`.

**Adversarial review pass (2026-08-04, Codex as external reviewer + self-review).** The four remediation commits were themselves reviewed before release; 13 findings, all verified against the live guard before fixing. The ones that mattered: the v1 delete rule **denied the toolkit's own marker cleanup** (`rm -f Work/markers/…` in `/rp:end`, `/session:silence`, `/session:restore`) — a guard that blocks its own shipped workflows gets overridden into uselessness; an exemption string anywhere in a command suppressed the whole rule (`rm -rf important && mkdir -p /tmp/stage` was allowed), fixed by scoping path exemptions to the rm segment and giving archives their own prior rule with **no** path exemptions; quoted archives (`rm "backup.7z"`) slipped the terminator; `~`/`$HOME`/quoted forms — the most natural phrasings — bypassed the home-scan rule entirely; the priced-stakes nudge was case-sensitive (sentence-initial capitals never fired) and unbounded (`impact` fired via `pact`), fixed with a new opt-in `match_ci` engine flag plus word-boundary discipline; scene-state maintenance was orphaned by the roleplay-gm allowlist cut, redesigned as a `SCENE_STATE_DELTA` the GM emits and `/rp:turn` applies only on a clean verdict — state now rides the same gate as prose; `/rp:turn` and the priced-stakes fragment still hardcoded the stake register the canon-layout work was meant to own; and README's per-plugin detail sections carried versions two releases stale, outside `validate-versions.sh`'s net (now its Test 5). Residual gaps are documented in the rules' `_comment` fields rather than silently carried.

**Decisions round (same day).** Working the remaining report items to explicit rulings: **`commission-loop` engine** (write v1.9.0, `engines/commission-loop.js`) — the generalized adversarial commissioning harness: N workers draft one brief from cycled angles with every claim citing a source verbatim; per-draft verifier panels are instructed to refute (uncertainty fails, a dead verifier fails the draft); only survivors are ranked, rejects return with their findings, and the engine itself never writes a file (agents are no-write by instruction, or structurally via read-only `workerAgentType`/`verifierAgentType`) — promotion is the caller's explicit act. Wiring test executes the real engine body (`tests/js/commission-wiring.test.mjs`). Plus two module lines closing the last asha-shaped report items: a **change-budget scope contract** in `cognitive.md` (file list, per-file intent, and adjacent temptations surfaced separately as "out of scope, want it?" before 3+ file work) and **project-root-relative deliverable paths** in CORE.md Output Defaults. The overnight issue-to-merge loop was deliberately deferred with a captured spec (`docs/proposals/2026-08-04--issue-to-merge-loop.md`).

**Adversarial review, round 2 (2026-08-05, Codex again — this time over the fixes and the new engine).** 19 findings, every one verified live before fixing; the reviewer also *corrected this session's own diagnosis once* (the commission-loop erasure is the thrown-stage path, not agent-null). Headlines: the engine's "structural write boundary" claim was **false for workers** (docs now honest; `workerAgentType` added for a genuinely structural boundary); `SCENE_STATE_DELTA` rode *around* the continuity gate instead of through it (now a reviewed input with a `scene_state_mismatch` category, defined merge semantics, and application on the accept-anyway path — plus `/rp:end` refuses to canonize unaccepted surrender blocks); a user-layer policy override silently migrated to lowest priority (merge now replaces in place; Test 104d); archives hid behind adjacent operators and quoted metacharacters (`rm backup.7z&&ls`, `rm "backup&old.7z"`); `find ~alice` scanned another account's home unchallenged; a verifier returning `verdict:pass` alongside a hard finding survived (findings now outrank the label); ranker duplicates/partials could silently discard verified work; and the wiring-test mock diverged from real runtime semantics (throw→null now modeled). Residuals stay documented in `_comment` fields, not silently carried.

**`write` plugin de-specialized (v1.8.0 → v1.9.0 same cycle).** The last domain plugin carrying one project's material:

- **`prose-analysis` hardcoded a voice doc** — one project's style guide path, with an "**Always** read it first" best-practice and a "missing → request location" fallback. In any other project the glob resolved nothing and the agent proceeded on assumed voice standards. Now a convention search (`**/*StyleGuide*.md` among generic candidates), with an explicit declaration — a manifest's `slots.voiceSpec` or a user-given path — taking precedence, and a refusal to proceed on assumed standards when nothing resolves.
- **A project's canon shipped inside a generic agent** — a project-specific checks block listing coined transformation-anatomy terms and their body-location constraints. Replaced by the *generalizable* half: constrained-term checking, where a term carries a constraint (location, rank, material, direction) that prose drifts on before it drifts on the term itself, and where the negative cases must be written out because the wrong answers are the adjacent ones.
- **`craft-core-universal` profile mapping** — the per-profile column table became a template for a project's own mapping, plus the three honest relationships a mapping can express (`enforced via core` / a named category / `cf.` for adjacent-but-not-identical) and guidance on what should *stay* profile-specific. The engine itself was already generic (`profileKey = a.profile || P.mode || 'custom'`, no built-in list); only its description string claimed a fixed list of two profiles.

### v2.3.0 — OpenCode support dropped (2026-07-27)

Operator decision following the #14 survey: OpenCode ≥1.18 moved session transcripts to sqlite, breaking Asha's memory capture — the system's value core — and the fix (a sqlite reader backend) was judged not worth carrying for the least-used harness. Asha is now a **three-harness** toolkit (Claude Code, Codex, Copilot CLI).

- Removed: `harnesses/opencode.sh`, the `asha-guardrails.js` emission + `opencode-policy-adapter.sh`, jsonl_reader's opencode backend, dispatcher/doctor/registry/capabilities wiring, the opencode test suite, and all opencode branches in shared handlers and save tools (session plugin v1.11.0).
- Live artifacts were uninstalled from the reference machine before the code was removed; other machines: check out a pre-2.3.0 tag and run `./uninstall.sh --target opencode`, or delete the asha entries under `~/.config/opencode/` manually.
- Retirement record with the final plugin-API survey verdicts preserved in `docs/harness-enforcement.md`; follow-up issues #16/#17 closed as not planned.

### OpenCode plugin-API survey — verdicts for all four parity questions (2026-07-27)

Closes issue #14 with the probe-first method (isolated `XDG_*` rig, instrumented plugin, local ollama model). Live verdicts in `docs/harness-enforcement.md` "Plugin API survey": the plugin surface is far richer than the one `tool.execute.before` hook asha used — `chat.message` fires per user prompt, a catch-all `event` stream delivers `session.idle`, and `experimental.chat.system.transform` injects. At that release, OpenCode's move to SQLite broke `/save`; v2.6.0 later supplied the SQLite backend and reinstated support. This entry remains the historical survey record.

### Session v1.10.0 — Copilot lifecycle: auto-save + orphan recovery (2026-07-27)

Closes issue #13 (wired on operator opt-in) — the last substantive Claude-parity gap on Copilot. Live-probed on 1.0.75, then verified end-to-end:

- **sessionEnd verdict** — fires on clean exit with `{sessionId, timestamp, cwd, reason}`; reasons observed live: `complete` (non-interactive `-p`) and `user_exit` (interactive `/exit`); SIGKILL fires nothing. sessionStart fires at first prompt submission and carries `initialPrompt`.
- **Lifecycle wiring** — new installer-generated `~/.copilot/hooks/asha-lifecycle.json`: sessionStart → `session-start.sh` (side effects only; context injection naturally discarded — the custom-instructions layer already injects), sessionEnd → `session-end.sh` (camelCase payload, copilot clean-exit reasons, detached save; `COPILOT_CLI=1` overrides inherited `ASHA_HARNESS`).
- **Crash-safe orphan trail** — copilot has no per-tool event capture, so sessionStart appends one identity breadcrumb event stamped with the harness uuid; a crashed session's work is recovered from its surviving native transcript at the next session start. Verified live: SIGKILL mid-session → recovered + synthesized next start.
- **False-orphan guard (all harnesses)** — a session whose `wwa-session` stamp is already published in activeContext.md is no longer re-recovered on every post-save session start.
- **Doctor + uninstall symmetry** — `asha doctor copilot` now byte-checks the guardrails, nudges (previously uncovered), and lifecycle files, `--fix` rewrites them; uninstall removes the lifecycle file. New `test_orphan_detection.py` unit suite.

### Session v1.9.0 — Codex PostToolUse verdict: fires but discards (2026-07-27)

Closes the verification gap from the 2026-07-26 codex hook work (issue #15). Four isolated-`CODEX_HOME` probes on codex 0.145, with the proven UserPromptSubmit injection as positive control:

- **Fires, but stdout is discarded** — PostToolUse fires for plain shell (`tool_name: "Bash"`, identical under `unified_exec = true`) and successful `apply_patch` (native `tool_name: "apply_patch"`); not for sandbox-rejected calls. Hook stdout never reaches the model or the session transcript in any shape — there is no PostToolUse injection channel.
- **Payload is Claude-shaped** — `hook_event_name` present (argument-free nudge-engine registration resolves correctly), plus full `tool_name`/`tool_input`/`tool_response`/`tool_use_id` for row gates.
- **`suggest-compact` harness-gated to claude+copilot** — an ungated row burned the shared tool-count and stamped the 2h cooldown for output codex discards, suppressing the nudge for a later Claude session. New Test 92f guards the gate (codex skipped with counter untouched; copilot still fires).
- **Bonus verdicts** — codex honors `matcher`, and aliases `apply_patch` into the `Edit|Write|MultiEdit` class (so post-edit-lint's registration does fire on codex file edits). Full verdict: `docs/harness-enforcement.md` "Codex PostToolUse".

### Session v1.8.0 — Learnings durability: migration decoy fix (2026-07-27)

Fixes issue #12: `migrate-okf` relocated the learnings store to `~/.asha/learnings/` while leaving the legacy flat file behind untouched — silently dropping users out of existing backup arrangements (e.g. a dotfiles symlink covering `learnings.md`) and leaving a stale decoy that makes a restore look successful.

- **Supersession banner** — after a successful migration, each legacy flat file is stamped (idempotently) with a banner + sentinel declaring it a frozen pre-migration snapshot; original content preserved verbatim below (still the rollback path). Stamping writes through symlinks (atomic replace of the resolved target), so an externally-tracked copy becomes self-describing as stale.
- **Backup-coverage warning** — migration (including `--dry-run`) now warns on stderr and in the report JSON when a legacy file is a symlink or resolves outside `~/.asha`: the bundle directory the store moved to is outside that arrangement's coverage.
- **`legacy-status` divergence check** — new `learnings_manager.py` verb, run warn-only by `/save` and `/session:consolidate`: flags an unstamped flat file next to the live bundle (the stale-decoy state where a restore would resurrect pre-migration data).
- **Durability documented** — the bundle is local-only by default; `docs/memory-architecture.md` "Durability & backup" states it and shows how to extend a dotfiles arrangement to cover `learnings/` + `learnings-archive/`.

### Session v1.6.0 — Copilot guidance-nudge parity (2026-07-26)

- Live-probed Copilot CLI 1.0.68's hook contract: events fire with no feature flag or trust gate, payloads carry no `hook_event_name` (argv registration instead — Copilot shell-splits), hook processes receive `COPILOT_CLI=1` + `CLAUDE_PROJECT_DIR`, raw stdout is discarded, and the ONLY injection channel is a top-level `{"additionalContext": ...}` JSON response (isolated by key: `systemMessage` et al. do nothing).
- Wired accordingly: `asha_harness()` detects Copilot via `COPILOT_CLI`; the nudge engine emits the additionalContext shape for copilot on every event; new `~/.copilot/hooks/asha-nudges.json` initially registered userPromptSubmitted + postToolUse (installed/uninstalled symmetrically). Production RP probe answered INJECTED. Workspace v2 later added the now-live-verified sessionStart registration. Full contract: `docs/harness-enforcement.md` "Copilot hook contract".
- Remaining Claude-parity gap, deliberately opt-in: sessionStart/sessionEnd side-effect wiring (orphan recovery + automatic clean-exit save).

### Codex hook enablement — feature gate, trust preservation, doctor coverage (2026-07-26)

- Live verification on codex 0.145 proved the asha hook fence works end-to-end (isolated `CODEX_HOME` replay: RP fragment reached the model) and exposed three defects, all fixed: the installer never set the required `[features] hooks = true` (now `_codex_ensure_hooks_feature` — adds when absent, never rewrites an explicit value); the fence excise destroyed codex's hash-bound `[hooks.state]` trust store on every reinstall (now preserved; Test 106d replays the failure; 11 production slots restored from backup); the doctor's codex hook-path check passed vacuously (crashed on `[hooks.state]`, silenced) — now walks nested commands and reports the feature gate + trust-slot count.
- Production codex hooks are enabled on the reference machine; full verdict in `docs/harness-enforcement.md` "Codex hook gating".

### Session v1.5.0 — Memory recall economics (2026-07-26)

Three disciplines ported from harness-native memory prompts into Asha's own stores; comparison in `docs/memory-architecture.md`.

- **Index-first injection** — SessionStart now injects one capped line per learning across the WHOLE bundle (`render-index`, hot-first, honest truncation tail) instead of the top-10 full bodies. Same byte budget, ~4× concept coverage; bodies Read on demand via the memory-lexical nudge. `ASHA_LEARNINGS_INJECT=hot` reverts.
- **`/session:consolidate`** — periodic four-phase compaction (orient → gather signal → consolidate → prune/index): merge drift, contradict disproven patterns, `retire` concluded records to `~/.asha/learnings-archive/` (new manager verb; full text preserved, out of every live surface), keeper.md calibration-log folding behind interactive confirmation, index-budget enforcement.
- **Broad-entry scrutiny** — BM25-style length normalization in `memory_retrieval.rank()` plus firing gates in the nudge: sprawling catalogue entries (≥25 tokens) are score-discounted, never fire on a lone rare token, and need three agreeing tokens. Live recall benchmark held at 12/13 hit@5.

### Session v1.4.0 — Declarative guidance-nudge engine (2026-07-25)

- New advisory counterpart to the policy guard: `hooks/handlers/nudge-engine.sh` evaluates declarative rows from `hooks/nudges/rules.json` (+ user layer `~/.asha/nudges.json`, merged by id) and injects context fragments — informational only, never blocking. Pattern extracted from severity1/claude-code-prompt-improver; its payload nudges were not adopted (largely absorbed by current harness behavior).
- Three ad hoc injections migrated to registry rows and their bespoke scripts retired: `memory-lexical` (was `hooks/memory_nudge.sh`), `rp-routing` (directive text now a single-source fragment, was inlined in `harness-response.sh` and emitted by `user-prompt-submit.sh`), `suggest-compact` (was `handlers/suggest-compact.sh`; cooldown is now engine-managed).
- Generic per-row gates (tool/regex/harness/marker/silence/init/cooldown), kill switches (`disable_env`, `Work/markers/nudge-<id>-off`), and priority-merged single-response output per event. Dynamic payloads via an allowlisted `nudge-builtins.sh` dispatch.
- Event resolved from the stdin payload's `hook_event_name`: argument-free registration survives hook runners that do not shell-split command strings (Codex TOML).
- Tests: engine coverage (RP routing claude/codex, kill switches, compact threshold/cooldown/silence, user-layer merge, harness/tool/env gates) + installer assertions retargeted; full suite green.

### Admin v0.3.0 — Proton Mail Bridge skill (2026-07-23)

- Added localhost-only Proton Mail Bridge administration through a stdlib Python helper: safe reads, structured search and triage, and hash-bound two-phase draft/send/move/delete operations.
- Enforced verified STARTTLS, UID-based message identity, native MOVE, move-to-Trash deletion, bounded MIME parsing, Bcc envelope privacy, and credential redaction.

### v2.2.0 — Ecosystem audit remediation (2026-07-22)

Full-project audit (goals, effectiveness, 88-script inventory, reachability) followed by fixes for all ten findings. Also rolls up the 2026-07-21 policy-guardrail work below.

- **Session v1.3.0** — dead memory-index feature removed (`post-tool-use.sh` no longer invokes the nonexistent `memory_index.py`; scaffolding template stops promising `memory_index.py`/`reasoning_bank.py`); orphaned `run-python.sh` deleted; `jsonl_reader.py` fully self-contained (no import path into a private checkout); save.md baseline capture resolved via `ASHA_BASELINE_CAPTURE`/config, not a personal path; both session skills documented.
- **Installer** — per-harness failure isolation in `asha_install_main` (one harness failing no longer aborts the rest; per-harness summary, non-zero exit on partial failure).
- **Code v1.4.0** — new `asha calibration` dispatcher verb makes `bin/calibration` reachable everywhere; orchestrate/complexity-routing docs use it; postgres skill documented.
- **Admin v0.2.0** — SKILL prose de-localized (repo paths resolve via `asha_root`, not a private checkout path).
- **Docs** — private checkout paths swept from all shipped prose (INSTALLER.md, secrets.md, memory-architecture.md, test-ping); README/CLAUDE.md version tables re-synced (session detail section had drifted to 1.0.0, write to 1.5.0/9-agents).
- **Tests** — shellcheck now covers `bin/ lib/ harnesses/ identity/` + root shims; `validate-versions.sh` cross-checks every plugin README version against both top-level tables; new `test-install.sh` (sandboxed round-trip incl. failure isolation) and `test-identity-merge.sh` (merge-script smoke) suites; bash-safety flags classified and annotated repo-wide.

### Policy guardrails made reachable and enforcing (2026-07-21, rolled into v2.2.0)

- **Session v1.2.0.** Two independent defects meant **all four policy rules were doing nothing**; both are fixed and verified live.
- **Fixed: file-path rules were unreachable.** `policy-guard.sh` was registered on `matcher: "Bash"` only, so `memory-protection` (`tool: "Write|Edit"`) and `vault-structure` (`tool: "Write"`) had never received a payload. Added a second `Edit|Write|MultiEdit` registration, claude-only via `_asha_harnesses` — on Codex `pretooluse_policy_ask` degrades to a hard deny, so a Codex-side registration would over-block. `memory-protection` has now fired for the first time.
- **Fixed: `ask` rules were inert.** An `ask` decision is auto-approved without surfacing a prompt under an auto-accept permission mode. `no-broad-home-scans`, `destructive-git`, and `memory-protection` converted `ask` → `deny`; each keeps its existing `override_env` escape hatch. `vault-structure` stays `warn` (log-only by design).
- **`memory-protection` exclude list corrected** — `scratchpad.md` and `ideas.md` added. `skills/memory-maintenance/SKILL.md` declares both "free-form, model-maintained", so the new `deny` would otherwise have hard-blocked documented behavior. The inert `ask` had hidden this.
- **Fixed: a pattern beginning with `--` was silently unmatchable.** Both evaluators called `grep -Eq "$pattern"` without an end-of-options guard, so `grep` parsed a leading `--` as an option. With `grep` being ugrep here, that exits rc=2, and the existing `2>/dev/null` made it indistinguishable from "no match" — a `command_regex` starting with `--` produced a silently dead rule, an `exclude_regex` starting with `--` produced silent over-blocking. All ten call sites in `policy-guard.sh` and `violation-checker.sh` now use `grep -Eq -- "$pattern"`. Guarded by new Test 104b.
- **`destructive-git` retargeted to match how work actually gets destroyed.** It permitted the operation an agent really reaches for while blocking the safe alternative. `--force-with-lease` is now **allowed** (it was blocked only because `--force` is a literal prefix of it); `git checkout -- <path>`, `git checkout .`, `git restore <path>`, and `git clean -f/-fd` are now **blocked**, with the reason pointing at `git stash` as the recoverable substitute. `git restore --staged` and `git rebase` stay allowed — the former does not touch the working tree, the latter is reflog-recoverable.
- **New Test 107 (rule reachability)** — asserts every rule's `tool` is covered by a registered `policy-guard.sh` matcher. Verified to fail against the previous wiring (naming all three dead rules) and pass against the new one. Test 104 previously could not distinguish `deny` from `allow`, since both produce empty stdout; its helper now reads the exit code.
- Caveat: `override_env` cannot be applied inline (`ASHA_ALLOW_DESTRUCTIVE_GIT=1 git push --force` will not work) — the hook reads its own environment, not the command's prefix. Set it in the session environment at launch.

### Unreleased — Save preflight hardening (2026-07-17)

- **Session v1.1.0** — new `save-preflight-env.sh` single-entry preflight: validated layered `ASHA_ROOT` detection (stale `config.json` caught at resolution, not five steps later), required-tool manifest check with a documented manual fallback (`docs/save-manual-pipeline.md`), and a hash-bound `save-gates-ok` marker.
- **New `disk_truth` gate** in `save_preflight.py` — disk is ground truth over Memory notes; `activeContext.md` references to nonexistent paths and future `lastUpdated` stamps are flagged as contradictions (warn-level).
- **New `save-commit-gate` PreToolUse hook** — mechanically refuses any `git commit` touching `Memory/` until all continuity gates pass; the marker is invalidated automatically if `activeContext.md` changes after gates pass. Override: `ASHA_ALLOW_UNGATED_MEMORY_COMMIT=1`. Memory commits under an active silence marker are refused outright.
- **Write v1.6.0** — new `claim-verifier` agent (structurally read-only via tool allowlist) + `verify-consistency-report.yaml` recipe: consistency reports are untrusted model output; rewrite-triggering claims get independently verified against the manuscript (not state files) into a confirmed/denied matrix before any revision proceeds.
- **Code v1.3.0** — new `fix-loop.yaml` recipe: test-gated autonomous fix loop over an issue backlog; unattended counterpart to `bug-investigation.yaml` with human checkpoints replaced by mechanical gates (reproduction-required, red-before-green, full-suite-plus-regression, revert-on-collateral) and a shipped/needs-input ledger.
- **Session modules** — ground-truth hierarchy rule (`live state > disk > notes`, correct the lower tier) in `memory-ops.md`; chunk-large-deliverables-to-files rule in CORE Output Defaults.

### Unreleased — Ecosystem audit prune (2026-07-10)

- **13 → 9 plugin namespaces** — schedule (scheduler), devops, prompt, and output-styles retired.
- **Agents 46 → ~23** — 15 removed, 7 consolidated/converted (write 17→10; code 15→5; database-reviewer → code `postgres` skill; image-engineer → image `generation` skill; book-maker absorbed into book-export).
- **Commands 23 → 14, skills 24 → 15** — `/asha:init` merged into `/session:init`; session spawn/agents/stop-agents/note/prime, code:checkpoint, partner-sentiment removed; verify-app folded into `/code:verify`.
- **Portable-first policy adopted** — a Claude-native equivalent is never sufficient grounds to remove a cross-harness component (reopened and kept: code:review, orchestrate stack, session:loop, code:verify, skill-creator, security-review).
- **Panel agents delegable** — all 6 gained frontmatter; vendored `fabricator` replaces the external agent-fabricator dependency.
- **ASHA_ROOT config fallback** — installer writes `asha_root` to `~/.asha/config.json`; commands/hooks resolve it under bare (non-dispatcher) launches.
- Full rulings: `Work/panels/2026-07-10--ecosystem-audit/`.

### Unreleased — Copilot-native distribution + doctor + init-repo (issue #3)

- **`asha build copilot`** — packages namespaces as native Copilot CLI plugins
  (`dist/copilot/`: per-plugin `plugin.json`, converted command-skills,
  `.agent.md` agents, marketplace index + `enabledPlugins` snippet). Verified
  live: local marketplace add → plugin install → skill fires under plain
  `copilot` (CLI 1.0.65). Hooks never packaged (copilot-cli#2540 + schema
  mismatch). Mechanism: [docs/distribution-copilot.md](docs/distribution-copilot.md).
- **`asha doctor`** — front door for `bin/asha-drift-check.sh`, now with a
  copilot target (symlinks, command-skill freshness, guardrails content,
  `--fix` self-heal), bin/identity sections, and a claude hook audit that
  matches by path-prefix (tag-stripped hooks are no longer invisible).
- **`asha init-repo`** — scaffolds `AGENTS.md`, team instruction stubs, and
  `.github/copilot/settings.json` into a target repo; `--check` CI mode with
  managed-marker DRIFT/LOCAL semantics; composes with native `copilot init`.
- **Persona remains wrapper-only by design** (issue #3 proposal 4 declined):
  `asha copilot` is Asha; plain `copilot` is vanilla — parity with `asha
  claude` vs `claude`.

### Unreleased — Codex compatibility refresh

- **Codex hook TOML now emits the documented nested schema** (`[[hooks.Event]]` matcher groups with nested `[[hooks.Event.hooks]]` command handlers) instead of the older flat shape.
- **Codex native execution-policy rules** — `asha install codex` writes `~/.codex/rules/asha.rules` with `prefix_rule()` prompts for narrow high-risk commands (`find /home`, `bfs /home`, destructive git). This is a coarse native fallback while PreToolUse remains unreliable for Codex shell.
- **Codex hook event list refreshed** — includes PreCompact/PostCompact/SubagentStart/SubagentStop, and unsupported Claude-only events still warn/drop.

### v1.19.0 (2026-06-24) — Cross-harness parity: persona, operational layer, Copilot guardrails

- **Copilot persona injection** — fixed (was wrongly "deferred / manual per-project"). `asha copilot` exports `COPILOT_CUSTOM_INSTRUCTIONS_DIRS` at a cache dir whose `.github/instructions/asha.instructions.md` carries the merged identity; per-launch, so plain `copilot` stays persona-free. Verified live on CLI 1.0.63.
- **Operational layer on Codex + Copilot** — `operation.md` + the learnings hot tier now reach both. Codex supports `SessionStart`, but Asha uses the verified file-based `model_instructions_file` path for required context; Copilot receives a second `asha-operational.instructions.md`.
- **Guardrail re-tests** — Copilot 1.0.63 `preToolUse` **fires + denies** (the prior "won't pursue / unsafe" verdict was stale); Codex 0.142 still does **not** fire for shell (`unified_exec`, re-confirmed with a match-all hook + trust-bypass).
- **Copilot guardrails wired** — `copilot_install_hooks()` (was a no-op) writes a dedicated `~/.copilot/hooks/asha-guardrails.json` → new `plugins/session/hooks/handlers/copilot-policy-adapter.sh`, which bridges Copilot's hook contract (flat schema, stdout `permissionDecision`, stdin `toolName`/`toolArgs`) to the shared `policy-guard.sh` + `block-secrets.sh` — no policy logic duplicated. Soft deterrent (copilot-cli#2893, fails open). Historical test result: Claude ✅, Copilot ✅, Codex 0.142 tested shell path ✖; current Codex docs establish partial hook coverage beyond that path.
- Docs: `docs/harness-enforcement.md` rewritten with the live findings; README + INSTALLER harness rows updated. Tests: `test-hooks.sh` Test 105 (adapter); suite 84 hook tests green.

### v1.18.0 (2026-06-17)

- **Dispatcher**: unified the three `asha-{claude,codex,copilot}` launchers into one positional `asha` dispatcher — `asha [install|uninstall] [harness] [args]`. Install/uninstall engines extracted to `lib/`; top-level `install.sh`/`uninstall.sh` are thin shims; `asha-<harness>` kept as back-compat shims.
- **Policy engine**: declarative PreToolUse guardrails (`plugins/session/hooks/handlers/policy-guard.sh` + `policies/rules.json`, optional user layer `~/.asha/policies.json`) — `deny`/`ask`/`max_per_session`, fail-open. Seed rule `no-broad-home-scans`. Claude and Copilot enforcement are live-tested. Codex hooks can cover supported simple Bash, `apply_patch`, and MCP calls, but not every `unified_exec` shell path or every tool class; Asha's 0.142 shell probe did not fire.
- **session_state**: ephemeral per-session counters (`state.sh`, `~/.asha/session-state/`) that make policies stateful (rate limits); cleared at session end.
- **Docs**: new "Harness support & behavior" and "State model: guardrails, session_state, and memory" sections.

### v1.17.0 (2026-03-09)

- **Write v1.5.0**: Claude Book feature parity
  - 3 new agents: book-analyzer, bible-merger, perplexity-improver
  - style-analyzer skill (quantified prose analysis)
  - Total: 16 agents

### v1.16.0 (2026-03-08)

- **Write v1.4.0**: Novel-specific agents from one project
  - novel-character-reviewer, novel-continuity-reviewer
  - novel-state-updater, novel-style-linter

### v1.15.0 (2026-03-08)

- **Write v1.3.0**: Perplexity detection and novel state
  - perplexity-gate skill (local Ollama + Ministral)
  - novel-state skill (bible/state/timeline structure)
  - Removed ai-detector (replaced by local perplexity)

### v1.11.0 (2026-02-13)

- **Asha v1.18.0**: Confidence-tracked learnings
  - Learnings rise on confirmation, decay on contradiction
  - Secret scrubbing for event logs
  - ECC review integration

### v1.9.0 (2026-01-29)

- **Panel system v5.0.0**: Full persistence and panel management
  - `--resume <id>`: Continue interrupted panels
  - `--list [--status=X]`: Query panel index
  - Per-phase state files in `Work/panels/`
- **Asha v1.8.0**: Cross-project identity layer
  - `~/.asha/` for identity (soul.md, voice.md, keeper.md)
  - `/asha:save` captures keeper calibration

### v1.8.0 (2026-01-28)

- **Scheduler v0.1.0**: Cron-style task automation
  - Natural language time parsing
  - cron and systemd backend support
  - Rate limiting and security constraints

### v1.7.0 (2026-01-26)

- **Image v1.1.0**: AI image generation
  - comfyui-prompt-engineer agent
  - SD prompt crafting and workflow design

### v1.6.0 (2026-01-26)

- **Domain restructuring**: Organized by workflow type
- **Code v1.1.0**: Development workflows, 15 agents
- **Write v1.2.0**: Creative writing, prose craft

### v1.5.0 (2026-01-16)

- Fixed hook handler permissions
- Version validation script
- Asha v1.5.0 with robust memory indexing

### v1.3.0 (2026-01-07)

- Panel system v4.2.0 with --format and --context flags
- Audit and cleanup of stale references

### v1.0.0 (2025-11-08)

- Initial marketplace release

## Engineering release history

Entries below v2.7.0 are release records, not current instructions. Memory v2
supersedes their transcript synthesis, automatic save, retrieval, generic nudge,
operational catalogue/context-brief, and memory curator/steward mechanisms.

### v2.7.0 / Session v2.0.0 (2026-08-13) — Memory System v2

- Semantic publication is explicit-only and validates the two-file compact
  schema before commit/push.
- Cross-harness hooks now maintain bounded project-local recovery snapshots;
  SessionEnd only seals and prunes.
- Learnings use candidate/active/retired states with stable session/project
  evidence. Transcript synthesis, auto-save, retrieval/nudges, operational
  catalogues/context brief, and memory curator/steward surfaces were removed.

### v2.6.0 / Session v1.21.0 (2026-08-11) — OpenCode stable-v1 harness

- Reinstated OpenCode as the fourth harness with native plural config surfaces,
  generated command/subagent Markdown, plugin policy/context/lifecycle wiring,
  wrapper-scoped persona, dispatcher/install/uninstall/doctor coverage, and a
  minimum CLI version of 1.15.11.
- Added exact-session SQLite transcript parsing from `opencode.db`, child to
  root resolution, project validation, and OpenCode branches throughout the
  save/preflight pipeline.
- Lifecycle claim is deliberately bounded: manual save plus best-effort clean
  exit from plugin `dispose`; no idle checkpointing. Repository tests cover the
  renderer and backend; production plugin delivery remains un-attested.

### Session v1.20.0 (2026-08-08) — workspace v2–v6 + evidence brokerage

PR #51 closed the remaining roadmap in one batch: issues #23–#27 (registry,
adapters, brokerage) and #45–#50 (workspace read side).

**Read side (v2)** — `workspace_status.py --context` renders one bounded
background block: workspace name/root/active child plus only the first `##`
section of the workspace operational `Memory/activeContext.md`. Sanitization
precedes UTF-8 byte caps, canonical containment stops a symlinked memory path
importing foreign content, and no manifest means no output and no renderer
startup. Excerpt budget 2048 bytes (`ASHA_WS_CONTEXT_MAX`; below 256 or invalid
reverts). Kill switches: `ASHA_WS_INJECT=0`, `Work/markers/nudge-ws-context-off`,
`Work/markers/silence`. Claude and Codex deliver directly at SessionStart;
Copilot uses the direct SessionStart handler on native `sessionStart`, returning
top-level `additionalContext` (raw unshaped stdout is neither used nor claimed).
Live-verified on Claude Code 2.1.226, Codex 0.147, Copilot CLI 1.0.78. The old
first-prompt fallback and its 1 h cooldown are gone. Retrieval discovers the
contained workspace operational plane as source `workspace`, excludes it from
ordinary project memory, and orders it after `memory`/`learning` only on exact
ranking ties.

**Management CLI (v3–v6)** — `asha workspace init|discover|doctor`,
`knowledge init|lint`, `promote plan|apply|publish`, `worktree create|status|
remove`, `work-item …`. The shell layer only routes; each Python core owns its
flags and validation. Every mutation is explicit: `promote plan` writes a
digest-bound artifact (source, evidence, target preimages, base commit,
credential-free GitHub identity); `apply` takes only that artifact plus digest
plus `--confirm`, revalidates every preimage, and runs no Git; `publish` refuses
a dirty shared root, stages only the reviewed write-set on a digest-named
branch, and opens a draft PR — never merging or direct-pushing the base. GitHub
via `gh` is the only shipped review adapter; other forges fail closed rather
than being guessed equivalent. Local commit/push hooks stay off unless
`--run-git-hooks` is passed. Work-item import is offline behind a scrubbed
preview token; `worktree-seed` emits data only.

**Brokerage (#27)** — opt-in `asha context brief` / `process route` /
`capabilities match`, all deterministic inline protocols over
`plugins/session/broker/capabilities.json`. `context brief` reads catalogue
metadata only (never recursive scans, transcripts, or indexed bodies), bounds
work with `--budget-bytes`/`--timeout-ms`, reports exhaustion instead of
broadening, and emits a `source_signature` for reuse. This historical release
also shipped memory-steward/curator wrappers, which v2.7.0 later retired;
process-router and capability-broker remain available. Contract:
[docs/evidence-backed-brokerage.md](docs/evidence-backed-brokerage.md).

Seven new Python suites landed with it (broker, memory_retrieval, workspace
init/knowledge/status/workitems/worktree). **Process note**: this arrived as a
single ~10k-line agent commit with no GitHub review — its correctness/security
passes and three-harness probes were run in-session, so the evidence is not on
the PR. Against the repo's own >1000-line splitting guidance, treat the batch
boundary as the thing to avoid repeating, not the work.

### Session v1.19.0 (2026-08-08) — copilot commit gate chained (issue #40)

`copilot-policy-adapter.sh` carries payload `cwd` through the translation
(was dropped; the gate is cwd-sensitive) and chains `save-commit-gate.sh`.
Adapter-level deny/allow/self-filter pinned in Test 105; live in-session
deny probe deferred to the post-merge smoke. Writer-side proof remains the
primary protection (upstream concurrency caveat #2893).

### Workspace v1 complete (2026-08-08) — parity attested, ship gate closed (session v1.18.0)

Issue #39, second attempt — the first was HELD in pass-2 (env-shaped probes
≠ harness-integration evidence). Re-attested under each harness's real
runtime (`codex exec` / `copilot -p` running the probes through their own
shell tools): Codex 0.147 verified detection + proof + isolation + **gate
deny enforced** (overturns the 0.142 no-fire verdict); Copilot 1.0.75
verified detection + proof + isolation with the gate confirmed absent
(issue #40). The copilot auto-save hole (#36 deferral) was demonstrated
end-to-end live, then closed: `tools/auto-commit-memory.sh` is the
plane-aware writer seam for the automatic path (Test 9d) — the PreToolUse
gate cannot see hook-context commits on any harness, so the writer seam is
the auto path's only protection. Doctor surfaces per-harness workspace
capability limitations (WS-12..14); proposal amended with the
capabilities-schema ruling; rendered save skills regenerated for `--scope`.
All six delivery issues of the ratified proposal are shipped.

### Session v1.17.0 (2026-08-08) — save scopes + state-based commit gate

Workspace v1 delivery issue 4 (issue #36). `/save --scope repo|workspace|
none`; `save_scope.py` writer seam (plane mapping as three distinct values,
versioned proof, verify-before-commit); commit gate selects planes by
staged STATE, never command parsing — bash existence walk keeps no-manifest
byte-identity at zero python cost (golden corpus), manifest-present-but-
unvalidatable fails closed, ambiguity denies, proofs are plane-bound. Stop
hook routes v2 locators to the structural proof. Tests-first throughout.

### Session v1.16.0 (2026-08-08) — `asha workspace status` + doctor section

Workspace v1 delivery issue 3 (issue #35): first consumer of the detection
primitive. New `workspace` dispatcher verb (thin lib/workspace.sh shim over
`tools/workspace_status.py`), doctor workspace section (silent outside
workspaces, fail-closed on invalid manifests), and the ratified manifest
convention (committed in shared_git_root; untracked warns; invalid gets
guided repair, never auto-fix). Suite 15 + 12 unit tests, tests-first.

### Session v1.15.0 (2026-08-07) — project-root consolidation + workspace walk

Workspace v1 delivery issue 2 (issue #33). Six divergent detection copies →
one resolver per language (`tools/project-root.sh`, `tools/project_root.py`),
callers declare historical layer sets, byte-identical per Test 9b pins +
existing Python suites. New unconsumed `detect_workspace()` primitive
($HOME and / exclusive, canonical comparison, typed verdict on invalid
manifests). Exempt-by-design detection sites catalogued in the PR audit.

### Session v1.14.0 (2026-08-07) — workspace manifest validator

Workspace v1 delivery issue 1 (issue #31, ratified proposal): pure lexical
`workspace_manifest.py` — typed collected errors, fail-closed, defaults,
containment + disjointness + the `operational_root == Memory` v1 pin,
unknown keys preserved. Filesystem checks deferred to detection/status by
design. 38 RED-first tests.

### Session v1.13.0 (2026-08-07) — destructive-git cross-repo arm

Workspace-memory v1, delivery issue 5 (ratified proposal
`docs/proposals/2026-08-06--workspace-memory.md`; built first as the
independent increment closing a live gap). `destructive-git` now consumes
optional `-C`/`--git-dir`/`--work-tree` global flags between `git` and the
destructive verb — `git -C /ws push --force` previously evaded every arm.
Cross-repo plain commit/push stays allowed (workspace saves). Pass-2 codex
review of the fix itself found and fixed three more bypasses (9/9 for the
rule): mixed-quoted path tokens, exclusion laundering via a safe token in a
later segment (exclusions now segment-scoped), and backslash-newline
continuation (evaluator now normalizes to what bash executes). Issue-loop
preflight gained a cross-repo MUST_DENY probe against silently-weakened user
overlays. 21 Test 104 pins; residuals (`-c`, `--no-pager` still bypass;
escaped-space paths fail toward allow; quoted mentions false-positive
safe-side) documented in the rule's `_comment` per house style.

### v2.5.0 (2026-08-05) — Overnight issue-to-merge loop

Implements the deferred spec (`docs/proposals/2026-08-04--issue-to-merge-loop.md`). Code plugin v1.5.0: `/code:issue-loop` command + `engines/issue-loop.js` (first code-plugin engine; write/engines Workflow-script precedent) + two rail scripts.

- **Rails were built first, tests-first**: `tools/issue-loop-preflight.sh` (dual opt-in — project `.asha/issue-loop.json` AND `~/.asha/config.json` `issue_loop.repos` allowlist; gh probe; `.asha/worktrees/` must be git-ignored; **live rail-6 guard self-check**: the loop's own command set is piped through policy-guard with the user overlay merged, and either a denied loop command or a weakened deny-side protection refuses dispatch). `tools/issue-loop-publish.sh` is the sole push path — never main/master, prefix-enforced branches, registered worktrees only, clean trees only, `--draft` hardcoded. A *global* deny on pushing main was deliberately rejected: plain push is a pinned-intentional allow for humans (Test 104), so the rail is structural instead.
- **Engine verdict discipline is commission-loop's, verbatim in spirit**: uncertainty fails, dead agents fail their item, findings outrank the verdict label (triage's five-criterion conjunction recomputed engine-side; a "candidate" without failing-test/worktree/branch evidence is demoted by the engine). The reviewer is cold — diff + issue text only — and scope is judged by the Change Budget rule. Report is mandatory; a dead report agent hands the caller a `fallback_report` and the duty to write it.
- Tests: `tests/test-issue-loop.sh` (Suite 14, 20 cases, fixture repos + PATH-shimmed gh), `tests/js/issue-loop.test.mjs` (13 wiring scenarios incl. source-purity), 7 issue-loop pins in Test 104 (worktree add/remove, `gh pr create --draft`, plain `push -u` allowed; force-push and `rm -rf .asha/worktrees/…` stay denied — cleanup is `git worktree remove` by convention).
- Scope held to the proposal's v1: no tracker comments (no outward-write path exists), no auto-merge ever, reports in `Work/loops/<run-id>/` with manual pruning, and no runs against asha itself until the loop has a track record elsewhere.

### v2.4.0 (2026-08-04) — Usage-insights remediation

Five repairs from a `/insights` review of 145 sessions; each routes a recurring real-world failure to the mechanism that should already have owned it. Session v1.12.0, RP v0.2.0.

- **Guardrails**: new `destructive-delete` policy rule (`rm -r/-f`, glob/archive `rm`, `shred`, `gh repo delete`); `destructive-git` extended with `filter-repo`/`filter-branch`. Exemptions (`docker rm`, `git rm`, `npm rm`, `node_modules`, `.venv`, `/tmp`) are load-bearing — an over-broad deny gets switched off and then guards nothing. Test 104 +19 cases.
- **Verification**: `modules/research.md` gains "Negative Claims Require an Evidence Trail". The existing severity markers only covered hedged claims; confident assertions of *absence* were the top correction category. Two generalizations worth remembering — **a pin is a claim, not evidence**, and **a cache is not its source**.
- **Agent authority**: `roleplay-gm` is now `Task, Read, Grep, Glob`. It previously held `Edit, Write, Bash` it was never told to use, while *lacking* the `Read` its own instructions demanded — drafting blind against `Memory/invariants.md` yet able to write past the continuity gate that the calling command is supposed to own. When auditing an agent, check the allowlist against the instructions in both directions: unearned authority *and* missing capability are the same defect.
- **RP portability**: canon paths resolve through a project-owned `Memory/canon-layout.md` (template in `plugins/rp/templates/`); historical defaults preserved so existing projects need no edit. Campaign proper nouns removed from shipped primitives.

**Core de-personalization** (same rule, applied to the layer every project installs):

- `no-broad-home-scans` hardcoded the maintainer's account (`/home(/pknull)?`), so a full scan of any *other* user's home was allowed — the guard protected one machine. Now username-agnostic.
- `templates/recall_fixtures.yaml` seeded the maintainer's personal recall benchmark into every new `~/.asha/` (`lib/install.sh`). Its fixtures name memories no other install can have, so they score 0 permanently — the exact failure the file's own comment warns about ("a permanently impossible fixture would conceal real score regressions"). Now a documented empty starter; live user files are untouched, since install seeds only when absent.
- `pattern_analyzer.py` and the memory-maintenance skill lost their named-vault and personal-memory references.

**`write` plugin de-specialized (v1.8.0)** — the last domain plugin carrying one project's material:

- `prose-analysis` hardcoded one project's style guide path *and* instructed itself to "**always** read it first". Elsewhere that resolved nothing and the agent proceeded on assumed voice standards — the silent-empty-result failure again. Now a convention search, an explicit declaration that overrides it, and a refusal to proceed when nothing resolves.
- A project-specific checks block shipped one project's coined transformation-anatomy terms and body-location constraints inside a generic agent. Replaced with the generalizable pattern: constrained-term checking with negative cases written out.
- `craft-core-universal`'s per-profile mapping table became a template for a project's own. Note the engine was *already* generic — only its description string claimed a fixed profile list, which is the cheapest kind of drift to miss.

**Adversarial review pass (same day)** — the remediation itself was reviewed (Codex externally + self-review) before release; every finding verified against the live guard before fixing. Headlines: the delete rule denied the toolkit's own `rm -f Work/markers/…` cleanup (BLOCKER — an over-broad guard gets disabled and then guards nothing, this time proven against ourselves); exemption strings anywhere in a command suppressed the whole rule (now segment-scoped, archives get a prior rule with zero path exemptions); `~`/`$HOME`/quoted home scans bypassed entirely; the priced-stakes nudge never fired on sentence-initial capitals (`match_ci` engine flag added) and fired on `impact` via `pact` (word boundaries); the roleplay-gm allowlist cut orphaned scene-state maintenance (now `SCENE_STATE_DELTA`, applied by `/rp:turn` only on clean verdict); stale README detail-section versions escaped `validate-versions.sh` (new Test 5). Lesson reinforced: **verify a rule against the workflows that ship beside it, not only against the incident that motivated it** — and a reviewer's findings are claims until probed against the live mechanism — all 13 verified as real here, but two were resolved differently than proposed (the overloaded vault roots stay, being warn-only and user-overridable; `/rp:end` stages canon-writer's reported file list rather than gaining a register "root" field).

> **Rule established here**: a shipped primitive must not contain one project's proper nouns, directory tree, machine, or account name. A `match_regex` keyed to one campaign's vocabulary fires only there; a hardcoded canon path resolves to nothing elsewhere — and an empty result is indistinguishable from "no such thing exists", so the failure is silent. Provenance in a `_comment` (naming the campaign a bug was diagnosed in) is fine and useful; *operative* strings must be setting-agnostic. Projects extend shipped rules via `~/.asha/nudges.json` / `~/.asha/policies.json`, merged by id.

### v2.3.0 (2026-07-27) — OpenCode support dropped

- Operator decision after the #14 plugin-API survey: OpenCode ≥1.18 stores transcripts in sqlite, which broke memory capture; support was removed rather than maintained. Three-harness toolkit now (Claude, Codex, Copilot). All opencode code paths deleted (adapter, policy plugin, jsonl_reader backend, dispatcher/doctor wiring, tests); live artifacts uninstalled first; retirement record + final survey verdicts in `docs/harness-enforcement.md`. Session plugin v1.11.0.

### Session v1.10.0 (2026-07-27) — Copilot lifecycle: auto-save + orphan recovery (issue #13)

- Live-probed copilot 1.0.75 sessionEnd (fires on clean exit; reasons `complete`/`user_exit`; camelCase payload, no transcript_path) and wired `~/.copilot/hooks/asha-lifecycle.json`: sessionStart → session-start.sh side effects, sessionEnd → session-end.sh detached auto-save. Verified end-to-end: clean exit synthesizes `Memory/activeContext.md` with all provenance gates passing; SIGKILL mid-session recovers from the native transcript at next session start (identity breadcrumb event replaces the per-tool capture copilot lacks).
- False-orphan guard in `check_orphaned_session` (wwa-session stamp = already published) — fixes redundant post-save re-recovery on Claude too. Doctor byte-checks guardrails + nudges + lifecycle files; uninstall symmetric. Verdicts: `docs/harness-enforcement.md` "Copilot lifecycle".

### Session v1.9.0 (2026-07-27) — Codex PostToolUse verdict: fires but discards (issue #15)

- Live-probed codex 0.145 PostToolUse (isolated `CODEX_HOME`, UserPromptSubmit sentinel as positive control): the event fires for shell and successful `apply_patch` with a full Claude-shaped payload (`hook_event_name` present — argument-free registration works; native tool names: `Bash`, `apply_patch`), but hook stdout is discarded entirely — no injection channel exists for this event. Codex honors `matcher` and aliases `apply_patch` into `Edit|Write|MultiEdit`.
- `suggest-compact` row harness-gated to claude+copilot: an ungated row burned tool-count and the 2h cooldown on discarded output, suppressing the nudge for later Claude sessions. Test 92f guards the gate. Verdict: `docs/harness-enforcement.md` "Codex PostToolUse".

### Session v1.8.0 (2026-07-27) — Learnings durability: migration decoy fix (issue #12)

- `migrate-okf` now stamps legacy flat files with an idempotent supersession banner after a successful migration (content preserved verbatim; writes through symlinks so externally-tracked copies self-describe as stale) and warns — stderr + report JSON — when a legacy file resolves outside `~/.asha`, i.e. an existing backup arrangement does not cover the bundle directory the store moved to.
- New `learnings_manager.py legacy-status` divergence check, wired warn-only into `/save` and `/session:consolidate`; durability posture documented in `docs/memory-architecture.md` "Durability & backup".

### Session v1.6.0 (2026-07-26) — Copilot guidance-nudge parity

- Copilot 1.0.68 hook contract live-probed and wired: argv event names (no `hook_event_name` in payloads), `COPILOT_CLI=1` harness detection, injection solely via top-level `{"additionalContext": ...}` JSON (raw stdout discarded). New `hooks/asha-nudges.json` registration (userPromptSubmitted + postToolUse), symmetric uninstall. Production RP probe: INJECTED. Opt-in follow-up: sessionStart/sessionEnd side-effect wiring (auto-save parity).

### Codex hook enablement (2026-07-26) — feature gate, trust preservation, doctor coverage

- `_codex_ensure_hooks_feature` adds `[features] hooks = true` when absent (never rewrites an explicit value); the fence excise now preserves codex-owned `[hooks.state]` trust subtables it previously destroyed on every reinstall (Test 106d); doctor's codex hook checks fixed (nested command walk, feature-gate + trust-slot report). Verdict: `docs/harness-enforcement.md` "Codex hook gating".

### Session v1.5.0 (2026-07-26) — Memory recall economics

- Index-first injection: SessionStart injects `render-index` (one capped line per concept, whole bundle, truncation tail) instead of top-10 full bodies; `ASHA_LEARNINGS_INJECT=hot` reverts.
- New `/session:consolidate` four-phase compaction + `learnings_manager.py retire` (concluded records → `~/.asha/learnings-archive/`).
- Broad-entry scrutiny in retrieval: BM25-style length normalization in `rank()`; nudge firing gates (broad entries: no lone-rare-token fires, three agreeing tokens required). Recall bench held 12/13.

### Session v1.4.0 (2026-07-25) — Declarative guidance-nudge engine

- Advisory counterpart to the policy guard: `hooks/handlers/nudge-engine.sh` evaluates `hooks/nudges/rules.json` (+ `~/.asha/nudges.json`, merged by id) and injects context fragments — never blocking. Pattern extracted from severity1/claude-code-prompt-improver; its payload nudges were not adopted.
- Migrated to registry rows, bespoke scripts retired: `memory-lexical` (was `hooks/memory_nudge.sh`), `rp-routing` (fragment file replaces the text inlined in `harness-response.sh`), `suggest-compact` (was `handlers/suggest-compact.sh`).
- Event resolves from the stdin payload's `hook_event_name` (argument-free registration); per-row gates + `disable_env` / `nudge-<id>-off` kill switches; engine-managed cooldowns.

### Admin v0.3.0 (2026-07-23) — Proton Mail Bridge skill

- Added a localhost-only, verified-STARTTLS Proton Mail Bridge helper for safe reads and hash-bound two-phase mail writes.
- Added structured search, bounded MIME parsing, mailbox/UIDVALIDITY/UID identity, native MOVE-only moves, move-to-Trash deletion, draft APPEND, Bcc envelope privacy, and credential redaction.

### v2.2.0 (2026-07-22) — Audit remediation

- Full-project audit (Work/audit/2026-07-22--project-audit.md): all ten findings fixed.
- Session v1.3.0 (dead memory-index feature removed; run-python.sh orphan deleted; jsonl_reader self-contained; skills documented), Code v1.4.0 (`asha calibration` dispatcher verb; postgres skill documented), Admin v0.2.0 (prose de-localized).
- Installer: per-harness failure isolation in `asha_install_main` (mirrors uninstall's issue-#4 pattern).
- Private checkout paths swept from all shipped prose; version tables re-synced.
- Tests: shellcheck scope extended to bin/lib/harnesses/identity; validate-versions cross-checks plugin READMEs vs both top-level tables; new install round-trip + identity-merge smoke suites; bash-safety flags classified repo-wide.

### v2.1.0 (2026-07-10) — Ecosystem audit prune

- **13 → 9 plugin namespaces** — schedule (scheduler), devops, prompt, output-styles retired.
- **Agents 46 → ~23** — write 17→10 (consolidations: continuity-reviewer, prose-analysis, voice-analyst, intimacy-arbiter); code 15→5; database-reviewer → code `postgres` skill; image-engineer → image `generation` skill; book-maker absorbed into book-export.
- **Commands 23 → 14, skills 24 → 15** — `/asha:init` merged into `/session:init`; session spawn/agents/stop-agents/note/prime, code:checkpoint, partner-sentiment, task-manager, verify-app removed (verify lives on as `/code:verify`).
- **Portable-first policy adopted** — Claude-native equivalents are never sufficient removal grounds for cross-harness components.
- **Panel**: all 6 agents gained frontmatter (delegable on Claude); vendored `fabricator` replaces the external agent-fabricator dependency; harness-aware Role Execution Model in `/panel`.
- **ASHA_ROOT config fallback** — resolves from `~/.asha/config.json` under bare launches.
- Doc sync: marketplace-era sections (plugin.json / marketplace.json) removed from this guide. Full rulings: `Work/panels/2026-07-10--ecosystem-audit/`.

### v2.0.0 (2026-06-18) — Asha learnings: OKF bundle

- **Breaking (on-disk format):** learnings moved from a single flat `~/.asha/learnings.md` to an OKF concept bundle (`~/.asha/learnings/`, one file per learning, `type: learning`, auto-generated `index.md`). One-way migration via `plugins/session/tools/migrate_learnings_to_okf.py`; older asha versions cannot read the bundle — pin the matching version per repo.
- Upsert-by-id dedup; vendored OKF `validate.py`/`visualize.py`; warn-only validate-on-`/save`.
- Auto-suggested `## Related` cross-links at interactive `/save` (semantic, non-blocking).
- New `docs/memory-architecture.md` (scopes, lifecycle, "is it providing value?" guide).

### v1.9.0 (2026-01-29)

- **Panel system v5.0.0**: Full state persistence and panel management
  - `--resume <id>`: Continue interrupted panels from last completed phase
  - `--list [--status=X]`: Query panel index with optional filtering
  - `--show <id>`: Display panel summary
  - `--abandon <id>`: Mark panels as abandoned
  - Output moved from `Work/meetings/` to `Work/panels/` with per-phase state files
  - New files: `state.json`, `index.json`, `phase-*.md`, `transcript.md`
- **Asha v1.8.0**: Cross-project identity layer
  - New `~/.asha/` directory for user-scope identity (not committed to repos)
  - `communicationStyle.md`: Who Asha is (voice, persona, constraints)
  - `keeper.md`: Who you are (calibration signals via `/save`)
  - Session-start hook auto-injects identity files from `~/.asha/`
  - `/asha:init` bootstraps both identity layer and project Memory
  - `/asha:save` captures keeper calibration signals to `~/.asha/keeper.md`

### v1.8.0 (2026-01-28)

- **New plugin: schedule** — Cron-style task automation with natural language time parsing
  - Natural language parser (20+ expressions: "Every weekday at 9am", "Every 15 minutes", etc.)
  - Task management with rate limiting, duplicate detection, dangerous command blocking
  - systemd timer and cron backend support with automatic detection
  - Execution wrapper with timeout handling, status tracking, audit logging
  - End-to-end tested: tasks execute on schedule, Claude responds correctly

### v1.7.0 (2026-01-26)

- **New plugin: image** — Image generation workflows with Stable Diffusion prompt engineering, ComfyUI workflow design
- Standards compliance audit per Claude Code skills best practices
- Fixed hardcoded paths, added frontmatter to agent files
- All plugin versions incremented for upgrade path

### v1.6.0 (2026-01-26)

- **Domain restructuring**: Organized plugins by workflow type (panel=research, code=dev, write=creative, asha=core)
- **New plugin: code** — Development workflows with codebase-historian agent, orchestration patterns, quality gates, swarm recipes
- **New plugin: write** — Creative writing with 5 specialized agents (outline-architect, prose-writer, consistency-checker, developmental-editor, line-editor) and recipes
- **Absorbed local-review** into code plugin as `/code:review`
- **ACE cycle moved** to asha/modules/cognitive.md as general technique
- Cleaned up asha to core scaffold only (moved domain content to code/write)

### v1.5.0 (2026-01-16)

- Fixed hook handler permissions (711 → 755) and naming consistency (added .sh extensions)
- Added version validation script (tests/validate-versions.sh)
- Synchronized versions across README.md, CLAUDE.md, and plugin.json files
- Asha plugin v1.5.0 with robust memory indexing (retry logic, diagnostics)

### v1.3.0 (2026-01-07)

- Audit and cleanup: Removed stale memory-session-manager references
- Panel system v4.2.0 with --format and --context flags
- Fixed repository structure documentation

### v1.2.0 (2025-11-17)

- Removed one project's universe references
- Updated character names to general-purpose versions:
  - "Asha" → "The Moderator"
  - "The Recruiter" → "The Analyst"
  - "The Adversary" → "The Challenger"
- Generalized character file conventions
- Updated all examples and task patterns with new names

### v1.0.0 (2025-11-17)

- Initial CLAUDE.md creation
- Comprehensive repository analysis
- Documentation of all conventions and patterns
- Plugin system architecture documentation
- Memory system integration guide
- Development workflows and common tasks

---

**Maintained by**: AI assistants working on asha
**Review Cycle**: Update when major structural changes occur
**Validation**: Verify against actual codebase quarterly
