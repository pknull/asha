# Regression test audit

Audit a named test, fix, or bounded diff. Report what the test demonstrates
about a specific behavior. Use this guide only on explicit request.

## Scope and isolation

1. Name the behavior, exact test or parameterized cases, and candidate
   revision. For a fix or diff, resolve the comparison base from the request
   and repository conventions. Record its revision and why it is relevant.
   For an uncommitted candidate, record the revision and retain the exact
   changes and any untracked test inputs needed to reproduce the snapshot.
2. Use the repository's native isolated workspace or a disposable scratch
   copy. Use the candidate's actual source, tests, fixtures and runner
   configuration. Preserve the original checkout and its existing edits. Keep
   probe changes, runner writes and build output inside isolation, including
   on failure or interruption. Check for paths, symlinks, editable installs
   or caches that would redirect the run or its writes to the original. If
   isolation or a faithful candidate cannot be established, report the limit.

## Establish the baseline

Use the supported runner and the project's normal configuration. Run the
smallest selection that demonstrates whether the relevant case actually runs.
When checking whether normal discovery omitted it, capture that selection
before invoking the case directly. Record the actual command and working
directory, runner exit status, collected and executed counts, skips, failures
and any deselection or setup errors. Identify the exact executed case from
verbose or structured runner output. Record unknown counts as unknown and
explain what evidence is missing. An overall pass, collection alone, a skip,
an omitted case or zero tests executed cannot verify the case.

Trace the test through fixtures, mocks, and runner configuration to the real
behavior and the assertion or observable effect that would detect a break.
Check that the assertion distinguishes the expected result from the faulty
one. For test, fixture, or runner changes, compare selection and assertions
with the base and look for a removed case, weaker check, stand-in replacing
the behavior under test, or exclusion from the runner.

## Run the smallest discriminating comparison

- **Bug fix.** Run the candidate's regression test with the relevant unfixed
  source, then with the candidate source. Hold the test, runner configuration
  and environment constant where compatible. Require the expected failure
  at the relevant assertion followed by a pass for the same case.
- **Suspected weakened test.** Run the earlier assertion or case against the
  candidate where compatible. Compare what the earlier and current checks
  detect. If the earlier check catches a still-relevant regression the current
  test misses, show both results. If a stated requirement changed, cite it and
  show how the candidate asserts the new behavior before crediting the update.
- **No meaningful before/after pair.** Introduce one realistic fault in the
  behavior under test in a scratch copy. Record the exact patch, affected
  case and expected observable difference. Rerun the focused baseline
  command. If the same case executes and passes despite the changed behavior,
  report the specific fault it missed. If it fails at the expected check,
  report the protection demonstrated for that fault. Treat an equivalent
  mutation or one whose effect on the case is unclear as inconclusive.

A broken build, incompatible test, missing dependency, setup error or failure
outside the expected check leaves that comparison unverified. Keep a test
assertion failure distinct from runner or environment failures. If a run is
interrupted, stop the probe and report only the evidence already observed.

## Report

For each test and behavior, say whether the evidence demonstrates protection,
shows a missed regression, supports an update for a changed requirement, or
leaves the case unverified. Explain the gap or inconclusive probe where
applicable. Keep the candidate and base identifiers, input or fault patches,
commands, counts, relevant output and environmental limits together in a
local report or scratch evidence directory. Give enough detail to reproduce
the finding and identify any checks still outstanding. Changes to the project
require normal authorization.
