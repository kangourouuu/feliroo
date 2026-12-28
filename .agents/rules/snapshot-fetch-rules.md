---
trigger: glob
globs: scripts/snapshots/fetch-official-pages.py, scripts/snapshots/snapshot-requests.py, scripts/snapshots/snapshot-robots.py, scripts/snapshots/snapshot-run.py, scripts/snapshots/snapshot-sources.py, scripts/snapshots/snapshot-checks.py
---

# Snapshot fetch rules

- Skip a source with `official: false` and a source with `refresh: manual` before any network request is made. Why: fetching unofficial or manual sources wastes traffic and risks overwriting curated snapshots with unapproved content.
- Choose the extractor from the source's requested fetch URL, never from the URL reached after a redirect. Why: a redirected URL could trigger the wrong extractor or route an HTML page through an API parser.
- A missing eCFR title fails that source before any request is made. Why: requesting an unresolved `{ecfr_date}` URL sends a bogus request and obscures the missing title metadata.
- A session error, a non-200 status, a `must_contain` miss and a shrink each keep the old file and record the reason. Why: overwriting a good snapshot with an error page or truncated fetch destroys verified source quotes.
- Save `fetched_url` as the URL finally read, including after a redirect. Why: recording only the initial URL hides where the captured text actually came from after a redirect.
- Record any network or protocol failure (including `http.client.HTTPException`, `EOFError`, `ValueError` and `OverflowError`) as a reason instead of raising, skipping the host for the run without re-reading `robots.txt` on a robots failure and returning a reason from `fetch_ecfr_titles`. Why: an uncaught failure in one host aborts the entire refresh run or hammers a failing server repeatedly.
- Record an unparseable redirect `Location` as a failure on both page and `robots.txt` hops so `fetch` never raises on malformed redirects. Why: an uncaught exception on a malformed redirect would stop the whole fetch instead of recording a failure for that hop.
- Decode `robots.txt` with `utf-8-sig` so a leading byte-order mark does not hide the first `User-agent` group. Why: a leading byte-order mark would hide the first User-agent group, so that group's crawl rules would be silently missed.
- Key `robots.txt`, rate-limit and redirect checks by scheme, host and effective port so default ports such as `:443` share the same host key. Why: splitting keys for explicit default ports bypasses robots rules, rate limits, and redirect checks.
- A host must be skipped with a recorded reason, without re-reading `robots.txt`, whenever `Crawl-delay` is not a usable number or exceeds `MAX_CRAWL_DELAY`. Why: invalid or huge crawl delays otherwise crash parsing, stall the refresh run, or ignore host pacing limits.
- When a change fixes a defect in `snapshot-*.py`, name the PR that introduced it on the `Corrects a defect from PR` line, found with `git blame` on the base branch. Why: `scripts/harness/pr-measures.py` counts a defect only against the PR named on that line, so `none` hides it from that PR's count.
- Load runtime environment data such as `ZoneInfo("America/Los_Angeles")` inside the command's `try` block rather than at module import time so missing system data returns exit 3 instead of crashing before argument checks, and test that exit-3 path. Why: import-time failures bypass argument validation and the run-level error handler, exiting with code 1 instead of the documented exit 3.
- Default optional CLI path overrides such as `--sources-file` (planned requirement on `scripts/snapshots/fetch-official-pages.py`) to `None` in `parse_args` and resolve `args.sources_file or sources_path` in `main`. Why: defaulting the CLI flag to `DEFAULT_SOURCES_PATH` overrides test-injected `sources_path` values and reads the live repository `data/sources.yaml`.
