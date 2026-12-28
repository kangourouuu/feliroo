---
trigger: glob
globs: scripts/snapshots/snapshot-extractors.py
---

# Snapshot extract rules

- Drop a PDF footnote digit only when it is smaller than 0.9 times the body size and starts within 0.2 pt of the end of the previous glyph on the same line. Why: looser rules strip real numbers from dollar amounts, dates, or tables in official PDFs.
- Emit nested eCFR block elements such as a `NOTE` containing a `P` once each, and keep a note heading separated from the word that follows it. Why: duplicate blocks or glued headings corrupt extracted regulation text and break exact quote matching.
- Keep only text inside `XML_BLOCK_TAGS` when extracting eCFR XML, dropping outside text and falling back to the whole text only when the listed blocks give no text. Why: unfiltered XML metadata pollutes saved quotes or empties valid documents that use other tags.
- Fall back from `main` to `body` when extracting an HTML page with no `main` element, and drop all `script` and `style` content. Why: skipping `body` empties valid pages and keeping scripts or styles pollutes snapshots with code.
- Apply the same size and position rule to two-digit PDF footnote marks without reusing a dropped mark's size as the body size reference for the next character. Why: comparing the second digit against the smaller first digit leaves the trailing footnote digit in the text.
