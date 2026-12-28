# Harness records and measures

Status: passed blind plan review on 2026-12-23 at `ee6a53c`. The user approved it the same day, with two changes made after that review: PR 3 is split, and the `/proc/self/cwd` hole is added to PR 4.

## Goal

The harness records every agent run, measures how often agents' work needs correction, and passes its own tests on the user's Windows machine. These numbers are the baseline before the product phase.

The user's longer goal is to drop the human approval for one class of PR at a time. This plan removes no approval. A second plan will cover checks on the generated code itself and live reviewer evals.

## Why now

Measured on 2026-12-23 from GitHub, PRs #1 to #67.

| Measure                                          | Value                                       |
| ------------------------------------------------ | ------------------------------------------- |
| Merged PRs                                       | 60                                          |
| Passed review with no `CHANGES NEEDED`           | 34 of 60 (57%)                              |
| `CHANGES NEEDED` comments before merge           | 91, of which 28 on #20, 14 on #41, 8 on #43 |
| PRs up to 100 changed lines that needed rework   | 2 of 21                                     |
| PRs over 100 changed lines that needed rework    | 24 of 39                                    |
| PRs merged while the newest verdict was not PASS | 2 (#20, #39)                                |
| Commits on `develop` that mention a revert       | 0                                           |

- **Zero reverts does not mean zero defects.** Defects were fixed forward, and nothing records which PR caused them. Examples: #44 added the test that #39 lacked, and #50 fixed the hook file from #28, which Antigravity 1.6.0 had never loaded.
- **Gate 8 passes with no record.** `check_reports` in `check-merge-gates.py` returns "0 dispatches ok". The `.agent-runs/` folders read on this machine hold no `run-log.jsonl`, and no instruction in `AGENTS.md` or the skills calls `record-run.py`. So `retro.py` has no input either.
- **The harness tests fail on Windows.** 31 failures and errors, counting subtests. CI on Linux is green. Some tests are wrong on Windows, and some show real holes in the guard. PRs 3 and 4 list them.

## PRs

Each PR has its own tests first, then code, then a blind review. Files stay under 200 lines. No new package. Unit tests use saved `gh` output and temporary git repositories.

### PR 1: a PR without a dispatch record fails gate 8

- **One log.** The run log is `.agent-runs/run-log.jsonl` in the main repository, the parent of `git rev-parse --git-common-dir`. `retro.py` and `hook-git-guards.py` already read it there. `check-merge-gates.py` changes to read it there too, from any worktree.
- `scripts/harness/record-run.py`: `--run-log` becomes optional and defaults to that log.
- `scripts/harness/check-merge-gates.py`: `check_reports` fails when no dispatch matches the PR, with a reason that names `record-run.py`.
- `AGENTS.md` section 6: the orchestrator runs `record-run.py dispatch` before a worker starts and `record-run.py finish --pr <number>` once the worker has reported and the PR exists. An author starts before the PR has a number, and `retro.py` reads only `finish` lines that carry it. After each merge the orchestrator runs `retro.py <number>` in the main repository, because the script refuses to run in a worktree.
- `evals/gates/`: one case with no dispatch record, expected to fail gate 8.
- **Existing tests that change, because the rule changes:** in `test_check_merge_gates.py`, the test that a missing run log exits 0 now expects 1. In `fixtures/merge-gates/cases.json`, "no owner review and no dispatch for the PR" now expects `[7, 8]`.
- Tests: no record fails; a record for another PR fails; a record matched by branch passes; a missing report still fails; a gate run in a worktree reads the log of the main repository; the hook allows `record-run.py dispatch` and `finish` without `--run-log`.
- Limit: the merge must run on the machine that recorded the dispatch.

### PR 2: measure rework, escaped defects and reverts

- `scripts/harness/measure-prs.py`, new, read-only. It reads merged PRs through `gh` and prints a table and, with `--json`, the raw rows. `--from` and `--to` limit it to a range of PR numbers:
  - first-pass rate and `CHANGES NEEDED` rounds, split by size (up to 100, 101 to 400, over 400 lines) and by class
  - merged without approval by review: the newest trusted verdict before the merge is not a `PASS` that names the merged head
  - escaped defects: merged PRs named as the cause by a later PR
  - reverts: merged PRs named as reverted by a later PR
  - for each class, how many of the newest PRs in a row are clean
- **Class**, from the changed paths, first match wins. It reuses `is_protected` from `approval-scope.py` and `pick_review_tier` from `pick-review-tier.py`:
  1. `guardrail`: any path that `is_protected` matches, or any renamed file, because the list from `gh` does not give its old path
  2. `plans`: every path is under `plans/`
  3. `product docs and data`: the review tier is Small when no business rule is assumed
  4. `product code`: everything else
- **Clean** means the newest trusted verdict before the merge is a `PASS` that names the merged head, both template lines below are filled, and no later PR that names it as a cause or reverts it. A PR from before the template lines is "not recorded" and ends the count.
- `.github/pull_request_template.md`: two lines, `- **Corrects a defect from PR:**` and `- **Reverts PR:**`, each filled with `#<number>` or `none`. Gate 4 already fails an empty line. Gate 3 refuses the subject that `git revert` writes, so the line is the record.
- `.agents/skills/blind-review/SKILL.md` and its `.claude/skills/` copy: for a pull request, the reviewer checks both lines against the history of the lines the PR corrects. A wrong `none` or a wrong number is a finding.
- `scripts/harness/fixtures/merge-gates/pr-view.json`: the saved PR body gets both lines. The gate tests and `evals/gates/` read the live template, so gate 4 would fail in them without this.
- Tests: a verdict after the merge is not counted; a `PASS` on an older head is not a `PASS` on the merged head; a `PASS` followed by `CHANGES NEEDED` on the same head is not clean; a renamed file makes the PR `guardrail`; a comment that only quotes a verdict is not a round; a missing line is "not recorded", never zero; a PR that names itself is refused; a harness PR with one changed line is not in a product class; a data file with a city name in its path is not `product docs and data`; a later defect ends the count for the PR that caused it; an empty result does not divide by zero; more than one page of PRs is read.
- Acceptance: with `--from 1 --to 67` the script gives the first six rows of the table above, or the PR explains each difference. Escaped defects and reverts show "not recorded" there. The last row came from `git log` and is not part of the script.
- Limit: the script cannot see whether a data change touches a product rule. The user checks that before relying on the count.

### PR 3: Windows failures where the test or the check script is wrong

A diagnosis on 2026-12-23 ran every harness test file and traced all 31 failures. 16 come from a wrong Windows assumption in a test, 6 from the check script, and 9 from the guard.

- **Tests:** `test_hook_cygdrive_folder_removal.py`, `test_hook_git_c_drive_roots_and_sourcing.py`, `test_hook_git_bash_drive_paths.py`, and the `ln -s` case in `test_hook_shell_syntax.py`. Each keeps its meaning on Linux.
- **`scripts/check-sources-and-questions.py`:** the page file is opened twice, which Windows refuses. With real curl, `--urls` does not crash: curl exits 23, the body is empty, and a good page is reported as "phrase not on the page". The file is opened once, and a failed curl write is reported as a failure of the check, not of the page. The script has 199 lines and may not grow.
- Acceptance: on this machine only the 9 guard failures remain, and the PR lists them. CI is green, and no test that runs on Linux today is skipped there.

### PR 4: guard holes on Git Bash

Found by the same diagnosis. In each case the guard allows a command that Git Bash runs against the repository.

- A script read from standard input by a relative name, such as `cd /dev && bash stdin <<< '...'` or `bash dev/stdin` from `/`. The guard never reads the script.
- A removal or write through `/proc/self/cwd/`.
- `/tmp`, which Git Bash maps to the user's temporary folder and the guard reads as `C:\tmp`. This also refuses harmless commands such as `cd /tmp && ls 2>/dev/null`.
- `~` when `HOME` and `USERPROFILE` differ. Git Bash uses `HOME`, and the guard reads `USERPROFILE`. The failing test is right and stays as it is.
- Only these four are fixed. A guard of this kind cannot stop every form, and another one found on the way is reported, not fixed here.
- Tests: each payload fails before the change, its harmless form stays allowed, and the Linux behavior is unchanged. No payload is ever run as a command.
- High trust, because it changes security code.
- Acceptance: with PR 3, 0 failures and 0 errors on this machine and in CI.

### Order

PR 1 merges first. PRs 2, 3 and 4 start after that and run in parallel, so each has a dispatch record from its first worker. PR 3 and PR 4 both touch `test_hook_shell_syntax.py`, so the second to merge rebases and runs it again. PR 1 records its own workers with today's `--run-log` option and the main repository's log.

## What the numbers are for

Proposal only. Approving this plan does not approve it.

- The first class to merge without the user would be `product docs and data`, after 20 clean PRs in a row and after the second plan is built. One escaped defect starts the count again.
- Guardrail files, dependencies and releases stay with the user.
- GitHub requires one approving review on `develop`, and the merge gates do not run on the server. Both need their own plan first.

## For the user to do

- `.claude/settings.json` does not cover the PowerShell tool, so on Windows an agent can skip the guard. Adding `"PowerShell"` to `permissions.deny` should close it; this was not tested. Agents may not edit this file.

## Risks

| Risk                                    | Response                                                                                 |
| --------------------------------------- | ---------------------------------------------------------------------------------------- |
| Authors leave the defect line as `none` | PR 2 adds this check to the blind-review skill                                           |
| The run log is lost with the machine    | Gate 8 then fails instead of passing. The numbers in PR 2 come from GitHub, not the log. |
| A Windows skip hides a real guard bug   | Each skip states its reason, and the same test still runs in CI on Linux                 |

## Out of scope

Checks that tests test the change, live reviewer evals, a merge gate on the server, a merge bot, product evals, React and `backend/` checks, shell-parser work beyond the four holes in PR 4, and any change to who approves.

## Acceptance

- `quality-gate.py`, `run-evals.py` and `check-sources-and-questions.py` exit 0 on each PR.
- Line coverage of `scripts/harness/` stays at 80% or more.
- After PR 1, a PR with no dispatch record fails gate 8. After PR 2, its acceptance check passes.
