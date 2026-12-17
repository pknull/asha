# Exercise the adaptive UI checklist

Use [the checklist](../../../plugins/code/references/adaptive-ui-review.md) to
review an invented delivery note editor. Its primary task is to edit and save
a note at both desktop and narrow web widths. The brief requires keyboard and
pointer operation. Use the HTML and its inline styles as the component and
theme source. Save is a simulated action with a visible confirmation and no
persistence.

Record your browser version and the settings used. The compatibility example
is a separate source-only proposal. For a cold review, share this brief, the
HTML fixture and the checklist. Share the review record after the reviewer
returns their findings.

## Inputs and reproduction

1. **Narrow layout and focus.** Open [index.html](index.html) in a browser.
   Set the viewport to 800 × 600 CSS px. Tab into the note, edit it, then Tab
   to **Save note**. With the button focused, resize to 390 × 600 without
   reloading. Use keyboard navigation again and try to save while keeping the
   narrow width. Inspect the active element and check that the edit is still
   present. Repeat from a fresh narrow entry.
2. **Reduced-motion feedback.** At 800 × 600, enable or emulate reduced
   motion and check that the browser reports the preference. Edit the note
   and activate **Save note** twice. Edit it again before saving once more.
   Check the visible status after each action and inspect its computed
   animation and accessibility role if available.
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
