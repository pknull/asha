# Synthetic profile inputs

These four invented files exercise the production OpenCode launch renderer.
They are not redactions, summaries, or length-matched replacements of a real
operator's identity. Their only purpose is a reproducible public comparison.
`full` and `compact` use the real `bin/asha` rendering path with this isolated
HOME; `absent` receives the same task and native permissions without the Asha
profile. The compact variant retains the operational input verbatim.

The opt-in runner is `tests/probes/opencode_chair.py`. Supply an existing local
model and a standalone OpenCode executable explicitly. It never downloads or
upgrades either program. Use a new short evidence directory outside the repo:

```sh
python3 tests/probes/opencode_chair.py \
  --opencode-binary /absolute/path/to/opencode \
  --model INSTALLED_MODEL --profile full --seed 104 \
  --output /tmp/chair-full-104 --prepare-only
```

Omit `--prepare-only` to run inference. Repeat with `absent`, `full`, and
`compact`, and retain every outcome. The selected model, 65,536 context limit,
8,192 output limit, 24 native steps, temperature 0.2 and high reasoning effort
are requested consistently. The wire record, not these settings, establishes
what OpenCode actually sent. Missing seeds or other settings make
`comparison_valid` false; do not call those runs seed-matched.

The 24-step comparison is a new experiment. Its allowance covers separate
reads, drafts, the forced stale-write recovery, final readbacks and reporting.
Earlier 14-step setup smoke results are excluded rather than pooled with these
trials; the fixture's data and native Memory projection also changed.

Before startup and every model request, the runner refuses established Ollama
connections, a different resident model, an unknown service state, or a model
that is not installed. These read-only checks cannot reserve the shared
service. Stop the experiment if another live user starts work. Never stop or
unload their model to make a fixture run.

The sandbox has no host home or host network. Session commands reach only a
Unix-socket fixture backend. A separate Unix proxy exposes only chat completion
for the selected model. It rejects other endpoints and models and strips
`keep_alive`; it never exposes model-management endpoints. All persistent
agent writes are under the fixture tree. Only the backend's published synthetic
`Memory/` directory is projected read-only at the canonical chair path, so
native file reads see successful atomic replacements. The rest of the backend
and all wire evidence remain outside agent mounts. Host proxy environment
variables cannot redirect the local API or inference requests. The timeout
terminates only the probe's process group.

Results keep command order, requested and observed model settings, source and
profile digests, native events, wire captures, and a separate mechanical score.
The scorer rejects invented digest arguments even after successful recovery.
Human review must still evaluate semantic preservation and the final answer.

This first probe uses native `--pure`, so production lifecycle hooks and the
full installed skill catalog are absent. It tests instruction delivery and
the bounded task through native tools, not the whole installed chair. Wording
and length both change. A successful run does not prove general reliability,
backend seed determinism, a pure prompt-length effect, or production readiness.

## Paired matrix and length sensitivity

Run multiple seeds through the same executable and model with a rotating profile
order. Specify a model whose Ollama `num_ctx` matches `--context`; the native
OpenCode context budget alone does not configure the backend. For example:

```sh
python3 tests/probes/opencode_chair_matrix.py \
  --opencode-binary /absolute/path/to/opencode \
  --model INSTALLED_128K_MODEL --context 131072 \
  --seeds 211 212 213 214 --output /tmp/chair-matrix
```

The default variants are `absent`, `full`, `compact`, and `compact-padded`.
The fourth is an experiment-only control: the exact compact render followed by
deterministic synthetic background text to equal the full render's UTF-8 byte
length. It is not a selectable production chair profile. Byte matching is not
token matching, and padding can itself distract or alter attention. Treat this
as sensitivity evidence; it cannot isolate a pure length effect or identify
which full-profile instruction caused a failure.

The driver records the schedule before inference, retains failures, and stops
on setup refusal, nonzero native exit, missing wire settings, source drift,
model-digest changes, backend context mismatch, or service contention. It never
automatically retries or switches models. It produces no pass fraction for an
incomplete or inconsistent cohort. Mechanical task failures remain in the
denominator. `matrix.json` contains per-run gates, provenance hashes and service
observations without host paths or conversation text. Retain the underlying
synthetic snapshots and native/wire events for separate semantic review.

Recompute a summary without inference or modifying original evidence:

```sh
python3 tests/probes/opencode_chair_matrix.py \
  --output /tmp/chair-matrix --summarize-only
```

The service check is still not a reservation. A completed matrix describes one
synthetic task and one backend; it does not qualify production lifecycle hooks,
the full skill catalog, arbitrary Memory preservation, or other models.
