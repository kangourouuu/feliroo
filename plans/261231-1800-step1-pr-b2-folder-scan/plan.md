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

The files this work needs are listed under Files. The decisions and the code each one touches are recorded on `origin/develop`.

## Decisions

1. **Folder and file names.** `--manual-folder PATH` reads each regular file directly inside `PATH`. It does not recurse. A file name is `<id>.<ext>`, split at the first dot. The id must match exactly a source in `data/sources.yaml` that is official. A name that does not match is skipped with a reason, and the run still succeeds. If two files give the same official id, the whole folder is refused with exit 2 before any save, as `--from-file` refuses a duplicate id (`scripts/snapshots/snapshot-manual-save.py:59-60`). This holds whether or not the source is accepted under decision 2.
2. **Which sources are accepted.** Only a source with `refresh: manual`, or one whose existing snapshot has `origin: manual`, is accepted from the folder. A live source that has a file in the folder is skipped with the reason `live source: file not used`, and it is not saved. Every skip reason is printed to stdout, one line per file. The reason is written to `status.json` only when the source has no complete old row; a complete old row is kept unchanged, as `snapshot-output-rules.py:81-82` already does.
3. **Capture date.** A required `--captured-on YYYY-MM-DD` flag gives `captured_on`. It is checked before any file in the folder is read. A value that is not a real date, or a date later than the run date, exits 2. The check runs even when every file would be skipped. The script never guesses the date. Without the flag, `--manual-folder` exits 2.
4. **No network, same save path.** The folder mode never builds an opener or a request session. Each accepted file goes through `build_manual_outcome` in `snapshot-manual-save.py` (lines 128-149), which the `--from-file` path already uses. The byte rule, the `must_contain` check and the output rules are unchanged. Folder saves never accept a shrink: `--accept-shrink` with `--manual-folder` exits 2. A folder save replaces an existing `origin: manual` file when its checks pass, as `--from-file` does, because `snapshot-output-rules.py:116-118` writes any manual outcome. The parent plan records this inline.
5. **Exclusive modes.** `--manual-folder` cannot be combined with `--from-file`, `--retry-manual`, `--accept-shrink` or `--check-only`. `--captured-on` cannot be used without `--manual-folder`. Each of these exits 2 before any file is read.
6. **Exit codes.** A missing folder, a folder that is not a directory, a bad `--captured-on`, duplicate official ids and an unreadable accepted file all exit 2, and none writes anything. A skipped file is not an error and exits 0.

## Later item, not in this PR

- `--retry-manual` keeps its current behaviour in this PR. It still fetches a `refresh: manual` id live (`scripts/snapshots/snapshot-run.py:162-164` skips `refresh: manual` only when the id is not retried). Refusing `refresh: manual` ids under `--retry-manual` is a separate PR, tracked in the open items. Until it merges, this mode does not change `--retry-manual`.

## Current code on origin/develop

- `scripts/snapshots/fetch-official-pages.py`: flags at lines 27-31; `--from-file` and `--retry-manual` are refused together at lines 44-45; the snapshots-directory check at lines 46-47; the run splits into the `--from-file` path and the live path at lines 157-180; exit 2 for manual errors at lines 166-168; exit 3 for any other error at lines 185-187. The file has 191 lines.
- `scripts/snapshots/snapshot-manual-save.py`: duplicate id refused at lines 59-60; `los_angeles_today` at lines 43-45; `_validate_path` at lines 76-92; `_validate_saved_on` at lines 95-106, whose messages name `SAVED_ON`; `validate_from_file_entries` at lines 109-125; `build_manual_outcome` at lines 128-149, with the byte rule at line 138 and `accept_shrink` defaulting to `False` at line 134; `collect_from_file` at lines 173-196, which gives every unnamed official id a `skipped` outcome with reason `not in this run` (lines 188-196). The file has 196 lines.
- `scripts/snapshots/snapshot-sources.py`: `official_sources` at lines 15-16 treats a source as official unless its `official` field is `false`.
- `data/sources.yaml`: `refresh: manual` on `fda-personal-importation` (line 373) and `edd-unemployment` (line 779). Two sources set `official: false` (lines 968 and 978). No source writes `official: true`, so the default applies.
- `scripts/snapshots/snapshot-output-rules.py`: `publish_decision` spans lines 105-140. A manual outcome is written at lines 116-118. A `skipped` outcome with an existing file is copied at lines 135-136. A complete old status row is kept at lines 81-82, and any other row is rebuilt at lines 83-86.

## Line budget

- `scripts/harness/quality-checks.py:9` sets `MAX_LINES = 199`, and the gate fails above it (lines 43-44).
- `fetch-official-pages.py` is 191 lines today. After this change it must be at most 198 lines.
- The folder logic goes in a new module, `scripts/snapshots/snapshot-manual-folder.py`, which must also stay at most 198 lines.
- If the entry point would exceed 198 lines, the argument assembly for the folder call moves into `snapshot-manual-folder.py`. The refusals stay in `parse_args`.

## What changes

- `--from-file` does not change. Its acceptance rule is still "any official id", which does not meet decision 2. That gap is not part of this PR.
- The entry point adds the two flags, the refusals, the loader name in the existing `mods` tuple and one folder branch placed before the `--from-file` branch.

## Files

- `plans/261231-1800-step1-pr-b2-folder-scan/plan.md` (this file)
- `plans/261231-1800-step1-pr-b2-folder-scan/phase-01-folder-scan.md`
- `plans/261213-1642-san-jose-grounded-chat-mvp/phase-01-collect-official-pages-from-us-server.md` (a dated note on line 164, decision 4 above)
- `scripts/snapshots/fetch-official-pages.py` (flags, refusals, folder branch; edit)
- `scripts/snapshots/snapshot-manual-folder.py` (new; folder scan, captured-on check, duplicate check, acceptance, outcomes)
- `scripts/snapshots/test_fetch_official_pages_manual_folder.py` (new; every case in the phase file)
- `scripts/snapshots/fixtures/fda-personal-importation-folder-page.html` (new; read by the save test; hand-written test data, labelled as such in the PR body)

## Open items

1. Refusing `refresh: manual` ids under `--retry-manual` (a later PR; see above).
2. `official: true` is not written in `data/sources.yaml`. This plan reads decision 1 as "official, which is any source whose `official` field is not `false`", the same rule as `official_sources`. If the owner wants the field written explicitly on every source, that is a data change in a separate PR.

## Status

Not yet reviewed.
