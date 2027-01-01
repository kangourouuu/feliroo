---
title: "Step 1 PR B2 folder scan: save raw pages from a folder without a live fetch"
description: "Plan for a --manual-folder mode of the official-page fetcher: the owner drops saved HTML or PDF pages into a folder and the script saves them through the existing manual save path"
status: "not yet reviewed"
priority: P1
effort: "to be set by the owner"
branch: chore/mvp-step1-b2-folder-scan-plan
tags: [snapshots, step-1, manual-save, folder-scan]
blockedBy: []
blocks: []
created: 2026-12-31
---

# Step 1 PR B2 folder scan: save raw pages from a folder without a live fetch

Phase file: [phase-01](./phase-01-folder-scan.md).

## What this plan does

Adds a `--manual-folder` mode to `scripts/snapshots/fetch-official-pages.py`. The owner puts raw saved pages in one folder, and the run saves them from that folder. The mode makes no network request. It reuses the manual save path in `scripts/snapshots/snapshot-manual-save.py`, so the quote checks, the shrink rule and the output rules stay as they are.

This plan changes only these two plan files. It records the decisions and the code each one touches on `origin/develop`.

## Decisions

1. **Folder and file names.** `--manual-folder PATH` reads each regular file directly inside `PATH`. It does not recurse. A file name is `<id>.<ext>`, split at the first dot. The id must match exactly a source in `data/sources.yaml` that is official. Any other file is skipped with a recorded reason, and the run still succeeds.
2. **Which sources are accepted.** Only a source with `refresh: manual`, or one whose existing snapshot has `origin: manual`, is accepted from the folder. A live source that has a file in the folder is skipped with a reason and is not saved.
3. **Capture date.** A required `--captured-on YYYY-MM-DD` flag gives `captured_on`. It must be a real date and not later than the run date. The script never guesses it. Without the flag, `--manual-folder` exits 2.
4. **No network, same save path.** The folder mode never builds an opener or a request session. Each accepted file goes through `build_manual_outcome` in `snapshot-manual-save.py`, which the `--from-file` path already uses. The byte rule, the `must_contain` check, the shrink rule and the output rules are unchanged.
5. **Exclusive modes.** `--manual-folder` cannot be combined with `--from-file` or `--retry-manual`, and it cannot be combined with `--check-only`. Each is refused by the argument parser with exit 2.
6. **Exit codes.** A missing folder or an unreadable accepted file exits 2, as `--from-file` does. A skipped file is not an error and exits 0.

## Later item, not in this PR

- `--retry-manual` keeps its current behaviour in this PR. It still fetches a `refresh: manual` id live (`scripts/snapshots/snapshot-run.py:162-164` skips `refresh: manual` only when the id is not retried). Refusing `refresh: manual` ids under `--retry-manual` is a separate PR, tracked here as an open item. Until it merges, this mode does not change `--retry-manual`.

## Current code on origin/develop

- `scripts/snapshots/fetch-official-pages.py`: flags at lines 27-31; `--from-file` and `--retry-manual` are refused together at lines 44-45; the snapshots-directory check at lines 46-47; the run splits into the `--from-file` path and the live path at lines 157-180; exit 2 for manual errors at lines 166-168; exit 3 for any other error at lines 185-187.
- `scripts/snapshots/snapshot-manual-save.py`: `los_angeles_today` at lines 43-45; `_validate_path` at lines 76-92; `_validate_saved_on` at lines 95-106; `validate_from_file_entries` at lines 109-125; `build_manual_outcome` at lines 128-149, with the byte rule at line 138; `collect_from_file` at lines 173-196, which gives every unnamed official id a `skipped` outcome with reason `not in this run` (lines 188-196).
- `scripts/snapshots/snapshot-sources.py`: `official_sources` at lines 15-16 treats a source as official unless its `official` field is `false`.
- `data/sources.yaml`: `refresh: manual` on `fda-personal-importation` (line 373) and `edd-unemployment` (line 779). Two sources set `official: false` (lines 968 and 978). No source writes `official: true`, so the default applies.
- `scripts/snapshots/snapshot-output-rules.py`: `publish_decision` at lines 105-134; a `manual` file is kept unless the outcome replaces it (lines 126-128).

## What changes

- `--from-file` does not change. Its acceptance rule is still "any official id", which does not meet decision 2. That gap is not part of this PR.
- The folder logic goes in a new module, `scripts/snapshots/snapshot-manual-folder.py`. `fetch-official-pages.py` is 191 lines and `snapshot-manual-save.py` is 196 lines, and the repository limit is 200 lines per hand-written file (`AGENTS.md`, section 2). The entry point only adds the flag, the refusals and one branch.

## Files

- `plans/261231-1800-step1-pr-b2-folder-scan/plan.md` (this file)
- `plans/261231-1800-step1-pr-b2-folder-scan/phase-01-folder-scan.md`

## Open items

1. Refusing `refresh: manual` ids under `--retry-manual` (a later PR; see above).
2. `official: true` is not written in `data/sources.yaml`. This plan reads decision 1 as "official, which is any source whose `official` field is not `false`", the same rule as `official_sources`. If the owner wants the field written explicitly on every source, that is a data change in a separate PR.

## Status

Not yet reviewed. No blind review has run on this plan.
