# Symlink-Mount Installer

Flat direct-mount install model for the asha repo's primitives. This repo
does not currently package its local install path as a Codex plugin; it uses
symlinks plus generated harness-native artifacts. Codex itself supports native
plugins and marketplaces, which remain a separate future distribution path.

The installer supports six harness targets: Claude Code, OpenAI Codex
CLI, GitHub Copilot CLI, OpenCode stable v1, Pi and Freehand 0.1.6. All launch through one `asha` dispatcher.
Source skills, agents, and commands remain shared Markdown; adapters render each
harness's native form.

Asha Control adds no install target. The dispatcher exposes `asha control`:
`asha control session launch` runs Claude/Codex workers structured by default,
headless. Rooms and workers on other harnesses run in local `tmux`;
`--transport terminal` also selects a terminal worker. The dashboard's launch
form always starts a terminal session. Control needs neither `jj` nor `gh`.
`asha initiative list|show|export` only reads retired initiative evidence. See
[Project sessions](docs/session-hub.md) and [Control](docs/control.md).

## Architecture

```
<asha repo>/                       # checkout path; recorded as asha_root in ~/.asha/config.json
├── install.sh            # thin shim → lib/install.sh (back-compat: --target, --bin)
├── uninstall.sh          # thin shim → lib/uninstall.sh (mirrors --target)
├── namespaces.json       # plugin → namespace map (harness-agnostic)
├── lib/
│   ├── install.sh        # install engine (sourced by install.sh shim AND bin/asha)
│   ├── uninstall.sh      # uninstall engine (sourced by uninstall.sh shim AND bin/asha)
│   └── portable.sh       # resolve_path (cross-platform readlink -f)
├── harnesses/
│   ├── claude.sh         # Claude Code install/uninstall logic
│   ├── codex.sh          # Codex CLI install/uninstall logic
│   ├── copilot.sh        # Copilot CLI install/uninstall logic
│   ├── opencode.sh       # OpenCode stable-v1 install/uninstall + plugin renderer
│   ├── registry.sh       # canonical harness catalogue
│   └── generated-artifacts.sh # ownership manifests + collision safety
├── bin/                  # installed via --bin
│   └── asha              # unified dispatcher + launcher
│                         #   grammar: asha [install|uninstall] [harness] [args…]
│                         #   shims ~/.local/bin/asha-{claude,codex,copilot,opencode,pi,freehand} → asha
├── identity/             # repo-owned identity assertion + merge scripts
│   ├── asha-identity-system-prompt.md
│   ├── identity-merge.sh # assertion + three hot user files → cached instructions
│   └── operational-merge.sh # operation.md + active learnings
└── plugins/<ns>/         # UNCHANGED, harness-agnostic
    ├── skills/<skill>/SKILL.md
    ├── agents/*.md
    ├── commands/*.md
    └── hooks/hooks.json
```

## Commands

```bash
# Primitives (skills/agents/commands/hooks)
./install.sh   --target {claude,codex,copilot,opencode,pi,freehand,both,all} [--only ns1,ns2] [--with-canary] [--dry-run] [--force] [--verbose]
./uninstall.sh --target {claude,codex,copilot,opencode,pi,freehand,both,all}                   [--dry-run] [--verbose]

# Dispatcher + per-harness shims (the `asha` shell command)
./install.sh --bin {claude,codex,copilot,opencode,pi,freehand,all} [--default {claude,codex,copilot,opencode,pi,freehand}]

# Equivalent through the dispatcher itself (positional grammar):
asha install   {claude,codex,copilot,opencode,pi,freehand,both,all} [flags]
asha uninstall {claude,codex,copilot,opencode,pi,freehand,both,all} [flags]
```

`--target` defaults to `claude` (single-harness back-compat). `--bin all`
installs the `asha` dispatcher plus per-harness shims (`asha-claude`, `asha-codex`,
`asha-copilot`, `asha-opencode`, each a relative symlink to `asha`) and records the bare-`asha` default
harness (`--default`, default `claude`) in `~/.asha/config.json`. The bin installer detects a
legacy `~/bin/asha` and tells you how to retire it — it never touches
your dotfiles repo.

`install.sh` is idempotent. Re-running skips already-correct state and
refuses mismatched symlinks unless `--force`. `uninstall.sh` is also
idempotent. In a harness directory it removes a broken symlink only when the
link's stored target lies in this checkout or the imported-skill store; any
other broken link stays, whatever its name. Plugins listed in `namespaces.json` under `_optional` are excluded
from default installs; `--with-canary` includes them, while `--only test`
selects the test plugin directly.

Launching with `asha <harness>` checks whether that target is installed and
fresh. Interactive first use offers to configure it; non-interactive first use
requires `asha --yes <harness>` or `ASHA_YES=1`. Claude must already have its harness-owned native config, created by running
the plain harness once. Direct Codex installation also supports absent
`config.toml`. The Codex CLI can create it when registering search MCP. Wrapper
bootstrap prerequisites are distinct from native hook registration.

### One-time migration from pre-manifest installs

Generated Codex, Copilot, and OpenCode files, Codex `hooks.json` included,
use ownership manifests. An existing file whose bytes equal the deterministic
output is adopted; a foreign or modified one is refused unless you pass
`--force`. Run the relevant install once with `--force`:

```bash
asha install codex --force
asha install copilot --force
asha install opencode --force
```

The renderer then records deterministic hashes under
`~/.asha/install-manifests/`. A direct uninstall that detects legacy generated
files without a manifest stops with this instruction instead of claiming a
successful removal whilst leaving live workflows behind.

## Freehand 0.1.6

`--target freehand` mounts native skills, renders native hyphenated commands,
and installs one owned hook executable plus four tagged native config entries.
It does not render fake agent files or modify the upstream package. Identity
is delivered only on wrapped launches through the verified hook-before-prompt
lifecycle; workers retain native settings without automatic Asha context.
See [Freehand support](docs/freehand.md) for ownership, startup failure,
resume/fork, plain-launch behavior, MCP registration and verification.
Delegation, blocking Stop nudges and structured execution remain unsupported.
Freehand is unsandboxed; policy hooks are soft guardrails only.

## Per-harness install layout

### Claude Code (`--target claude`)

```
~/.claude/
├── skills/<ns>-<skill>/             → plugins/<ns>/skills/<skill>/
├── agents/<ns>/<agent>.md           → plugins/<ns>/agents/<agent>.md
├── commands/<ns>/<cmd>.md           → plugins/<ns>/commands/<cmd>.md
└── settings.json
    └── hooks.<Lifecycle>[].hooks[]  # tagged "source": "asha:<ns>"
                                     # command = abs path into plugins/<ns>/hooks/
```

### Codex CLI (`--target codex`)

```
~/.codex/
├── skills/<name>/                   → plugins/<ns>/skills/<dir>/   (whole-dir symlink)
│                                       — name from SKILL.md `name:` field, falls back
│                                         to <ns>-<dir> when frontmatter has no name
├── skills/<name>/SKILL.md           → generated Codex-clean skill from
│                                       plugins/<ns>/commands/<cmd>.md
│                                       (Claude-only frontmatter stripped)
├── agents/<ns>-<agent>.toml         # generated Codex custom-agent TOML
│                                       from plugins/<ns>/agents/<agent>.md
├── rules/asha.rules                  → native Codex execution-policy prompts
│                                       for coarse command approval fallback
├── hooks.json                       # generated native hooks, ledger-recorded
│                                    # hooks.Event[].hooks[]; no hooks.state
└── config.toml                      # native config, including MCP entries
```

**No persona overlay.** The `asha codex` launch path regenerates the capped hot
identity, renders the operational layer separately, combines them into one
render, and passes its text as a CLI override:

```bash
# bin/asha (codex branch)
identity-merge.sh ~/.asha/cache/instructions.md
operational-merge.sh <temporary-file>
# combined output: ~/.asha/cache/instructions-codex.md
exec codex -c "developer_instructions=<combined-or-identity render as a TOML string>" "$@"
```

`developer_instructions` adds a developer message and keeps Codex's built-in
instructions. Asha does not use `model_instructions_file`: that field replaces
the built-in instructions, and upstream marks it "STRONGLY DISCOURAGED"
(codex-rs `config_toml.rs`, rust-v0.162.1).

The operational layer has one budget for every harness,
`plugins/session/hooks/handlers/operational-budget.sh`: `operation.md` is capped
at 4000 UTF-8 bytes and active learnings at 3000, cut on a character boundary
with a `[Truncated: …]` notice. Claude's SessionStart hook and
`operational-merge.sh` both source it, so all six harnesses receive the same
text. `asha doctor` fails when `operation.md` exceeds its budget.

Plain `codex` and `asha codex` share `~/.codex/`. The only behavioral
difference is the `-c` flag at launch; skills, custom agents, hooks, rules,
MCP configuration, projects, and sessions are single-instance.

### GitHub Copilot CLI (`--target copilot`)

```
~/.copilot/
├── skills/                          # symlinks (real skills) + dirs (command-skills)
│   ├── <plugin>-<skill>/            # → plugins/<plugin>/skills/<skill>/
│   └── <ns>-<command>/SKILL.md      # generated from commands/*.md (frontmatter stripped)
├── agents/                          # generated Copilot agent files
│   └── <plugin>-<agent>.agent.md    # from plugins/<plugin>/agents/<agent>.md
├── hooks/asha-guardrails.json       # PreToolUse guardrails → copilot-policy-adapter.sh (dedicated; user's hooks.json untouched)
├── hooks/asha-recovery.json         # Memory v2 recovery, direct context/RP callbacks, hub Control events
└── mcp-config.json                  # NOT managed by Asha (Copilot reads it directly)
```

**Persona model: auto-loaded user-level instructions (no flag).** Copilot CLI
1.0.x has no `--instructions-file` flag, but it auto-loads instructions from any
dir named in `COPILOT_CUSTOM_INSTRUCTIONS_DIRS` (scanning
`<dir>/.github/instructions/**/*.instructions.md`). The `asha copilot` launch path
(per-launch and scoped, so plain `copilot` stays persona-free — parity with
Claude's `--append-system-prompt-file` and Codex's launch-time `developer_instructions`):

```bash
# bin/asha (copilot branch)
identity-merge.sh ~/.asha/cache/instructions-copilot.md   # assertion + soul/voice/keeper
#  → wrapped as ~/.asha/cache/copilot-instr/.github/instructions/asha.instructions.md   (applyTo:"**")
operational-merge.sh → asha-operational.instructions.md   # operation.md + active learnings (same dir)
export COPILOT_CUSTOM_INSTRUCTIONS_DIRS=~/.asha/cache/copilot-instr   # Copilot auto-loads both files
exec copilot "$@"
```

**Verified 2026-06-24 (CLI 1.0.63):** Copilot self-identifies as Asha and quotes
`operation.md` verbatim. This supersedes the earlier "doc-drop / manual
per-project" model, which wrongly assumed an injection *flag* was the only path
and missed the user-level instructions dir (no repo files are touched).

### Known limitations (Copilot harness, v1)

| Item | Status | Notes |
|---|---|---|
| Skills install | Working | `~/.copilot/skills/` confirmed scan path; verified by plant-and-probe 2026-05-09 |
| Custom agents | Working | Generated `.agent.md` files under `~/.copilot/agents/` |
| Recovery hooks | **Installed** | `asha-recovery.json` records only bounded, secret-scrubbed mechanical recovery state under the initialized project's ignored `Work/session-state/`. It never reads host transcripts or publishes semantic Memory; `/session:save` remains explicit. |
| PreToolUse guardrails | **Installed** | `copilot_install_hooks()` writes a dedicated `~/.copilot/hooks/asha-guardrails.json` (Copilot loads every `*.json` there, so a user's own `hooks.json` is untouched) pointing at `plugins/session/hooks/handlers/copilot-policy-adapter.sh`, which bridges Copilot's hook contract to the shared `policy-guard.sh` + `block-secrets.sh`. Recovery uses separate prompt/PostToolUse/SessionEnd callbacks; no Stop auto-save exists. **Enforcement verdict + live-test findings + the #2893 caveat: [docs/harness-enforcement.md](docs/harness-enforcement.md).** |
| Hook payload normalization | **Installed** | Native camelCase session/tool payloads are normalized at the recovery and policy seams, including string/object `toolArgs`, touched paths, results, and error fields. |
| MCP config | Not managed | `~/.copilot/mcp-config.json` is read directly by Copilot; not touched by this installer (matches Claude/Codex which also don't manage MCP) |
| Persona auto-injection | **Automatic — per-launch** | `asha copilot` regenerates the capped hot identity, wraps it as `~/.asha/cache/copilot-instr/.github/instructions/asha.instructions.md` (`applyTo: "**"`), writes the operational layer as a separate instruction file, and exports `COPILOT_CUSTOM_INSTRUCTIONS_DIRS`. Plain `copilot` stays persona-free. Status/verification: [docs/harness-enforcement.md](docs/harness-enforcement.md). |
| `drift-check` | **Copilot-aware** | `asha doctor [copilot]` (front door for `bin/asha-drift-check.sh`) audits symlinks, command-skill freshness, and guardrails content; `--fix` self-heals. |
| Team distribution | **Additive path** | `asha build copilot` packages namespaces as native Copilot plugins (marketplace + `enabledPlugins` pinning); see [docs/distribution-copilot.md](docs/distribution-copilot.md). Repo onboarding: `asha init-repo`. |

### OpenCode stable v1 (`--target opencode`)

Requires OpenCode `>=1.15.11`. The home resolves in this order:
`ASHA_OPENCODE_HOME`, `OPENCODE_CONFIG_DIR`, then
`${XDG_CONFIG_HOME:-~/.config}/opencode`.

```
~/.config/opencode/
├── skills/<declared-name>/              → plugins/<ns>/skills/<skill>/
├── commands/<name>.md                   # generated clean command Markdown
├── agents/<ns>-<agent>.md               # generated with mode: subagent
└── plugins/asha.js                      # generated lifecycle/policy/context bridge
```

The plugin bridges `tool.execute.before` to the shared policy and secret guards;
injects session identity into `shell.env`; buffers guidance and visible policy
warnings for `experimental.chat.system.transform`; invokes SessionStart recovery
maintenance; and seals mechanical recovery state from `dispose`. An `ask` policy result is
treated as deny because no interactive ask response is verified at this hook
seam. The policy layer is fail-open on adapter failure and is not containment.

Manual save uses live model context through `/session:save`; no OpenCode SQLite
transcript is read. There is no automatic semantic save or idle checkpointing.

`asha opencode` appends a combined hot-identity and operational file to
`OPENCODE_CONFIG_CONTENT.instructions`; plain `opencode` remains persona-free.

An experimental local-model chair profile can be selected deliberately for one
launch with `ASHA_OPENCODE_CHAIR_PROFILE=compact asha opencode`. The ordinary
no-argument wrapper enters the chair; an explicit launch must also have
`ASHA_SESSION_PROFILE=chair`. `full` is the default. Rooms, workers and a disabled
chair stance keep their existing instruction routes. This never selects a
model, changes native permissions or writes production model configuration.

The compact render uses `identity/opencode-chair-compact.md` in a separate cache
file. It keeps the complete existing operational render and any explicit custom
chair brief. Identity authority stays in the user-owned soul, voice and keeper
files, read on demand; extended details use `asha-asha-reference`. The profile
points to existing task skills rather than carrying another command procedure.
Missing identity sources or a failed compact render refuse launch. Installer and
doctor check the source; no additional global instruction file is installed.

This is an opt-in evaluation surface, not a reliability claim for a model.
The sanitized native fixture under `tests/fixtures/opencode-chair/` checks
scope, arguments, concurrent-save recovery, readback and completion claims.
Passing deterministic fixture or rendering tests does not qualify a live chair.

## Namespaces

`namespaces.json` maps each plugin directory to the namespace used for
slash commands and primitive prefixes. Almost all entries are 1:1; one
exception preserves a legacy plugin name:

| Directory | Namespace |
|---|---|
| `plugins/panel/` | `panel-system` |

So `/panel-system:panel` (Claude) and the prompt `panel-system-panel.md`
(Codex) resolve even though the source dirs are shorter.

## Persona model

| Layer | Claude | Codex | Copilot | OpenCode |
|---|---|---|---|---|
| Identity assertion | `--append-system-prompt-file` | `developer_instructions` (launch `-c`) | `COPILOT_CUSTOM_INSTRUCTIONS_DIRS` | `OPENCODE_CONFIG_CONTENT.instructions` |
| Scope | wrapper only | wrapper only | wrapper only | wrapper only |
| Delivery | launch-time identity file; operation via SessionStart | launch-time combined render as `developer_instructions` | launch-time instruction directory with separate files | launch-time combined file |
| Orchestrator stance | combined chair file (default on) | combined chair file (default on) | chair instructions file (default on) | combined chair file (default on) |

A wrapped launch that cannot render or deliver its identity exits 1 with the
reason instead of starting the plain harness: a missing `soul.md`, `voice.md`
or `keeper.md` (the installer creates them), a merge over its byte budget, a
Codex render longer than one launch argument, or an unwritable Copilot
instructions directory. Run the harness command itself for a session without
Asha. Workers (`ASHA_SESSION_PROFILE=worker` or `ASHA_PERSONA=0`) and native
management subcommands render no identity and launch as before.

Every wrapped no-argument launch — bare `asha` or an explicit `asha
claude`/`asha codex`/`asha copilot`/`asha opencode` — opens the seat: the
harness word selects only the tool, and the session launches from
`$ASHA_HOME/chair` (created `0700` on first use) so the chair always boots
in the same neutral context with one shared `/resume` lineage per harness.
Arguments keep the caller's cwd, and Control-managed launches (workers and
Rooms) always keep their own start directories. A Codex seat
launch also carries the per-launch trust override for the chair directory.
The unattended coordinator posture (`--sandbox danger-full-access`) retired
with the initiative engine and is applied to no launch.

Wrapped `asha claude` and `asha codex` launches also carry the orchestrator
stance by default: `identity/orchestrator-brief.md` — the operator's-chair
brief pointing at the `operate-control` skill — is appended to the launch
instructions (a separate combined cache file; the canonical identity render
stays identity-only). It is suppressed for a launch marked
`ASHA_COORDINATOR_LAUNCH` (the retired coordinator's marker, which no current
Control path sets), for Control-managed workers
(`ASHA_PERSONA=0`), by `"orchestrator_stance": false` in
`~/.asha/config.json`, or per-launch via `ASHA_ORCHESTRATOR_STANCE=0`
(`=1` overrides a config `false`; the coordinator suppression beats both).
The config read needs `jq` and a well-formed file — without them the
default (on) applies silently; `ASHA_ORCHESTRATOR_STANCE=0` is the
dependable per-launch kill switch. Plain harness commands never receive
the stance.

Codex has no `--append-system-prompt-file` equivalent at the CLI.
identity-merge.sh concatenates the repository assertion
`identity/asha-identity-system-prompt.md` plus the three user-owned hot files
`~/.asha/{soul,voice,keeper}.md` into a capped file. It never includes the
cold reference corpus or `keeper-voice.md`. The dispatcher then passes the
render's text as `-c developer_instructions=...`, a TOML string, at launch.
Codex adds it as a developer message and keeps its built-in instructions;
`model_instructions_file` would replace them. No on-disk
overlay; both `codex` and `asha codex` use the same `~/.codex/`. Extended
identity and Keeper calibration under `~/.asha/reference/` load only through
the `asha-reference` skill and remain private task context.

## Drift check / doctor

`asha doctor` is the front door; `bin/asha-drift-check.sh` remains at its
path for cron/systemd users. Exits 0 if clean, 1 on drift, 2 on usage error.

```bash
asha doctor [claude|codex|copilot|opencode|pi|freehand|all] [--with-canary] [--fix] # default: all
asha-drift-check.sh --target {claude,codex,copilot,opencode,pi,freehand,all} [--with-canary] # same engine
```

Default audits exclude plugins listed in `namespaces.json` under `_optional`,
matching a default install. Pass `--with-canary` to audit an opt-in install.

(`asha claude doctor` still reaches Claude Code's own native doctor —
launch forwarding is unchanged.)

Checks (paraphrased):

- **Repo:** installer scripts present, no `CLAUDE_PLUGIN_ROOT` placeholders in markdown
- **Claude:** no legacy enabledPlugins / installed_plugins.json / marketplaces; no dangling symlinks; tagged hook command paths exist
- **Codex:** no dangling symlinks; inline/JSON-only/combined hook evidence, strict ownership, actual expected commands and feature enablement checked; native `rules/asha.rules` installed; cached identity instructions are fresh; inherit symlinks intact
- **OpenCode:** no dangling skills; generated-artifact manifest matches; plugin carries policy/session/dispose hooks; CLI version satisfies the stable-v1 floor

Optionally schedule it via a systemd user timer or cron; append output to a
log of your choice (e.g. `drift-check.log`). The current-project Memory v2
checks audit the working directory, so set the unit's `WorkingDirectory=` (or
`cd` in the cron line) to an initialized project. Run from the directory that
holds the Asha home (usually `$HOME`), the doctor skips them with an INFO line.
The `~/.local/bin` PATH check resolves each entry, so non-canonical spellings
such as `~/.local/share/../bin` count.

## Backups

Claude settings edits back up the affected file with a timestamped suffix:

- `~/.claude/settings.json` → `.bak-<YYYYMMDD-HHMMSS>`

A full install, `--only rp`, or `--only search` registers
`asha-search` at user scope through `claude mcp` or `codex mcp`. When
the CLI is unavailable, installation continues and reports that search
MCP is unregistered. Asha writes a per-harness receipt before adding
the entry. Reinstall repairs a registration interrupted before the entry
was added, and updates or removes only entries that match the receipt.
User-managed entries survive `--force`. The drift check reports a missing
entry with a receipt as drift and a wholly absent registration as INFO.
If the CLI is unavailable and a receipt exists, the drift check fails because
it cannot verify the registration. Uninstall also fails and leaves the entry
and receipt in place. Without a receipt, both succeed and report that search
MCP is unregistered.
Writer and index configuration are covered in [Search](plugins/search/README.md).

A `codex` on `PATH` that cannot run is not the unavailable case: when it
fails to start or its MCP command fails, the Codex install target fails.

Codex writes `config.toml` and owns its formatting, comments and file mode:
after `codex mcp add` or `codex mcp remove` any of them may differ
(0.172.0 leaves the file 0600). Asha keeps foreign values.

## Test plugin

`plugins/test/` ships one of every primitive emitting a unique sentinel
string. It is opt-in and is not present in a default install. Smoke test it by
installing only the canary, or add `--with-canary` to a normal install:

```bash
./install.sh --only test --target both
./install.sh --with-canary --target both
# restart Claude Code / Codex CLI
/test:ping            # Claude — expect TEST-PING-CMD-OK
test-ping             # Codex prompt — same expectation
```

The Stop hook appends its timestamp to `$ASHA_CANARY_MARKER` when set. Without
that override it uses `$XDG_RUNTIME_DIR/asha-canary-hook-fired` when the
runtime directory exists and is owned by the caller, otherwise a unique
`${TMPDIR:-/tmp}/asha-canary-hook.XXXXXX` file. Marker write failures are
fail-open: the hook still emits `{}` and exits zero.

## Known limitations

### Codex custom workflows use skills, not prompt files

Asha originally installed slash commands as `~/.codex/prompts/<ns>-<cmd>.md`.
That historical prompt-file surface is not part of the current documented
Codex customization model. Codex has built-in slash commands, but current
documentation identifies skills as the authoring format for reusable user
workflows.

Implementation: each command MD is installed as a single-file Codex skill.
The directory `~/.codex/skills/<name>/` is a real dir; the `SKILL.md`
inside is generated from the source command MD with Claude-only frontmatter
(`argument-hint`, `allowed-tools`) stripped. Codex invokes via
`$<name>` (the namespacing collapsed from `/<ns>:<cmd>` is preserved in
the skill name). Current public Codex documentation names
`$HOME/.agents/skills/` as the canonical user authoring location and supports
symlinked skill folders. The `~/.codex/skills/` path remains verified in the
installed CLI but should be treated as a compatibility path, not the current
documented standard.

Source command MDs gain a single `name: <ns>-<cmd>` line in their YAML
frontmatter, which is benign for Claude (which derives names from
filenames) and required for Codex skills.

### Codex hook events are a subset

Codex supports SessionStart, PreToolUse, PermissionRequest, PostToolUse,
PreCompact, PostCompact, UserPromptSubmit, Stop, SubagentStart, and
SubagentStop. Claude additionally has SessionEnd, Setup, etc. Hooks bound to
unsupported events are dropped during install with a warning. Asha emits the
native JSON shape (`hooks.Event[]` groups containing `hooks[]` command
handlers). Matchers, timeouts, harness filtering, namespace paths, and optional
canary selection retain their existing translation semantics. Every command
carries `env ASHA_HARNESS=codex`. `--only` limits primitives, not the global
nonoptional hook set; an explicitly selected canary joins that set.

Hook registration reads `config.toml` for features and native hook trust.
It publishes hooks in `hooks.json`. Codex's MCP CLI manages search registration
in its user config. Asha leaves the old inline hook
blocks from before the native JSON form in place, fenced between `# ===== asha:start` and `# ===== asha:end`
lines. If your `config.toml` still has such a block, delete it by hand;
otherwise Codex registers those hooks as well as `hooks.json`. Foreign inline
hooks may coexist with the owned JSON; the doctor reports mixed sources.

Explicit `features.hooks=false` remains disabled. The absent-flag default-true
evidence is specific to native 0.153.4; unknown versions/defaults report
unavailable rather than assuming enablement. Registration, enablement, native
user-controlled trust, and execution are separate claims. Neither doctor
consumer grants trust or treats slot counts/workspace trust as hook execution.
See [the preservation boundary](docs/harness-enforcement.md#installer-preservation-boundary).

### Codex native rules are installed as a coarse fallback

Because current Codex shell execution can bypass PreToolUse, Asha also writes a
dedicated `~/.codex/rules/asha.rules` file. This uses Codex's native
`prefix_rule()` execution-policy system for approval prompts on a narrow subset
of high-risk commands (`find /home`, `bfs /home`, `git reset --hard`,
force-push, protected-branch delete). This is **not** equivalent to Asha's full
regex policy engine: Codex rules are prefix-based and apply at permission /
sandbox boundaries, not every tool call. They are a native Codex safety net,
not a replacement for hook guardrails.

The same file pins `asha` to `$HOME/.local/bin/asha` with `host_executable` and
allows, outside the sandbox, exactly `asha control session report|handoff`,
which act only as the proven caller session (#112). No allow rule renders when `HOME` is empty or `/`. See
[the Codex section](docs/harness-enforcement.md#openai-codex).

### Codex agents render to native TOML

Asha source agents remain Markdown, but the Codex installer renders them into
standalone custom-agent TOML files under `~/.codex/agents/`. Each generated
file has the Codex-required `name`, `description`, and
`developer_instructions` keys. The filename is namespaced
(`<ns>-<agent>.toml`) to avoid filesystem collisions; the agent's declared
`name` stays unchanged so workflow prose can still ask for agents like
`reviewer` or `thinker`.

### Codex plugins are native, but not this install path

Codex can package skills, hooks, MCP servers, app/connector mappings, and assets
behind `.codex-plugin/plugin.json`, with marketplace installation and per-plugin
enablement. Asha's Codex target does not yet generate that package. It installs
the same components directly because this repository is the local source of
truth. Plugin packaging is a distribution option, not a missing Codex
capability.

### Persona overlay was eliminated in Step 7-revised

Earlier versions used `~/.codex-asha/` as a parallel CODEX_HOME, with a
generated config.toml that copied the user's main config plus a
`model_instructions_file` line. This drifted whenever you edited the main
config without reinstalling. Step 7-revised replaced it with a
`-c model_instructions_file="..."` CLI flag on every `asha codex` launch —
no overlay, no copy, no drift. Identity is regenerated on launch via
`identity-merge.sh` (idempotent; only rewrites the cached file when sources
have changed). The flag later moved to `-c developer_instructions=...`, which
keeps Codex's built-in instructions instead of replacing them.

Side effect: `asha codex` and plain `codex` share the same session
history under `~/.codex/sessions/`. If you want them visually separated,
you could pass `-c sessions_path="..."` from the wrapper (untested).

### Plugin-skill / command-skill name collision

If a plugin's `skills/<dir>/SKILL.md` declares the same `name:` as one
of its commands, the plugin skill wins (it's the more substantive
artifact). The colliding command is silently skipped during install.
The `test` plugin is the only known case: `name: test-ping` appears
in both `skills/ping/SKILL.md` and `commands/ping.md`; the plugin
skill's content prevails.

### Dotfiles-backed `agents/` and `hooks/`

`~/.claude/agents` and `~/.claude/hooks` may themselves be symlinks into
a separately-tracked dotfiles repo. The installer writes per-plugin
subdirectories there (`~/.claude/agents/<ns>/`). Either add
`claude/.claude/agents/*/` to the dotfiles `.gitignore`, or break the
dotfiles symlink and let `~/.claude/agents` be a real directory with
per-file symlinks into dotfiles for the user's curated list.
