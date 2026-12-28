---
title: "Publish the official snapshots (MVP Step 1b)"
description: "A dev podman container, started daily by a systemd timer on the dev host, opens a pull request into develop with the official snapshots at most every 3 days"
status: "ready for blind plan review (not approved)"
priority: P1
effort: to be set after the owner decisions
branch: chore/publish-snapshots-plan
tags: [snapshots, dev-cron, publishing]
blockedBy: ["MVP Step 3, for the model run (plans/261213-1642-san-jose-grounded-chat-mvp/phase-03-grounded-answers-and-evaluation.md); open owner item 5"]
blocks: []
created: 2026-12-27
---

# Publish the official snapshots (Step 1b)

Parent plan: [MVP plan](../261213-1642-san-jose-grounded-chat-mvp/plan.md), Step 1b. Full design, tests and facts: [phase-01](./phase-01-publish-snapshots.md).

Step 1 PR B1 is merged on `origin/develop` (`4d5b99a`): `scripts/snapshots/fetch-official-pages.py` supports normal runs and `--check-only` (#140, #144), with the title gate (#138), `scripts/snapshots/snapshot-issues.py` (created by #129, extended by #137), and missing-title test/rule fixes (#145). (MVP `phase-01` Todo still leaves PR B1 unchecked and needs a separate doc update.)

## Owner answers (2026-12-27)

1. **Runner.** The refresh runs inside the dev podman container. A systemd timer on the dev Linux host in Vietnam starts that container with `podman run`.
2. **Timeout.** No GitHub job limit applies. The fetcher's per-request limits stay (`scripts/snapshots/snapshot-requests.py`).
3. **Cron form.** A systemd timer with `Persistent=true`.
4. **Cadence.** The timer runs daily at 02:00 `Asia/Ho_Chi_Minh`. A publish happens only when at least 3 days have passed since the last successful push.
5. **Releases.** Prod gets a release every half month; `develop` syncs to `main` only then, approved by the owner.
6. **Location.** The fetch runs from the dev container on the Vietnam host. Blocked US sites stay blocked; the owner checks them by hand.
7. **Token.** One classic token, created by `quockhanhnguyenn20`, with the minimum scope `repo`. Stored in the root-only host file `/etc/feliroo/snapshot-token` and mounted read-only into full runs at the same path (never mounted in `--check-only`). Only root processes in the container read it, and only as `GH_TOKEN`.
8. **Stale input.** A run lock stops concurrent runs; the publish is refused if the branch tip moved.
9. **Branch lifecycle and mirror deletion.** Snapshots live on one unprotected branch, `chore/snapshots-version-day`, created per cycle from `origin/develop`, merged only by pull request (no direct push and no bypass of `develop` protection), and deleted after merge (handled by `cleanup-pr-branches.py` in `merge-pr.py`). The next run deletes a removed source's `.md`.
10. **Merge path.** Author `quockhanhnguyenn20`, approver `kangourouuu`. On the latest head: evaluation (static check and model run), a PASS from Claude Opus 5.6, then the owner's approval. A new push dismisses the approval.
11. **Fetcher isolation.** The fetcher runs as `snapshot-fetch`, which cannot read the token, in both full runs and `--check-only`.
12. **400-line exception, approved.** Applies to each snapshot pull request carrying only files under `data/snapshots/` written by the generator (requires `AGENTS.md` section 6 prose update and MVP condition update).
13. **Failure notice.** One GitHub issue per failing source (`snapshot-issues.py`), closed when it passes.
14. **Reviewer.** High-trust review by Claude Opus 5.6 for every snapshot pull request; Gemini 4 Neon only as a named fallback. Earlier GitHub Actions items (hosted runner, action pinning, workflow timeout, PyYAML requirements file, workflow checkout timing, `pull-requests: write`, schedule vs cron) are superseded by the dev container.

## Design (proposed)

- **Dev container.** Image from `scripts/snapshots/dev-container.Containerfile` (`python:3.14-slim`). Volumes: `feliroo-checkout` at `/srv/feliroo` (approved commit only) and `feliroo-state` at `/var/lib/feliroo` (lock, state, publish worktree, output).
- **Wrapper.** `dev-container-run.py` checks Python >= 3.14, requires non-empty `FELIROO_APPROVED_COMMIT`, takes the run lock, clones (if missing) and fetches `origin` with the one-shot credential helper, resets the checkout, checks out `FELIROO_APPROVED_COMMIT`, then runs `refresh-official-snapshots.py` from it (in `--check-only`, refuses any token mount or `GH_TOKEN`, skips git network/reset, and checks `HEAD == FELIROO_APPROVED_COMMIT`).
- **Sources input and publish work.** Full runs pass `--sources-file <worktree>/data/sources.yaml` (at `origin/develop`) to both `fetch-official-pages.py` and `snapshot-issues.py` so stale `/srv/feliroo/data/sources.yaml` is never read. Publish work runs in `/var/lib/feliroo/publish-worktree` on `chore/snapshots-version-day` from `origin/develop`.
- **Resume rule.** Compare the origin tip with pull requests on that head (`--state all`). Open PR with tip: stop. No PR with tip, branch exists: resume after failed `gh pr create`. Merged/closed PR with tip: delete leftover branch.
- **Clean start.** Each full run recreates the publish worktree and resets `/srv/feliroo`, discarding partial files from a stopped run.
- **Token and identity.** Token goes only into `GH_TOKEN` and a one-shot git credential helper. Commit sets author name and email explicitly (open owner item 9).
- **Check-only.** `--check-only` runs as `snapshot-fetch` without `/etc/feliroo/snapshot-token`, reads `--sources-file` from `origin/develop` (mounted read-only from the host), writes nothing, makes no commit and opens no pull request.

## Ceiling, budget and protection status

- Owner ceiling: 200,000 VND a month (~$7.00). Organization cap $4, production $3.50, evaluation $0.50 a month (`phase-06` line 80). Proposed $1.00 evaluation limit makes $4.50, above cap (open item 2).
- **Branch protection and Actions (verified 2026-12-28):** On the private repo, `develop` currently requires 1 approving review with `enforce_admins=true` and empty required status checks (`gh api repos/kangourouuu/feliroo/branches/develop`), and GitHub Actions cannot start until the repo has a public copy. Local `check-merge-gates.py` enforces gates until then.

## Pull requests

- Docs + tests (`Normal` tier, under `scripts/harness/test_*.py`): PR 0 (`AGENTS.md` line 89), PR 0b (`AGENTS.md` section 6 prose, `.agents/skills/blind-review/SKILL.md`, and `.claude/skills/blind-review/SKILL.md` synced via `scripts/harness/sync-agent-copies.py`; `.claude/skills/` guardrail), PR 0c (MVP condition).
- Harness & fetcher prep: S2 (`--sources-file` on `fetch-official-pages.py`), H1 (3-day check), H3 (tier routing and updates `test_pick_review_tier_thresholds_and_cli.py`), S1 (source check reads snapshot text and updates `test_check_snapshot_ownership.py`), H4 (approval and evaluation gate via new `merge-gate-snapshots.py` + `protected-paths.py` + `merge-gates-ci.py`).
- Script: P1a to P1i, nine pull requests (~2,600 changed lines in total; `snapshot-issues.py` is already on `develop` and reused in P1i; P1c isolates `snapshot-fetch` before P1d adds `--check-only`). Each PR stays under 400 changed lines.

## Open decisions and assumptions for the owner

Options are in [phase-01](./phase-01-publish-snapshots.md) under Decisions. No default is set unless noted.

1. **Missing snapshot result.** (i) check fails and seed PR waits, or (ii) passes and gap is listed in PR body.
2. **Evaluation cost.** ~10 publishes/month cost ~$3 of model runs before judge (`phase-03` line 209). Options: (a) raise cap ($4 to $4.50+); (b) model run only on releases and changes to answered sources; (c) change cadence.
3. **Branch creation owner.** Script creates `chore/snapshots-version-day` each cycle, or owner creates it by hand.
4. **Gate 8 for unattended runs.** Step 13 writes `.agent-runs/report.md` and runs `record-run.py finish` (closing any leftover interrupted dispatch with `stop` first) in `/srv/feliroo/.agent-runs/run-log.jsonl`. Confirm (i) accepting that report and importing container log lines into the owner's run log, vs (ii) skipping gate 8 on snapshot PRs.
5. **Model run dependency.** Step 3 builds the model run. Options: (a) publish waits for Step 3; (b) merge on static check until Step 3, then add model run; (c) Step 3 goes first.
6. **Word for word quotes.** `AGENTS.md` section 5 vs `snapshot-checks.py` normalisation, and how a corrected `must_contain` reaches `develop`.
7. **CI copy of the evaluation gate.** Actions cannot run until the public copy; once running, `merge-gates-ci.py` lacks `.agent-runs/evaluation.json`. Options: (a) commit status + `statuses: read` in `merge-gates.yml`; (b) CI reports "not checked in CI".
8. **Failed checks on snapshot PRs.** `develop` currently has empty required status checks; for `check-merge-gates.py` (and once CI checks are required): (a) every required check still passes (recommended per `AGENTS.md` section 6 step 8; `secret-scan-scope.py` excludes `data/snapshots/`); (b) only approval changes.
9. **Commit identity values.** Owner supplies `<SNAPSHOT_AUTHOR_NAME>` and `quockhanhnguyenn20`'s GitHub noreply email.
10. **Host/container/token assumptions (untested locally).** Owner verifies on the Vietnam Linux host: `quockhanhnguyenn20` classic token with `repo` scope only, rootful Podman letting container `root` read `/etc/feliroo/snapshot-token` (0600) while `snapshot-fetch` cannot, `runuser` isolation, named volumes, and `systemd` timer in `Asia/Ho_Chi_Minh`.

## Release order

- Prod gets a release every half month; `develop` syncs to `main` only then, approved by the owner. The dev container verifies `develop` before each release, and no snapshot PR merges between an evaluation run and its release PR.
