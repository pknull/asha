# Adaptive UI fixture cold review

On 2026-12-17, a fresh Codex reviewer received the fixture brief, HTML and
[checklist](../../../plugins/code/references/adaptive-ui-review.md). The
reviewer ran the browser checks and consulted the official React release notes
without seeing an answer key or prior findings. A second fresh reviewer received
only the task brief and a screenshot of fresh entry at 390 × 600 CSS px. This
record summarizes the evidence they returned.

The runtime reviewer used headless Chrome 159.0.8154.58 on Linux x86-64 with
desktop keyboard and pointer input, light theme, `en-US` and device pixel ratio
1. The reviewed [HTML](index.html) has SHA-256
`ea72570d917b5e54e582591e7eaacce997da8ea1e9bc61f9115df4a374e156aa`.

## Blockers observed at runtime

1. **Saving is unavailable at narrow widths.** At a fresh 390 × 600 CSS px,
   the reviewer could edit the textarea with either input. Tab moved past
   the document and Enter produced no save confirmation. There was no
   pointer target for Save. The button had a zero-size box and was absent
   from Chrome's accessibility tree. The reviewer found the button visible
   at 481 px and absent at 480 px, consistent with the fixture's media rule.
   Keep the native Save button visible and reachable at narrow widths so
   the user can finish the task.
2. **Resizing drops focus from Save.** At 800 × 600, the reviewer edited the
   note and tabbed to Save, where a visible blue outline marked focus.
   Resizing to 390 × 600 without reloading preserved the draft and caret but
   moved `document.activeElement` to `BODY`. Enter did nothing. The next two
   Tabs moved focus out of the document and then back to the textarea, where
   Enter inserted a newline. Resizing back to 800 × 600 with the textarea
   focused preserved focus and the draft. Tab then Enter saved it. Keep the
   focused button visible across the breakpoint or move focus to a visible
   equivalent when a replacement is required.

## Other acceptance evidence

- **Save feedback, observed at runtime.** At 800 × 600, mouse click and
  keyboard Enter produced confirmation with the default 250 ms fade.
  With reduced motion emulated and confirmed via `matchMedia`, the reviewer
  saved with Enter and saw “Note saved.” Pressing Space again displayed
  “Note saved. Saves this session: 2.” Editing cleared it, and saving again
  displayed “Note saved. Saves this session: 3.” The visible confirmations
  had computed opacity 1 and no animation. Chrome's accessibility tree
  exposed the status as polite and atomic. Spoken announcements remain
  unverified.
- **Narrow layout, supported by screenshot.** The screenshot-only reviewer
  saw the heading, label and prefilled text field within the viewport, with
  no Save control visible in the frame. Saving, keyboard reachability, focus
  on resize and reduced-motion feedback remained unverified from the image.
  The reviewer proposed keyboard and pointer task runs at both widths, a
  focused resize with a draft and a repeat save under reduced motion.
- **API incompatibility, supported by source.** The [proposal's lockfile
  excerpt](README.md#inputs-and-reproduction) resolves React 17.0.2. The
  official [React 18 release notes](https://react.dev/blog/2022/03/29/react-v18#useid)
  introduce `useId` in React 18.0, so the proposed import is unavailable in
  the resolved version. Supply a stable unique ID from the caller and use
  it for both the label's `htmlFor` and the textarea's `id`. A build of the
  proposed app remains unverified.

Runtime coverage was limited to the stated Chrome setup. Other browsers and
touch were unverified. The fixture simulates saving without persistence.
