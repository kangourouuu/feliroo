# Phase 01: --manual-folder mode (PR B2 folder scan)

Parent: [plan.md](./plan.md). Decisions 1 to 6 are stated there as decided; this phase gives the work for each. The files and the line budget are in the parent plan, under Files and Line budget.

## Item 1: flags and refusals

- **Files:** `scripts/snapshots/fetch-official-pages.py` in `parse_args` (lines 21-48): add `--manual-folder PATH` (type `_dir_path`) and `--captured-on DATE` next to the flags at lines 27-31. Refusals, each `p.error` so it exits 2: `--manual-folder` with `--check-only`, `--from-file`, `--retry-manual` or `--accept-shrink`; `--manual-folder` without `--captured-on`; `--captured-on` without `--manual-folder`; a `--manual-folder` path that is not a directory (same pattern as the snapshots-directory check at lines 46-47).
- **Red tests:** `scripts/snapshots/test_fetch_official_pages_manual_folder.py`. Each refusal exits 2, writes nothing and makes no request.
- **Mutation check:** delete the `--accept-shrink` refusal; the accept-shrink test must fail. Delete the `--from-file` refusal; the from-file test must fail.
- **Success check:** the CI unittest step passes the new file.

## Item 2: folder scan, names and duplicates

- **Files:** new `scripts/snapshots/snapshot-manual-folder.py`, loaded through the `mods` tuple in `fetch-official-pages.py` (line 142) like the other snapshot modules. It lists only the entries directly in the folder (`os.scandir`, no recursion). An entry that is not a regular file is skipped. Each name is split at the first dot. A name with no dot, or an empty id or extension, is skipped. An id that is not an official source id (`official_sources`, `snapshot-sources.py:15-16`) is skipped. Two or more files giving the same official id raise `ManualSaveError` before any save, so the entry point exits 2 (handler at `fetch-official-pages.py:166-168`). The duplicate check counts every file, not only accepted ones.
- **Red tests:** `scripts/snapshots/test_fetch_official_pages_manual_folder.py`: a folder with `fda-personal-importation.html` and `fda-personal-importation.pdf` exits 2 and writes nothing; a subfolder is not read; a file with no dot is skipped; a file named with an unknown id (`zzz-unknown.html`) is skipped with a reason and the run exits 0.
- **Mutation check:** remove the duplicate check; the duplicate test must fail. Remove the dot split; the save test in Item 5 (`test_folder_saves_fda_personal_importation_html_as_manual`) must fail. The unknown-id test does not catch this mutation, because `zzz-unknown.html` matches no id either way, so it is not the check for the split.
- **Success check:** the CI unittest step passes.

## Item 3: acceptance

- **Files:** `scripts/snapshots/snapshot-manual-folder.py`. A matching official id is accepted only when its source has `refresh: manual`, or its existing snapshot has `origin: manual`. The origin comes from `_old_state` (`scripts/snapshots/fetch-official-pages.py:63-70`, which returns `(origin, body)`). Any other matching source is skipped with the reason `live source: file not used`, and no file is read for it.
- **Red tests:** a file for `fda-personal-importation` (`refresh: manual`) is accepted; a file for a live source with no `origin: manual` snapshot is skipped and its snapshot is not written; a file for a source whose old snapshot has `origin: manual` is accepted.
- **Mutation check:** change the acceptance check to accept every official source; the live-source test must fail.
- **Success check:** the CI unittest step passes.

## Item 4: capture date, checked before any file is read

- **Files:** `scripts/snapshots/snapshot-manual-folder.py` gets a `validate_captured_on(raw, run_date)` that runs before the folder is listed. It uses `DATE_RE` from `snapshot-manual-save.py:13` and `date.fromisoformat`. It does not call `_validate_saved_on` (`snapshot-manual-save.py:95-106`), because that function's messages say `SAVED_ON`. A value that is not a real `YYYY-MM-DD` date raises `ManualSaveError` with a message that names `--captured-on`. So does a date later than the run date (`run_date` comes from `los_angeles_today`, `snapshot-manual-save.py:43-45`, via `fetch-official-pages.py:153`).
- **Red tests:** `2026-02-30` exits 2; `2027-01-30` on run date 2026-12-30 exits 2 with a message that names `--captured-on`, and nothing is written; a future date exits 2 even when every file in the folder would be skipped; a folder with an unreadable accepted file and a bad `--captured-on` reports the `--captured-on` message, which shows the date is checked first; `--captured-on 2026-12-10` on 2026-12-30 gives `captured_on: 2026-12-10` in the saved status row.
- **Mutation check:** move `validate_captured_on` after the folder scan; the bad-date-with-unreadable-file test must fail with the file message. Remove the future-date refusal; the future-date test must fail.
- **Success check:** the CI unittest step passes.

## Item 5: no network, same save path

- **Files:** `scripts/snapshots/fetch-official-pages.py` adds a folder branch inside the inner `try` (lines 154-168), before the `if args.from_file:` branch at line 157, and the live branch at line 169 is skipped when `--manual-folder` is given. The branch never calls `req_m.build_opener` or `RequestSession`. `snapshot-manual-folder.py` builds each accepted file with `build_manual_outcome` (`snapshot-manual-save.py:128-149`) and a `ManualEntry` (`snapshot-manual-save.py:36-40`) whose `saved_on` is `--captured-on`.
- **Red tests:** `test_folder_saves_fda_personal_importation_html_as_manual` copies `scripts/snapshots/fixtures/fda-personal-importation-folder-page.html` into a temporary folder as `fda-personal-importation.html`, runs the folder mode, and asserts `origin: manual`, `captured_on` from the flag, and `fetched_url` equal to `fda-personal-importation.html`. `test_folder_mode_makes_no_network_request` patches `build_opener` and `RequestSession` on the loaded `snapshot_requests` module with `mock.patch.object`, runs a folder save, and asserts neither was called.
- **Mutation check:** add a `req_m.build_opener()` call in the folder branch; the no-request test must fail, because the patched `build_opener` is called.
- **Success check:** the CI unittest step passes.

## Item 6: outputs and status rows

- **Files:** `scripts/snapshots/snapshot-manual-folder.py` returns one outcome per official source, in the same shape as `collect_from_file` (`snapshot-manual-save.py:188-196`): a source with no accepted file gets `skipped` with reason `not in this run`; a live source with a file gets `skipped` with `live source: file not used`. Each skipped file prints one line to stdout before the run writes output. `write_output` (`snapshot-output.py`) and `publish_decision` (`snapshot-output-rules.py:105-140`) stay unchanged. The status row for a skipped source is kept unchanged when its old row is complete (`snapshot-output-rules.py:81-82`), and is rebuilt with the skip reason otherwise (`snapshot-output-rules.py:83-86`).
- **Red tests:** a live source with a complete old row and a file in the folder keeps its row unchanged (`result: saved`, `reason: ""`) and its stdout line is printed; a live source with a file and no complete old row gets a `skipped` row with the reason; two accepted files save, and every other file and status entry is copied through unchanged, `last_checked` included.
- **Mutation check:** in the folder mode, drop unnamed official ids from the outcome list; the copy-through test must fail with exit 3, as the `--from-file` scope test does. Write the reason over a complete old row; the complete-row test must fail.
- **Success check:** the CI unittest step passes.

## Item 7: accept-shrink

- **Files:** `scripts/snapshots/snapshot-manual-folder.py` calls `build_manual_outcome` without `accept_shrink` (its default is `False`, `snapshot-manual-save.py:134`), so a folder save never accepts a shrink. `--accept-shrink` with `--manual-folder` is refused in Item 1.
- **Red tests:** a folder page shorter than the old `origin: manual` snapshot is not saved; the old file is kept with reason `shrink` and the run exits 0; `--accept-shrink fda-personal-importation` with `--manual-folder` exits 2 and writes nothing.
- **Mutation check:** pass `accept_shrink=True` in the folder call; the shrink test must fail.
- **Success check:** the CI unittest step passes.

## Item 8: exit codes

- **Files:** a folder that does not exist or is not a directory is refused in `parse_args` (Item 1). An unreadable accepted file is checked with `_validate_path` (`snapshot-manual-save.py:76-92`) for every accepted file before any outcome is built, and raises `ManualSaveError`, so exit 2 comes from the handler at `fetch-official-pages.py:166-168`. Nothing is written on any exit 2.
- **Red tests:** a missing folder exits 2; a folder path that is a file exits 2; an accepted file without read permission exits 2 and writes nothing; a folder with only skipped files exits 0.
- **Mutation check:** make an unreadable accepted file skip instead of raising; the unreadable-file test must fail.
- **Success check:** the CI unittest step passes.

## Item 9: tests and fixtures

- **Files:** `scripts/snapshots/test_fetch_official_pages_manual_folder.py` (new). If it would exceed 198 lines, split it into two test files by topic, each `test_*.py`. `scripts/snapshots/fixtures/fda-personal-importation-folder-page.html` (new, hand-written test data that contains the phrase `personal importation`; the PR body labels it as hand-written test data, not a saved official page). The CI coverage step already covers `scripts/snapshots/*`.
- **Red tests:** every case above. Tests use temporary folders and fake openers; none uses the network.
- **Success check:** the CI coverage report is at least 80% for `scripts/snapshots/*`.
