#!/usr/bin/env bash
# validate-plugins.sh
#
# Validates plugin structure under the symlink-mount installer model.
# The legacy marketplace.json + plugin.json metadata layer has been retired
# (see top-of-CLAUDE.md migration notice); this suite tests what remains:
# directory layout, command frontmatter, and required artifacts per plugin.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$SCRIPT_DIR")"

RED='\033[0;31m'
GREEN='\033[0;32m'
NC='\033[0m'

PASSED=0
FAILED=0

namespace_for_plugin() {
    python3 - "$REPO_ROOT/namespaces.json" "$1" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    namespaces = json.load(handle)
print(namespaces.get(sys.argv[2], sys.argv[2]))
PY
}

skill_name_matches_destination() {
    python3 - "$1" "$2" <<'PY'
import pathlib
import sys
import yaml

path = pathlib.Path(sys.argv[1])
text = path.read_text(encoding="utf-8")
end = text.find("\n---\n", 4)
data = yaml.safe_load(text[4:end]) or {}
expected = f"{sys.argv[2]}-{path.parent.name}"
actual = data.get("name") if isinstance(data, dict) else None
if actual != expected:
    print(f"declares name {actual!r}; expected {expected!r}")
    raise SystemExit(1)
PY
}

skill_frontmatter_keys_allowed() {
    python3 - "$1" <<'PY'
import pathlib
import sys
import yaml

allowed = {"name", "description", "license", "allowed-tools", "metadata", "compatibility"}
path = pathlib.Path(sys.argv[1])
text = path.read_text(encoding="utf-8")
end = text.find("\n---\n", 4)
data = yaml.safe_load(text[4:end]) or {}
extra = sorted(str(key) for key in set(data) - allowed) if isinstance(data, dict) else []
if extra:
    print("has non-Agent-Skills frontmatter key(s): " + ", ".join(extra))
    raise SystemExit(1)
PY
}

skill_description_says_when() {
    python3 - "$1" <<'PY'
import pathlib
import re
import sys
import yaml

path = pathlib.Path(sys.argv[1])
text = path.read_text(encoding="utf-8")
end = text.find("\n---\n", 4)
data = yaml.safe_load(text[4:end]) or {}
description = data.get("description") if isinstance(data, dict) else None
if not isinstance(description, str):
    print(f"description is a {type(description).__name__}, not a string")
    raise SystemExit(1)
if not re.search(r"(?:^|[.;!?]\s+)(?:Use|Triggers on)\b", description):
    print("description has no when-clause sentence (Use when ..., Use for ..., Triggers on ...)")
    raise SystemExit(1)
PY
}

echo "=== Plugin Structure Validator ==="
echo "Repository: $REPO_ROOT"
echo ""

# Test 1: Every plugin directory has at least one primitive.
# A plugin with no commands, agents, skills, hooks, or modules has nothing
# to install — it's dead weight. Catch this before it ships.
echo -n "Test 1: Every plugin has at least one primitive... "
EMPTY_PLUGINS=()
for plugin_dir in "$REPO_ROOT"/plugins/*/; do
    plugin_name=$(basename "$plugin_dir")
    has_primitive=false
    for primitive in commands agents skills hooks modules templates rules; do
        if [[ -d "$plugin_dir$primitive" ]] && [[ -n "$(ls -A "$plugin_dir$primitive" 2>/dev/null)" ]]; then
            has_primitive=true
            break
        fi
    done
    if [[ "$has_primitive" == false ]]; then
        EMPTY_PLUGINS+=("$plugin_name")
    fi
done
if [[ ${#EMPTY_PLUGINS[@]} -eq 0 ]]; then
    echo -e "${GREEN}PASS${NC}"
    PASSED=$((PASSED + 1))
else
    echo -e "${RED}FAIL${NC}"
    for p in "${EMPTY_PLUGINS[@]}"; do
        echo "  $p has no commands/agents/skills/hooks/modules/templates/rules"
    done
    FAILED=$((FAILED + 1))
fi

# Test 2: Every command markdown file has a name + description in frontmatter.
# Without these, the slash command can't render in /help and Claude can't
# decide when to invoke it.
echo -n "Test 2: Command files have name + description frontmatter... "
MISSING_META=()
for cmd_file in "$REPO_ROOT"/plugins/*/commands/*.md; do
    [[ ! -f "$cmd_file" ]] && continue
    plugin_name=$(basename "$(dirname "$(dirname "$cmd_file")")")
    cmd_name=$(basename "$cmd_file")

    head -20 "$cmd_file" | grep -q "^name:" || MISSING_META+=("$plugin_name/$cmd_name (no name:)")
    head -20 "$cmd_file" | grep -q "^description:" || MISSING_META+=("$plugin_name/$cmd_name (no description:)")
done
if [[ ${#MISSING_META[@]} -eq 0 ]]; then
    CMD_COUNT=$( { ls "$REPO_ROOT"/plugins/*/commands/*.md 2>/dev/null || true; } | wc -l)
    echo -e "${GREEN}PASS${NC} ($CMD_COUNT commands)"
    PASSED=$((PASSED + 1))
else
    echo -e "${RED}FAIL${NC}"
    for m in "${MISSING_META[@]}"; do echo "  $m"; done
    FAILED=$((FAILED + 1))
fi

# Test 2b: Every SKILL.md has parseable YAML frontmatter with name + description.
echo -n "Test 2b: Skill files have valid name + description frontmatter... "
SKILL_ERRORS=()
while IFS= read -r skill_file; do
    [[ -f "$skill_file" ]] || continue
    if ! python3 - "$skill_file" <<'PY' 2>/tmp/asha-validate-skill.err; then
import sys, yaml
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
if not text.startswith("---\n"):
    raise SystemExit("missing opening frontmatter")
end = text.find("\n---\n", 4)
if end == -1:
    raise SystemExit("missing closing frontmatter")
data = yaml.safe_load(text[4:end]) or {}
if not isinstance(data, dict):
    raise SystemExit("frontmatter is not a mapping")
for key in ("name", "description"):
    if not data.get(key):
        raise SystemExit(f"missing {key}")
PY
        SKILL_ERRORS+=("$skill_file ($(cat /tmp/asha-validate-skill.err))")
    fi
done < <(find "$REPO_ROOT/plugins" -path '*/skills/*/SKILL.md' -type f | sort)
rm -f /tmp/asha-validate-skill.err
if [[ ${#SKILL_ERRORS[@]} -eq 0 ]]; then
    SKILL_COUNT=$(find "$REPO_ROOT/plugins" -path '*/skills/*/SKILL.md' -type f | wc -l)
    echo -e "${GREEN}PASS${NC} ($SKILL_COUNT skills)"
    PASSED=$((PASSED + 1))
else
    echo -e "${RED}FAIL${NC}"
    for m in "${SKILL_ERRORS[@]}"; do echo "  $m"; done
    FAILED=$((FAILED + 1))
fi

# Test 2c: Every agent follows docs/agent-frontmatter.md. The tool vocabulary,
# MCP tool-name pattern and per-harness enforcement facts come from the
# capability registry rather than a second list embedded in this validator.
echo -n "Test 2c: Agent files match the documented frontmatter schema... "
if AGENT_RESULT="$(python3 - "$REPO_ROOT" 2>&1 <<'PY'
import json
import re
import sys
from pathlib import Path

import yaml

root = Path(sys.argv[1])
capabilities_path = root / "harnesses" / "capabilities.json"
try:
    capabilities = json.loads(capabilities_path.read_text(encoding="utf-8"))
    contract = capabilities["agent_frontmatter"]
    vocabulary_values = contract["tool_vocabulary"]
    mcp_tool = re.compile(contract["mcp_tool_pattern"])
    enforcement = contract["tool_allowlist_enforced"]
except (OSError, ValueError, KeyError, TypeError, re.error) as exc:
    print(f"harnesses/capabilities.json: invalid agent_frontmatter contract: {exc}")
    raise SystemExit(1)

errors = []
if (
    not isinstance(vocabulary_values, list)
    or not vocabulary_values
    or any(not isinstance(item, str) or not item for item in vocabulary_values)
    or len(vocabulary_values) != len(set(vocabulary_values))
):
    errors.append("harnesses/capabilities.json: tool_vocabulary must be a non-empty list of unique strings")
vocabulary = set(vocabulary_values) if isinstance(vocabulary_values, list) else set()

harness_names = set(capabilities.get("harnesses", {}))
if (
    not isinstance(enforcement, dict)
    or set(enforcement) != harness_names
    or any(type(value) is not bool for value in enforcement.values())
):
    errors.append("harnesses/capabilities.json: tool_allowlist_enforced must contain one boolean per harness")

allowed_keys = {
    "name",
    "description",
    "tools",
    "model",
    "memory",
    "trigger",
    "dispatch_priority",
    "ownership",
}
name_pattern = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
agent_files = sorted(root.glob("plugins/*/agents/*.md"))
if not agent_files:
    errors.append("plugins/*/agents/*.md: no agent files found")

for path in agent_files:
    display = path.relative_to(root)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        errors.append(f"{display}: cannot read: {exc}")
        continue
    if not text.startswith("---\n"):
        errors.append(f"{display}: missing opening frontmatter delimiter")
        continue
    end = text.find("\n---\n", 4)
    if end == -1:
        errors.append(f"{display}: missing closing frontmatter delimiter")
        continue
    try:
        data = yaml.safe_load(text[4:end])
    except yaml.YAMLError as exc:
        errors.append(f"{display}: invalid YAML frontmatter: {exc}")
        continue
    if not isinstance(data, dict):
        errors.append(f"{display}: frontmatter must be a mapping")
        continue

    unknown = sorted(set(data) - allowed_keys)
    if unknown:
        errors.append(f"{display}: unsupported frontmatter key(s): {', '.join(unknown)}")

    name = data.get("name")
    if not isinstance(name, str) or not name_pattern.fullmatch(name):
        errors.append(f"{display}: name must match ^[a-z0-9]+(-[a-z0-9]+)*$")
    description = data.get("description")
    if not isinstance(description, str) or not description.strip():
        errors.append(f"{display}: description must be a non-empty string")

    if "tools" not in data:
        errors.append(f"{display}: tools is required (use [] for no tools)")
    else:
        raw_tools = data["tools"]
        if isinstance(raw_tools, str):
            tools = [item.strip() for item in raw_tools.split(",")]
            if not raw_tools.strip() or any(not item for item in tools):
                errors.append(f"{display}: tools must be [] or a non-empty comma-separated list")
                tools = []
        elif isinstance(raw_tools, list):
            tools = raw_tools
            if any(not isinstance(item, str) or not item for item in tools):
                errors.append(f"{display}: tools list entries must be non-empty strings")
                tools = []
        else:
            errors.append(f"{display}: tools must be [] or a list")
            tools = []
        if len(tools) != len(set(tools)):
            errors.append(f"{display}: tools contains duplicate entries")
        unknown_tools = sorted(
            tool for tool in set(tools) - vocabulary if not mcp_tool.fullmatch(tool)
        )
        if unknown_tools:
            errors.append(f"{display}: unknown tool(s): {', '.join(unknown_tools)}")

    if "model" in data and data["model"] not in {"haiku", "sonnet", "opus"}:
        errors.append(f"{display}: model must be one of haiku, sonnet, opus")

# A spawn must name an agent that exists: a shipped agent, a harness built-in,
# or a vault-local character agent (character:<name>) that the project supplies.
agent_names = set()
for path in agent_files:
    match = re.search(r"^name:\s*['\"]?([A-Za-z0-9:-]+)", path.read_text(encoding="utf-8"), re.M)
    if match:
        agent_names.add(match.group(1))
builtin_agents = {"general-purpose", "Explore", "Plan", "claude"}
spawn_pattern = re.compile(r"subagent_type[\"'`]?\s*[:=]\s*[\"'`]?([A-Za-z0-9_:-]+)")
for path in sorted(root.glob("plugins/**/*.md")):
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        for target in spawn_pattern.findall(line):
            if (target not in agent_names and target not in builtin_agents
                    and not re.fullmatch(r"character:[A-Za-z0-9-]+", target)):
                errors.append(f"{path.relative_to(root)}:{lineno}: subagent_type "
                              f"'{target}' names no shipped or built-in agent")

if errors:
    print("\n".join(errors))
    raise SystemExit(1)
print(len(agent_files))
PY
)"; then
    echo -e "${GREEN}PASS${NC} ($AGENT_RESULT agents)"
    PASSED=$((PASSED + 1))
else
    echo -e "${RED}FAIL${NC}"
    printf '  %s\n' "$AGENT_RESULT"
    FAILED=$((FAILED + 1))
fi

# Test 2d: A plugin skill's declared name is its portable destination name.
echo -n "Test 2d: Skill names equal <namespace>-<directory>... "
SKILL_NAME_ERRORS=()
while IFS= read -r skill_file; do
    [[ -f "$skill_file" ]] || continue
    plugin_name=$(basename "$(dirname "$(dirname "$(dirname "$skill_file")")")")
    namespace="$(namespace_for_plugin "$plugin_name")"
    if ! error="$(skill_name_matches_destination "$skill_file" "$namespace")"; then
        SKILL_NAME_ERRORS+=("$skill_file ($error)")
    fi
done < <(find "$REPO_ROOT/plugins" -path '*/skills/*/SKILL.md' -type f | sort)
if [[ ${#SKILL_NAME_ERRORS[@]} -eq 0 ]]; then
    echo -e "${GREEN}PASS${NC}"
    PASSED=$((PASSED + 1))
else
    echo -e "${RED}FAIL${NC}"
    for m in "${SKILL_NAME_ERRORS[@]}"; do echo "  $m"; done
    FAILED=$((FAILED + 1))
fi

# Test 2e: Agent Skills permits only these six top-level frontmatter keys.
echo -n "Test 2e: Skill frontmatter uses only Agent Skills keys... "
SKILL_KEY_ERRORS=()
while IFS= read -r skill_file; do
    [[ -f "$skill_file" ]] || continue
    if ! error="$(skill_frontmatter_keys_allowed "$skill_file")"; then
        SKILL_KEY_ERRORS+=("$skill_file ($error)")
    fi
done < <(find "$REPO_ROOT/plugins" -path '*/skills/*/SKILL.md' -type f | sort)
if [[ ${#SKILL_KEY_ERRORS[@]} -eq 0 ]]; then
    echo -e "${GREEN}PASS${NC}"
    PASSED=$((PASSED + 1))
else
    echo -e "${RED}FAIL${NC}"
    for m in "${SKILL_KEY_ERRORS[@]}"; do echo "  $m"; done
    FAILED=$((FAILED + 1))
fi

# Test 2f: Prove the name, key and description validators reject one
# deliberately broken fixture.
echo -n "Test 2f: Skill name, key and description validators fail closed... "
BROKEN_FIXTURE_ROOT="$(mktemp -d)"
mkdir -p "$BROKEN_FIXTURE_ROOT/broken/skills/example"
cat > "$BROKEN_FIXTURE_ROOT/broken/skills/example/SKILL.md" <<'EOF'
---
name: wrong-name
description: Deliberately broken validator fixture.
triggers: [invalid-top-level-key]
---
# Broken fixture
EOF
BROKEN_FIXTURE="$BROKEN_FIXTURE_ROOT/broken/skills/example/SKILL.md"
name_failed=0
keys_failed=0
description_failed=0
skill_name_matches_destination "$BROKEN_FIXTURE" broken >/dev/null 2>&1 || name_failed=1
skill_frontmatter_keys_allowed "$BROKEN_FIXTURE" >/dev/null 2>&1 || keys_failed=1
skill_description_says_when "$BROKEN_FIXTURE" >/dev/null 2>&1 || description_failed=1
rm -rf "$BROKEN_FIXTURE_ROOT"
if [[ $name_failed -eq 1 && $keys_failed -eq 1 && $description_failed -eq 1 ]]; then
    echo -e "${GREEN}PASS${NC}"
    PASSED=$((PASSED + 1))
else
    echo -e "${RED}FAIL${NC}"
    [[ $name_failed -eq 1 ]] || echo "  broken name fixture was accepted"
    [[ $keys_failed -eq 1 ]] || echo "  broken key fixture was accepted"
    [[ $description_failed -eq 1 ]] || echo "  broken description fixture was accepted"
    FAILED=$((FAILED + 1))
fi

# Test 2g: Review discovery must follow the target path, not a legacy book root.
# This is an instruction-driven primitive, so textual regression checks are the
# executable contract shared by Claude, Codex, and Copilot renderings.
echo -n "Test 2g: Review paths are project-root relative... "
REVIEW_COMMAND="$REPO_ROOT/plugins/write/commands/review-section.md"
PROSE_AGENT="$REPO_ROOT/plugins/write/agents/prose-analysis.md"
REVIEW_PATH_ERRORS=()
if grep -Fq 'Vault/Books/[Project]' "$REVIEW_COMMAND"; then
    REVIEW_PATH_ERRORS+=("review-section.md retains legacy Vault/Books project discovery")
fi
if grep -Fq 'Vault/Books/[Project]' "$PROSE_AGENT"; then
    REVIEW_PATH_ERRORS+=("prose-analysis.md retains legacy Vault/Books project discovery")
fi
grep -Fq 'walk upward toward the repository root' "$REVIEW_COMMAND" \
    || REVIEW_PATH_ERRORS+=("review-section.md does not require ancestor-based discovery")
grep -Fq 'from the nearest discovered' "$PROSE_AGENT" \
    || REVIEW_PATH_ERRORS+=("prose-analysis.md does not honor the discovered review config")
grep -Fq 'Accept either one path or a list' "$PROSE_AGENT" \
    || REVIEW_PATH_ERRORS+=("prose-analysis.md does not support multiple documentation authorities")
if [[ ${#REVIEW_PATH_ERRORS[@]} -eq 0 ]]; then
    echo -e "${GREEN}PASS${NC}"
    PASSED=$((PASSED + 1))
else
    echo -e "${RED}FAIL${NC}"
    for m in "${REVIEW_PATH_ERRORS[@]}"; do echo "  $m"; done
    FAILED=$((FAILED + 1))
fi

# Test 2h: A skill description says what the skill does and when to use it,
# in a sentence an agent can match (#119).
echo -n "Test 2h: Skill descriptions say when to use the skill... "
SKILL_WHEN_ERRORS=()
while IFS= read -r skill_file; do
    [[ -f "$skill_file" ]] || continue
    if ! error="$(skill_description_says_when "$skill_file")"; then
        SKILL_WHEN_ERRORS+=("$skill_file ($error)")
    fi
done < <(find "$REPO_ROOT/plugins" -path '*/skills/*/SKILL.md' -type f | sort)
if [[ ${#SKILL_WHEN_ERRORS[@]} -eq 0 ]]; then
    echo -e "${GREEN}PASS${NC}"
    PASSED=$((PASSED + 1))
else
    echo -e "${RED}FAIL${NC}"
    for m in "${SKILL_WHEN_ERRORS[@]}"; do echo "  $m"; done
    FAILED=$((FAILED + 1))
fi

# Test 3: Every plugin has README.md and LICENSE.
echo -n "Test 3: Every plugin has README.md and LICENSE... "
MISSING_DOCS=()
for plugin_dir in "$REPO_ROOT"/plugins/*/; do
    plugin_name=$(basename "$plugin_dir")
    [[ -f "$plugin_dir/README.md" ]] || MISSING_DOCS+=("$plugin_name (README.md)")
    [[ -f "$plugin_dir/LICENSE" ]] || MISSING_DOCS+=("$plugin_name (LICENSE)")
done
if [[ ${#MISSING_DOCS[@]} -eq 0 ]]; then
    echo -e "${GREEN}PASS${NC}"
    PASSED=$((PASSED + 1))
else
    echo -e "${RED}FAIL${NC}"
    for m in "${MISSING_DOCS[@]}"; do echo "  $m"; done
    FAILED=$((FAILED + 1))
fi

# Test 4: Optional plugin metadata names real plugins and keeps the installer
# canary out of the default set.
echo -n "Test 4: Optional plugins are valid and the canary is opt-in... "
OPTIONAL_ERRORS=()
if ! jq -e '
    ._optional as $optional
    | (($optional | type) == "array")
      and all($optional[]; type == "string" and length > 0)
      and (($optional | length) == ($optional | unique | length))
  ' "$REPO_ROOT/namespaces.json" >/dev/null 2>&1; then
    OPTIONAL_ERRORS+=("namespaces.json _optional must be an array of unique, non-empty plugin names")
else
    while IFS= read -r optional_plugin; do
        [[ -n "$optional_plugin" ]] || continue
        [[ -d "$REPO_ROOT/plugins/$optional_plugin" ]] \
            || OPTIONAL_ERRORS+=("optional plugin '$optional_plugin' has no plugins/$optional_plugin directory")
        jq -e --arg plugin "$optional_plugin" \
            'has($plugin) and ((.[$plugin] | type) == "string")' \
            "$REPO_ROOT/namespaces.json" >/dev/null 2>&1 \
            || OPTIONAL_ERRORS+=("optional plugin '$optional_plugin' has no top-level namespace entry")
    done < <(jq -r '._optional[]' "$REPO_ROOT/namespaces.json")
fi
jq -e '._optional | index("test") != null' "$REPO_ROOT/namespaces.json" >/dev/null 2>&1 \
    || OPTIONAL_ERRORS+=("test is not listed in namespaces.json _optional")

# shellcheck source=../lib/install.sh
source "$REPO_ROOT/lib/install.sh"
DEFAULT_PLUGINS="$(ONLY="" WITH_CANARY=0 all_plugin_dirs)"
if grep -Fxq test <<<"$DEFAULT_PLUGINS"; then
    OPTIONAL_ERRORS+=("test appears in the installer's default plugin set")
fi

if [[ ${#OPTIONAL_ERRORS[@]} -eq 0 ]]; then
    echo -e "${GREEN}PASS${NC}"
    PASSED=$((PASSED + 1))
else
    echo -e "${RED}FAIL${NC}"
    for m in "${OPTIONAL_ERRORS[@]}"; do echo "  $m"; done
    FAILED=$((FAILED + 1))
fi

# List registered slash commands (sourced from on-disk file structure).
echo ""
echo "=== Registered Commands ==="
for plugin_dir in "$REPO_ROOT"/plugins/*/; do
    plugin_name=$(basename "$plugin_dir")
    cmd_dir="$plugin_dir/commands"
    if [[ -d "$cmd_dir" ]] && [[ -n "$(ls "$cmd_dir"/*.md 2>/dev/null)" ]]; then
        echo ""
        echo "Plugin: $plugin_name"
        for cmd_file in "$cmd_dir"/*.md; do
            cmd_name=$(basename "$cmd_file" .md)
            # Extract frontmatter name if present, else use filename
            display_name=$(head -20 "$cmd_file" | grep "^name:" | head -1 | sed 's/^name: *//; s/"//g' || echo "$cmd_name")
            echo "  /$plugin_name:$cmd_name (display name: $display_name)"
        done
    fi
done

# Test 5: The OKF gate runs over committed fixture twins and fails closed.
# The good twin must pass with its exact file count; the broken twin must fail
# naming the spec error and the orphan; any other exit (including 2, validator
# unavailable) is a failure of the gate itself, never a skip.
echo -n "Test 5: OKF gate passes the good fixture and fails the broken one... "
OKF_GATE="$REPO_ROOT/plugins/okf/tools/okf_validate.py"
OKF_ERRORS=()
good_rc=0
good_out="$(python3 "$OKF_GATE" "$REPO_ROOT/tests/fixtures/okf/good" --strict 2>&1)" || good_rc=$?
if [[ $good_rc -ne 0 ]]; then
    OKF_ERRORS+=("good fixture rc=$good_rc (validator did not pass; rc 2 means unavailable)")
elif [[ "$good_out" != *"5 file(s), 0 error(s), 0 lint(s)"* ]]; then
    OKF_ERRORS+=("good fixture summary did not name 5 files with 0 errors and 0 lints")
fi
broken_rc=0
broken_out="$(python3 "$OKF_GATE" "$REPO_ROOT/tests/fixtures/okf/broken" --strict 2>&1)" || broken_rc=$?
if [[ $broken_rc -ne 1 ]]; then
    OKF_ERRORS+=("broken fixture rc=$broken_rc (expected 1)")
else
    [[ "$broken_out" == *"missing a non-empty 'type'"* ]] || OKF_ERRORS+=("broken fixture: type error not reported")
    [[ "$broken_out" == *"orphan concept"* ]] || OKF_ERRORS+=("broken fixture: orphan not reported")
fi
# The gate has call sites: the explicit save and the learnings writer's index/log seams.
grep -q 'okf_validate.py' "$REPO_ROOT/plugins/session/commands/save.md" \
    || OKF_ERRORS+=("plugins/session/commands/save.md does not invoke okf_validate.py")
grep -q '_okf_tools()' "$REPO_ROOT/plugins/session/tools/learnings_manager.py" \
    || OKF_ERRORS+=("learnings_manager.py does not import the okf tools")
if [[ ${#OKF_ERRORS[@]} -eq 0 ]]; then
    echo -e "${GREEN}PASS${NC}"
    PASSED=$((PASSED + 1))
else
    echo -e "${RED}FAIL${NC}"
    printf '  %s\n' "${OKF_ERRORS[@]}"
    FAILED=$((FAILED + 1))
fi

# Test 6: The repository docs are an OKF bundle (phase three): every guide and
# proposal carries the v0.2 fields, the generated indexes are current, and the
# strict gate passes over the committed tree. A stale index or a doc without a
# description fails here, not at the next reader.
echo -n "Test 6: docs/ is a clean OKF bundle with current indexes... "
DOCS_ERRORS=()
docs_rc=0
if [[ ! -d "$REPO_ROOT/docs" ]]; then
    # A plugin-only tree (the skill-creator init test copies plugins, harnesses, lib and fixtures) has no docs
    # bundle to gate; the full repository always has one, so this branch never runs there.
    echo -e "${YELLOW:-}SKIP${NC} (no docs/ in this tree)"
else
docs_out="$(python3 "$OKF_GATE" "$REPO_ROOT/docs" --strict 2>&1)" || docs_rc=$?
if [[ $docs_rc -ne 0 ]]; then
    DOCS_ERRORS+=("docs gate rc=$docs_rc (2 means validator unavailable, never a pass)")
    # grep exits 1 when nothing matches (rc 2 output, a traceback); never let pipefail abort the suite here
    DOCS_ERRORS+=("$(printf '%s' "$docs_out" | grep -E '^(ERROR|LINT)|asha:|^error|okf_validate:' | head -8 || true)")
fi
index_rc=0
index_out="$(python3 "$REPO_ROOT/plugins/okf/tools/okf_index.py" "$REPO_ROOT/docs" --check 2>&1)" || index_rc=$?
if [[ $index_rc -ne 0 ]]; then
    DOCS_ERRORS+=("docs indexes are stale; run okf_index.py docs in place (never delete docs/index.md first: its okf_version and heading live there) and commit: $(printf '%s' "$index_out" | head -3 | tr '\n' ' ' || true)")
fi
if [[ ${#DOCS_ERRORS[@]} -eq 0 ]]; then
    echo -e "${GREEN}PASS${NC}"
    PASSED=$((PASSED + 1))
else
    echo -e "${RED}FAIL${NC}"
    printf '  %s\n' "${DOCS_ERRORS[@]}"
    FAILED=$((FAILED + 1))
fi
fi

# Test 7: asha is public. No tracked file may name a private project of the
# owner's (campaigns, characters, books, private repositories). The names come
# from a local config that is never committed (tests/check-private-names.py),
# so without one, in CI, the check reports a skip; so does a copied tree that
# lacks the script. Hits print as file:line (a path can itself be the hit).
echo -n "Test 7: No private project names in tracked files... "
NAMES_CHECK="$REPO_ROOT/tests/check-private-names.py"
if [[ ! -f "$NAMES_CHECK" ]]; then
    echo -e "${GREEN}PASS${NC} (skipped: tests/check-private-names.py not in this tree)"
    PASSED=$((PASSED + 1))
else
    names_rc=0
    names_out="$(python3 "$NAMES_CHECK" --root "$REPO_ROOT" --locations 2>&1)" || names_rc=$?
    if [[ $names_rc -eq 0 ]]; then
        if [[ "$names_out" == *"skipped"* ]]; then
            echo -e "${GREEN}PASS${NC} (skipped: no local private-names config)"
        else
            echo -e "${GREEN}PASS${NC}"
        fi
        PASSED=$((PASSED + 1))
    else
        echo -e "${RED}FAIL${NC}"
        # --locations prints file:line, for logs that may be pasted publicly (a path can itself be a hit). Any
        # other failure prints nothing of the config (it may name private paths).
        if [[ $names_rc -eq 1 ]]; then
            printf '%s\n' "$names_out" | grep -v '^check-private-names:' | head -20 | sed 's/^/  /' || true
            echo "  (run tests/check-private-names.py to see the names)"
        else
            echo "  check-private-names could not run (exit $names_rc); run it directly to see why"
        fi
        FAILED=$((FAILED + 1))
    fi
fi

# Test 8: Paths in installed primitives resolve where they are installed (plugin
# rule 8). A skill is linked whole, so its relative paths resolve inside it;
# agents and commands are single files and name plugin files as
# $ASHA_ROOT/plugins/... or name another skill. A fixture proves it fails closed.
echo -n "Test 8: Primitive file references resolve when installed... "
REFS_CHECK="$REPO_ROOT/tests/check-references.py"
refs_rc=0
refs_out="$(python3 -I "$REFS_CHECK" --root "$REPO_ROOT" 2>&1)" || refs_rc=$?
REFS_FIXTURE="$(mktemp -d)"
mkdir -p "$REFS_FIXTURE/plugins/demo/agents" "$REFS_FIXTURE/plugins/demo/modules"
printf 'x\n' > "$REFS_FIXTURE/plugins/demo/modules/rule.md"
printf 'Follow `modules/rule.md`.\n' > "$REFS_FIXTURE/plugins/demo/agents/demo.md"
fixture_rc=0
python3 -I "$REFS_CHECK" --root "$REFS_FIXTURE" >/dev/null 2>&1 || fixture_rc=$?
rm -rf "$REFS_FIXTURE"
if [[ $refs_rc -eq 0 && $fixture_rc -eq 1 ]]; then
    echo -e "${GREEN}PASS${NC}"
    PASSED=$((PASSED + 1))
else
    echo -e "${RED}FAIL${NC}"
    [[ $refs_rc -eq 0 ]] || printf '%s\n' "$refs_out" | sed 's/^/  /'
    [[ $fixture_rc -eq 1 ]] || echo "  an agent path that resolves only from the plugin root was accepted"
    FAILED=$((FAILED + 1))
fi

echo ""
echo "=== Test Summary ==="
echo -e "Passed: ${GREEN}$PASSED${NC}"
echo -e "Failed: ${RED}$FAILED${NC}"
echo ""

if [[ $FAILED -eq 0 ]]; then
    echo -e "${GREEN}✓ All tests passed!${NC}"
    exit 0
else
    echo -e "${RED}✗ Some tests failed${NC}"
    exit 1
fi
