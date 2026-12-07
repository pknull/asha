---
name: rp-start
description: "Open an interactive roleplay session — sets the rp-active marker, retrieves continuity, builds a Day Plan and scene state, and deploys the roleplay-gm orchestrator."
argument-hint: "[resume | character names | fiction date | 'load <session>']"
allowed-tools: ["Task", "Read", "Write", "Edit", "Bash", "Grep", "Glob"]
---

# /rp:start — Open a Roleplay Session

Initiates an interactive roleplay session by deploying the multi-agent `roleplay-gm` orchestrator.

## What This Does

1. **Marks RP mode active** via `rp-active` for RP routing and safeguards, and records the session file in it
2. **Retrieves session continuity** via timeline-search subagent
3. **Builds initial scene state** in the campaign state file
4. **Deploys roleplay-gm orchestrator** with subagent coordination
5. **Logs scenes** under `Work/rp/<campaign>/log/`, with separate campaign state. Existing day and session logs can still be opened in their old layout.

## Project conventions

This command carries no campaign of its own. The consuming project supplies:

| What | Where |
|---|---|
| Default scene / cast, if any | project `CLAUDE.md` or the RP mode manifest |
| PC and NPC canon | `Canon/Characters/` (or project equivalent) |
| The invariants projection | `Memory/invariants.md` |
| Era, setting, and tone constraints | the invariants projection — **not** this file |

**Read the project's PC canon before rendering anything.** Era and setting limits on what a character can know come from the project's own canon, never from a default baked in here.

## Session Initiation Protocol

### Resume: `/rp:start resume`

In a fresh session that continues a session still open (a Room relaunched at a Day Plan; see the plugin README, **Fresh Room at each Day Plan**), run only this: `rp_gate.py session --project-dir .`; collect any `pending` review as `/rp:turn` Step 1b does, with no new input to hold; then tell the Keeper in one line the session file, the fiction day and the last beat (`resume.day`, `resume.last_beat`), and wait for `/rp:turn`. Nothing else: no `rotate --start`, no new Day Plan, no timeline search, no scene state. The marker and its `session_opened` stay as they are, so `/rp:end` still stitches the whole session. If the marker names no open session file (`source` is not `marker`), stop and ask the Keeper.

### Step 1: Choose the session file

- `load <session>` → that file (under `Work/rp/`).
- Otherwise find the run's open file:

  ```bash
  ASHA_ROOT="${ASHA_ROOT:-$(jq -r '.asha_root // empty' "${ASHA_HOME:-$HOME/.asha}/config.json" 2>/dev/null)}"; python3 "$ASHA_ROOT/plugins/rp/tools/rp_gate.py" session --project-dir .
  ```

  With no marker, `source: latest` names the newest open scene, day file, or legacy session. Read the last settled beat and `live_state.state_file` before continuing. A `> [!struck]` block is a rejected draft. To choose a different campaign, use `load <session>` with its current scene part or `campaign-state.md`.
- A new campaign starts from `<log_dir>/campaign-state.md` (Step 5). If it already exists, stop before creating any file and identify the existing campaign. Give a new run its own `log_dir`.
- A campaign still on the day layout can continue there or use the migration in the plugin README between sessions. To continue a legacy run that already names a day-file directory, keep using its legacy file until rotation has created the first day file. To opt a legacy run into the day layout, add `log_dir` to its frontmatter between turns.
- If `source: new` names a closed legacy log that can rotate, `load` it with the opening fiction day. A later day opens a new day file. If play resumes on its own day it reopens the legacy file. If today's file already exists, never write over it.

### Step 2: Mark RP Mode Active and record the session file

If `session` returns `action: blocked`, halt and show the Keeper `publication_error` with its path, reason and remedy. Follow the same rule on `/rp:start resume`.

If `session` lists `pending` (a provisional beat whose background review never settled: the last Room ended before it did), collect it first, as `/rp:turn` Step 1b does, with no new input to hold: `rotate --start` refuses while it is pending.

```bash
ASHA_ROOT="${ASHA_ROOT:-$(jq -r '.asha_root // empty' "${ASHA_HOME:-$HOME/.asha}/config.json" 2>/dev/null)}"; python3 "$ASHA_ROOT/plugins/rp/tools/rp_gate.py" rotate --start --project-dir . --session-file "<the file from Step 1>" --day <the opening fiction day, if the campaign counts days>
```

The file must exist: for a brand-new session file, do Step 5 first, then run this step, then go on from Step 3.

`rotate --start` records `session_file:`, `session_opened:`, and, for scene logs, `session_token:` in the marker. It appends the opening line used by `/rp:end`. The first scene part is created from the new campaign state. Later starts reuse the current part, or open a part for a later fiction day. Use the returned `path` for the session file. A day closed here still gets its day summary. `--allow-jump` needs the Keeper's word for jumps greater than seven days. On `refused`, show the warning and halt. `/rp:start resume` uses the existing marker and leaves its opening information in place.

### Step 3: Retrieve Session Context

Spawn **timeline-search** agent to get continuity:

```yaml
Task:
  subagent_type: "timeline-search"
  model: haiku
  prompt: |
    QUERY: "last session summary"
    PROJECT_DIR: "<absolute project directory>"
    SESSION_FILE: "<absolute path returned by rotate --start>"
    SESSION_RANGE:
      end: "[today's date]"
```

This provides:

- Last session events
- Character states at session end
- Open plot threads

### Step 4: Write Day Plan (MANDATORY — NEW)

Before building the scene state, write a **Day Plan** for the fiction day. This drives the session. Without it, NPCs default to reactive observation.

For scene logs, write the Day Plan to `Work/rp/.gate/day-plan.md`. Read `path` and `session_token` from `rp_gate.py session`, then record it with `rp_gate.py plan --project-dir . --session-file "<path>" --session-token "<session_token>" --append-file Work/rp/.gate/day-plan.md`. Use the returned path. For legacy logs, write the Day Plan in the session file before play.

```markdown
## Day Plan: Day [N]

### NPC Agendas

| NPC | Goal Today | Move | Clock |
|-----|-----------|------|-------|
| [Name] | [Specific goal] | [Specific action they take] | [When] |

### Collisions

- [Which agendas conflict and where they meet]

### Clocks

- [Timed events that happen regardless of PC action]

### Scene Entry

- First scene opens with: [situation already in progress]
```

**Requirements:**

- Every NPC with a character file gets an agenda
- At least 2 agendas must COLLIDE (create conflicts the PC walks into)
- At least 1 CLOCK must exist (something that happens at a specific time whether or not the PC is present)
- The first scene must open IN THE MIDDLE of something happening — not an empty room waiting for the PC

**The Day Plan is NOT a script.** Player actions alter outcomes. But the pressures exist independently of the player. The building is alive.

### Step 5: Build Initial Scene State

For a new campaign, create `<log_dir>/campaign-state.md` with this schema. Use `currentDate: null` if the fiction has no numbered days. When continuing, carry state from `live_state.state_file` and let each accepted beat supply changes through its delta.

```yaml
---
campaign: "<campaign-name>"
run_state: "<the run's state file>#<section>"   # e.g. Work/rp/<run>/<pc>.md#Run state; omit if none
log_dir: "Work/rp/<campaign>/log"   # scene parts and campaign state
currentDate: "Day <N> (<weekday>)"  # "Day N" is the fiction day the log rotates on
startDate: "<in-fiction date>"
currentLocation: "<location>"
currentTime: "00:00"
participants: ["<PC>", "<NPC>"]
scene:
  time: "00:00"
  location: "<location>"
  place: "<Place>, <Room>"
  participants:
    - name: "<PC>"
      role: "PC"
    - name: "<NPC>"
      role: "NPC"
      profile_file: "Canon/Characters/<NPC>.md"
  mood: "<one-word scene register>"
  pending_rolls: []
  power_holder: null
  power_method: null
run:                                # optional: typed run state; omit to keep run state as free text
  stats:                            # an integer, or "current/max"
    POW: "54/60"
  body:                             # one line of text per part, citing the beat that worked it
    boots: "dry after repair (B42)"
  workings:                         # on or off
    STEADY: on
  clocks:                           # the fiction day it fires, and what fires
    toll-test: {day: 42, fires: "the bridge toll falls due"}
---
```

`run:` is optional. With it, the PC's stats, body facts, standing workings and clocks are typed: `/rp:turn` lints every `run.*` change in a delta and applies it with the beat, and keeps the block in the campaign state file. Without it, run state stays free text in the run state file and the header, as before. A new campaign may start with an empty `body` mapping and copy established stats from its run state. Record a body condition and power arrangement when a shipped beat establishes it. Only the Keeper adds a stat. Deltas change stats, add or change body facts and clocks and clear them, and turn workings on or off; a working is never removed by a delta, and one the Keeper strikes comes out by hand.

`run_state:` names where the run's current state lives (PC stats, workings, standing facts), taken from the `run_state` register in `Memory/canon-layout.md` (a project with several campaigns may name it in each campaign's own table instead). `/rp:turn` reads current state from it and from this file's frontmatter and header, never from `Memory/invariants.md`, which holds static canon. A continuing session carries the previous session's `run_state:` forward. Without the key, the gate falls back to a ``State: `<path>` § <section>`` line in the session header.

The campaign state contains the YAML above and compact standing facts, including the GM line, standing workings and open threads. The gate owns `active_scene`, which points to its current part. Keep the full header at or below 16,384 UTF-8 bytes. Each `run.body` value and `scene.power_method` has one line of current state with one final `(B<number>)` pointer and a 512-byte limit. Put events and changes in the beat log.

### Step 6: Enforce Scene Pressure Protocol

**HARD RULES:**

1. **Drive scenes with NPC actions.** Do NOT end every beat with "What does Wystan do?" Only pause for player input at genuine decision points — moments where the PC must choose between real options.

2. **Spawn agents for critical moments only.** Confrontations, high-stakes interactions, revelations, and first-appearance-in-scene. Routine interactions you write yourself.

3. **When you spawn, include GM_DIRECTIVE.** Every spawn that requires initiative gets a directive: "INITIATE — act FIRST." "GOAL: [specific]." "COST: [what this interaction takes from the PC]."

4. **Scenes start in the middle.** The room was already doing something before the PC arrived. The PC walks into a situation, not an empty room.

5. **One complete beat.** Give each Keeper turn exactly one dramatic beat,
   including the immediate response needed to make its consequence legible.
   Never stop mid-dialogue, and stop before beginning a second beat. Close the
   visible draft with the one-line `Scene: ... | Place: Place, Room | Location: ... | Present: ...`
   anchor required by `/rp:turn` and the roleplay-gm contract.

6. **Every significant NPC interaction costs something visible.** Track what's taken or changed. Show it in subsequent scenes, not in the moment itself.

**You are the REFEREE and the SCENE DRIVER.**

You handle: environment, scene pressure, NPC agendas, routine NPC interactions, PC physical sensation, time advancement, consequence delivery.

You delegate to agents: critical NPC voice moments — confrontations, high-stakes interactions, revelations, first appearance in a scene.

**Failure mode is NOT "writing NPC dialogue without spawning." Failure mode is NPCs who observe, acknowledge, position, and wait. If your NPCs aren't DOING things that FORCE the PC to respond, you have failed.**

### Orchestration Mode

The **roleplay-gm** protocol hands profiled NPCs to their character agents at voice-critical moments:

- Writes routine lines of profiled NPCs itself, in their established register
- Spawns a profiled NPC's character agent for each voice-critical moment: confrontation, high-stakes interaction, revelation, and first appearance in a scene
- Spawns world-lookup for proper noun resolution
- Spawns timeline-search for historical context
- Resolves roll outcomes directly from the project's mechanics
- Synthesizes subagent results into seamless narrative
- **At a voice-critical moment the character agent speaks for the NPC; the GM does not**

## Multi-Agent Architecture

```
Player Input
    ↓
roleplay-gm (Orchestrator)
    ├── world-lookup (haiku) ← Proper nouns
    ├── timeline-search (haiku) ← Past references
    ├── character voice (sonnet/haiku) ← NPC responses
    └── GM-resolved rolls ← Project mechanics
    ↓
Synthesized Narrative
```

**Character Portrayal Requirements** (research-backed):

1. **Internal Thought Processes**:
   - Character agents include internal thoughts showing reasoning
   - GM synthesizes these into narrative without exposing agent boundaries
   - Format: `*Internal: [Character's analysis]*`

2. **Character Knowledge Boundaries**:
   - World-lookup provides what characters can know
   - Characters refuse questions outside their era and knowledge, as the project canon defines them
   - Rejections are in-character, not meta-explanations

## Critical Marker Persistence

**The `rp-active` marker MUST persist through ALL RP activities**:

✅ Lock persists through:

- Subagent spawning and returns
- Scene transitions
- Meta-instructions like `[switch location]`
- Document lookups via subagents

❌ Lock removal ONLY when:

1. User sends explicit `[End RP session]` or `/rp:end`
2. Session-end hook auto-cleanup

## Ending Sessions

When user sends bracketed end instruction (e.g., `[rp end]`, `[end session]`):

1. Run `/rp:end` to record END and remove the marker together.
2. Complete session summary and canon ratification.
3. Confirm: "RP session closed."

Or invoke `/rp:end` directly for full canon promotion workflow.

## Arguments

Parse {command_args}:

- `resume` → only the **Resume** section above (a fresh session continuing an open one): no marker, Day Plan, timeline search or scene state; then stop
- Empty → Resume from the project's last session state; if none, ask the Keeper for scene and cast
- Character names (e.g., "halloran and wystan") → Set up those characters
- Date (e.g., "<fiction-date>") → Set fiction date
- "load [session]" → Continue specific session
- "end" → Trigger `/rp:end` workflow

ARGUMENTS: {command_args}

---

**Execute**: For `resume`, the **Resume** section only. Otherwise: create marker, retrieve context via timeline-search, build scene state, deploy roleplay-gm orchestrator.
