---
title: "Freehand harness support"
description: "Freehand 0.1.6 native skills, commands, launch-scoped context and terminal sessions, with explicit delegation, sandbox and ACP limits"
type: guide
status: draft
---

# Freehand harness support

Freehand is the sixth install target. This first increment supports native
skills and commands, Asha's conversational chair, project Rooms and terminal
workers. It does not provide native specialist agents or structured workers.
The startup lifecycle is qualified for **Freehand 0.1.6 only**; other versions
must be requalified before persona-enabled launch. No Freehand package file is
modified, no provider is contacted during install or doctor, and Asha neither
selects nor escalates the model.

## Install and launch

```sh
./install.sh --target freehand --bin freehand
asha freehand                              # chair
asha freehand "inspect this repository"    # current directory
asha control session launch --project sample-project --harness freehand --prompt 'Inspect the parser'
asha control session launch --project sample-project --harness freehand --profile room --prompt 'Discuss the parser'
asha doctor freehand
./uninstall.sh --target freehand
```

Use `FREEHAND_HOME` to select the native home (default `~/.freehand`) and
`ASHA_FREEHAND_CMD` to select the native executable. `--target all` and `--bin
all` include Freehand. A first native configuration file is not required.
Freehand owns credentials, model/provider selection, project trust and session
history. Headless native work in an untrusted project leaves project
instructions out; Asha never silently trusts it. Test installs must scrub
`FREEHAND_HOME` as well as Asha's existing home/config environment variables.

## Native artifacts and ownership

- Skills are directory symlinks under `skills/<declared-name>/`.
- Commands are rendered Markdown under `commands/<namespace>-<command>.md`.
  Names use hyphens, not Claude's colons. Freehand supplies `$ARGUMENTS` and
  appends typed arguments when the source has no placeholder.
- No `agents/` directory is installed. Commands explicitly name required
  delegation/independent-review steps as unsupported, not successful inline
  substitutes. Starting another model requires separate authorization.
- `hooks/asha.sh` is a generated, owned executable. It calls the source
  `lib/freehand_bridge.py` through the system Python, never a project Python.
- Four tagged hook entries are merged into native `config.json`. The receipt
  is `~/.asha/install-manifests/freehand-hooks.json`; generated files use the
  ordinary `freehand.json` ownership manifest. Foreign values and hooks are
  preserved, including dotfiles config symlinks. JSON formatting may change.
  A modified hook entry refuses reinstall/uninstall rather than being erased;
  inspect it, or explicitly use `--force` for reinstall. Modified generated
  commands survive uninstall under the shared artifact rules.
- With search selected, `asha-search` is registered using `freehand mcp add`
  and a separate ownership receipt. Foreign or modified entries are preserved.
  An absent CLI permits an offline artifact install with search unregistered.

## Launch-scoped context

Freehand 0.1.6 invokes `on_session_start` before loading the session's
`prompt.md`. Asha's hook appends a marked block there, preserving Freehand's
base prompt. A wrapped launch renders a private per-launch snapshot containing
hot identity, operations and (for the chair only) the chair brief. The hook
adds the bounded shared SessionStart Memory/workspace/recovery rendering.
Published Memory is read through the existing publication lock. Hooks never
publish semantic Memory, commit, push or extract transcripts.

New sessions, native resume and fork replace this one owned block rather than
accumulating copies. A plain start or explicit worker removes the block before
loading the prompt. This removes automatic instructions, **not historical
conversation text**: a resumed conversation can still remember its earlier
identity. Existing session prompts are not rewritten by uninstall. A plain
nested Freehand process does not inherit its caller's context snapshot.

The launcher checks the exact startup hook, its ownership and the qualified
native version before persona launch. Freehand normally ignores startup hook
failures. For a wrapped context-injection failure, the exec'd hook instead
terminates **its own Freehand parent** before prompt loading; the launcher
restores terminal settings, removes the per-launch snapshot and reports the
startup error. This is a version-bound integration contract, not a security
boundary against a same-user process rewriting hooks during launch.

A worker needs only Freehand itself. It carries no Asha identity, operations,
chair brief or automatic Memory. Native instructions, skills and installed
policy/telemetry hooks remain available.

## Guardrails and observations

`pre_bash` translates the command to the shared policy engine; `ask` becomes
`deny` because no native interactive approval response is available here. The
secret guard checks at most 64 lexical shell words as candidate paths. It does
not evaluate expansion, indirection or shell programs. Internal guard errors
fail open. Freehand's own hook timeout/failure behavior can still block a
command. **Freehand does not sandbox Bash; none of this is containment.**

Startup, pre/post Bash and post-turn hooks bridge bounded Control observations.
Post-Bash also maintains ignored recovery notes for non-workers. No native
prompt-submitted or process-exit hook is claimed. `post_turn` is observational:
it cannot block completion, request a retry, or deliver a graceful-close turn.
Queued messages and explicit reports/handoffs retain their existing meanings;
a turn ending does not establish successful task completion. Native conversation
switches inside a managed Room have no qualified rebinding contract; launch a
new Room instead. Control native resume is not advertised in this increment.

Freehand's ACP server is available upstream, but Asha deliberately marks
structured Freehand execution unsupported pending a separately tested profile.
The optional process/capability broker is not qualified for Freehand either.

## Verification

`tests/test-freehand.sh` covers rendering, install/reinstall/uninstall and dry
run, collisions and modified artifacts, hooks, context refresh/removal, worker
profiles, startup failure, shared guards, MCP custody and terminal routing.
The aggregate runner includes it.

For an installed Freehand 0.1.6, run this **offline** probe with that
installation's Python (not an arbitrary project interpreter):

```sh
/path/to/freehand/python -I tests/probes/freehand_lifecycle.py "$PWD"
```

It uses a throwaway home, opens real native Controllers for new/resumed/forked
sessions, verifies plain/worker prompt removal and command arguments, and
checks supervised startup failure. It submits no model turn and requires no
credentials. This is lifecycle evidence, not a paid runtime, interactive TUI,
model-behavior or end-to-end Control delivery qualification.

For real native headless turns and a TUI Room, a second probe uses only a
loopback mock API and an invented key:

```sh
python3 tests/probes/freehand_mock.py "$PWD" /path/to/freehand
```

It verifies identity, operations and published Memory on the native request,
resume refresh and plain-launch removal, then opens a real Freehand Room in a
private tmux server and checks startup/turn-end delivery into Control. It
requires tmux and Freehand 0.1.6 but no provider account. This bounded synthetic
fixture is not model-behavior, native permission, cost or general reliability
qualification. The native startup hook has no prompt-submitted or exit event,
and these tests do not imply one.
