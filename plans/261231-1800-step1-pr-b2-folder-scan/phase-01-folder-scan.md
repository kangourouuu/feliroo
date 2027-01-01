# Phase 01: --manual-folder mode (PR B2 folder scan)

Parent: [plan.md](./plan.md). Decisions 1 to 6 are stated there as decided; this phase gives the work for each.

## Item 1: flag and argument rules

- **Files:** `scripts/snapshots/fetch-official-pages.py` (add `--manual-folder PATH` and `--captured-on YYYY-MM-DD` next to the flags at lines 27-31; extend the refusals at lines 33-45: `--manual-folder` with `--check-only`, `--from-file` or `--retry-manual` exits 2; `--manual-folder` without `--captured-on` exits 2; `--captured-on` without `--manual-folder` exits 2).
- **Red tests:** `scripts/snapshots/test_fetch_official_pages_manual_folder.py`. Each refusal above exits 2 and writes nothing, with no request.
- **Mutation check:** delete the `--from-file` refusal; the refusal test must fail.
- **Success check:** the CI unittest step passes the new file.

## Item 2: which files and which sources

- **Files:** new `scripts/snapshots/snapshot-manual-folder.py`, loaded by `_load` like the other snapshot modules. It lists the files directly in the folder (no recursion), splits each name at the first dot, and matches the id exactly against the official sources (`official_sources`, `snapshot-sources.py:15-16`). A name that does not match is skipped with a recorded reason. A matching id is accepted only when its source has `refresh: manual`, or its existing snapshot has `origin: manual` (read through `_old_state`, `fetch-official-pages.py:63-70`). Any other matching source is skipped with reason `live source: file not used`.
- **Why not in the entry point:** `fetch-official-pages.py` is 191 lines now; the limit is 200 (`AGENTS.md`, section 2).
- **Red tests:** `scripts/snapshots/test_fetch_official_pages_manual_folder.py`: a `fda-personal-importation.html` file saves as `origin: manual`; a file named with an unknown id is skipped with a reason and the run exits 0; a file named after a live source is skipped and not saved; a file for a source whose old snapshot has `origin: manual` is accepted; a subfolder is not read; a name with no dot is skipped.
- **Mutation check:** change the `refresh` check to accept every source; the live-source test must fail. Remove the dot split, and the unknown-id test must fail.
- **Success check:** the CI unittest step passes.

## Item 3: capture date

- **Files:** `scripts/snapshots/fetch-official-pages.py` (`--captured-on` parsed in `parse_args`); `scripts/snapshots/snapshot-manual-save.py` `_validate_saved_on` (lines 95-106) is reused for the date check. The error text names `--captured-on`, so the message is clear for this flag.
- **Red tests:** a missing `--captured-on` exits 2; `2026-02-30` exits 2; a date after the run date exits 2 with no write; `--captured-on 2026-12-10` on 2026-12-30 gives `captured_on: 2026-12-10` in the saved status row.
- **Mutation check:** remove the future-date refusal in `_validate_saved_on` (`snapshot-manual-save.py:104-105`); the future-date test must fail.
- **Success check:** the CI unittest step passes.

## Item 4: no network, same save path

- **Files:** `scripts/snapshots/fetch-official-pages.py` (the folder branch runs before the `if not args.from_file:` live branch at line 169 and never calls `req_m.build_opener` or `RequestSession`); `scripts/snapshots/snapshot-manual-folder.py` builds a `ManualEntry` (`snapshot-manual-save.py:36-40`) and calls `build_manual_outcome` (`snapshot-manual-save.py:128-149`) for each accepted file, with `saved_on` set to `--captured-on`.
- **Red tests:** a fake opener that records every call is passed to `main`; after a folder run, it has zero calls. `fetched_url` in the saved row is the file name.
- **Mutation check:** in the folder branch, add a `build_opener` call; the no-request test must fail.
- **Success check:** the CI unittest step passes.

## Item 5: outputs and scope

- **Files:** `scripts/snapshots/snapshot-manual-folder.py` returns one outcome per official source, using the same shape as `collect_from_file` (`snapshot-manual-save.py:188-196`): a source with no accepted file gets `skipped` with reason `not in this run`. `write_output` (`snapshot-output.py`) and `publish_decision` (`snapshot-output-rules.py:105-134`) are unchanged.
- **Skipped files:** a reason for each skipped file is printed to stdout, one line each, before the run writes output. Status rows record the reason only for the source id that was skipped.
- **Red tests:** two accepted files save, every other file and status entry is copied through unchanged, and `last_checked` of the other entries is not touched.
- **Mutation check:** make the folder mode drop unnamed official ids from the outcome list; the copy-through test must fail with exit 3, as the `--from-file` scope test does.
- **Success check:** the CI unittest step passes.

## Item 6: exit codes

- **Files:** `scripts/snapshots/fetch-official-pages.py` (a folder that does not exist or is not a directory is refused in `parse_args` with exit 2, like the snapshots-directory check at lines 46-47); `scripts/snapshots/snapshot-manual-folder.py` reuses `ManualSaveError` from `snapshot-manual-save.py` for an unreadable accepted file (`_validate_path`, lines 76-92) and raises it before any write, so exit 2 comes from the existing handler at lines 166-168.
- **Red tests:** a missing folder exits 2; a folder path that is a file exits 2; an accepted file without read permission exits 2 and writes nothing; a skipped file alone exits 0.
- **Mutation check:** change the unreadable-file `return 2` path to skip the file; the unreadable-file test must fail.
- **Success check:** the CI unittest step passes.

## Item 7: tests and no network

- **Files:** `scripts/snapshots/test_fetch_official_pages_manual_folder.py` (new; a fixture file, if any, is added in this same PR and the PR body says whether it is a saved page or hand-written test data). The CI coverage step includes the new module through `scripts/snapshots/*`.
- **Red tests:** every case above. Tests use temporary folders and fake openers; none uses the network.
- **Success check:** the CI coverage report is at least 80% for `scripts/snapshots/*`.

## Test run before the change

Not applicable to this plan. Nothing in this phase has been written yet.
