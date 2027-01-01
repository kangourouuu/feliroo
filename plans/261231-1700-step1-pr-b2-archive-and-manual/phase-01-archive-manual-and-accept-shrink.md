# Phase 01: archive fallback, manual saves and --accept-shrink (PR B2)

Parent: [plan.md](./plan.md). Source requirements: [phase-01 of the MVP plan](../261213-1642-san-jose-grounded-chat-mvp/phase-01-collect-official-pages-from-us-server.md), sections "Decisions", "Requirements", "Steps" (item 4, PR B2) and "Test cases" (PR B2).

## B2 requirements, restated

- **Archive URL.** A source with `archive_copy` and a live refusal is requested at `https://web.archive.org/web/<archive_copy as YYYYMMDD>id_/<url>`, with the same robots.txt, agent and delay rules as live pages. `id_` returns the page without the Wayback toolbar.
- **`captured_on` from the capture.** It is the date in the 14-digit timestamp of the final URL. A missing timestamp, or a date that differs from `archive_copy`, is rejected and recorded.
- **Archive fallback.** Used only when live is refused: non-200 status, robots.txt disallow or skip, request failure or timeout, a disallowed or non-https redirect hop, more than 5 hops, an error caught for the source, empty text, or a `must_contain` miss. A page that only shrank is not refused and the archive is not tried. An archive result never replaces a `live` or `manual` file. Under `--retry-manual` the archive is not tried (plan.md open item 2).
- **`--from-file ID PATH SAVED_ON`** (repeatable). Reads the file only, with no request of any kind. Byte rule only: PDF when the bytes start with `%PDF-`, HTML otherwise. Runs the B1 checks. Saves `origin: manual`, `captured_on = SAVED_ON`, `fetched_url` = the file name, no `ecfr_date`. `SAVED_ON` is required, is `YYYY-MM-DD`, and may not be later than the run date.
- **`--retry-manual ID ...`.** Fetches the named sources live. Replaces a manual file only after the checks pass. Owner decisions in [plan.md](./plan.md#open-items): a `refresh: manual` id must be refused (open item 1), and a refused live fetch keeps the current copy with no archive attempt (open item 2). Those two decisions change this bullet.
- **`--accept-shrink ID ...`.** Lifts only the shrink check, only for the named ids. Never lifts `must_contain`.
- **Scope.** A run with `--from-file` or `--retry-manual` acts only on the named ids, requests nothing for the others, and copies every other file and status entry through unchanged, `last_checked` included.
- **Exit codes.** 2 for an unknown id, an id of an `official: false` source, a bad `SAVED_ON`, or a bad path; nothing is written. 3 for any unexpected run-level error in every mode. 1 only in `--check-only`, when a source's last attempt (live or archive) fails `must_contain`.
- **Coverage and tests.** `coverage==7.18.0`, `--fail-under=80` on `scripts/snapshots/*`. Tests make no network call: `urlopen` and `socket` are patched to raise.

## Item 1: archive URL and capture date

- **Files:** `scripts/snapshots/snapshot-archive.py` (`archive_url` lines 22-26, `capture_date` lines 29-45); `scripts/snapshots/snapshot-run.py` (`_attempt_archive` lines 115-145, the archive URL built from `source["url"]` on line 128, `capture_date` on line 130).
- **Red tests:** `scripts/snapshots/test_snapshot_archive.py`. Cases: `archive_copy: 2025-08-27` gives `https://web.archive.org/web/20250827id_/<url>`; final timestamp `20250827123456` gives `captured_on: 2025-08-27`; `20250901000000` and a URL with no timestamp are rejected.
- **Mutation check:** delete the `captured != expected` line (`snapshot-archive.py:43-44`) in a temporary copy; `test_snapshot_archive.py` must fail. Delete the host check (`:34-35`); the same file must fail.
- **Success check:** the CI unittest step (`harness-checks.yml:36`) passes these cases.
- **Status on develop:** met. The URL and the date check are implemented as specified.

## Item 2: archive fallback

- **Files:** `scripts/snapshots/snapshot-run.py` (`_attempt_live` lines 67-112: a shrink returns at 106-107 with no archive; empty text and `must_contain` misses fall through at 108 and 110-112; `fetch_source_outcome` lines 175-188 calls the archive); `scripts/snapshots/snapshot-requests.py` (`USER_AGENT = "feliroo"` line 17; `fetch` lines 159-170 checks https, robots.txt and disallow for each hop, including `web.archive.org`); `scripts/snapshots/snapshot-output-rules.py` (`publish_decision` lines 121-125: an archive result is written only over an `archive` file or no file, otherwise copied as `kept`).
- **Red tests:** `scripts/snapshots/test_fetch_official_pages_archive_and_precedence.py` (each live refusal leads to the archive and is saved as `origin: archive`; an allowed redirect to another host is followed and does not trigger the archive; a shrink does not; the archive request sends `User-Agent: feliroo` and reads web.archive.org robots.txt first; an archive result never replaces a live or manual file). `scripts/snapshots/test_fetch_official_pages_archive_check_only.py` (`--check-only` with a failing live page and a passing archive gives exit 0).
- **Mutation check:** change `if problem == "shrink"` (`snapshot-run.py:106`) to fall through; the shrink test in the precedence file must fail. Remove the `old_origin in ("live", "manual")` test (`snapshot-output-rules.py:122`); the precedence test must fail.
- **Success check:** the CI unittest step passes.
- **Status on develop:** met for the requirement text. The retry case is decided in [plan.md](./plan.md#open-items) open item 2: `fetch_source_outcome` skips the archive under `--retry-manual` (`snapshot-run.py:177-179`), which is the owner's decision.

## Item 3: `--from-file`

- **Files:** `scripts/snapshots/fetch-official-pages.py` (flag definition lines 27-29; `main` lines 157-168); `scripts/snapshots/snapshot-manual-save.py` (`validate_from_file_entries` lines 109-125; `_validate_path` lines 76-92; `_validate_saved_on` lines 95-106, future date refused at 104-105; `build_manual_outcome` lines 128-149, byte rule at 138; `collect_from_file` lines 173-196); `scripts/snapshots/snapshot-extractors.py` (`choose_extractor` lines 34-41 gives JSON or XML only when a URL is passed, so `extract_by_bytes` with no URL gives PDF or HTML; `extract_by_bytes` lines 136-140, title gate at 138-139).
- **Red tests:** `scripts/snapshots/test_fetch_official_pages_scope_and_manual.py` (the `--from-file` PDF with no Content-Type goes to the PDF path; the two browser-page fixtures `ecfr-8-265-1-browser-page.html` and `fr-public-charge-2026-browser-page.html` save as `origin: manual` through the HTML path, the eCFR one with no `ecfr_date`; the fake opener records no request; `SAVED_ON 2026-12-10` on 2026-12-30 gives `captured_on: 2026-12-10`; missing, malformed or future `SAVED_ON` exits 2 and writes nothing). `scripts/snapshots/test_snapshot_manual_save.py`.
- **Mutation check:** replace `extract_by_bytes` with a JSON-aware extractor and the Federal Register fixture `fr-public-charge-2026-browser-page.html` must fail (checked in a temporary copy by routing the manual extractor through `extract_content` with the source's fetch URL; `test_from_file_saves_browser_fixtures_and_pdf_as_manual_without_requests` at `scripts/snapshots/test_fetch_official_pages_scope_and_manual.py:74-91` then errors, and the eCFR page still extracts); remove the `saved_on > run_date` check (`snapshot-manual-save.py:104-105`) and the future-date case must fail.
- **Success check:** the CI unittest step passes.
- **Status on develop:** met. Two fixtures exist under `scripts/snapshots/fixtures/`, read by the scope test.

## Item 4: `--retry-manual`

- **Files:** `scripts/snapshots/fetch-official-pages.py` (flag line 31; `_skip` lines 76-77 skips every id not named; `_collect` lines 94-98 requests titles only for a named eCFR source); `scripts/snapshots/snapshot-run.py` (`retry` line 162, live fetch with `replace_manual=retry` line 173, archive skipped on retry line 178); `scripts/snapshots/snapshot-output-rules.py` (manual file kept unless `replace_manual`, lines 126-128).
- **Red tests:** `scripts/snapshots/test_fetch_official_pages_retry_manual.py` (requests only the named host; replaces the manual file only after the checks pass; copies everything else through). `scripts/snapshots/test_snapshot_retry_manual_direct.py` (a non-empty `retry_manual_ids` with an unnamed `refresh: manual` or `archive_copy` source is not retried; a non-retry live save does not replace an old `origin: manual` file).
- **Mutation check:** make `replace_manual` always false (`snapshot-run.py:173`); the manual-replacement test must fail. Change `retry = sid in retry_manual_ids` to `retry = bool(retry_manual_ids)`; the direct test must fail.
- **Success check:** the CI unittest step passes.
- **Status on develop:** met for the flag and the replacement rule. Both owner decisions are recorded in [plan.md](./plan.md#open-items). Decision 2 (no archive attempt under retry, `snapshot-run.py:178`) matches the code. Decision 1 does not yet match it: `snapshot-run.py:163` still fetches a `refresh: manual` id live under `--retry-manual`, and the change that refuses it is a later PR.

## Item 5: `--accept-shrink`

- **Files:** `scripts/snapshots/fetch-official-pages.py` (flag line 30; ids validated in `main` line 155); `scripts/snapshots/snapshot-manual-save.py` (`validate_accept_shrink_ids` lines 70-73; `build_manual_outcome` line 139 drops the old text when accepted); `scripts/snapshots/snapshot-run.py` (`old = None if sid in accept_shrink_ids` line 87 and the archive line 134); `scripts/snapshots/snapshot-checks.py` (`check_text` lines 20-25: the empty and `must_contain` checks run before the shrink check, so `must_contain` is never lifted).
- **Red tests:** `scripts/snapshots/test_fetch_official_pages_accept_shrink.py` (two shrunk sources with `--accept-shrink` naming one: the named one is saved, the other is kept; a named source that fails `must_contain` is still rejected).
- **Mutation check:** delete `if sid in accept_shrink_ids` on line 87 (use the full old text); the accept-shrink test must fail. Move the `must_contain` check after the shrink check; a test with a shrunk, phrase-failing page must fail.
- **Success check:** the CI unittest step passes.
- **Status on develop:** met.

## Item 6: scope of a manual run

- **Files:** `scripts/snapshots/fetch-official-pages.py`: `_skip` (lines 76-77) returns `"not in this run"` for every unnamed id, but only when `--retry-manual` names ids (`retry_manual_ids` is not empty), and `_collect` builds the `skipped` outcome from it (lines 102-105). A `--from-file` run never calls `_collect`; `main` branches at line 169 (`if not args.from_file:`). Its scope comes from `scripts/snapshots/snapshot-manual-save.py:187-196`: `collect_from_file` gives each official id that was not named a `skipped` outcome with the reason `"not in this run"` (lines 189-194); `scripts/snapshots/snapshot-output-rules.py` (skipped with an old file is copied, lines 135-136; a complete old status entry is kept unchanged, lines 81-82, so `last_checked` is not touched); `scripts/snapshots/snapshot-output.py` (`_publish_one` lines 40-71, `write_output` lines 74-92, status written last).
- **Red tests:** `scripts/snapshots/test_fetch_official_pages_scope_and_manual.py` (two `--from-file` entries send no request, save both, and copy every other file and entry through byte for byte); `scripts/snapshots/test_fetch_official_pages_output_folder.py`.
- **Mutation check:** (1) For `--retry-manual`, change `_skip` (lines 76-77) to return `None` for unnamed ids; `scripts/snapshots/test_fetch_official_pages_retry_manual.py:95` must fail, because it asserts that only the named host is requested. (2) For `--from-file`, change `collect_from_file` (`scripts/snapshots/snapshot-manual-save.py:187-196`) so unnamed ids get no `skipped` outcome, for example by returning only the built outcomes; `scripts/snapshots/test_fetch_official_pages_scope_and_manual.py`, test `test_from_file_scope_copies_other_files_and_handles_missing_old_status` (line 115), must fail at line 129 with exit code 3 instead of 0 (checked in a temporary copy: `snapshot-output.py:87` raises `KeyError` for the unnamed source, and `fetch-official-pages.py:185-187` returns 3), so the rows asserted at lines 136-138 are not reached. (3) Remove the `all(key in old ...)` guard at `snapshot-output-rules.py:81` (checked in a temporary copy): `scripts/snapshots/test_fetch_official_pages_output_folder.py:191-194` (`test_skipped_source_without_old_status_uses_old_file_front_matter`) errors with `KeyError: 'last_checked'` at `snapshot-output-rules.py:82`, and `test_fetch_official_pages_scope_and_manual.py:129` (in `test_from_file_scope_copies_other_files_and_handles_missing_old_status`) fails with exit code 3 instead of 0.
- **Success check:** the CI unittest step passes.
- **Status on develop:** met.

## Item 7: exit codes and dates

- **Files:** `scripts/snapshots/fetch-official-pages.py` (`main` lines 138-187: `check_output_dir` exit 2 at 147-151; manual errors exit 2 at 166-168; any other exception exit 3 at 185-187; `los_angeles_today` called inside the try at line 153); `scripts/snapshots/snapshot-manual-save.py` (`los_angeles_today` lines 43-45 uses `America/Los_Angeles`, loaded lazily).
- **Red tests:** `scripts/snapshots/test_fetch_official_pages_scope_and_manual.py:152-163` (bad `--from-file` entries: empty, malformed or future date, unknown or non-official id, duplicate id, missing file or a directory; each exits 2 with no request and no write), `scripts/snapshots/test_fetch_official_pages_accept_shrink.py:169-185` (bad `--accept-shrink` values, including an unknown id with `--from-file`; each exits 2 with no request and no write), `scripts/snapshots/test_fetch_official_pages_retry_manual.py:188-196` (bad `--retry-manual` values and the duplicate-id case; each exits 2 with no request and no write), `scripts/snapshots/test_fetch_official_pages_archive_check_only.py:73-92` (`--check-only` exits 1 only when the last attempt fails `must_contain`; this guards the exit 1 rule, not line 168).
- **Mutation check:** change `return 2` at line 168 to `return 3`; the bad-input test must fail on the exit code. Checked in a temporary copy: `test_fetch_official_pages_scope_and_manual.py:163`, `test_fetch_official_pages_accept_shrink.py:184` and `test_fetch_official_pages_retry_manual.py:195` fail, and the archive check-only file does not. Remove the `except Exception` at line 185; the tests must fail. Checked in a temporary copy, with the handler narrowed to `except SystemExit` because deleting it leaves a `try` without `except`: `scripts/snapshots/test_fetch_official_pages_full_run_errors.py:66-91` and `scripts/snapshots/test_fetch_official_pages_check_only_and_errors.py:157-196` (both `test_missing_packages_tz_unreadable_sources_and_write_error_exit_three`, which exit 3 for missing packages, an unreadable timezone and a write error) and `scripts/snapshots/test_fetch_official_pages_sources_flag.py:86-111` (`test_missing_sources_file_exits_3`) each error out instead of exiting 3.
- **Success check:** the CI unittest step passes.
- **Status on develop:** met.

## Item 8: coverage and no network

- **Files:** `.github/workflows/harness-checks.yml` (lines 34-44: `coverage==7.18.0`, `coverage run -m unittest discover -s scripts/snapshots -p "test_*.py"`, `coverage report --fail-under=80 --include="scripts/snapshots/*"`); `scripts/snapshots/test_no_network.py` (class `NoNetworkTests`, lines 15-71: patches `urlopen` and `socket`, passes a fake opener to every run through `kw` (lines 48-50), and runs a full run, an archive run and a `--from-file` run).
- **Red tests:** `test_no_network.py` itself. Any network call fails the test.
- **Mutation check:** remove `--fail-under=80` from line 44 in a temporary copy of the workflow; `scripts/harness/test_harness_checks_workflow.py` (the `--fail-under=80 --include=` assertion, line 139) must fail. Mutation for the no-network test: in `scripts/snapshots/fetch-official-pages.py:170`, make the fetcher ignore the given opener (always `req_m.build_opener()`); `scripts/snapshots/test_no_network.py:68` must fail at its assertion `assertEqual(("archive", "manual"), ...)`, because with the mutation the archive run is not saved as `archive`. Removing the patches is not a valid mutation, because every run in that test already gets the fake opener.
- **Success check:** the CI coverage report step prints at least 80% for `scripts/snapshots/*`.
- **Status on develop:** met in the workflow. Line coverage is read from the CI run named in the PR body.

## Open items (not met, or not settled)

1. `--retry-manual` still fetches `refresh: manual` sources live (`snapshot-run.py:163`). Owner decision 1 requires refusing them; the code change is a later PR (see plan.md, open item 1).
2. `--retry-manual` skips the archive (`snapshot-run.py:177-179`). This is owner decision 2 (see plan.md, open item 2); the code matches it.
3. `plans/261213-1642-san-jose-grounded-chat-mvp/phase-01-collect-official-pages-from-us-server.md` still shows B2 as open (Todo, line 178).
