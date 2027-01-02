# Outer harness overview

This page says what enforces the process in `AGENTS.md` section 6. Read that section for the steps. Read this page for which file enforces each step, and what the enforcement cannot see.

## Five layers

| Layer | Runs when | Enforced by | Stops |
|---|---|---|---|
| 1. Agent hooks | Before every Bash, Edit or Write call, and when an agent stops | `hook-guard.py`, wired in `.claude/settings.json` and `.agents/hooks.json` | Unsafe commands, edits to protected files, a worker that stops without a valid report (first stop attempt only, see Known gaps) |
| 2. Git hooks | On `git commit` and `git push`, after `install-git-hooks.py` runs in the clone | `.githooks/`, `git-hook-checks.py` | Wrong commit subjects, wrong branch names, pushes to `develop` or `main` |
| 3. Quality gate | Quick on commit, full on push and in CI | `quality-gate.py`, `quality-checks.py` | Lint, format, types, security scan, secrets, 199-line limit, names, comments, symlinks |
| 4. CI | Pull requests and pushes to `develop` or `main` | `harness-checks.yml` (harness job), and `code-evidence` on pull requests, which runs `check-test-strength.py` | Failing harness tests, coverage under 80%, failing gate, evals, source check, rule caps check, or a failing step that starts PostgreSQL from `backend/db/postgres-image.txt` (`Start PostgreSQL from the image file`), applies the `.sql` files in `backend/db/` (`Apply the SQL files in backend/db`) or audits the pinned dependencies (`Audit the pinned dependencies`, which ignores only CVE-2026-137940). `code-evidence` tries up to 10 small edits to changed conditions and calls, and reports those that no test notices. Its findings do not block the merge, but a red or pending `code-evidence` job does |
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
6. **Blind review.** A fresh agent runs `python3 scripts/harness/rule-scope.py match --rules-dir .agents/rules` on the changed files, opens each matching rule file, inspects the diff and repository, reads the PR's GitHub Actions checks on the reviewed head without running tests locally, and posts `PASS` or `CHANGES NEEDED`, with the reviewed commit hash, a `Rules read:` line directly after the `Reviewed commit` line (or `none`), and CI check results. The reviewer is a fresh Claude Opus 5.6 agent for a Claude or an Antigravity author. If Claude has no allowance left, Antigravity Gemini 4 Neon reviews instead. A blind reviewer may be the same model as the author. Findings go back to an implementing agent, then to a new review. After three rounds without a pass, the orchestrator asks you.
7. **Merge.** The agent runs `gh pr merge N`, or the merge is done on GitHub. On GitHub, the `merge-gates` check shows the CI result.
8. **Cleanup.** `cleanup-pr-branches.py N` runs as a dry run, then with `--apply`. Cleanup reads the run log and removes only the branches and worktrees linked to the PR. `rule-scope.py trigger` then reads the PR's comments, unless the PR is a rule PR, and on exit 0 the orchestrator dispatches one rule worker, as `AGENTS.md` section 6 describes.

## What the CI merge gate does and does not do

It does:

- Read the PR, its newest verdict, approval and checks from GitHub, with no quality-gate line in the review comment. Mergeability comes from GitHub's `mergeable` field, so the job needs no git history of the PR.
- Run the gate script and the PR template from `develop`, not from the PR. A PR cannot change the gate code or the template that judge it.
- Fail gate 5 closed when no checks exist, require `harness-checks` to pass for gate 6, and fail the `merge-gates` check when any of gates 1 to 7 fails. The exception is a missing verdict comment or a missing owner approval, when that is the only failing gate: the job then exits 0 and prints `WAITING` lines, so the check is green until both arrive. A malformed verdict, a verdict on an older head, and `CHANGES NEEDED` exit 1.
- Ignore its own pending check, so it does not block itself.

It does not:

- Check gate 8. The run log is local, so CI cannot see dispatch records.
- Run when a verdict is posted as a PR comment. The workflow has no `issue_comment` trigger, so a comment never starts it; the post-verdict rerun path is at line 51. The check runs when a PR is opened, updated, reopened or edited (title, body or base branch), and when a review is submitted or dismissed. After a comment, re-run the newest `merge-gates` run (highest run ID) or start a new event.
- Block the Merge button by itself. Only a required status check in branch protection does that, and that setting is the owner's.
- Verify that the reviewer is a different agent from the author. Gate 1 trusts any owner, member or collaborator comment with `PASS` on the head commit.
- Change the workflow file itself. Under `pull_request` and `pull_request_review`, GitHub reads `.github/workflows/merge-gates.yml` from the PR's merge commit. A PR can therefore edit or remove the job, and its check can report whatever that edited job says. The protection is owner approval for changes under `.github/`, which gate 7 requires on the agent path, and the owner's review. Running the job with `pull_request_target` would close this gap, and it is an open decision. That event takes the workflow from the repository's default branch, which is `main` here, not from `develop`. So the switch would take effect for PRs into `develop` only after the workflow reaches `main` in a release.

## Effect on the agent merge

- `check-merge-gates.py` (gate 5) does not leave out the `merge-gates` check. While that check is pending or failing, `gh pr merge N` is refused.
- The job runs when a PR is opened, updated, reopened or edited, and when a review is submitted or dismissed. Each event starts its own run, and different events can list separate entries in `gh pr checks`. Gates 5 and 6 keep only the newest GitHub Actions run ID from `link` for each check name (falling back to all checks unchanged if a name is missing or duplicate names lack a usable run ID), so a fresh passing `merge-gates` run supersedes an older failed run, and a newer failed run supersedes an older pass. Because a rerun keeps its original run ID, if no new event runs the job after the verdict comment is posted, re-run the newest `merge-gates` run (highest run ID) on the head commit or start a new event, never an older failed run.
- A verdict posted as a PR comment does not trigger the job. After the verdict is posted, re-run the newest `merge-gates` run (highest run ID) or start a new event.
- A green check can go stale. A later `CHANGES NEEDED` comment on the same head does not trigger the job, so the GitHub check stays green. The agent path still refuses the merge at once, because gate 1 reads the live comments on every `gh pr merge`. The GitHub UI merge is stopped by this check only if the check is required and red. Treat a green check as valid only for the verdict it was run against.
- The job does not re-run when `harness-checks` or `code-evidence` finish. If either is still pending when `merge-gates` runs, re-run the newest `merge-gates` run (highest run ID) or start a new event after they finish.
- If GitHub reports the PR's mergeability as `UNKNOWN` at the moment the job runs, gate 2 fails with "conflicts". This fails closed, so no unmerged change passes. Re-run the newest `merge-gates` run (highest run ID) or start a new event after a minute.
- A PR with a merge conflict may get no new `merge-gates` run, because GitHub reportedly does not run `pull_request` workflows while the PR is conflicting. This is not tested here. Its last result would then stay on the old head, so resolve the conflict and re-run the newest `merge-gates` run (highest run ID) or start a new event if needed.
- A PR into `main` (a release, AGENTS.md section 7) always fails gate 2, because gate 2 requires `develop`. Its `merge-gates` check stays red by design. Do not make this check required on `main` unless the owner decides releases should be blocked by it.

## Current state

- **Public Actions CI is enabled.** GitHub Actions runs on the public repository with required checks `harness-checks`, `code-evidence` and `merge-gates`. Gate 5 fails closed when no checks exist, and gate 6 requires the `harness-checks` check to pass.
- **Gate 8 remains local-run-log only.** It fails locally for a PR with no dispatch record (blocking the agent path for a PR that bypasses `record-run.py`), and is reported as not checked in CI.
- **A PR into `main` still fails gate 2 by design**, because gate 2 requires `develop`. Do not make `merge-gates` required on `main` unless the owner decides releases should be blocked by it.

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
