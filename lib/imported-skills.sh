#!/usr/bin/env bash
# source-scoped library: no set flags or execution at file scope
# lib/imported-skills.sh — skill source enumeration and imported mount adapters.
#
# Sourced by lib/install.sh after MARKET_ROOT and portable helpers are available.
# The functions intentionally reuse the install engine's die/log/say/ensure_dir/
# mklink helpers and the harnesses' existing source enumeration machinery.

# Repository and local skills declare their mount name. Imports derive it
# separately because their upstream frontmatter stays intact.
plugin_skill_destination_name() {
  local skill_dir="${1%/}" namespace="$2" skill_md expected declared label="plugin skill"
  skill_md="$skill_dir/SKILL.md"
  expected="${namespace}-${skill_dir##*/}"
  if [[ "$namespace" == local ]]; then
    label="local skill"
    if [[ ! "$expected" =~ ^local-[a-z0-9]+(-[a-z0-9]+)*$ || ${#expected} -gt 64 ]]; then
      echo "WARN: invalid local skill mount name '$expected': $skill_md; skipping" >&2
      return 1
    fi
  fi
  declared="$(python3 - "$skill_md" <<'PY'
import re
import sys

try:
    text = open(sys.argv[1], encoding="utf-8").read()
except (OSError, UnicodeError):
    raise SystemExit(0) from None
if not text.startswith("---\n"):
    raise SystemExit(0)
end = text.find("\n---\n", 4)
if end < 0:
    raise SystemExit(0)
match = re.search(r"^name\s*:\s*(.+?)\s*$", text[4:end], re.MULTILINE)
if not match:
    raise SystemExit(0)
value = match.group(1)
if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
    value = value[1:-1]
print(value)
PY
)"
  if [[ -z "$declared" ]]; then
    echo "WARN: $label missing declared name '$expected': $skill_md; skipping" >&2
    return 1
  fi
  if [[ "$declared" != "$expected" ]]; then
    echo "WARN: $label name '$declared' must equal '$expected': $skill_md; skipping" >&2
    return 1
  fi
  printf '%s\n' "$declared"
}

# The user-owned import plane is deliberately outside the repository. Skills
# from it use one stable namespace on every harness and remain opt-in under a
# scoped install (`--only imported` or an unscoped install).
asha_imported_skills_root() {
  printf '%s/skills\n' "${ASHA_HOME:-$HOME/.asha}"
}

asha_local_skills_root() {
  local asha_home="${ASHA_HOME:-$HOME/.asha}"
  [[ "$asha_home" == /* ]] || asha_home="$PWD/$asha_home"
  printf '%s/local-skills\n' "${asha_home%/}"
}

_asha_skill_source_selected() {
  [[ -z "${ONLY:-}" ]] && return 0
  local item
  local -a _asha_only_items
  IFS=',' read -ra _asha_only_items <<<"$ONLY"
  for item in "${_asha_only_items[@]}"; do
    [[ "$item" == "$1" ]] && return 0
  done
  return 1
}

# Emit selected user skill sources as tab-separated root, namespace, kind and
# label. Harness adapters use the same skill installer for all sources.
selected_user_skill_sources() {
  local kind root
  for kind in imported local; do
    _asha_skill_source_selected "$kind" || continue
    root="$(asha_${kind}_skills_root)"
    [[ -d "$root" ]] || continue
    printf '%s\t%s\t%s\t%s\n' "$root" "$kind" "$kind" "$kind"
  done
}

# Preserve ownership if the user unstows the root. Require the mount name and
# the exact stored source path to match.
local_skill_mount_owned() {
  local target="$2" name="${1##*/}"
  [[ "$name" =~ ^local-[a-z0-9]+(-[a-z0-9]+)*$ ]] || return 1
  [[ "$target" == "$(asha_local_skills_root)/${name#local-}" ]]
}

# Follow the configured source root (e.g. Stow), then resolve each entry before
# descending. Track visited directories so in-root aliases cannot loop.
_local_skill_links_stay_in_root() {
  python3 - "$1" "$2" <<'PY'
from pathlib import Path
import sys

root = Path(sys.argv[1]).resolve()
pending = [Path(sys.argv[2])]
visited = set()
while pending:
    path = pending.pop()
    try:
        target = path.resolve()
        if not target.is_relative_to(root):
            raise SystemExit(f"WARN: local skill path {path} points outside {root}; skipping")
        if target not in visited and target.is_dir():
            visited.add(target)
            pending.extend(target.iterdir())
    except (OSError, RuntimeError) as exc:
        raise SystemExit(f"WARN: cannot inspect local skill path {path}: {exc}; skipping") from None
PY
}

# Enumerate skill directories within one selected source. The repository is
# authoritative for bundled sources. The user store is authoritative only
# through imported.lock.json: an untracked directory must never become an
# executable harness surface merely because it exists under ~/.asha/skills.
skill_dirs_from_source() {
  local src_dir="$1" kind="$2" skill name lock
  if [[ "$kind" == local ]]; then
    for skill in "$src_dir"/*; do
      [[ -d "$skill" || -L "$skill" ]] || continue
      _local_skill_links_stay_in_root "$src_dir" "$skill" || continue
      [[ -f "$skill/SKILL.md" ]] || continue
      printf '%s\n' "$skill"
    done
    return 0
  fi
  if [[ "$kind" != imported ]]; then
    for skill in "$src_dir"/*/; do
      [[ -d "$skill" ]] || continue
      printf '%s\n' "${skill%/}"
    done
    return 0
  fi

  [[ "${ASHA_IMPORTED_SKILLS_DRIFTED:-0}" != 1 ]] || return 0
  lock="$src_dir/imported.lock.json"
  [[ -f "$lock" ]] || return 0
  while IFS= read -r name; do
    printf '%s\n' "$src_dir/$name"
  done < <(jq -r '.skills | keys[]' "$lock")
}

# Validate an imported source in the harness process (not inside process
# substitution), so a malformed lock or missing recorded directory fails that
# harness loudly instead of being mistaken for an empty source. Retire local
# mounts whose sources no longer pass the same checks as new mounts.
validate_skill_source() {
  local src_dir="$1" kind="$2" skill name lock drift_rc=0
  if [[ "$kind" == local ]]; then
    _prune_invalid_local_skill_mounts "$src_dir" "$3"
    return $?
  fi
  [[ "$kind" == imported ]] || return 0
  ASHA_IMPORTED_SKILLS_DRIFTED=0
  lock="$src_dir/imported.lock.json"
  [[ -e "$lock" || -L "$lock" ]] || return 0
  [[ -f "$lock" ]] \
    || die "imported skill lockfile must be a regular file: $lock" 4
  while IFS= read -r name; do
    [[ "$name" =~ ^[a-z0-9]+(-[a-z0-9]+)*$ ]] \
      || die "invalid imported skill name in lockfile: $name" 4
    [[ ${#name} -le 64 ]] \
      || die "invalid imported skill name in lockfile (must be 1-64 characters): $name" 4
    [[ $((9 + ${#name})) -le 64 ]] \
      || die "imported skill mount name exceeds Agent Skills 64-character limit: imported-$name" 4
    skill="$src_dir/$name"
    [[ -d "$skill" && -f "$skill/SKILL.md" ]] \
      || die "imported skill recorded but missing SKILL.md: $skill" 4
  done < <(jq -r '.skills | keys[]' "$lock")
  python3 - "$MARKET_ROOT/plugins/asha/skills/find-skills/tools" "$lock" <<'PY' \
    || drift_rc=$?
import sys
from pathlib import Path

try:
    sys.path.insert(0, sys.argv[1])
    from find_skills_common import ValidationError
    from find_skills_store import load_lock, status_store

    lock_path = Path(sys.argv[2])
    try:
        document = load_lock(lock_path)
        asha_home = lock_path.parent.parent
        for name in document["skills"]:
            status = status_store(asha_home, name)["skills"][0]
            if status["state"] != "clean":
                skill_path = lock_path.parent / name
                unsafe = skill_path.is_symlink() or any(
                    issue["kind"] == "unsupported-local-symlink"
                    for issue in status["issues"]
                )
                if unsafe:
                    print(
                        f"imported skill has unsafe symlink drift: {name} at {skill_path}",
                        file=sys.stderr,
                    )
                    raise SystemExit(3)
                raise SystemExit(f"imported skill has drifted: {name} at {skill_path}")
    except ValidationError:
        raise SystemExit(2) from None
except Exception:
    raise SystemExit(4) from None
PY
  case "$drift_rc" in
    0) ;;
    1|3) ASHA_IMPORTED_SKILLS_DRIFTED=1 ;;
    2) die "invalid imported skill lockfile: $lock" 4 ;;
    4) die "imported skill drift probe failed: $src_dir" 4 ;;
    *) die "imported skill drift probe exited unexpectedly: $src_dir" 4 ;;
  esac
}

# Local links already installed stay live as the user edits their source.
# On reinstall, remove an owned link if that source is no longer eligible.
# Enumeration below the caller prints any validation warnings.
_prune_invalid_local_skill_mounts() {
  local root="$1" mounts="$2" link target
  for link in "$mounts"/local-*; do
    [[ -L "$link" ]] || continue
    target="$(readlink "$link")" || continue
    local_skill_mount_owned "$link" "$target" || continue
    if _local_skill_links_stay_in_root "$root" "$target" 2>/dev/null \
        && [[ -f "$target/SKILL.md" ]] \
        && plugin_skill_destination_name "$target" local >/dev/null 2>&1; then
      continue
    fi
    if [[ ${DRY_RUN:-0} -eq 1 ]]; then
      say "  RM [retired-link]  $link -> $target"
    else
      rm -f "$link" || return $?
      log "removed invalid local skill mount: $link -> $target"
    fi
  done
}

# Build one harness-neutral mount adapter for an imported skill. The canonical
# store remains byte-for-byte upstream; only the derived SKILL.md name changes
# to match the portable `imported-<name>` mount directory.
prepare_imported_skill_adapter() {
  local source="$1" mounted_name="$2" root adapters adapter stage
  root="$(asha_imported_skills_root)"
  adapters="$root/.mounts"
  adapter="$adapters/$mounted_name"
  [[ "$mounted_name" =~ ^imported-[a-z0-9]+(-[a-z0-9]+)*$ ]] \
    || die "invalid imported skill mount name: $mounted_name" 4
  [[ ${#mounted_name} -le 64 ]] \
    || die "imported skill mount name exceeds Agent Skills 64-character limit: $mounted_name" 4
  # Sourced harness adapters consume this declared output channel immediately.
  # shellcheck disable=SC2034
  ASHA_IMPORTED_SKILL_ADAPTER="$adapter"
  if [[ ${DRY_RUN:-0} -eq 1 ]]; then
    log "would derive imported skill adapter: $source -> $adapter"
    return 0
  fi
  ensure_dir "$adapters"
  stage="$(mktemp -d "$adapters/.${mounted_name}.XXXXXX")"
  if ! cp -R "$source/." "$stage/"; then
    rm -rf "$stage"
    die "failed to copy imported skill into mount adapter: $source" 4
  fi
  if ! python3 - "$stage/SKILL.md" "$mounted_name" <<'PY'
import sys
from pathlib import Path
try:
    import yaml
    from yaml.events import (
        AliasEvent,
        MappingEndEvent,
        MappingStartEvent,
        ScalarEvent,
        SequenceEndEvent,
        SequenceStartEvent,
    )
except ImportError:
    raise SystemExit(
        f"PyYAML is required to adapt imported skill {sys.argv[2]}; "
        "install PyYAML for python3 and retry"
    ) from None

path, name = Path(sys.argv[1]), sys.argv[2]
text = path.read_text(encoding="utf-8")
lines = text.splitlines(keepends=True)
if not lines or lines[0].rstrip("\r\n") != "---":
    raise SystemExit("imported SKILL.md lost its frontmatter")
end = next((i for i, line in enumerate(lines[1:], 1) if line.rstrip("\r\n") == "---"), -1)
if end < 0:
    raise SystemExit("imported SKILL.md lost its frontmatter")
frontmatter = "".join(lines[1:end])
parsed = yaml.safe_load(frontmatter)
if not isinstance(parsed, dict) or not isinstance(parsed.get("name"), str):
    raise SystemExit("imported SKILL.md must contain one frontmatter name")

events = list(yaml.parse(frontmatter))

def consume(index):
    event = events[index]
    if not isinstance(event, (MappingStartEvent, SequenceStartEvent)):
        return index + 1
    end_type = MappingEndEvent if isinstance(event, MappingStartEvent) else SequenceEndEvent
    index += 1
    while not isinstance(events[index], end_type):
        index = consume(index)
    return index + 1

root = next((i for i, event in enumerate(events) if isinstance(event, MappingStartEvent)), -1)
matches = []
index = root + 1
while root >= 0 and not isinstance(events[index], MappingEndEvent):
    key_index = index
    index = consume(index)
    value_index = index
    index = consume(index)
    key = events[key_index]
    if isinstance(key, ScalarEvent) and key.value == "name":
        matches.append(events[value_index])
if len(matches) > 1 or (
    matches and not isinstance(matches[0], (ScalarEvent, AliasEvent))
):
    raise SystemExit("imported SKILL.md must contain one frontmatter name")

if not matches:
    root_event = events[root]
    if root_event.flow_style:
        insert = root_event.end_mark.index
        frontmatter = frontmatter[:insert] + f"name: {name}, " + frontmatter[insert:]
    else:
        indent = " " * root_event.end_mark.column
        frontmatter = f"{indent}name: {name}\n" + frontmatter
else:
    value = matches[0]
    replacements = [(value.start_mark.index, value.end_mark.index, name)]
    if isinstance(value, ScalarEvent) and value.anchor:
        replacements.extend(
            (event.start_mark.index, event.end_mark.index, parsed["name"])
            for event in events
            if isinstance(event, AliasEvent) and event.anchor == value.anchor
        )
    for start, stop, replacement in sorted(replacements, reverse=True):
        frontmatter = frontmatter[:start] + replacement + frontmatter[stop:]
try:
    rewritten = yaml.safe_load(frontmatter)
except yaml.YAMLError as exc:
    raise SystemExit(
        f"rewritten frontmatter is invalid YAML for imported skill {name}: {exc}"
    ) from None
if not isinstance(rewritten, dict) or rewritten.get("name") != name:
    raise SystemExit(
        f"rewritten frontmatter does not carry the name for imported skill {name}"
    )
lines[1:end] = [frontmatter]
path.write_text("".join(lines), encoding="utf-8")
PY
  then
    rm -rf "$stage"
    die "failed to rewrite imported skill mount name: $source" 4
  fi
  [[ ! -e "$adapter" || -d "$adapter" ]] \
    || { rm -rf "$stage"; die "imported skill adapter must be a directory: $adapter" 4; }
  rm -rf "$adapter"
  mv "$stage" "$adapter"
}

# Upgrade an older direct canonical-store link without requiring --force.
# Any other destination remains foreign and goes through mklink's refusal.
mklink_imported_skill() {
  local canonical="$1" adapter="$2" dest="$3" kind="$4" current expected
  if [[ -L "$dest" ]]; then
    current="$(resolve_path "$dest" 2>/dev/null || true)"
    expected="$(resolve_path "$canonical" 2>/dev/null || true)"
    if [[ -n "$expected" && "$current" == "$expected" ]]; then
      if [[ ${DRY_RUN:-0} -eq 1 ]]; then
        say "  LINK [$kind]  $adapter -> $dest (replaces direct imported mount)"
        return 0
      fi
      rm -f "$dest"
    fi
  fi
  mklink "$adapter" "$dest" "$kind"
}

# Return the canonical imported skill name for a direct store mount or its
# hidden derived mount adapter. Other nested and foreign paths are not owned.
imported_skill_name_from_target() {
  local target="$1" root="$2" abs_root="$3" name
  case "$target" in
    "$root"/*) name="${target#"$root"/}" ;;
    *)
      [[ -n "$abs_root" ]] || return 1
      case "$target" in "$abs_root"/*) name="${target#"$abs_root"/}" ;; *) return 1 ;; esac
      ;;
  esac
  case "$name" in
    .mounts/imported-*) name="${name#.mounts/imported-}" ;;
  esac
  [[ "$name" != */* && "$name" =~ ^[a-z0-9]+(-[a-z0-9]+)*$ ]] || return 1
  printf '%s\n' "$name"
}
