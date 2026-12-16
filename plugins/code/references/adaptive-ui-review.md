# Adaptive UI review checklist

Load this reference when a project brief or UI workflow asks for an adaptive
UI design or review. Use the project's standing instructions, screen specs,
component library, theme and interaction conventions as authority. For games,
follow the project's game-specific input guidance and the game UX designer's
review method when invoked. Identify any rule conflict for the owner to
resolve. Return findings and choices. Edits require an implementation request.

## Establish the brief and the evidence

- Record the user's primary task and success condition, affected screens and
  transitions, target platforms, supported inputs, and applicable project rules.
  State material assumptions and the findings that depend on them. Ask a
  focused question when a missing requirement would change a finding or choice.
- Read the actual components, parent layout, state or focus logic, theme
  tokens, and applicable shared components. Trace overrides and variants that
  affect the task. For a design proposal, identify which pieces already exist
  and which would need to be built.
- For each proposed version-sensitive component or API, identify the exact
  package, import or symbol, and the version and release channel actually
  resolved by the affected app. Inspect its lockfile entry and, where
  available, the installed package or build resolution. A manifest range or
  the latest docs alone cannot establish availability. Check current
  authoritative docs, versioned references or official release notes for when
  the symbol is available and any channel, flag or platform restrictions.
  Cite both sides of the comparison. Flag incompatibility before suggesting a
  dependency or framework change, and give a supported alternative when one
  fits the project. If resolution is unavailable, mark compatibility unverified
  and name the check needed to resolve it.

## Walk the task and its recovery path

- Start at the real entry point. Complete the task and verify its outcome.
  Force a relevant failure or refusal and try the offered recovery, such as
  retry, cancel, Back or requesting access. Check that recovery preserves work
  where the project calls for it and tells the user how to proceed.
- For a design without a runnable build, walk the proposed sequence through
  its design artifacts and relevant existing code. Identify the behavior that
  still needs a prototype or runtime check.
- Exercise applicable empty, loading, error, success, disabled, selected and
  permission states. Check that the user can tell what happened, what is
  currently possible and what action comes next. Check both initial entry in a
  state and transitions that reach or leave it.
- Run the same task at narrow and expanded sizes and at layout breakpoints.
  Check whether primary, secondary and recovery actions remain reachable when
  panes stack, collapse, move or become overlays. Resize in both directions
  mid-task with a selected item, meaningful focus, a scrolled region and
  unsaved input where applicable. Verify what is retained and where focus goes
  if its original target has to disappear. Check the next action after each
  transition.
- Exercise the supported keyboard, pointer and touch paths. Verify keyboard
  reachability, visible focus, meaningful order, activation and focus return
  after closing or dismissing a surface. Check pointer and touch targets and
  any gesture or hover-dependent action. Inspect accessible names, roles,
  states and feedback using the platform accessibility tree or assistive
  technology where available. Check text scaling and contrast in the actual
  theme and states.
- When motion conveys state or feedback, repeat the transition with the
  platform's reduced-motion preference enabled. Verify that progress,
  completion or failure remains perceivable and the task still advances.
  Where feedback disappears, propose a persistent label, a static indicator
  or another accessible equivalent that conveys the same state.
- Where localization is in scope, exercise representative long labels and
  right-to-left layout. Check wrapping, clipping, alignment, reading and focus
  order, and directional controls through the same task and recovery path.

For web reviews, use the applicable project criteria and the
[WCAG 2.2 Recommendation](https://www.w3.org/TR/WCAG22/). For native surfaces,
consult the target platform's current official guidance.

## Report findings

Record the scope and environment, including the build or revision, device or
platform, input, viewport or layout, theme, locale and accessibility settings
as relevant. Put each confirmed task-completion or accessibility blocker in
its own finding near the top of the review, even when the other checks pass.

Give each finding the affected task or state, environment and reproduction
steps or evidence location, user impact, and a proposed correction. Use one of
these labels for each material claim, splitting claims with different evidence:

| Evidence | What to record |
| --- | --- |
| **Observed at runtime** | What happened during a live check, with inputs and conditions that reproduce it. |
| **Supported by source or screenshot** | Cite the code, resolved version or image. Describe what the cited material establishes. |
| **Unverified** | Name the missing evidence or access and the smallest follow-up check. |

In a screenshot-only review, report visible layout evidence in the captured
state. Mark reachability, keyboard and focus behavior, announcements, state
retention and transitions unverified unless there is separate evidence for
those claims. A control absent from the captured view may exist elsewhere in
the flow.
