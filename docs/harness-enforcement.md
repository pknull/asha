---
title: "Harness Enforcement and Memory Delivery"
description: "The per-capability matrix of what each harness enforces, how primitives mount, live-test findings and caveats; the single source of truth for enforcement status"
type: guide
status: stable
---

# Harness Enforcement and Memory Delivery

Asha installs one source corpus into six harness-native surfaces. The shared
contract is portability of behavior, not identical primitives.

## Capability matrix

| Capability | Claude Code | OpenAI Codex | GitHub Copilot CLI | OpenCode |
|---|---|---|---|---|
| Commands | Native slash commands | Rendered skills | Rendered skills | Native commands |
| Agents | Markdown agents | TOML custom agents | `.agent.md` files | Native agents |
| Persona | Append-system-prompt file | `developer_instructions` (launch `-c`) | Custom instructions directory | Wrapper `instructions` array |
| Policy guard | Native `PreToolUse` | Native hooks/rules where supported | `preToolUse` adapter | `tool.execute.before` adapter |
| Recovery state | Native prompt/tool/session hooks | Native prompt/tool/session hooks | `asha-recovery.json` hooks | Direct plugin callbacks |
| Semantic Memory publication | Explicit `/session:save` | Explicit session save skill | Explicit session save skill | Explicit session save command |
| Workspace context | SessionStart delivery | SessionStart delivery | SessionStart delivery | Plugin SessionStart delivery |

## Freehand 0.1.6 (limited native target)

Native skills, rendered native commands, launch-scoped context and terminal
chair/Room/worker sessions are supported. Native named agents/subagents,
structured execution and blocking completion nudges are unsupported. The
startup hook runs before the session prompt is loaded; wrapped injection
failures terminate that native launch, while plain/worker starts remove the
owned prompt block without rewriting history. Pre-Bash uses shared policy
(`ask` becomes deny); post-Bash recovery and startup/tool/turn telemetry are
best-effort. No prompt-submitted, session-exit or Room native-switch rebinding
claim is made. Bash is unsandboxed. See [Freehand support](freehand.md) for
ownership, exact lifecycle qualification and offline verification.

## Fail-open completion nudge

The nudge comes from a handler under `plugins/session`; harness adapters only
select the verified delivery seam. It never publishes Memory or blocks a tool.

| Nudge | Claude Code | OpenAI Codex | GitHub Copilot CLI | OpenCode |
|---|---|---|---|---|
| Declared verification pass | `Stop` runs `verify-pass-complete.sh`; remaining fixed-string hits return one `{"decision":"block","reason":...}` retry and `stop_hook_active` suppresses the loop | Same Stop JSON, subject to Codex's per-command hash-bound hook trust | No Stop claim: next `userPromptSubmitted` runs the handler and returns top-level `additionalContext` | Root `session.idle` appends handler stdout to turn context, carried into the next turn's system transforms; known child-session idles are ignored |

The declared-pass handler excludes `.git`, `.jj`, and `Work` from its
fixed-string search, including binary/NUL-containing files, names remaining
files, and after an empty proof clears the marker only
when its `old` value, re-read under the lock, still equals the value that was
proved. Internal search or lock errors fail open. The marker lock uses
`flock(1)`, which `lib/portable.sh` does not yet cover: without it the
declare tool refuses with a Linux-only error and the handler is a `{}` no-op.

Hooks can run outside the harness sandbox, so no handler executes a file inside
the project tree, which a sandboxed agent can write. The project-local
`.asha/style-audit` nudge and the project `.asha/.venv` interpreter preference
were removed for that reason; Python handlers use the system `python3`.

## Control status event claims

Control writes one bounded current snapshot per managed run. These are status
observations, not enforcement hooks, and only the following native bindings are
claimed:

| Control event | Claude Code | OpenAI Codex |
|---|---|---|
| `session-start` | Wired from `SessionStart` | Wired from `SessionStart` |
| `prompt-submitted` | Wired from `UserPromptSubmit` | Wired from `UserPromptSubmit` |
| `tool-completed` | Wired from `PostToolUse` | Wired from `PostToolUse`; interception is known incomplete for `unified_exec` |
| `permission-requested` | Wired from `PermissionRequest`. The native event and its payload are live-observed on Claude Code 2.1.317: a logging probe saw it fire before the operator answered a Bash "variable can't be checked" dialog, carrying `tool_name` and `tool_input`. Routing to `control-event.sh`, its inert `{}` output and the hub mapping are covered by automated tests; end-to-end native delivery into Control is not live-verified. `Notification` stays unused: it is multi-purpose, and its `permission_prompt` arrived about 6 s later. | Wired from `PermissionRequest`; delivery before the operator answers is live-proven on Codex 0.147.0. |
| `turn-stopped` | Wired from `Stop`. The Stop payload's whole last assistant message is forwarded on standard input with `ASHA_HOOK_SAID_STDIN=1`; the hub redacts before its 160/240-character excerpt (at most 407 characters); schema-established, and live-observed once on Claude Code 2.1.332 in a terminal Room (2026-11-29). | Wired from `Stop`; live-proven on Codex 0.147.0. Delivery remains subject to Codex's hash-bound interactive hook trust. The Stop payload's whole last assistant message is forwarded on standard input with `ASHA_HOOK_SAID_STDIN=1`; the hub redacts before its 160/240-character excerpt (at most 407 characters); schema-established, and live-observed once on Codex 0.172.0 in a terminal worker (2026-11-29). |
| `turn-stopped` return channel | The Stop hook can return one fail-open `block` wake decision per new coordinator journal cursor; a hub session's pending graceful-close request rides the same channel once per request (`docs/session-hub.md`). | not claimed; requires a live probe. Hub close requests for Codex are therefore queued-only. |
| `session-ended` | Wired from `SessionEnd` | Codex has no equivalent event. |

Copilot and OpenCode provide process liveness only to Control tasks; Asha
claims no semantic task events for either harness. OpenCode hub sessions report
session start, tool start/end and idle through the generated plugin, and
Copilot hub sessions report session start, prompt, tool completion and session
end through its recovery hook file (`harnesses/capabilities.json`; neither is
live-proven).

A harness with no wired stop or exit event (Copilot and OpenCode) never
emits a signal that supersedes an in-progress `working`/`needs-input` snapshot.
Reconciliation therefore ages those states to `unknown` once the snapshot is
older than `control.event_staleness_seconds` (default 30 minutes): a live
process with only stale in-progress evidence reads as `unknown`, never as a
false positive. Observed 2026-08-16: a Codex task otherwise reported `working`
for 25+ hours while idle at its prompt before Codex Stop was wired. Claude
wires `Stop` and `SessionEnd`; Codex now wires the live-proven
`PermissionRequest` and `Stop` seams but has no session-end equivalent. The
Codex 0.147.0 permission probe fired before the operator answered a real
network escalation, and the same managed turn later delivered `tool-completed`
and `turn-stopped`. A newly rendered Codex hook command requires its own
interactive trust grant, so installation shape is not itself proof of delivery.

No harness performs automatic semantic publication. Prompt and tool hooks write
only ignored recovery state under `Work/session-state/`. Session end seals that
state and prunes entries older than seven days. An explicit save uses the live
model context to publish `Memory/activeContext.md` and `Memory/decisions.md`, then
validates and performs the requested Git operation.

## Policy boundary

Claude Code has the broadest native hook surface. Codex supports native hooks
and execution rules, including denial for supported simple shell, `apply_patch`,
and MCP calls. This is not a complete enforcement boundary: interception of
every unified shell path and every tool is not available.

Copilot's `preToolUse` adapter translates payloads into the shared policy
engine. Upstream parallel-hook and timeout behavior means it remains a
guardrail, not containment. It answers only `deny` or `ask`: when nothing
objects, and on every fail-open path, it exits 0 with empty output, because
an explicit `allow` approves the call and suppresses Copilot's own approval
prompt (Copilot 1.0.18 changelog; shown over ACP on 1.0.117 for one file
write, 2026-11-30). Live over ACP on Copilot 1.0.117 (2026-11-30), the fixed
hook ran with no output and Copilot sent `session/request_permission` for a
file write. OpenCode runs the same shared policy through
`tool.execute.before`; unsupported interactive `ask` decisions become denials.

**Recorded Codex ask finding (documentation checked 2026-09-02; no behavior
change):** PreToolUse `ask` is "parsed but not supported yet. Codex marks the hook run as failed, reports the error, and continues the tool call";
"PermissionRequest accepts only allow|deny." Asha therefore retains its
existing conservative Codex policy mapping from `ask` to an exit-2 denial
instead of emitting an inert ask response.

Secret scanning remains a separate pre-tool guard. Memory publication is not a
policy side effect and no save gate runs during ordinary tool use.

## Recovery state

Each active harness session owns one file:

```text
Work/session-state/<harness>-<session>.json
```

The writer uses a same-directory temporary file plus atomic replacement, caps
the serialized document at 2 KiB, keeps at most ten deduplicated paths, scrubs
secret-shaped values, and records the stable project identifier from
`.asha/config.json`. The directory is ignored and is not part of published
Memory.

SessionStart may present the newest unexpired recovery state as explicitly
unpublished continuity. UserPromptSubmit records prompt metadata and performs
direct RP routing. PostToolUse records changed paths. SessionEnd seals and
prunes; it does not summarize, commit, or push.

## Installed hook surfaces

### Claude Code

`plugins/session/hooks/hooks.json` is the source of truth. It registers
SessionStart, UserPromptSubmit, PreToolUse, PostToolUse, PostToolUseFailure,
PermissionRequest, Stop, StopFailure, SubagentStart, SubagentStop, and
SessionEnd handlers. The `PermissionRequest` handler is the Control bridge
only; it answers `{}`, so Claude's own dialog still decides. `StopFailure`
(Claude only) is also the Control bridge only: it reports a turn that an API
error ended and answers `{}`. `SubagentStart` and `SubagentStop` (Claude only)
are the Control bridge only too: they report a subagent's id and type so its
session's row shows it, and answer `{}`; they never refuse or gate a subagent.

### OpenAI Codex

The installer renders source hooks and execution rules into Codex-native
configuration. Custom agents and commands are rendered separately because
Claude command metadata is not portable to Codex.
Control-managed launches trust the workspace root through a per-launch
override; they never modify Codex's persisted trust store.
Headless Codex result staging remains supported when its sandbox cannot reach
the tmux socket or host PID ancestry: a digest-bound launch token proves the
staging reservation, while the pane proof remains primary wherever tmux is
reachable.

Terminal session reports and Memory handoffs take their session from the
environment only (`ASHA_HUB_SESSION_ID` and `ASHA_HUB_GENERATION`), with no
tmux or process-ancestry proof; the generation and lifecycle fences refuse a
stale or closed session. On a Claude session they also refuse when the caller's
`CLAUDE_CODE_SESSION_ID` names another conversation than the generation's
binding (#149, unit-tested; `docs/session-hub.md`). They write Control state,
which the workspace-write sandbox mounts read-only. The installer-owned `rules/asha.rules` therefore pins
`asha` to `$HOME/.local/bin/asha` with `host_executable` and allows exactly
`asha control session report` and `asha control session handoff`, so Codex runs
those two outside the sandbox without a prompt. Neither takes a session
argument, and no allow rule may add one or set those variables, so both act
only for the session the environment names. Codex bypasses the sandbox only
when every segment of a command is allowed, so a save chained with other
commands, or using redirection, `$VAR` or a heredoc, stays sandboxed and fails
on the read-only Control state. Without the pin, a bare-name allow rule also matches a planted `./asha`,
`Work/asha` or `/tmp/x/asha`; with it they no longer match. No allow rule
renders when `HOME` is empty or `/`. Tested qualifier: Codex 0.160.0, terminal
Rooms and workers, by `codex execpolicy check --resolve-host-executables`
against the rendered rules; a live Room probe is pending (#112). Structured
Codex workers were not probed.

The pin covers only `asha`. Allow rules you approve yourself, such as those
Codex appends to `~/.codex/rules/default.rules`, also match by bare name: an
agent that writes `./git` or `Work/curl` into its workspace matches a `git` or
`curl` allow rule and runs it unsandboxed. Pin each program you allow with your
own `host_executable(name = ..., paths = [...])` line. An allowed `asha` command
also runs asha's own code, so do not run a Codex session whose writable
workspace contains the checkout that `~/.local/bin/asha` points to.

#### Installer preservation boundary

Codex owns `config.toml`. For the search MCP registration, Asha delegates
config writes to `codex mcp add` and `codex mcp remove`. Codex may create the
file and owns its formatting, comments and mode. Asha keeps foreign values,
not bytes. Asha records the intended entry before adding it and checks
ownership against `codex mcp get asha-search --json` before changing or
removing it. If the CLI is unavailable, install continues with search MCP
reported as unregistered; a `codex` that is found but cannot run fails the
Codex install target.

Hook setup only reads `config.toml`, following a dotfiles symlink. It
validates that the file is regular and parses as TOML, that `features` and
`hooks` are tables when present, and that `features.hooks` is boolean when
present. Features and trust settings are native-owned. A leftover pre-JSON
`asha:start` block is the user's to delete (INSTALLER.md).

Asha renders deterministic native `CODEX_HOME/hooks.json`, without
`hooks.state`, and owns it through the generated-artifact ledger like every
other generated file: identical bytes are adopted, a foreign, modified or
symlinked file refuses unless `--force`, and uninstall removes it only while
its bytes match the recorded hash (a modified file stays, with a warning).
Install renders the hooks and checks the config before any staging, mounts,
rules, agents or legacy cleanup, so that refusal changes nothing. Direct
sourced hook calls partial-finalize their own manifest cycle, retaining
unrelated records and caller shell/stage state. Dry-run performs the same
checks without publishing hooks or ownership. The local user and their
processes are trusted (Keeper threat model, 2026-10-05): no ancestor, owner,
link-count or identity check guards these paths, and the ledger's replacement
is not compare-and-swap against a concurrent writer.

The preserved `f491` last-config-rename failure and its red receipt remain
historical evidence; they were not waived or relabeled. The obsolete writer
assertion is replaced by real native replacement/in-place saves at owned JSON
publication/removal, plus full-process syscall evidence of zero installer
config writes. Removing the shared-config writer removes that native-save
loss path, not every possible race against arbitrary artifact writers.

Both installed drift and Control hook probes inspect absent, malformed and
ownership evidence (the installed `hooks.json` must match its ledger row)
against actual expected commands/filters, including verification `Stop` and
recovery `PostToolUse`.
Explicit `features.hooks=false` is disabled. The retained **0.153.4** empty-config
default-true evidence applies only to that release; other absent-flag versions
remain unavailable/unsupported. Neither probe inserts a feature flag.
**Registered, enabled, trusted and executed are different states.** Hash-bound
hook trust stays native and user-controlled; slot counts and a workspace trust
fixture are not hook loading/execution proof. Native acceptance remains the
operator's separate live step.

The parent install/uninstall engines own launcher outcomes. `--bin` installs
the dispatcher and the requested shims, and `--default` records the default
harness, whether or not an adapter in the same run failed: routing is
reversible by reinstalling, so a failed adapter does not hold it back, and the
run still exits nonzero. A dispatcher or shim symlink that points elsewhere is
retargeted only with `--force`; a foreign real file in its place is never
replaced. `--default` without bin installation retains its existing
no-default-write behavior. Uninstall removes only proven-owned shims for
successful selected adapters, including `--target all`, and retains the
dispatcher for protected, foreign or unknown survivors.
The source-only launcher helper is `lib/installer-launchers.sh`; public entry
points and Bash 3.2 compatibility are retained.

### GitHub Copilot CLI

The installer emits:

- `asha-guardrails.json` for translated policy and secret guards
- `asha-recovery.json` for start, prompt, post-tool, and session-end recovery,
  each followed by a hub-session-only `control-event.sh` report
- the declared-pass next-prompt check in `asha-recovery.json`
- the remaining feature-specific hook files required by installed plugins

Legacy lifecycle and nudge hook files are removed during reconciliation.

### OpenCode

`harnesses/opencode.sh` generates `plugins/asha.js`. It calls the shared recovery
handlers directly for start, prompt, post-tool, and dispose, and runs the
declared-pass handler on `session.idle`.
Startup output rides every system-context transform of its session; turn output
rides every transform until the next user message. Dispose invokes only
the session-end seal path. Commands and agents remain native Markdown under
plural `commands/` and `agents/` directories.

The launcher supports an explicit experimental compact chair profile through
`ASHA_OPENCODE_CHAIR_PROFILE=compact`, only with the `chair` session profile and
enabled chair stance. It uses the existing instruction-array delivery seam and
keeps operational guidance and native permissions. Full rendering remains the
default; neither Rooms nor other harnesses adopt this profile. See
`INSTALLER.md` for authority and selection details. Model task reliability is a
separate qualification from rendered-artifact correctness.

## RP and workspace routing

RP routing is a direct UserPromptSubmit concern, sourced from
`plugins/session/hooks/handlers/rp-routing.md`; it no longer depends upon a
general nudge engine. Workspace context remains a SessionStart concern and is
delivered before optional guidance.

## Verification

The machine-readable support matrix is `harnesses/capabilities.json`. Installer
tests prove rendered artifacts and stale-file reconciliation. Drift checks
compare installed surfaces with their generated source:

```bash
./tests/run-tests.sh
./bin/asha-drift-check.sh --target codex
./bin/asha-drift-check.sh --target opencode
```

Treat `supported`, `partial`, and `unsupported` in the capability matrix as
claims requiring those tests. Documentation does not upgrade a harness
primitive that the host cannot enforce.

## Retired session experience

Session experience capture, review and adoption, with their native review gate,
were retired on 2026-10-07 (subtraction N2); see
[the session hub](session-hub.md#retired-session-experience-capture). Selected
guidance remains.

## Pi

The adapter targets Pi 1.6.1. Native skills mount under the agent directory,
commands render into `prompts/`, and `extensions/asha.ts` translates lifecycle
and tool events. `PI_CODING_AGENT_DIR` overrides `~/.pi/agent`; `ASHA_PI_CMD`
overrides the executable. Newer versions are reported as unqualified.

Identity is appended only by the Asha launcher. Chair and Room profiles carry
identity and operations; only the chair adds its coordination brief. Workers
carry no automatic Asha context. Published project Memory is read through the
shared reader; the extension does not import recovery hints or transcripts.

Control observes `agent_settled`, not intermediate `agent_end`, as idle.
Aborted runs can settle but never imply task success. Close uses the existing
queued request and bounded, ownership-checked pointer mechanism, not a Stop
block. Explicit saves retain the Room. Native session switches can rebind only
through Pi-specific lifecycle sources; nested startup cannot take ownership.

Pi has no built-in sandbox or per-call approval gate. Tool calls pass through
the existing policy and secret-file guards. Explicit denial blocks; policy ask
is conservatively denied. Handler errors fail open, matching existing partial
guardrail contracts. Extensions, user shell commands, and other execution paths
are not a containment boundary. Usage accounting is not implemented.

Agents and the recovery, prompt, tool-result, completion and session-end hooks
install into the chair folder only, through two pinned packages:
`@tintinweb/pi-subagents` 0.27.0 and `@jordyvanvorselen/pi-claude-hooks` 0.1.2.
Terminal workers launch with `--no-approve`, which skips them, and a structured
Pi worker is refused in that folder. Each rendered
agent sets `isolated: false`; the agent file outranks the caller, and an
isolated agent would load neither a sandbox extension nor Asha's tool guard. A
subagent cannot show a permission prompt.

Under the `pi-sandbox` package, Pi's bash has a private process table and ends
its children with the command. Control recognises that shell by
`SANDBOX_RUNTIME=1` and treats an owner it cannot see from there as running:
`session list` and `session show` restart nothing, a stop is recorded for the
owner, and a message is queued. A structured launch or resume is refused before
anything is stored; launch with `--transport terminal` instead.

`tests/test-pi.sh` covers adapter contracts and mocked lifecycle wiring. These
tests are not live provider or Control delivery evidence.
