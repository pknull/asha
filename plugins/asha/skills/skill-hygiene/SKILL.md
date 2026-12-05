---
name: asha-skill-hygiene
description: "Find which skill copies a harness can load and assess whether local guidance is redundant, shadowed, or worth keeping. Use when asked to compare, reconcile, or clean up overlapping installed and local skills."
---

# Reconcile skill copies

Assess named or demonstrably overlapping skills in the harnesses and
projects that matter to the user. Return a read-only recommendation.

## Establish what can load

1. Identify the affected harness, project, profile, and skill name or task.
   Use the harness's skill listing, installation records, or documented
   discovery locations. Record the discovered path, its resolved source,
   owner, and version or revision where available. For generated skills,
   include the generating source when its ownership is known.
2. Resolve which copies are eligible in each requested context, including
   scope and precedence if verified. A checkout, uninstalled package,
   download cache, or backup does not establish what the harness can load.
   If resolution cannot be verified, report the candidates and keep the
   local copy. Use `asha-find-skills` for pinned import provenance and drift
   when the copy came through Asha's import store.

## Compare behavior and references

- Compare when the skill loads, what it covers, required tools and scope,
  authorization boundaries, failure behavior, and output checks. Read the
  linked instructions and helpers that make a material difference. A similar
  name or description is a lead. Even identical bytes can behave differently
  if relative dependencies or discovery scopes differ.
- Check named references and launch or discovery configuration in the
  relevant scopes. Preserve local extensions, narrower permissions, fixes
  absent from the active replacement, and copies invoked by callers that
  still need them. A pending upstream contribution does not count as an
  installed replacement.
- Report **keep**, **consolidate**, or **retirement candidate** for each
  local path, with the active counterpart, evidence, and any unique behavior
  or callers. Recommend retirement only when the replacement is available
  everywhere the old copy is needed and no behavior or caller would be lost.
  State how the exact local content could be recovered, or flag it if
  recovery is unverified. Any removal requires a separate request naming
  the paths.
