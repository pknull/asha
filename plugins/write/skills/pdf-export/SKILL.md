---
name: write-pdf-export
description: Export an authored local HTML report, handout, or printable brief to PDF and inspect every rendered page. Also accepts flowing Markdown. Use for local document exports with print styles, images, fonts, paper overrides, or an expected page count. Use write-book-export for fiction manuscripts.
---

# Export a local document to PDF

Keep the source and its layout intact. Use the bundled `scripts/export.mjs`
next to this `SKILL.md`. Resolve the script from the loaded skill's directory
and run it with Node.js 20 or later. The command takes paths from the user's
working directory and expects the destination's parent directory to exist.

```bash
node /path/to/write-pdf-export/scripts/export.mjs report.html --output report.pdf
node /path/to/write-pdf-export/scripts/export.mjs brief.md --output brief.pdf --paper letter --orientation landscape --expect-pages 3
```

Chromium or Google Chrome and Poppler (`pdfinfo`, `pdftoppm`) are needed at
export time. Markdown also uses Pandoc. If the browser lives outside `PATH`,
pass `--browser /path/to/executable`. Report a missing dependency and use the
normal authorization flow for installation. Run with Chromium's sandbox enabled.

HTML uses the author's print CSS and backgrounds, including `@page` and
forced page breaks. Markdown supports GitHub-flavored headings, lists, tables,
and code. Its default print CSS repeats table headers. Keep linked print
styles, images, and fonts under the source document's directory, or embed them.
The browser renders static content in a fresh profile with page scripts and
external requests blocked. Script-built layouts require a static HTML export.
Chromium judges width and height queries, and image `sizes`, by its default
Letter page (about 741 by 981 CSS pixels) whatever sheet the document sets, so a
wide sheet can still get narrow-screen styles. Use `@media print` for print rules.

Omit paper options to keep the authored sheet sizes, including named pages.
`--paper a4|letter` sets the paper size. `--orientation portrait|landscape` sets
the direction. When only one option is supplied, the other comes from the first
authored sheet. Overrides apply to all pages, and the report flags a change in
physical dimensions. The author may choose to adapt the source layout separately.

## Verify the rendered pages

The command reports the PDF path, verified page count and per-page dimensions in
points (72 per inch), a fresh directory of numbered PNGs, and diagnostic
warnings. A renderer failure, wrong expected count, dimension verification
failure, or preview failure leaves an existing destination intact.

Open **every** numbered image in a local image viewer. Check for blank pages,
clipped or missing content, footer collisions, stranded headings, broken
images or fonts, and table headers separated from their rows. Check any forced
breaks and paper overrides against the author's intent. The automated clipping
and footer diagnostics use the browser's continuous print layout and can miss
issues that appear at page boundaries. They do not look inside shadow DOM.
Review reported asset failures too.
The exporter checks responsive image candidates before printing, so a missing
candidate can be reported even if the printed page uses another image. It cannot
do this in a closed shadow root, where a responsive picture may print the wrong
image; `closed_shadow_root` warns that the document has one.

The previews take most of the time, roughly 0.4 seconds for each text page. Allow
for that in the command's time limit when a document runs past 100 pages.

Return the output path, page count, physical dimensions, preview location, and
remaining warnings. State any visible defects. If image viewing is unavailable,
report that visual verification is incomplete. Call the PDF ready only after
checking the rendered pages and resolving any delivery-blocking findings.
