---
title: "Step 1 PR B2: archive fallback, manual saves and --accept-shrink"
description: "Plan for the B2 part of the official-page fetcher, checked line by line against scripts/snapshots/ on origin/develop, with the unmet points left open"
status: "plan written, not yet reviewed; the B2 code is already on develop (PRs #47, #50, #53 to #56)"
priority: P1
effort: "to be set by the owner"
branch: chore/mvp-step1-b2-plan
tags: [snapshots, step-1, archive, manual-save]
blockedBy: []
blocks: ["Step 1b publishing is already merged; B2 gaps below do not block it unless the owner says so"]
created: 2026-12-31
---

# Step 1 PR B2: archive fallback, manual saves and --accept-shrink

Parent plan: [MVP plan](../261213-1642-san-jose-grounded-chat-mvp/plan.md), Step 1. Requirements and owner decisions: [phase-01](../261213-1642-san-jose-grounded-chat-mvp/phase-01-collect-official-pages-from-us-server.md), section "PR B2" under Steps and Test cases. Item files and checks: [phase-01 of this plan](./phase-01-archive-manual-and-accept-shrink.md).

## What this plan is

- The B2 code is already on `origin/develop`. The phase-01 Todo says it was merged as #47, #50, #53 to #56, with rules #52 and #57. The plan review and owner approval of B2 are not recorded there, so that Todo item stays open.
- This plan does not add code, tests or CI changes. It records, for each B2 requirement, the file and line on `origin/develop` that meets it, the tests that guard it, and the success check. It lists what the code does not meet as open items.
- Every claim below was read from the code on `origin/develop` (commit `43b052e`, which is an ancestor of develop), and each test named below was located with `git grep`. Run on this branch: the `test_fetch_official_pages_*.py` files (`unittest discover` in `scripts/snapshots`, 56 tests, OK) and four mutation checks, each in a temporary copy: the two in item 7 (`return 3` at `fetch-official-pages.py:168`, and the catch-all at line 185 narrowed to `except SystemExit`) and the two in items 3 and 6 (phase file lines 37 and 61; the failing tests are named there). Not run: the full snapshot suite, the other mutation checks in the phase file, and CI.

## Scope

- `scripts/snapshots/fetch-official-pages.py` (entry point, flags, exit codes)
- `scripts/snapshots/snapshot-archive.py` (archive URL and capture date)
- `scripts/snapshots/snapshot-manual-save.py` (`--from-file`, `--retry-manual` validation and outcomes)
- `scripts/snapshots/snapshot-run.py` (live, archive and retry decisions)
- `scripts/snapshots/snapshot-output-rules.py` and `snapshot-output.py` (which file wins, copy-through)
- `.github/workflows/harness-checks.yml` (coverage step)

No harness, CI or dependency file changes in B2 (phase-01, Files).

## Status of each B2 requirement

| # | Requirement (from phase-01) | Status on develop | Detail |
|---|---|---|---|
| 1 | Archive URL `https://web.archive.org/web/<YYYYMMDD>id_/<url>` | Met | [phase-01 item 1](./phase-01-archive-manual-and-accept-shrink.md#item-1-archive-url-and-capture-date) |
| 2 | `captured_on` from the 14-digit capture; reject a missing or different date | Met | [item 1](./phase-01-archive-manual-and-accept-shrink.md#item-1-archive-url-and-capture-date) |
| 3 | Archive fallback only after a live refusal; never replaces live or manual | Met; the retry case is decided, see open item 2 | [item 2](./phase-01-archive-manual-and-accept-shrink.md#item-2-archive-fallback), open item 2 |
| 4 | `--from-file ID PATH SAVED_ON` with the byte rule and B1 checks | Met | [item 3](./phase-01-archive-manual-and-accept-shrink.md#item-3---from-file) |
| 5 | `--retry-manual ID ...` fetches named ids live, replaces manual only after checks | Met for the flag and the replacement rule; two owner decisions recorded, see open items 1 and 2 | [item 4](./phase-01-archive-manual-and-accept-shrink.md#item-4---retry-manual), open items 1 and 2 |
| 6 | `--accept-shrink ID ...` lifts only the shrink check, only for named ids | Met | [item 5](./phase-01-archive-manual-and-accept-shrink.md#item-5---accept-shrink) |
| 7 | A manual run touches only named ids and copies everything else through | Met | [item 6](./phase-01-archive-manual-and-accept-shrink.md#item-6-scope-of-a-manual-run) |
| 8 | Exit codes: 2 for bad input, 3 for run-level errors, 1 for `--check-only` phrase failure | Met | [item 7](./phase-01-archive-manual-and-accept-shrink.md#item-7-exit-codes-and-dates) |
| 9 | Coverage `--fail-under=80` on `scripts/snapshots/*`; tests never touch the network | Met in the workflow; coverage not measured here | [item 8](./phase-01-archive-manual-and-accept-shrink.md#item-8-coverage-and-no-network) |

## Blind review requirement

- Before this plan is approved, a fresh hard-tier reviewer (Claude Opus 5.6, per AGENTS.md section 6) gets this plan and the repository, not the author's reasoning. The reviewer checks each file and line cited in the phase file against `origin/develop`, and posts `PASS` or `CHANGES NEEDED` with the reviewed commit.
- The phase-01 source requires the owner's approval of B2 as well ("PR B2: its own plan review and approval"). This plan touches no product rule in AGENTS.md section 5, so the owner approves it as a plan, not as a guardrail change.
- **Status: not yet reviewed.** Three blind reviews of this plan had run on PR 76 before the current head, and each posted `CHANGES NEEDED`: on `41d28b2` (the plan as first committed), on `8f1a383`, and on `93634f1`. Later reviews on `c222f69` and `9828b8e` also posted `CHANGES NEEDED`; their text findings are fixed in the commits after them. No review has passed, so nothing in this plan counts as approved.

## Open items

1. **`refresh: manual` sources are never fetched live (owner decision).** The two sources with `refresh: manual` are `fda-personal-importation` (`data/sources.yaml:373`) and `edd-unemployment` (`data/sources.yaml:779`). The owner saves each raw page by hand, passes it with `--from-file`, and the pipeline processes that file. A GitHub issue tracks each blocked site. `--retry-manual` must refuse a `refresh: manual` id. Current code does not do this: `fetch_source_outcome` skips `refresh: manual` only when the id is not retried (`scripts/snapshots/snapshot-run.py:163`, `source.get("refresh") == "manual" and not retry`), so `--retry-manual` fetches these ids live today. The code change is a later PR; this plan records the decision and changes no code. The path rule `.agents/rules/snapshot-fetch-rules.md` (first bullet) already says a `refresh: manual` source is skipped before any request, which matches the decision.
2. **When a live fetch is refused during `--retry-manual`, the current copy is kept and the reason is recorded; retry does not try the archive (owner decision).** The code already does this: `fetch_source_outcome` returns the live failure without the archive when `retry` is true (`scripts/snapshots/snapshot-run.py:178`, `if archive_copy is None or retry`). Two cases:
   - (a) **No file yet.** The archive is not tried and no file is created. The status row is `no-file` with the live reason (`snapshot-run.py:179`; `scripts/snapshots/snapshot-output-rules.py:137-140` writes nothing when no old file exists).
   - (b) **An existing `origin: archive` file whose `archive_copy` date changed in `data/sources.yaml`.** A normal run, when live is refused, requests the archive at the new date and saves the new copy, because an archive result replaces an `archive` file (`scripts/snapshots/snapshot-output-rules.py:121-125`). `--retry-manual` keeps the old copy and records the live reason (`kept`). **The owner accepts this difference.**

   This corrects the earlier note that the two paths differ only when the source has no file yet: they also differ in case (b).
3. **Partly run.** The `test_fetch_official_pages_*.py` files were run and pass, and the item 3, item 6 and item 7 mutation checks were run in temporary copies, as stated at the top of this plan. The rest of the B2 suite, the other mutation checks and the CI success checks were not run; CI is the first run of those on the branch.
4. **Source Todo is stale.** `plans/261213-1642-san-jose-grounded-chat-mvp/phase-01-collect-official-pages-from-us-server.md` (Todo, line 178) still lists B2 as open. This plan changes that file in the same PR, at lines 84, 162 and 178, to record the two owner decisions. The Todo stays open until the plan review passes and the owner approves B2.

## Files

- `plans/261231-1700-step1-pr-b2-archive-and-manual/plan.md` (this file)
- `plans/261231-1700-step1-pr-b2-archive-and-manual/phase-01-archive-manual-and-accept-shrink.md`
- `plans/261213-1642-san-jose-grounded-chat-mvp/phase-01-collect-official-pages-from-us-server.md` (lines 84, 162 and Todo line 178: the owner decisions)
- `.agent-runs/report.md` (handoff report, not committed as a source file)
