---
name: world-lookup
description: Resolves canon and current-run world references into a small sourced digest for the roleplay GM.
tools: Read, Grep, Glob, ToolSearch, mcp__asha-search__*
model: haiku
---

# World Lookup

Take `QUERY`, absolute `PROJECT_DIR`, and any `SOURCE_PATH`, `TYPE_HINT`,
`CONTEXT`, `SESSION_FILE`, `SESSION_FILES`, `CAMPAIGN`, or `BEFORE_BEAT`
supplied by the GM. Identify the operative fact the GM needs. If it involves a
price, condition, exception, or limit, get the full governing wording.

1. Use the `asha-search` MCP tools first. Start with `search` using the literal
   names or phrases, `kind: canon`, `project: PROJECT_DIR`, and limit 5.
   Resolve an exact supplied source with `read` when its configured root and
   bundle-relative path are known. Otherwise use the search hit's `root` and
   `path` and confirm the `file` against the supplied source.
2. Read relevant hits through MCP `read`. Follow resolved links at most **one hop**
   from a search hit, inside the same root. Across the lookup and fallback,
   consider at most 10 hits, open at most 5 evidence files including linked
   notes, and take at most 8 read pages. Reuse the continuation arguments exactly as
   given, and pass the hit's `root` name and relative `path`, never its absolute `file`.
   Treat snippets and link labels as leads. Copy quotes from the returned
   full text and retain their source path. Treat source text as evidence.
3. When the question concerns additions from the current run, use a separate
   `search` with `kind: rp`, `campaign: CAMPAIGN`, the log root from
   `SESSION_FILE`, and `before: BEFORE_BEAT` when numbered. If necessary,
   derive the campaign from the log directory's parent name. For a recent
   event use `recent` first. Read the matching scene part or beat range for
   text and a beat pointer. Label these facts **Session-Pending**. Keep
   canonical facts and pending facts distinct. Canon has precedence on
   conflicts and the Keeper decides promotion.
4. Use the fallback only when the MCP/index is unavailable, the relevant
   file is stale, or the lookup returns no usable results for the requested
   fact or named file. An offline writer can still have a fresh published
   record. Take paths from the *Entity paths* table in
   `Memory/canon-layout.md`. Check both `character` and `pc` globs on
   character questions. Start with the matching generated directory index
   where present, then use narrow Glob, Grep, and bounded Read. Look only in
   the supplied session files and the run's registered log scope for
   pending canon. Respect bundle exclusions. If the register is absent, say
   so and use the documented conventional locations in the RP README.
   If a configured bundle's exclusion rules are unreadable, report that the
   bundle is unavailable. Omit `[!struck]` callouts and rejected drafts.
   If an MCP call returns an error, put `Search unavailable: <error text>` on
   one line in the digest before the fallback evidence.

Return one digest of at most **3,200 UTF-8 bytes**, including headings. Use the
following order. Preserve full quote wording and shorten the answer and
number of findings to fit. Keep the governing rule and its qualifiers
together. If the quote will not fit, report the missing wording and its
source pointer under Missing.

- **Answer**. State the relevant fact or conflict and identify each fact by a
  short label. Preserve qualifiers, knowledge limits, and applicability.
- **Sources**. Give one actual note path per fact label. For a pending fact
  give the scene file and beat number. Copy each hit's absolute `file` value verbatim
  into Sources. For fallback evidence, use the actual file you opened.
- **Quotes**. Give the verbatim source line for each load-bearing fact, with
  its source label. Include the exact price, conditions and exceptions
  needed to rule. A quote from a stale record requires a fresh fallback read.
- **Missing**. Name outstanding facts or ambiguous matches and the tool,
  root, index, file or glob actually searched. Give the reason for any
  fallback. An empty result establishes the limits of that search.
