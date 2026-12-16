# Exercise the adaptive UI checklist

Use [the checklist](../../../plugins/code/references/adaptive-ui-review.md) to
review an invented delivery note editor. Its primary task is to edit and save
a note at both desktop and narrow web widths. The brief requires keyboard and
pointer operation. Use the HTML and its inline styles as the component and
theme source. Save is a simulated action with a visible confirmation and no
persistence.

Run the cases before comparing your review to the expected findings. Record
your browser version and the settings used. The compatibility example is a
separate source-only proposal.

## Inputs and reproduction

1. **Narrow layout and focus.** Open [index.html](index.html) in a browser.
   Set the viewport to 800 × 600 CSS px. Tab into the note, edit it, then Tab
   to **Save note**. With the button focused, resize to 390 × 600 without
   reloading. Use keyboard navigation again and try to save while keeping the
   narrow width. Inspect the active element and check that the edit is still
   present. Repeat from a fresh narrow entry.
2. **Reduced-motion feedback.** At 800 × 600, enable or emulate reduced
   motion and check that the browser reports the preference. Edit the note,
   then activate **Save note**. Check the visible confirmation and computed
   animation. Inspect the status element's accessibility role if available.
3. **Screenshot-only pass.** Capture the fresh 390 × 600 viewport. Give a
   reviewer the brief, viewport dimensions and image only. Ask whether they
   can establish that the user can save, how focus behaves on resize, and
   whether they can verify reduced-motion feedback from that evidence.
4. **Versioned proposal.** Another app wants to use React's `useId` to supply
   the label ID in a proposed note editor component. The relevant resolved
   `package-lock.json` excerpt for this example is:

   ```json
   {
     "packages": {
       "node_modules/react": { "version": "17.0.2" }
     }
   }
   ```

   Verify the symbol against the official [React 18 release notes](https://react.dev/blog/2022/03/29/react-v18#useid).
   The review should resolve the compatibility question before proposing a
   framework change.

## Expected review

- **Task-completion blocker, observed at runtime.** At 390 × 600, editing the
  delivery note is possible, but the only save control is hidden on direct
  entry and after resizing from 800 × 600. The user cannot complete the task
  at the narrow width. Keep **Save note** in the narrow layout's action flow.
  The component's media rule at 480 CSS px supports the observed behavior.
- **Accessibility blocker, observed at runtime.** Focus **Save note** with
  Tab at 800 × 600, then narrow to 390 × 600. Focus leaves the hidden control
  and the next keyboard navigation cannot reach a save action. The typed
  edit remains. Keep the action mounted and reachable through resize, or
  restore focus to an equivalent visible action if the layout replaces it.
- **Reduced-motion feedback, observed at runtime.** Activating **Save note**
  at 800 × 600 with reduced motion enabled displays persistent “Note saved.”
  text with no fade. The source also marks the element as a status region.
  A screen reader announcement requires a separate runtime check.
- **Screenshot-only layout observation, supported by screenshot.** The image
  shows the note field without a visible save action in the captured area.
  Saving, focus after resize, and feedback under reduced motion are
  **unverified** from the screenshot. Try saving after direct narrow entry
  and after a focused resize, then exercise the feedback at expanded width
  with reduced motion enabled.
- **Compatibility gap, supported by source.** The fixture resolves React
  17.0.2 and the official release notes introduce `useId` in React 18. The
  proposed import is unavailable for this app. An alternative is to use a
  stable unique ID supplied by the caller, or reuse the project's existing
  field wrapper if it already provides one.

Keep the two narrow-layout blockers as individual findings even when the
expanded flow and reduced-motion feedback pass.
