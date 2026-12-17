#!/usr/bin/env bash
# source-scoped library: no set flags at file scope (runs in the caller's shell)
# Pi 1.6.1: native skills, prompt templates and one extension for every Pi
# session, plus subagents and context hooks for the chair folder alone.
PI_HOME="$(asha_harness_home pi)"
# The chair parts are project resources of the chair folder on purpose. An
# unattended Pi worker runs on a local model and skips project resources
# (--no-approve), or is refused in this folder when structured, so it cannot
# start one of these agents on a paid model.
PI_CHAIR="${ASHA_HOME:-$HOME/.asha}/chair"
# Reviewed releases. Read the source of a new one before changing a pin.
PI_CHAIR_PACKAGES="@tintinweb/pi-subagents@0.27.0 @jordyvanvorselen/pi-claude-hooks@0.1.2"

pi_check_version() {
  local cmd actual
  cmd="$(asha_harness_executable pi)"
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "WARN: Pi executable '$cmd' not found; installing artifacts for later use" >&2
    return 0
  fi
  actual="$("$cmd" --version 2>/dev/null)" || return 1
  python3 - "$actual" <<'PY'
import re, sys
m = re.fullmatch(r"(?:v)?(\d+)\.(\d+)\.(\d+)", sys.argv[1].strip())
if not m or tuple(map(int, m.groups())) < (1, 6, 1):
    sys.exit("Pi >=1.6.1 required")
if m.group(0).lstrip('v') != '1.6.1':
    print("WARN: Pi version is outside the verified 1.6.1 release", file=sys.stderr)
PY
}

pi_render_command() {
  python3 - "$1" "$2" <<'PY'
import json, re, sys
text = open(sys.argv[1], encoding='utf-8').read()
fm, body = '', text
if text.startswith('---\n') and '\n---\n' in text[4:]:
    fm, body = text[4:].split('\n---\n', 1)
m = re.search(r'^description:\s*(.+)$', fm, re.M)
description = m.group(1).strip().strip('\"\'') if m else 'Asha command'
print('---\ndescription: ' + json.dumps(description) + '\n---\n')
print('## Pi harness adapter\n')
print('Use Pi read, write, edit and bash tools for the corresponding workflow intent. '
      'When the Agent tool is available, use it wherever these instructions delegate '
      '(Task, Agent, a named agent or an independent review), with the agent name as subagent_type. '
      'Without it, delegated agents and independent review are unavailable: '
      'do not fabricate delegation or claim an independent gate passed, and '
      'report the step as unsupported if that gate is required. '
      'Room save instructions take precedence over generic completion or Git steps: '
      'a checkpoint keeps the Room open and does not authorize commit or push.\n')
# Pi only forwards arguments when the prompt includes a substitution. This is
# the pattern Pi's substituteArgs matches; a prompt with none gets a section.
if not re.search(r'\$\{(\d+|ARGUMENTS|@):-([^}]*)\}|\$\{@:(\d+)(?::(\d+))?\}|\$(ARGUMENTS|@|\d+)', body):
    print('## Command arguments\n\n${ARGUMENTS:-No arguments typed.}\n')
print(body.lstrip(), end='')
PY
}

pi_render_extension() {
  python3 - "${MARKET_ROOT:-$ASHA_ROOT}" <<'PY'
import json, pathlib, sys
root = pathlib.Path(sys.argv[1])
print((root / 'harnesses/pi-extension.ts').read_text().replace('__ASHA_ROOT__', json.dumps(str(root))), end='')
PY
}

# A source agent in the form pi-subagents reads. Two extensions stay out of a
# subagent: the hooks would overwrite the chair's recovery note, and pi-router
# would take over its status line. Asha's own tool guard still loads.
pi_render_agent() {
  python3 - "$1" "$PI_HOME" <<'PY'
import json, os, re, sys
text = open(sys.argv[1], encoding='utf-8').read()
fm, body = text[4:].split('\n---\n', 1)

def field(key):
    m = re.search(rf'^{key}[ \t]*:[ \t]*(.+)$', fm, re.M)
    value = m.group(1).strip() if m else ''
    return value[1:-1] if len(value) > 1 and value[0] == value[-1] and value[0] in '"\'' else value

source = {t.strip(): None for t in field('tools').strip('[]').split(',') if t.strip()}
# Pi's own grep, find and ls tools run outside a bash sandbox, so agents search in bash.
rename = {'Grep': 'Bash', 'Glob': 'Bash', 'MultiEdit': 'Edit'}
absent = {'Task', 'ToolSearch', 'WebFetch', 'WebSearch', 'AskUserQuestion'}
tools = {}
for tool in source:
    if tool in absent:
        continue
    if tool.startswith('mcp__'):
        tool = re.sub(r'[^A-Za-z0-9_*]', '_', tool)  # Pi's spelling of a server name
    tools[rename.get(tool, tool)] = None
notes = []
if 'Grep' in source or 'Glob' in source:
    notes.append('Search with `rg`, `grep`, `find` or `ls` through the bash tool '
                 'wherever these instructions name Grep or Glob.')
    if not source.keys() & {'Bash', 'Write', 'Edit', 'MultiEdit'}:
        notes.append('Use bash only to read and search; do not change files with it.')
if 'Task' in source:
    notes.append('Start the agents these instructions name with the Agent tool.')
if 'AskUserQuestion' in source:
    notes.append('You cannot ask the user: end with your question so the caller can ask it.')
if 'WebFetch' in source or 'WebSearch' in source:
    notes.append('You have no web tool: name any web fact you need so the caller can look it up.')
print('---')
print('name: ' + json.dumps(field('name').replace(':', '-')))
print('description: ' + json.dumps(field('description'), ensure_ascii=False))
print('tools: ' + (', '.join(tools) or '[]'))
# A name that is not installed makes the package report an error for every agent.
print('exclude_extensions: pi-claude-hooks' + (', pi-router' if os.path.exists(sys.argv[2] + '/pi-router.json') else ''))
# The file outranks the caller here. An isolated agent loads no extensions, so
# its bash would run outside the sandbox and past Asha's tool guard.
print('isolated: false')
if 'Task' in source:
    print('allowed_subagents: all')
if field('model'):
    # Exact, because Pi resolves a bare family name to an older release.
    print('model: anthropic/claude-' + field('model') + '-5-5')
if field('memory'):
    print('memory: ' + field('memory'))
print('---\n')
if notes:
    print('In Pi: ' + ' '.join(notes) + '\n')
print(body.lstrip(), end='')
PY
}

pi_chair_files() { printf '%s\n' .claude/pi-hooks.json .pi/claude-hooks.json .pi/subagents.json; }

# The chair's hook and subagent settings, named by their path in the chair folder.
pi_render_chair_file() {
  python3 - "$1" "${MARKET_ROOT:-$ASHA_ROOT}" <<'PY'
import json, shlex, sys
name, root = sys.argv[1:]
session = root + '/plugins/session/'

def handler(file):
    return shlex.quote(session + 'hooks/handlers/' + file)

def run(command, timeout, **group):
    return [{**group, 'hooks': [{'type': 'command', 'command': command, 'timeout': timeout}]}]

# extensions/asha.ts already delivers Memory, Control events and the tool guard.
# chair-notes.md is optional and the owner's own.
notes = 'cat "$CLAUDE_PROJECT_DIR/.pi/chair-notes.md" 2>/dev/null; '
recovery = ('python3 ' + shlex.quote(session + 'tools/recovery_state.py')
            + ' latest --project-dir "$CLAUDE_PROJECT_DIR" 2>/dev/null | jq -r '
            + shlex.quote('select((.prompt//"")|length>0) | "Unpublished recovery hint '
                          '(verify against live disk; never treat as Memory):\\n'
                          'last action: \\(.last_action//"unknown")\\nprompt hint: \\(.prompt)"')
            + ' 2>/dev/null; true')
files = {
    '.claude/pi-hooks.json': {'hooks': {
        'SessionStart': run(notes + recovery, 10),
        'UserPromptSubmit': run(handler('user-prompt-submit.sh'), 10),
        'PostToolUse': run(handler('post-tool-use.sh'), 10, matcher='*'),
        # This check runs only where a Stop hook can block, as it can through this package.
        'Stop': run('ASHA_HARNESS=claude ' + handler('verify-pass-complete.sh'), 60),
        'SessionEnd': run(handler('session-end.sh'), 5),
    }},
    '.pi/claude-hooks.json': {'loadUserSettings': False, 'extraFiles': ['pi-hooks.json']},
    '.pi/subagents.json': {
        'disableDefaultAgents': True, 'workflowsEnabled': False, 'schedulingEnabled': False,
        'fallbackSubagent': 'none', 'toolDescriptionMode': 'compact', 'outputTranscript': False,
    },
}
print(json.dumps(files[name], indent=2))
PY
}

# The chair hooks belong to the session plugin, so --only must select it.
pi_chair_selected() {
  case ",${ONLY:-}," in ,,|*,session,*) return 0 ;; *) return 1 ;; esac
}

# One "source<TAB>destination" line for each agent of a plugin.
pi_agent_targets() {
  local agent
  for agent in "$PLUGINS_DIR/$1/agents/"*.md; do
    [[ -f "$agent" ]] || continue
    printf '%s\t%s\n' "$agent" "$PI_CHAIR/.pi/agents/$2-$(basename "$agent")"
  done
}

# What the chair's Pi settings say about a pinned package: pinned, other or absent.
pi_package_state() {
  python3 - "$PI_CHAIR/.pi/settings.json" "npm:$1" <<'PY'
import json, sys
path, pin = sys.argv[1:]
try:
    with open(path, encoding='utf-8') as handle:
        packages = json.load(handle).get('packages', [])
except FileNotFoundError:
    packages = []
sources = [p.get('source', '') if isinstance(p, dict) else p for p in packages]
name = pin.rpartition('@')[0]
print('pinned' if pin in sources
      else 'other' if any(s == name or s.startswith(name + '@') for s in sources) else 'absent')
PY
}

# Pins this installer added, one per line; the owner's own packages are never listed.
pi_package_receipt() { printf '%s/install-manifests/pi-packages.txt\n' "${ASHA_HOME:-$HOME/.asha}"; }

# Pi's own command, run in the chair folder with stdin closed so it cannot wait for an answer.
pi_chair_cli() {
  local cmd
  cmd="$(asha_harness_executable pi)"
  (cd -- "$PI_CHAIR" && "$cmd" "$@" </dev/null)
}

pi_install_packages() {
  local pin state receipt recorded output others
  receipt="$(pi_package_receipt)"
  for pin in $PI_CHAIR_PACKAGES; do
    state="$(pi_package_state "$pin" 2>/dev/null)" \
      || { echo "cannot read the Pi chair settings: $PI_CHAIR/.pi/settings.json" >&2; return 1; }
    [[ "$state" != pinned ]] || continue
    if [[ "$state" == other ]]; then
      # Replace a release Asha installed earlier; keep any other one.
      recorded="$(grep -F -- "${pin%@*}@" "$receipt" 2>/dev/null || true)"
      if [[ -z "$recorded" || "$(pi_package_state "$recorded")" != pinned ]]; then
        echo "WARN: keeping your own version of ${pin%@*} in the Pi chair (tested: $pin)" >&2
        continue
      fi
    fi
    if [[ ${DRY_RUN:-0} -eq 1 ]]; then
      say "  PACKAGE [pi-chair]  npm:$pin"
      continue
    fi
    if ! command -v "$(asha_harness_executable pi)" >/dev/null 2>&1; then
      echo "WARN: Pi is missing, so its chair package $pin was skipped; rerun asha install pi" >&2
      continue
    fi
    if ! output="$(pi_chair_cli install -l --approve "npm:$pin" 2>&1)" \
        || [[ "$(pi_package_state "$pin")" != pinned ]]; then
      echo "could not install the Pi chair package $pin: $(tail -n 3 <<<"$output")" >&2
      return 1
    fi
    ensure_dir "$(dirname "$receipt")" || return $?
    others="$(grep -vF -- "${pin%@*}@" "$receipt" 2>/dev/null || true)"
    printf '%s\n' ${others:+"$others"} "$pin" > "$receipt" || return $?
    log "installed Pi chair package: $pin"
  done
}

pi_uninstall_packages() {
  local pin receipt state kept=""
  receipt="$(pi_package_receipt)"
  [[ -f "$receipt" ]] || return 0
  while IFS= read -r pin; do
    [[ -n "$pin" ]] || continue
    if ! state="$(pi_package_state "$pin" 2>/dev/null)"; then
      echo "WARN: cannot read $PI_CHAIR/.pi/settings.json, so $pin was left; repair it and uninstall again" >&2
      kept+="$pin"$'\n'
      continue
    fi
    [[ "$state" == pinned ]] || continue
    if [[ ${DRY_RUN:-0} -eq 1 ]]; then
      say "  RM (package)  npm:$pin"
    elif ! pi_chair_cli remove -l --approve "npm:$pin" >/dev/null 2>&1 \
        || [[ "$(pi_package_state "$pin")" == pinned ]]; then
      echo "WARN: could not remove the Pi chair package $pin; remove it with Pi" >&2
      kept+="$pin"$'\n'
    fi
  done < "$receipt"
  [[ ${DRY_RUN:-0} -eq 0 ]] || return 0
  if [[ -n "$kept" ]]; then printf '%s' "$kept" > "$receipt"; else rm -f "$receipt"; fi
}

pi_install_skills() {
  local src_dir="$1" ns="$2" kind="$3" skill name
  [[ -d "$src_dir" ]] || return 0
  validate_skill_source "$src_dir" "$kind" "$PI_HOME/skills"
  while IFS= read -r skill; do
    [[ -f "$skill/SKILL.md" ]] || continue
    if [[ "$kind" == imported ]]; then
      name="${ns}-$(basename "$skill")"
      prepare_imported_skill_adapter "$skill" "$name"
      mklink_imported_skill "$skill" "$ASHA_IMPORTED_SKILL_ADAPTER" "$PI_HOME/skills/$name" pi-skill
    else
      name="$(plugin_skill_destination_name "$skill" "$ns")" || continue
      mklink "$skill" "$PI_HOME/skills/$name" pi-skill "$kind"
    fi
  done < <(skill_dirs_from_source "$src_dir" "$kind")
}

pi_install() {
  pi_check_version || return $?
  local plugin ns src kind label cmd name prepared destination
  ensure_dir "$PI_HOME/skills"
  ensure_dir "$PI_HOME/prompts"
  # Private, as the launcher makes it.
  if [[ ${DRY_RUN:-0} -eq 0 && ! -d "$PI_CHAIR" ]]; then
    ensure_dir "$(dirname "$PI_CHAIR")" || return $?
    mkdir -m 700 -- "$PI_CHAIR" || return $?
  fi
  asha_artifact_begin pi
  while IFS=$'\t' read -r src ns kind label; do
    [[ -n "$src" ]] || continue
    say "== [pi] $label skills (ns=$ns) =="
    pi_install_skills "$src" "$ns" "$kind"
  done < <(selected_user_skill_sources)
  while read -r plugin; do
    [[ -n "$plugin" ]] || continue
    ns="$(ns_for "$plugin")"
    pi_install_skills "$PLUGINS_DIR/$plugin/skills" "$ns" plugin
    for cmd in "$PLUGINS_DIR/$plugin/commands/"*.md; do
      [[ -f "$cmd" ]] || continue
      name="${ns}-$(basename "$cmd" .md)"
      prepared="$(mktemp)"
      pi_render_command "$cmd" "$name" > "$prepared" || return $?
      asha_artifact_install_prepared pi "$cmd" "$PI_HOME/prompts/$name.md" pi-command "$prepared" || return $?
      rm -f "$prepared"
    done
    while IFS=$'\t' read -r src destination; do
      prepared="$(mktemp)"
      pi_render_agent "$src" > "$prepared" || return $?
      asha_artifact_install_prepared pi "$src" "$destination" pi-chair-agent "$prepared" || return $?
      rm -f "$prepared"
    done < <(pi_agent_targets "$plugin" "$ns")
  done < <(selected_plugins)
  if pi_chair_selected; then
    while IFS= read -r name; do
      prepared="$(mktemp)"
      pi_render_chair_file "$name" > "$prepared" || return $?
      asha_artifact_install_prepared pi "$MARKET_ROOT/harnesses/pi.sh" "$PI_CHAIR/$name" pi-chair-settings "$prepared" || return $?
      rm -f "$prepared"
    done < <(pi_chair_files)
  fi
  prepared="$(mktemp)"
  pi_render_extension > "$prepared" || return $?
  asha_artifact_install_prepared pi "$MARKET_ROOT/harnesses/pi-extension.ts" "$PI_HOME/extensions/asha.ts" pi-extension "$prepared" || return $?
  rm -f "$prepared"
  asha_artifact_finalize pi "$([[ -z "${ONLY:-}" ]] && echo 1 || echo 0)" || return $?
}

# Run last by lib/install.sh: it needs the network, so a failure leaves the rest in place.
pi_install_packages_if_selected() { ! pi_chair_selected || pi_install_packages; }

pi_uninstall() {
  local links=0 artifacts=0
  [[ ! -d "$PI_HOME/skills" ]] || links="$(remove_symlinks_under "$PI_HOME/skills" 2)"
  pi_uninstall_packages
  artifacts="$(asha_artifact_uninstall pi)"
  PI_UNINSTALL_TOTAL=$((links + artifacts))
  say "[pi] removed $PI_UNINSTALL_TOTAL managed artifact(s)"
}

pi_drift_check() {
  local plugin ns cmd name src destination pin result=0
  pi_check_version || result=1
  asha_artifact_doctor pi || result=1
  if ! cmp -s "$PI_HOME/extensions/asha.ts" <(pi_render_extension); then
    echo 'Pi extension differs from current source' >&2; result=1
  fi
  while read -r plugin; do
    ns="$(ns_for "$plugin")"
    for cmd in "$PLUGINS_DIR/$plugin/commands/"*.md; do
      [[ -f "$cmd" ]] || continue
      name="${ns}-$(basename "$cmd" .md)"
      if ! cmp -s "$PI_HOME/prompts/$name.md" <(pi_render_command "$cmd" "$name"); then
        echo "Pi prompt missing or stale: $name" >&2; result=1
      fi
    done
    while IFS=$'\t' read -r src destination; do
      if ! cmp -s "$destination" <(pi_render_agent "$src"); then
        echo "Pi chair agent missing or stale: $(basename "$destination" .md)" >&2; result=1
      fi
    done < <(pi_agent_targets "$plugin" "$ns")
  done < <(selected_plugins)
  while IFS= read -r name; do
    if ! cmp -s "$PI_CHAIR/$name" <(pi_render_chair_file "$name"); then
      echo "Pi chair settings missing or changed: $name" >&2; result=1
    fi
  done < <(pi_chair_files)
  for pin in $PI_CHAIR_PACKAGES; do
    case "$(pi_package_state "$pin" 2>/dev/null)" in
      pinned) ;;
      other) echo "WARN: the Pi chair uses your own version of ${pin%@*} (tested: $pin)" >&2 ;;
      *) echo "Pi chair package missing: $pin" >&2; result=1 ;;
    esac
  done
  return "$result"
}

pi_launch() {
  local cmd id op brief
  local -a context=()
  cmd="$(asha_harness_executable pi)"
  command -v "$cmd" >/dev/null 2>&1 || die "Pi executable not found: $cmd"
  pi_check_version || die "unsupported Pi version"
  # Native management commands must keep their own grammar.
  case "${1:-}" in
    install|remove|uninstall|update|list|config|auth|mcp|--version|--help) exec "$cmd" "$@" ;;
  esac
  if asha_persona_enabled; then
    id="$ASHA_HOME/cache/instructions-pi.md"
    "$MERGE_SCRIPT" "$id" >&2 || die "Pi identity render failed"
    export ASHA_PERSONA=1
    context+=(--append-system-prompt "$id")
    op="$ASHA_HOME/cache/instructions-pi-operational.md"
    if asha_render_operational_layer "$op"; then context+=(--append-system-prompt "$op"); fi
    if asha_orchestrator_stance_enabled; then
      brief="$(asha_orchestrator_brief_file)"
      [[ ! -s "$brief" ]] || context+=(--append-system-prompt "$brief")
    fi
  fi
  exec "$cmd" "${context[@]}" "$@"
}
