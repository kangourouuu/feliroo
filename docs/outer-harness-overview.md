# Outer harness overview

This page says what enforces the process in `AGENTS.md` section 6. Read that section for the steps. Read this page for which file enforces each step, and what the enforcement cannot see.

## Five layers

| Layer | Runs when | Enforced by | Stops |
|---|---|---|---|
| 1. Agent hooks | Before every Bash, Edit or Write call, and when an agent stops | `hook-guard.py`, wired in `.claude/settings.json` and `.agents/hooks.json` | Unsafe commands, edits to protected files, a worker that stops without a valid report (first stop attempt only, see Known gaps) |
| 2. Git hooks | On `git commit` and `git push`, after `install-git-hooks.py` runs in the clone | `.githooks/`, `git-hook-checks.py` | Wrong commit subjects, wrong branch names, pushes to `develop` or `main` |
| 3. Quality gate | Quick on commit, full on push and in CI | `quality-gate.py`, `quality-checks.py` | Lint, format, types, security scan, secrets, 199-line limit, names, comments, symlinks |
| 4. CI | Pull requests and pushes to `develop` or `main` | `harness-checks.yml` (harness job), and `code-evidence` on pull requests, which runs `check-test-strength.py` | Failing harness tests, coverage under 80%, failing gate, evals, source check or rule caps check. `code-evidence` tries up to 10 small edits to changed conditions and calls, and reports those that no test notices. Its findings do not block the merge, but a red or pending `code-evidence` job does |
| 5. Merge gates | At merge time, in two places | `check-merge-gates.py` for agents, `merge-gates.yml` for GitHub | A merge without the required review, approval, template, checks or worker report |

Layer 5 has two parts:

- **Agent merge.** `gh pr merge N` runs `check-merge-gates.py N`. All eight gates run, including worker reports from the local run log.
- **CI merge gate.** `merge-gates.yml` runs `merge-gates-ci.py N` on each pull request. It uses the same gate functions with data read from GitHub. It checks gates 1 to 7. Gate 8 is reported as not checked in CI, because the run log stays on the orchestrator's machine.

## One task, end to end

1. **Plan.** The orchestrator writes the plan. It does not write code. Plans that touch a guardrail path or a product rule need your approval.
2. **Dispatch.** The orchestrator writes a spec. `spec-check.py` requires `Status: READY` and six filled sections. Once the worker has started, `record-run.py dispatch` writes `.agent-runs/dispatch.json` and appends a `dispatch` line to the run log. It exits 2 and writes nothing if the earlier dispatch in that worktree has no `finish` or `stop` line, or if the id is already in the run log.
3. **Worker.** The worker runs under layer 1. When it tries to stop, it must write `.agent-runs/report.md` with a status, its dispatch id and the handoff sections. A `WAITING` report is exempt from the handoff sections (see Known gaps).
4. **Finish.** `record-run.py finish --pr N` exits 2 and records nothing if the report names another dispatch. Otherwise it saves a fresh report that names this dispatch once as `.agent-runs/report-<dispatch id>.md`, checks that copy and appends a `finish` line with `ok`, `missing` or the list of problems. It appends a new line and does not change the dispatch line. Gate 8 and the dispatch lookup in `record-run.py` use the latest matching line.
5. **PR and CI.** The push passes the git hooks and the quality gate. The PR goes into `develop`. CI runs.
6. **Blind review.** A fresh agent reviews the PR and posts `PASS` or `CHANGES NEEDED`, with the reviewed commit hash. The reviewer is a fresh Claude Opus 5.6 agent for a Claude or an Antigravity author. If Claude has no allowance left, Antigravity Gemini 4 Neon reviews instead. A blind reviewer may be the same model as the author. Findings go back to an implementing agent, then to a new review. After three rounds without a pass, the orchestrator asks you.
7. **Merge.** The agent runs `gh pr merge N`, or the merge is done on GitHub. On GitHub, the `merge-gates` check shows the CI result.
8. **Cleanup.** `cleanup-pr-branches.py N` runs as a dry run, then with `--apply`. Cleanup reads the run log and removes only the branches and worktrees linked to the PR. `rule-scope.py trigger` then reads the PR's comments, unless the PR is a rule PR, and on exit 0 the orchestrator dispatches one rule worker, as `AGENTS.md` section 6 describes.

## What the CI merge gate does and does not do

It does:

- Read the PR, its newest verdict, approval, checks and quality-gate line from GitHub. Mergeability comes from GitHub's `mergeable` field, so the job needs no git history of the PR.
- Run the gate script and the PR template from `develop`, not from the PR. A PR cannot change the gate code or the template that judge it.
- Fail the `merge-gates` check when any of gates 1 to 7 fails.
- Ignore its own pending check, so it does not block itself.

It does not:

- Check gate 8. The run log is local, so CI cannot see dispatch records.
- Run when a verdict is posted as a PR comment. The check runs when a PR is opened, updated, reopened or edited (title, body or base branch), and when a review is submitted or dismissed. After a comment, run the `merge-gates` job again.
- Block the Merge button by itself. Only a required status check in branch protection does that, and that setting is the owner's.
- Verify that the reviewer is a different agent from the author. Gate 1 trusts any owner, member or collaborator comment with `PASS` on the head commit.
- Change the workflow file itself. Under `pull_request` and `pull_request_review`, GitHub reads `.github/workflows/merge-gates.yml` from the PR's merge commit. A PR can therefore edit or remove the job, and its check can report whatever that edited job says. The protection is owner approval for changes under `.github/`, which gate 7 requires on the agent path, and the owner's review. Running the job with `pull_request_target` would close this gap, and it is an open decision. That event takes the workflow from the repository's default branch, which is `main` here, not from `develop`. So the switch would take effect for PRs into `develop` only after the workflow reaches `main` in a release.

## Effect on the agent merge

- `check-merge-gates.py` (gate 5) does not leave out the `merge-gates` check. While that check is pending or failing, `gh pr merge N` is refused.
- The job runs when a PR is opened, updated, reopened or edited, and when a review is submitted or dismissed. Each event starts its own run. On PR 108, three failed `pull_request` runs on the same head gave one `merge-gates` entry in `gh pr checks`, the newest. A `pull_request_review` run may be listed separately; this is not observed. So gate 5 is not confirmed to see every failed run. A failed run stays failed until it is re-run. Re-run the failed `merge-gates` job on the head commit once the verdict and approval are in.
- A verdict posted as a PR comment does not trigger the job. After the verdict is posted, run the `merge-gates` job again.
- A green check can go stale. A later `CHANGES NEEDED` comment on the same head does not trigger the job, so the GitHub check stays green. The agent path still refuses the merge at once, because gate 1 reads the live comments on every `gh pr merge`. The GitHub UI merge is stopped by this check only if the check is required and red. Treat a green check as valid only for the verdict it was run against.
- The job does not re-run when `harness-checks` or `code-evidence` finish. If either is still pending when `merge-gates` runs, run `merge-gates` again after they finish.
- If GitHub reports the PR's mergeability as `UNKNOWN` at the moment the job runs, gate 2 fails with "conflicts". This fails closed, so no unmerged change passes. Run the job again after a minute.
- A PR with a merge conflict may get no new `merge-gates` run, because GitHub reportedly does not run `pull_request` workflows while the PR is conflicting. This is not tested here. Its last result would then stay on the old head, so resolve the conflict and re-run the job if needed.
- A PR into `main` (a release, AGENTS.md section 7) always fails gate 2, because gate 2 requires `develop`. Its `merge-gates` check stays red by design. Do not make this check required on `main` unless the owner decides releases should be blocked by it.

## Current state

- **Actions jobs do not start.** GitHub reports a failed payment or a spending limit. A job that does not start is reported as a failed check, so gate 5 refuses `gh pr merge` until billing is fixed. Merges then need the owner's UI merge, and the required-check setting decides whether the UI blocks them too.
- **Gate 8 fails locally** for a PR with no dispatch record. A PR that bypasses `record-run.py` is blocked on the agent path.
- **The check exists only on PR 108 until PR 108 is merged.** The job checks out `develop`, and `develop` does not yet contain `scripts/harness/merge-gates-ci.py`. So PR 108's own check is red, whatever the verdict. Other PRs show no `merge-gates` check, because GitHub reads the workflow from the PR's merge commit. PR 108 must be merged by the owner on GitHub, because gate 5 refuses it while its own check is red. Do not make the check required before that merge.
- **The job has never run on GitHub.** Its permissions include `actions: read`, which a private repository may need for `gh pr checks`. The first real run, after PR 108 merges, is the test. If `gh pr checks` is refused, add `statuses: read` as well.

## Known gaps

- Git hooks protect only clones where `install-git-hooks.py` has run.
- Gate 8 depends on a local run log, so it cannot be checked on GitHub.
- The stop hook checks a report only on the first stop attempt. When `stop_hook_active` is set, or when `.agent-runs/dispatch.json` does not exist, `guard_stop` returns without checking. A second stop therefore passes with no valid report. `finish` records `missing` or the list of problems and still exits 0, but it exits 2 and records nothing if the report names another dispatch. Gate 8 refuses the merge later, at `gh pr merge`.
- `cleanup-inputs.py` reads every run-log line, but only its `event`, `dispatch`, `pr`, `branch`, `worktree`, `created_on_branch` and `checked_out_branch` fields. It selects a finished rule run with no PR (`pr` null, `branch` `chore/rules-from-pr-<number>`, latest line `finish` or `stop`) only when every line of that dispatch has `pr` null. It skips a worktree shared with a running dispatch (only a `dispatch` line) or with a dispatch whose PR is another number. It never reads the report status, so a `missing` line does not change its output.
- `hook-git-guards.py` `guard_deletion` takes the last run-log line that names the branch, without filtering by event, to choose the PR for the cleanup dry run.
- A first stop with `**Status:** WAITING` skips the handoff-section check, so a worker can stop with no handoff sections.
- The agent guard parses POSIX, zsh and Git Bash forms. It does not parse PowerShell. Claude has the PowerShell tool denied in `.claude/settings.json`. The other agents' configuration was not checked.
- Coverage is measured in CI only. The local quality gate does not measure it.
- Tests outside `scripts/` do not run in CI.

## Where to read

| Topic | File |
|---|---|
| Agent hooks and command rules | `scripts/harness/hook-guard.py`, `hook-shell-guards.py`, `hook-git-guards.py` |
| Protected paths | `scripts/harness/protected-paths.py` |
| Quality gate | `scripts/harness/quality-gate.py`, `quality-checks.py` |
| Agent merge gates | `scripts/harness/check-merge-gates.py` |
| CI merge gate | `scripts/harness/merge-gates-ci.py`, `.github/workflows/merge-gates.yml` |
| CI checks | `.github/workflows/harness-checks.yml` |
| Run log | `scripts/harness/record-run.py`, `record-run-report.py` |
| Review routing | `scripts/harness/pick-review-tier.py` |
