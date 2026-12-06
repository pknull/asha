# Pi and Copilot workers

## Pi workers

Pi's terms (Keeper, 2026-11-30): unattended Pi has the user's full
permissions, Asha's deny guards and no sandbox. Give it low-stakes tasks only.
It works in a jj workspace, never the main working copy: the brief has it
create one (`jj workspace add`) and edit only there; a project without jj gets
no Pi fallback. The brief forbids installs, pushes and publishing. Review the
diff before anything lands. The fallback Pi job has no pane (Keeper,
2026-12-01): it has the turn deadline and turn budget of any structured job
(`--turn-timeout`, default 1800 s; `--max-turns`, default 12); the deadline
pauses while a request waits for you, and a request left 24 hours ends the
turn. Pi's own tools ask nothing; an
extension's yes-or-no confirm reaches you as a permission request, which
`--basis own` cannot allow, and its pick-one select as a question you answer
with `session answer-native`. A guard deny fails the turn. Pi runs there with
no terminal, so its project-trust prompt cannot arise: a project Pi has no
remembered trust for loads none of its `.pi` settings, MCP servers,
extensions, skills, prompts or themes, `SYSTEM.md`, `APPEND_SYSTEM.md` or
`.agents/skills`, while `AGENTS.md` and `CLAUDE.md` still load; a trust
decision Pi already remembers for the folder or a parent
(`~/.pi/agent/trust.json`), or a `defaultProjectTrust` of `always`, still
applies. When the Keeper wants to watch, a terminal Pi worker remains
available with `--transport terminal`: it runs in a pane with no turn deadline
or budget and launches with `--no-approve`. Never name or pass a hosted Pi
model; Pi's model choice is a later decision of the Keeper's.


## Copilot workers

Copilot's terms (Keeper, 2026-12-01) are Pi's: the user's full permissions, no
sandbox, Asha's deny guards as the only check, low-stakes tasks only, a jj
workspace and never the main working copy, a brief that forbids installs,
pushes and publishing, and your review of the diff before anything lands. Every
Copilot job also has a credit cap: state `--max-credits` (30 to 1000; Control
applies 100 when it is omitted). A Copilot worker is one prompt-mode run
(`copilot --prompt`) in a pane; checked live on Copilot CLI 1.0.118:

- It never waits at a prompt. Shell commands and file writes inside the
  project folder are approved. Anything else is refused and the run carries
  on: a path outside the folder other than the system temporary directory,
  whether given to a file tool or named in a shell command; a URL; an MCP
  tool (the built-in GitHub servers are off). So the brief has it create its jj
  workspace inside the project (`mkdir -p .workspaces && jj workspace add
  .workspaces/NAME`, globally ignored), never beside it, and use jj only
  there: git in a nested workspace acts on the main checkout.
- Asha's deny guards hold: a denied command is refused although the shell is
  approved, also among eight parallel calls. Copilot treats a guard that
  outlasts its 15-second timeout as no objection (upstream copilot-cli#2893),
  and the command then runs: another reason to keep these jobs low-stakes.
- It shows no folder-trust prompt and records no trust. In a folder Copilot
  does not trust it skips the repository's own hooks and MCP configuration;
  Asha's user-level hooks, `AGENTS.md` and `CLAUDE.md` still load. Never pass
  `--trust-folder` or change the live Copilot configuration for it.
- The pane exits when the run ends, so `session wait ID --until
  finished,failed,ended` returns. It reads `finished` with the worker's
  report; `failed` with `failure.category` from Copilot's record (`quota`,
  `billing`, `authentication`, `provider`, or `transport` when the run left no
  clean record and no report); `budget-exhausted` (`native-budget`) when the
  credits reached 90% of the cap, where Copilot's last call runs without tools
  and the work stops short; or `needs-input` with the worker's question when
  it reported one and stopped. One rule: any error in Copilot's record fails
  the run whatever follows it or the worker reported, so `--until finished`
  does not match one; otherwise the worker's own report decides, and a finished
  report reads `finished` even when the cap was nearly used; with no report the
  run is `failed` (`budget-exhausted` at 90% of the cap, else `transport`):
  read `last_said`. The failure survives a close or stop. The overview counts
  an asking worker among those needing input. While the pane lives the row
  reads `working`.
- Nothing can answer it mid-run, and it cannot be resumed (`session resume`
  is refused and changes nothing): a blocked worker reports needs-input and
  exits, and the row reads `needs-input` with its question. Answer by launching
  a new job whose brief carries the assignment, the question and your answer;
  a failed run's `retry_condition` says the same, never to resume.
  A close never types into its pane: an exited run closes at once, a running
  one is terminated, unsaved, after the close's bounded wait.
- The cap is Copilot's own: 30 credits at least, and the run stops near 90% of
  it.
- A run that hangs reads `working` with nothing to show it stalled: give
  `session wait` a `--timeout`, and attach when it passes.
