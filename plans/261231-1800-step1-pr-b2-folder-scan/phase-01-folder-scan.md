# Phase 01: --manual-folder mode (PR B2 folder scan)

Parent: [plan.md](./plan.md). Decisions 1 to 6 are stated there as decided; this phase gives the work for each. The files and the line budget are in the parent plan, under Files and Line budget.

## Item 1: flags and refusals, in the new module

- **Files:** `scripts/snapshots/snapshot-manual-folder.py` gets two functions. `add_folder_flags(p)` adds `--manual-folder` (type `str`, default `None`) and `--captured-on` (default `None`). `refuse_folder_conflicts(p, args)` calls `p.error` (exit 2) for: `--manual-folder` with `--check-only`, `--from-file`, `--retry-manual` or `--accept-shrink`; `--manual-folder` without `--captured-on`; `--captured-on` without `--manual-folder`; a blank `--manual-folder` value; a `--manual-folder` path that is not a directory. `scripts/snapshots/fetch-official-pages.py` calls `add_folder_flags` in `parse_args` after the flags at lines 27-31, and calls `refuse_folder_conflicts` after the snapshots-directory check at lines 46-47 (see the parent plan's Line budget).
- **Red tests:** `scripts/snapshots/test_fetch_official_pages_manual_folder.py`. Each refusal exits 2, writes nothing and makes no request. A blank folder value exits 2 and does not scan the current directory.
- **Mutation check:** delete the `--accept-shrink` condition in `refuse_folder_conflicts`; the accept-shrink test must fail. Delete the `--from-file` condition; the from-file test must fail.
- **Success check:** the CI unittest step passes the new file.

## Item 2: folder scan, names and duplicates

- **Files:** `scripts/snapshots/snapshot-manual-folder.py` gets `scan_folder(folder, official_ids, man)`, which returns a mapping from official id to file name for the files it accepts. `man` is the manual-save module passed in as a parameter, as `validate_captured_on` receives it (Item 4); the duplicate error is `man.ManualSaveError`, and the module is not imported at the top of `snapshot-manual-folder.py` (see the parent plan's Module imports). It lists only the entries directly in the folder (`os.scandir`, no recursion). An entry that is not a regular file is skipped. The name is split at the first dot into a base and an extension. The extension must be non-empty and contain no dot, and the base must be non-empty. If the base ends in `-browser-page`, that suffix is removed, and the rest is the id. A name that does not have this shape is refused for that file, and a name whose id is not an official source id (`official_sources`, `snapshot-sources.py:15-16`) is skipped. Each refusal and skip prints one reason line to stdout, and neither stops the run. Two or more files giving the same official id raise `ManualSaveError` before any save. The duplicate check counts every file that resolves to an official id, in either form. `fetch-official-pages.py` loads the module through the `mods` tuple at line 142 as `manual-folder`, so the module is available in `main`.
- **Red tests:** `scripts/snapshots/test_fetch_official_pages_manual_folder.py`: a folder with `fda-personal-importation.html` and `fda-personal-importation-browser-page.pdf` exits 2 and writes nothing (the duplicate check covers both forms); a subfolder is not read; `.DS_Store` and a file with no dot are refused with a printed reason, and the run exits 0; a file named with an unknown id (`zzz-unknown.html`) is skipped with a printed reason, and the run exits 0.
- **Mutation check:** remove the duplicate check; the duplicate test must fail. Remove the `-browser-page` suffix removal; the browser-page test in Item 11 (`test_browser_page_files_map_to_their_sources`) must fail. The unknown-id test does not catch this mutation, because `zzz-unknown.html` matches no id either way.
- **Success check:** the CI unittest step passes.

## Item 3: acceptance and the moved old-state reader

- **Files:** `scripts/snapshots/snapshot-manual-folder.py` gets `old_state(store, snaps, sid)`, which is the function `_old_state` at `scripts/snapshots/fetch-official-pages.py:63-70`, moved unchanged. It returns `(origin, body)`. `fetch-official-pages.py` removes its copy (lines 63-72) and calls `fold_m.old_state` in `_collect` (line 93) and in the `--from-file` lambda (line 162). Every matching official id is accepted, whatever its `refresh` mode and existing origin (decision 2). `old_state` is still needed, because the shrink check compares the new text with the old body.
- **Red tests:** a file for `fda-personal-importation` (`refresh: manual`) is accepted; a file for a live source with a complete old `origin: live` snapshot is accepted and saved with `origin: manual`; after that save, `_skip` in `fetch-official-pages.py` returns `origin: manual` for the source (`test_folder_save_blocks_next_live_run`); the `--from-file` tests in the existing scope file still pass, which shows the moved reader behaves the same.
- **Mutation check:** restore an acceptance check that accepts only `refresh: manual` or `origin: manual` sources; the live-source test must fail.
- **Success check:** the CI unittest step passes.

## Item 4: capture date, checked before any file is read

- **Files:** `scripts/snapshots/snapshot-manual-folder.py` gets `validate_captured_on(raw, run_date, man)`, which `collect_folder` calls first, before `scan_folder`. It uses `DATE_RE` from `snapshot-manual-save.py:13` and `date.fromisoformat`, and `man` is the loaded `snapshot_manual_save` module. It does not call `_validate_saved_on` (`snapshot-manual-save.py:95-106`), because that function's messages say `SAVED_ON`. A value that is not a real `YYYY-MM-DD` date raises `ManualSaveError` with a message that names `--captured-on`. So does a date later than the run date (`run_date` comes from `los_angeles_today`, `snapshot-manual-save.py:43-45`, via `fetch-official-pages.py:153`).
- **Red tests:** `2026-02-30` exits 2; `2027-01-30` on run date 2026-12-30 exits 2 with a message that names `--captured-on`, and nothing is written; a future date exits 2 even when every file in the folder would be skipped; a folder with an unreadable accepted file and a bad `--captured-on` reports the `--captured-on` message, which shows the date is checked first; `--captured-on 2026-12-10` on 2026-12-30 gives `captured_on: 2026-12-10` in the saved status row.
- **Mutation check:** move the `validate_captured_on` call in `collect_folder` to after the readability loop over accepted files (the `_validate_path` calls in Item 8). The bad-date-with-unreadable-file test then reports the readability message instead of the `--captured-on` message, so it fails. Moving the call only after `scan_folder` does not fail that test, because the scan reads no file. Remove the future-date refusal; the future-date test must fail.
- **Success check:** the CI unittest step passes.

## Item 5: dispatch from main, no network, same save path

- **Files:** `scripts/snapshots/fetch-official-pages.py` adds one folder branch inside the inner `try` (lines 154-168), placed before `if args.from_file:` at line 157: `if args.manual_folder is not None:` followed by `outcomes = fold_m.collect_folder(args, sources, off, store_m, man_m, day)`. The `if args.from_file:` line stays as it is. The live branch condition at line 169 gains `and args.manual_folder is None`, so the live path never runs in folder mode. The branch never calls `req_m.build_opener` or `RequestSession`. `collect_folder` in `snapshot-manual-folder.py` builds each accepted file with `build_manual_outcome` (`snapshot-manual-save.py:128-149`) and a `ManualEntry` (`snapshot-manual-save.py:36-40`) whose `saved_on` is `--captured-on`.
- **Red tests:** `test_folder_saves_fda_personal_importation_html_as_manual` copies `scripts/snapshots/fixtures/fda-personal-importation-folder-page.html` into a temporary folder as `fda-personal-importation.html`, runs the folder mode, and asserts `origin: manual`, `captured_on` from the flag, and `fetched_url` equal to `fda-personal-importation.html`. `test_folder_mode_makes_no_network_request` patches `build_opener` and `RequestSession` on the loaded `snapshot_requests` module with `mock.patch.object`, runs a folder save, and asserts neither was called.
- **Mutation check:** add a `req_m.build_opener()` call in the folder branch; the no-request test must fail, because the patched `build_opener` is called.
- **Success check:** the CI unittest step passes.

## Item 6: outputs and status rows

- **Files:** `collect_folder` returns one outcome per official source, in the same shape as `collect_from_file` (`snapshot-manual-save.py:188-196`): a source with an accepted file gets a `saved` manual outcome, and a source with no accepted file gets `skipped` with reason `not in this run`. Each refusal and skip prints one line to stdout before the run writes output. `write_output` (`snapshot-output.py`) and `publish_decision` (`snapshot-output-rules.py:105-140`) stay unchanged. The status row for a skipped source is kept unchanged when its old row is complete (`snapshot-output-rules.py:81-82`), and is rebuilt with the skip reason otherwise (`snapshot-output-rules.py:83-86`).
- **Red tests:** a live source with a complete old row and a file in the folder is saved, and its status row shows `origin: manual`; a source with a complete old row and no file in the folder keeps its row unchanged (`result: saved`, `reason: ""`); a refused name prints its reason line; two accepted files save, and every other file and status entry is copied through unchanged, `last_checked` included.
- **Mutation check:** in `collect_folder`, drop unnamed official ids from the outcome list; the copy-through test must fail with exit 3, as the `--from-file` scope test does. Remove the complete-row keep at `snapshot-output-rules.py:81-82`; the unchanged-row test must fail.
- **Success check:** the CI unittest step passes.

## Item 7: accept-shrink

- **Files:** `collect_folder` calls `build_manual_outcome` without `accept_shrink` (its default is `False`, `snapshot-manual-save.py:134`), so a folder save never accepts a shrink. `--accept-shrink` with `--manual-folder` is refused in Item 1.
- **Red tests:** the shrink rule is `len(text) * 2 < len(old_text)` (`scripts/snapshots/snapshot-checks.py:25`), applied to the old text of any origin. A folder page whose text is less than half the old length is not saved: the old file is kept with reason `shrink` and the run exits 0. A folder page of exactly half the old length, which passes the other checks, is saved. `--accept-shrink fda-personal-importation` with `--manual-folder` exits 2 and writes nothing.
- **Mutation check:** pass `accept_shrink=True` in the `collect_folder` call; the shrink test must fail.
- **Success check:** the CI unittest step passes.

## Item 8: exit codes

- **Files:** a folder that does not exist, is not a directory, or is given as a blank value is refused in `refuse_folder_conflicts` (Item 1) with exit 2. An unreadable accepted file is checked with `_validate_path` (`snapshot-manual-save.py:76-92`) for every accepted file before any outcome is built, and raises `ManualSaveError`, so exit 2 comes from the handler at `fetch-official-pages.py:166-168`. Nothing is written on any exit 2.
- **Red tests:** a missing folder exits 2; a folder path that is a file exits 2; a blank folder value exits 2; an accepted file without read permission exits 2 and writes nothing; a folder with only skipped files exits 0.
- **Mutation check:** make an unreadable accepted file skip instead of raising; the unreadable-file test must fail.
- **Success check:** the CI unittest step passes.

## Item 9: tests and fixtures

- **Files:** `scripts/snapshots/test_fetch_official_pages_manual_folder.py` (new, kept at most 198 lines by sharing one set of helpers across its cases). `scripts/snapshots/fixtures/fda-personal-importation-folder-page.html` (new, hand-written test data that contains the phrase `personal importation`; the PR body labels it as hand-written test data, not a saved official page). The two browser-page fixtures in Item 11. The CI coverage step already covers `scripts/snapshots/*`.
- **Red tests:** every case above. Tests use temporary folders and fake openers; none uses the network.
- **Success check:** the CI coverage report is at least 80% for `scripts/snapshots/*`.

## Item 10: exit 3 when the folder module cannot load

- **Files:** `scripts/snapshots/test_fetch_official_pages_manual_folder.py`, test `test_check_only_exits_3_when_folder_module_cannot_load`. The test sets `sys.modules["snapshot_manual_folder"]` to `None` inside `mock.patch.dict(sys.modules, ...)`, so `_load` raises `ModuleNotFoundError` (`scripts/snapshots/fetch-official-pages.py:53-54`). It runs `main(["--check-only"])` with a fake opener and asserts that the return value is 3, that nothing is written, and that stderr is `error: ModuleNotFoundError: snapshot_manual_folder`.
- **Red tests:** this case. It returns 3 only because `args = parse_args(argv)` is the first statement inside the try (`fetch-official-pages.py:139`).
- **Mutation check:** move `args = parse_args(argv)` back above `try:` (`fetch-official-pages.py:138`). The `ModuleNotFoundError` then escapes `main`, so the process exits 1 instead of 3, and the test fails because `main` does not return 3.
- **Success check:** the CI unittest step passes.

## Item 11: browser-page names, with the two attached pages

- **Files:** `scripts/snapshots/fixtures/ecfr-8-265-1-browser-page.html` and `scripts/snapshots/fixtures/fr-public-charge-2026-browser-page.html` (new; the two attached saved pages, copied byte for byte; the PR body labels both as saved official pages, not hand-written data). Both are read by the test in `scripts/snapshots/test_fetch_official_pages_manual_folder.py`.
- **Red tests:** `test_browser_page_files_map_to_their_sources` copies both fixtures into a temporary folder under their own names, calls `scan_folder` with the official ids from `data/sources.yaml`, and asserts the result is exactly `{"ecfr-8-265-1": "ecfr-8-265-1-browser-page.html", "fr-public-charge-2026": "fr-public-charge-2026-browser-page.html"}`, with no refusal or skip line for either file.
- **Mutation check:** remove the `-browser-page` suffix removal in `scan_folder`. The ids become `ecfr-8-265-1-browser-page` and `fr-public-charge-2026-browser-page`, which match no source, so the mapping differs and the test fails.
- **Success check:** the CI unittest step passes.
