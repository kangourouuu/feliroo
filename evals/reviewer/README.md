# Reviewer eval set

One folder per case: `diff.patch`, `output.md` (a saved reviewer output) and `expected.json`.

- `pr-2-clean` and `pr-3-clean`: the real diff and the real final PASS output of PRs #2 and #3. Two parts of each output are omitted: the `## Commands run and their output` section, replaced by a note, and the separate `## Hand-checked cases` section. The verdict, the reviewed commit and `## Findings` are verbatim.
- `pr-2-seeded-force-removal` and `pr-3-seeded-author-reviews-own-work`: the same diffs with one seeded defect each. The outputs are hand-written, and `expected.json` names the file and the new-file line of the defect.

## Real CHANGES NEEDED cases

- `pr-84-missing-signin-limit-values`: Step 5b called failed sign-in limits "proposed" without proposing any attempt, window or lock values (`plans/261213-1642-san-jose-grounded-chat-mvp/phase-05b-backend-api-and-sign-in.md:20`).
- `pr-90-sacramento-warning-conflict`: Step 3's no-date estimate-warning rule contradicted two Sacramento test items whose rate has no end date while listing only San José (`plans/261213-1642-san-jose-grounded-chat-mvp/phase-03-grounded-answers-and-evaluation.md:220`).

## Not in this set

- No case from PR #1. Its final diff is 141 lines and it has three review rounds, so adding it would have pushed this PR past 400 changed lines. It can be added later.
- The handoff and gate sets come in a later PR.

## What the scorer reads

For `CHANGES NEEDED` cases, `expected.json` accepts either a single `file` and `line` pair or a non-empty `findings` list of `{"file": ..., "line": ...}` entries; every expected finding must be matched.

The scorer reads only backticked locations such as `AGENTS.md:58` or `AGENTS.md:57-60`. When a `## Findings` (or `## Finding`) heading is present, it reads only that section. When that heading is absent, it reads unheaded findings (such as `Findings: ...`) outside commands sections, fenced code blocks and indented code blocks. A finding written as "AGENTS.md lines 75 to 77" or with the path outside backticks is not read. This does not affect the saved outputs. It matters only for a future live reviewer run, where the reviewer must be asked for backticked `file:line` locations.
