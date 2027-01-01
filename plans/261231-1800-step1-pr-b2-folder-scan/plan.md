---
title: "Step 1 PR B2 folder scan: save raw pages from a folder without a live fetch"
description: "Plan for a --manual-folder mode of the official-page fetcher: the owner drops saved HTML or PDF pages into a folder and the script saves them through the existing manual save path"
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

The files this work needs are listed under Files. The decisions are recorded in this plan itself, under Decisions. The code that each decision touches is on `origin/develop`, and the line numbers below were read from there.

## Decisions

1. **Folder and file names.** `--manual-folder PATH` reads each regular file directly inside `PATH`. It does not recurse. A file name must be `<source-id>.<ext>` or `<source-id>-browser-page.<ext>`, where `<ext>` is one extension with no dot. The id is the part before the first dot, with a `-browser-page` suffix removed, and it must match exactly an official source in `data/sources.yaml`. A name of neither form is refused for that file only: it is not saved, and a reason is printed. A name of either form whose id matches no official source is skipped with a reason. `.DS_Store` is a name of neither form, so it gets the same printed reason. The folder is never refused for these names, and the run exits 0. If two files give the same official id, in either form, the whole folder is refused with exit 2 before any save, as `--from-file` refuses a duplicate id (`scripts/snapshots/snapshot-manual-save.py:59-60`).
2. **Which sources are accepted.** Owner decision A, 2027-01-01: every source whose `official` field is not `false` is accepted from the folder, whatever its `refresh` mode and whatever its existing origin. A source with no file in the folder gets the reason `not in this run`. Every skip and refusal reason is printed to stdout, one line per file. A complete old status row for a skipped source is kept unchanged, as `snapshot-output-rules.py:81-82` already does.
3. **Capture date.** A required `--captured-on YYYY-MM-DD` flag gives `captured_on`. It is checked before any file in the folder is read. A value that is not a real date, or a date later than the run date, exits 2. The check runs even when every file would be skipped. The script never guesses the date. Without the flag, `--manual-folder` exits 2.
4. **No network, same save path.** The folder mode never builds an opener or a request session. Each accepted file goes through `build_manual_outcome` in `snapshot-manual-save.py` (lines 128-149), which the `--from-file` path already uses. The byte rule, the `must_contain` check and the output rules are unchanged. Folder saves never accept a shrink: `--accept-shrink` with `--manual-folder` exits 2. A folder save replaces the existing file, of any origin, when its checks pass, because `snapshot-output-rules.py:116-118` writes any manual outcome. The parent plan's dated note on its B2 bullet records this, with the reason.
   **Known effect (owner decision A, 2027-01-01).** A folder save sets the source's origin to `manual`. From then on a normal run skips that source before any request, with the reason `origin: manual`. `_skip` in `scripts/snapshots/fetch-official-pages.py` (lines 78-80) returns that reason, and `_collect` records it as a skipped outcome with no fetch (lines 102-105). Only a `--retry-manual` run lifts the skip, because `_skip` returns no reason for a retried id (lines 76-77). The source is then fetched live, and a passing live fetch replaces the manual file and sets `origin: live` (`snapshot-run.py:173`, `snapshot-output-rules.py:126`). A refused live fetch under `--retry-manual` keeps the file and its `origin: manual`, so the skip stays. A later `--from-file` or folder save writes the file but keeps `origin: manual`, so it does not lift the skip. Open item 3 records that the owner's intent differs from this.
5. **Exclusive modes.** `--manual-folder` cannot be combined with `--from-file`, `--retry-manual`, `--accept-shrink` or `--check-only`. `--captured-on` cannot be used without `--manual-folder`. Each of these exits 2 before any file is read.
6. **Exit codes.** A missing folder, a folder that is not a directory, a blank folder path, a bad `--captured-on`, duplicate official ids and an unreadable accepted file all exit 2, and none writes anything. A skipped file is not an error and exits 0.

## Later item, not in this PR

- `--retry-manual` keeps its current behaviour in this PR. It still fetches a `refresh: manual` id live (`scripts/snapshots/snapshot-run.py:162-164` skips `refresh: manual` only when the id is not retried). Refusing `refresh: manual` ids under `--retry-manual` is a separate PR, tracked in the open items. Until it merges, this mode does not change `--retry-manual`.

## Current code on origin/develop

- `scripts/snapshots/fetch-official-pages.py`: flags at lines 27-31; the parse is at line 32; `--from-file` and `--retry-manual` are refused together at lines 44-45; the snapshots-directory check at lines 46-47; `_old_state` at lines 63-72 (the function and its two trailing blank lines); `_collect` reads the old state at line 93; the run splits into the `--from-file` path and the live path at lines 157-180; the `--from-file` lambda reads the old state at line 162; exit 2 for manual errors at lines 166-168; exit 3 for any other error at lines 185-187. The file has 191 lines.
- `scripts/snapshots/snapshot-manual-save.py`: duplicate id refused at lines 59-60; `los_angeles_today` at lines 43-45; `_validate_path` at lines 76-92; `_validate_saved_on` at lines 95-106, whose messages name `SAVED_ON`; `validate_from_file_entries` at lines 109-125; `build_manual_outcome` at lines 128-149, with the byte rule at line 138 and `accept_shrink` defaulting to `False` at line 134; `collect_from_file` at lines 173-196, which gives every unnamed official id a `skipped` outcome with reason `not in this run` (lines 188-196). The file has 196 lines.
- `scripts/snapshots/snapshot-sources.py`: `official_sources` at lines 15-16 treats a source as official unless its `official` field is `false`.
- `data/sources.yaml`: `refresh: manual` on `fda-personal-importation` (line 373) and `edd-unemployment` (line 779). Two sources set `official: false` (lines 968 and 978). No source writes `official: true`, so the default applies.
- `scripts/snapshots/snapshot-output-rules.py`: `publish_decision` spans lines 105-140. A manual outcome is written at lines 116-118. A `skipped` outcome with an existing file is copied at lines 135-136. A complete old status row is kept at lines 81-82, and any other row is rebuilt at lines 83-86.

## Line budget

- `scripts/harness/quality-checks.py:9` sets `MAX_LINES = 199`, and the gate fails above it (lines 43-44).
- `fetch-official-pages.py` is 191 lines today. The planned count after this change is 185 lines, and the rule is at most 198.
- The change, line by line:
  - Remove `_old_state` (lines 63-72, 10 lines). It moves to the new module as `old_state`, unchanged.
  - In `parse_args`, after the flags at line 31: one line that loads the new module and calls `add_folder_flags(p)`. After the snapshots-directory check at lines 46-47: one line that calls `refuse_folder_conflicts(p, args)`. That is 2 lines.
  - In `_collect`, the `mods` tuple gains the module as a fourth element, and `_old_state` is called as `fold_m.old_state`. Line count unchanged.
  - In `main`, the `mods` tuple and its unpacking gain `manual-folder`. Line count unchanged.
  - In `main`, the folder branch is two lines (an `if` and one dispatch call to `collect_folder`), placed before `if args.from_file:`. The live branch condition gains `and args.manual_folder is None`. That is 2 lines.
  - Net: 191 - 10 + 2 + 2 = 185.
- `snapshot-manual-folder.py` is a new module, and it must stay at most 198 lines.

## Module imports

- `snapshot-manual-folder.py` imports only the standard library at module top. It does not import `snapshot-manual-save.py` or any required package.
- The manual-save module is passed in as a parameter named `man`: `validate_captured_on`, `scan_folder` and `collect_folder` each receive it.
- `parse_args` loads the folder module, and `main` calls `parse_args` inside its try block, as the first statement, so a load failure exits 3 in every mode, `--check-only` included. The change moves `args = parse_args(argv)` from before the `try:` (`fetch-official-pages.py:138`) to the first line of the try (line 139). The line count does not change.
- A missing required package fails when `main` imports the packages (`fetch-official-pages.py:140-141`) and loads the manual-save module through `mods` (lines 142-145). All of these are inside the try, so the run exits 3.

## What changes

- The flags, their refusals and the folder logic live in `scripts/snapshots/snapshot-manual-folder.py`. The entry point keeps only the two parse calls and one dispatch call in `main`.
- `--from-file` does not change. Its acceptance rule is "any official id", the same rule as decision 2.

## Files

- `plans/261231-1800-step1-pr-b2-folder-scan/plan.md` (this file)
- `plans/261231-1800-step1-pr-b2-folder-scan/phase-01-folder-scan.md`
- `plans/261213-1642-san-jose-grounded-chat-mvp/phase-01-collect-official-pages-from-us-server.md` (dated notes on lines 84 and 165 for decision 4 above, and on line 141 for the module load order in Module imports)
- `scripts/snapshots/fetch-official-pages.py` (edit: two parse calls, one dispatch call, `_old_state` removed, `fold_m` threaded through `_collect`)
- `scripts/snapshots/snapshot-manual-folder.py` (new: `add_folder_flags`, `refuse_folder_conflicts`, `old_state`, `validate_captured_on`, folder scan, acceptance, `collect_folder`)
- `scripts/snapshots/test_fetch_official_pages_manual_folder.py` (new; every case in the phase file, kept at most 198 lines)
- `scripts/snapshots/fixtures/fda-personal-importation-folder-page.html` (new; read by the save test; hand-written test data, labelled as such in the PR body)
- `scripts/snapshots/fixtures/ecfr-8-265-1-browser-page.html` (new; a real saved eCFR page, the attached file, 72 KB; read by the browser-page name test; labelled as a saved official page in the PR body)
- `scripts/snapshots/fixtures/fr-public-charge-2026-browser-page.html` (new; a real saved Federal Register page, the attached file, 1.6 MB; read by the browser-page name test; labelled as a saved official page in the PR body)

## Open items

1. Refusing `refresh: manual` ids under `--retry-manual` (a later PR; see above).
2. `official: true` is not written in `data/sources.yaml`. This plan reads decision 1 as "official, which is any source whose `official` field is not `false`", the same rule as `official_sources`. If the owner wants the field written explicitly on every source, that is a data change in a separate PR.
3. **Owner intent not in the code (2027-01-01).** Owner decision A says a normal run still tries the live site first for a folder-saved source, and keeps the saved copy when the live fetch is refused. The code does not do this: `_skip` returns `origin: manual` before any request (`scripts/snapshots/fetch-official-pages.py:78-80`, recorded as a skipped outcome at lines 102-105). This plan describes the code and does not change `_skip`. Before the implementation PR, the owner decides between keeping the skip, where only `--retry-manual` lifts it, and changing `_skip` so a normal run tries the live site first.
