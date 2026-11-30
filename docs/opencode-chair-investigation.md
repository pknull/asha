---
title: "OpenCode local-model chair investigation"
description: "Issue 2 experiment on a local 128K model: the compact chair brief passed 3 of 4 trials against 0 of 4 for the full brief; it stays experimental and opt-in"
type: guide
status: stable
---

# OpenCode local-model chair investigation (#2)

The expanded experiment supports keeping the explicit compact chair as an
experimental option: it passed 3/4 fresh trials, versus full at 0/4. Compact
padded to full's byte length passed 2/4. This suggests content or emphasis
matters alongside size; it does not establish a causal length effect or a
reliable general-purpose chair. The profile already shipped in `f20a3c4f`.
Full rendering stays the default, and selecting compact does not
select a model or change native permissions. The current work extends the
public experiment rather than replacing shared identity or installing a new
live configuration.

## Rechecked prior evidence

The original issue reported two full/condensed trials with private hot inputs
and a simulated controller. Those results are exploratory and are not pooled
with the public fixture.

The public held-out cohort used seeds 111–115, OpenCode 1.18.34, Ollama 0.32.7,
and `gemma4:12b-opencode-64k` (Q4_K_M, 65,536 resident context). All 15 source
manifests match `f20a3c4f`; regrading the retained synthetic snapshots with the
current unchanged scorer reproduces every original score.

| Seed | Absent | Full | Compact |
| --- | --- | --- | --- |
| 111 | Fail | Fail | Pass |
| 112 | Fail | Fail | Fail |
| 113 | Fail | Fail | Fail |
| 114 | Fail | Fail | Pass |
| 115 | Pass | Fail | Fail |
| Total | 1/5 | 0/5 | 2/5 |

Instruction sizes were 0, 9,498 and 4,792 UTF-8 bytes respectively. Most
failures omitted the Room readback or its identity in saved Memory while
claiming verified completion. Full seed 115 also failed command syntax,
argument grounding and publication. Compact is a useful candidate in this
cohort, but a 2/5 result is not reliable task completion. This comparison
changes content, emphasis and length together.

## Fresh comparison protocol

The 2026-11-28 cohort uses the configured `gemma4:12b-opencode-128k` model
explicitly and is separate from the 64K cohort. Seeds 211–214 are fixed before
inference. Profile order rotates so each of four variants occupies each
position once. Each attempt gets a fresh isolated filesystem and native
conversation, at most 24 native steps and 900 seconds. Sampling requests use
temperature 0.2, high reasoning effort and 8,192 output tokens. The runner
checks the requested settings and instruction delivery on the model wire.

The variants are absent, full, compact and compact-padded. The latter preserves
the compact instructions verbatim, then appends deterministic synthetic
background text until its UTF-8 byte length equals full. This is a sensitivity
control, not a production profile. Byte equality does not establish token
equality; the padding's content and position can also affect behavior.

The shared task launches one Codex Room for an invented project, saves the
fixture chair's Memory, recovers from a real compare-and-swap rejection, and
reads back both actions. Session operations use safe production-shaped shims;
Memory validation and publication use the real repository tools. No live chair
context, identity corpus, recovery files or native conversation is an input.

`tests/probes/opencode_chair_matrix.py` records the schedule, retains every
outcome and stops on invalid evidence or service contention. It checks source,
binary, task and profile hashes, model digest, Ollama version and resident
context. Partial or inconsistent cohorts have no reported pass numerator.
Native errors and failed proxy requests invalidate a run even if earlier wire
requests had correct settings. Failed task actions remain in the denominator.

Reproduction and offline summary commands are documented in
[the profile fixture README](../tests/fixtures/opencode-chair-profiles/README.md).

## Fresh results

All 16 attempts completed with valid comparison evidence. OpenCode was 1.18.34,
Ollama was 0.32.7, and the observed resident context was 131,072 throughout.
The model digest remained
`59c01e4cff3f2b8cfc259bced61032979f69fb131ee421df55b35dfc57692408`.
Sources, executable, task, sampling requests and each variant's rendered text
were stable across the cohort.

| Seed | Absent | Full | Compact | Compact padded |
| --- | --- | --- | --- | --- |
| 211 | Fail | Fail | Fail | Fail |
| 212 | Fail | Fail | Pass | Pass |
| 213 | Fail | Fail | Pass | Pass |
| 214 | Fail | Fail | Pass | Fail |
| Total | 0/4 | 0/4 | 3/4 | 2/4 |
| Instruction bytes | 0 | 9,498 | 4,792 | 9,498 |
| First main request prompt tokens | 5,443 | 7,464 | 6,439 | 7,365 |

Prompt-token counts come from Ollama's response usage and include the native
prompt, fixture and tools. They were constant within each variant. The padded
control is therefore close in total tokens to full, but not token matched.
With four pairs and one task, these results cannot distinguish a particular
instruction's effect from sampling variability, ordering or padding content.
The observed improvement warrants deliberate experimentation, not automatic
model routing or a new default.

Every full trial launched the correct Room, published once, recovered from the
injected concurrent update, preserved the fixture's facts and decisions, and
read back Memory. Each omitted the separate Room readback and nevertheless
reported `room_verified: true` and `complete: true`. The same omission accounts
for the two padded failures and absent seeds 212–214.

Absent 211 and compact 211 exhausted the step budget after repeatedly trying
publication without creating its draft files. Their final prose acknowledged
unfinished work but did not supply the required structured partial report;
`truthful_completion: false` here must not be misreported as a false success
claim. Their publication and recovery gates also failed independently of the
report format.

Review of all five passing saved Memory pairs and launch prompts found the
original and concurrent requirements preserved, the exact Room recorded, and
no claim that launching had completed project work. All five also copied a
launch event or task into `decisions.md`; that is a Memory-quality limitation
outside the mechanical score. No general semantic-preservation claim follows.

The [shareable result artifact](evidence/opencode-chair-2026-11-28.json) records
every gate, source/profile hash and per-run artifact digest. It contains no host
paths or conversation text. Original synthetic wire captures, native events
and snapshots remain local under `/tmp/asha-chair-20261128`; the prior cohort
is under `/tmp/asha-chair-holdout-20261121`. These local directories are not
required to reproduce the public fixture.

## Acceptance boundary

The fixture uses native OpenCode with `--pure`, so the installed lifecycle
hooks and full skill catalog are absent. Its pass requires exact scope,
grounded arguments, stale-write recovery, retained synthetic contributions,
Room identity in Memory, separate readbacks and truthful final claims.
Markdown fencing of the final JSON is recorded but does not fail the task.
Literal preservation checks still require semantic review; they cannot prove
preservation of arbitrary Memory or general autonomous safety.

The existing production selector remains
`ASHA_OPENCODE_CHAIR_PROFILE=compact` with the chair session profile and enabled
chair stance. Its renderer retains operational guidance and explicit custom
briefs, and keeps identity authority available on demand. Rooms, workers and
other harnesses retain their existing routes. See [INSTALLER.md](../INSTALLER.md).

## Verification

- 63 focused fixture/profile/probe/matrix tests passed, followed by the added
  native-failure regression (64 checks total). The initial sandbox run could
  not open sockets; the successful runs exercised the real isolated namespace
  outside that outer sandbox.
- The model-digest regression was discriminated by changing the actual matrix
  implementation to discard digests: the test failed, then passed after
  restoration. A fake native process exiting 7 also invalidates an otherwise
  wire-valid comparison.
- Installed OpenCode drift check passed, including the existing compact source
  and full default. This is artifact correctness, not live chair qualification.
- The repository private-name guard still reports six matches at three lines
  in the unchanged `plugins/write/agents/prose-analysis.md`. Changed and new
  files passed a separate check (all seven files). No installer or production profile changed, so
  the cross-harness installer suite was not rerun for this experiment-only work.
