---
name: code-release-check
description: "Determine version changes from the release base and verify that release evidence applies to the candidate artifacts. Use when asked to review release readiness, recommend or check a version bump, or reuse earlier release verification."
---

# Check a release candidate

Use the repository's release rules and the scope the user named. A readiness
check is read-only. Version edits, deployments, and release publication each
need their own authorization.

## Determine the version change

1. Identify the intended release or PR base and the candidate revision. Read
   the repository's release policy and locate the authoritative version field
   for each independently released artifact. Include relevant working-copy
   changes in the comparison when they are part of the candidate. If the base
   is unclear, leave the version recommendation open and name the missing ref.
2. Compare each artifact's effective behavior against that base. Apply the
   project's compatibility and versioning rules. Identify which artifacts
   need a version change and why. Resolve prerelease and release-train rules
   from the project instead of guessing from the version string.
3. Calculate the proposed version from the base. Compare it with the current
   candidate version. If the candidate already has the intended bump, report
   it as present and leave it alone. Flag a different bump for review and
   preserve it until the user resolves the discrepancy. Treat dependency
   upgrades as their own changes.
4. For an authorized version edit, update the authoritative field and any
   mirrors the repository requires. Run its narrow version check and reread
   the diff against the same base.

## Decide what the evidence covers

- Name the acceptance criterion, the check that exercises it, the source
  revision and any relevant local changes, and the environment or harness that
  ran it. For a check on a built or installed artifact, record its immutable
  digest or equivalent content identity. Include the test revision, selector,
  resolved dependencies, or effective configuration when they can affect the
  result.
- Compare those inputs with the candidate before carrying a result forward.
  A rebuild can change the bytes or dependencies at the same commit and
  version. Reuse the result only where evidence establishes that the inputs
  material to the claim still match. A new build number alone can describe
  identical bytes. Retain prior results under their original identities.
- Give a check credit only for what it exercised. Use **passed**, **failed**,
  **blocked**, **not run**, or **unverified** for each required check. Zero
  selected cases means **not run**. Setup failure before execution means
  **blocked**. Missing or stale evidence leaves the criterion **unverified**.
  If a retry ran, report both outcomes.
- Use the smallest repository-owned check to close a material evidence gap
  when authorized. Report the base, candidate, per-artifact version
  disposition, and applicable evidence. State the exact check or artifact
  identity still needed for any open release gate.
