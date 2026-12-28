---
trigger: glob
globs: scripts/snapshots/snapshot-store.py, scripts/snapshots/snapshot-output.py, scripts/snapshots/snapshot-issues.py, .gitattributes, plans/261227-1200-publish-snapshots/*.md
---

# Snapshot publish rules

- Write files only through the atomic writers in `snapshot-store.py`. Write `status.json` last. Why: partial writes or updating status early can leave corrupt snapshots or claim a save that never completed.
- A skipped source that has an old status entry keeps that entry unchanged. A skipped source without one takes `origin` and `captured_on` from the old file's front matter. Why: regenerating or blanking skipped entries loses when the saved snapshot was originally captured.
- In `snapshot-issues.py`, reject a malformed status row or sources file with a message and exit 2, never a traceback: a status row that is not an object or whose `result` is not a string such as a list, and a sources file or entry that is not a mapping. Why: an uncaught `TypeError` or `AttributeError` exits 1, the code for a failed `gh` call, so a bad input is mistaken for a GitHub failure.
- Read saved snapshots as bytes decoded as UTF-8, never in text mode, so `\r\n` in extracted text keeps the same stored hash on re-read. Why: text-mode reads turn `\r\n` into `\n`, so an identical page with carriage returns is saved again instead of `unchanged`.
- Keep `data/snapshots/*.md` byte-exact in git by marking it `-text` in `.gitattributes`, so `text=auto` does not rewrite `\r\n` on commit or checkout. Why: a rewritten file hashes differently after checkout, so the next identical fetch is saved again.
- Pass an explicit `--sources-file` from `origin/develop` to `scripts/snapshots/fetch-official-pages.py` (planned requirement alongside its default) and `scripts/snapshots/snapshot-issues.py` in scheduled runs instead of relying on `DEFAULT_SOURCES_PATH` in a pinned checkout. Why: a pinned checkout's sources list goes stale after data PRs merge to `develop`, breaking mirror deletion and `must_contain` checks.
- Keep `/srv/feliroo` and the `--sources-file` input read-only to `snapshot-fetch` while denying `snapshot-fetch` read access to `/etc/feliroo/snapshot-token` and write access to `/srv/feliroo` and `publish-worktree` (planned container requirement). Why: making `/srv/feliroo` unreadable to `snapshot-fetch` breaks `runuser` execution of `fetch-official-pages.py` in both full and `--check-only` runs.
- Pass the one-shot `GH_TOKEN` credential helper to `git clone` as well as `git fetch` and `git push` when bootstrapping an empty checkout of the private repository without embedding credentials in the remote URL or CLI arguments (planned container requirement). Why: an unauthenticated `git clone` on an empty volume fails non-interactively before the first fetch or checkout can run.
- Require `FELIROO_APPROVED_COMMIT` in every documented container invocation including manual `--check-only` commands whenever the wrapper validates `HEAD` against it, and test the missing-variable refusal (planned wrapper requirement). Why: omitting `FELIROO_APPROVED_COMMIT` from a documented command makes the wrapper refuse every manual `--check-only` run.
