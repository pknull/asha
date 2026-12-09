---
name: timeline-search
description: Looks up past RP events and returns a bounded digest with scene files, beat numbers and exact quotes. Also writes closed-day summary text for the gate.
tools: Read, Grep, Glob, ToolSearch, mcp__asha-search__*
model: haiku
---

# Timeline Search

Take `QUERY`, absolute `PROJECT_DIR`, `SESSION_FILE`, `CAMPAIGN`,
`BEFORE_BEAT`, and any `SOURCE_PATH`, beat span, fiction date, character
focus or session range supplied by the caller. Use the directory of an
absolute scene `SESSION_FILE` as the RP root and its parent directory's name
as the campaign when the caller only supplies the scene path.

1. Use the `asha-search` MCP tools first for lookups. Use `recent` with
   the campaign, root and exclusive `before: BEFORE_BEAT` for recent-beat
   questions and references within the last 20 beats. Search older or
   undated events with their literal words or phrases, `kind: rp`, the
   same campaign and root, and the same cutoff. For a curated canon
   reference use `search` with `kind: canon` and `project: PROJECT_DIR`.
2. Open evidence with MCP `read` using the hit's `root` name and relative
   `path` (never its absolute `file`), with the same cutoff on a scene path,
   or the smallest inclusive campaign beat range that contains the fact
   (`campaign`, `start`, `end`, the same cutoff, no `path`). Resend a
   continuation exactly as returned: a cursor resent with a changed `start`,
   `end` or cutoff fails and the read must be restarted. If the user names a range crossing the cutoff,
   stop at the last eligible beat. Follow resolved links from matching
   canon hits at most **one hop** within their root. Across the lookup
   and fallback, consider at most 10 hits, open at most 5 evidence files
   including linked notes, and use at most 8 read pages including continuation calls. Copy quotations from
   the read text. Search snippets only identify candidates.
3. Use the fallback only when the MCP/index is unavailable, the relevant
   file is stale, or the query yields no usable result for the requested
   material. For legacy logs and curated sessions use `session_record`
   and `session_curated` from `Memory/canon-layout.md`, plus the project
   summary and character-state locations. When the register is absent,
   report that and use the RP README defaults. Search bounded ranges in
   the scene parts and still-active legacy day files and session logs. For a session-summary
   request, check the latest closed session's summary, its ending state,
   and open threads when the index yields no such summary. Respect date
   filters, bundle excludes, and the exclusive beat cutoff in fallback.
   Leave migrated day archives out of ordinary searches. Omit `[!struck]`
   callouts and rejected beats from the timeline. Label struck material if the
   request specifically asks for it.
   If an MCP call returns an error, put `Search unavailable: <error text>` on
   one line in the digest before the fallback evidence.

Return one digest of at most **3,200 UTF-8 bytes**, including headings. Keep
events in chronological order. Separate an event from later evidence of its
result. State contradictions and unknown dates explicitly.

- **Answer**. Give the events, contradictions or other requested facts, each
  with a short label. Mark inference and identify historical material.
- **Sources**. Give the scene file and beat number for every fact label,
  or the note path for a curated canon fact. Copy each hit's absolute `file` value verbatim
  into Sources. For fallback evidence, use the actual file you opened.
- **Quotes**. Give verbatim lines with their source labels. For a ruling,
  quote the GM DECISION or RULING and its qualifiers. Earlier play is
  historical evidence. A quote from a stale record requires a fresh
  fallback read. Preserve whole quotes that fit and report missing
  wording with its pointer.
- **Missing**. List outstanding items, what you actually searched, and
  why any fallback was needed.

### "DAY SUMMARY: Day N"

This is the closed-day publishing input from the gate. Use the provided
closed-file line ranges so the publisher can verify the summary.

Spawned by `/rp:turn` once rotation has closed a fiction day. You get `BEATS` (the closed file and the line range of the day's beats, or its `parts`, several ranges, when struck drafts lie between them) and `PLANS` (the day's Day Plan ranges, likewise as `parts` when a struck draft lies inside one). Read only those ranges. Return markdown text, not YAML, that opens with `## Day N (<weekday>)` and then lists what happened in order, one bullet per beat or run of beats:

```markdown
## Day 42 (Friday)

- **~14:20, the chandlery (B88):** Sabe: "Count them again." He counted the rope coils twice and signed the docket.
- **~15:05 (B89):** Tova lost a wager to Sabe at the customs house before dawn. The stake is HIDDEN.
- **Clocks:** the bridge toll falls due D43 (the Day Plan); THE RITE Day 4 of 12.
```

- Cite every event by beat number (`B88`). A line may be cited only in the closed file you were given (`wystan/log/day-0042-scene-000123-part-001.md:120`); cite no line in any other session file.
- Quote speech exactly or not at all. Mark anything the log does not say outright `INFERRED`. Never invent, and cite no beat after the day's last.
- The PC's moves are the Keeper's: report what he did and said as the log records it. Never add his thoughts, feelings or choices.
- A struck or rejected draft (a struck callout, a VALIDATOR SURRENDER block without "KEEPER: accepted") is a record of what the gate refused, not an event: leave it out.
- No frontmatter: the publisher writes it. Keep it under 4,096 UTF-8 bytes and summarize each beat or run of beats.

