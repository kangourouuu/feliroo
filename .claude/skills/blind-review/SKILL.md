---
name: blind-review
description: Use when reviewing a pull request or plan independently without the author's reasoning.
---

# Blind review

Review only the pull request or plan and the repository. Do not read or ask for the author's reasoning or chat history.

Follow these steps:

1. Read `AGENTS.md` and the pull request diff or plan.
2. For a pull request, check out the branch and inspect the diff and repository. Do not run tests or `quality-gate.py` locally; read the pull request's GitHub Actions checks on the reviewed head, for example with `gh pr checks`. Then check the description's `Corrects a defect from PR` and `Reverts PR` lines against the history of the lines the pull request corrects, for example with `git blame` on the base branch. A wrong `none` or a wrong number is a finding; cite the corrected line.
3. Report only real problems. Skip style preferences.
4. Write every finding as a backticked full repository path followed by a line number or a line range, for example `plans/261213-1642-san-jose-grounded-chat-mvp/phase-02-database-and-passage-search.md:14` or `scripts/harness/run-evals.py:79-86`. Each finding also gives a concrete failing case. A short name such as `PLAN:41`, `S5:143` or a bare line number with no file path is not a valid finding. Do not use an alias or a bare line number anywhere in a finding.
5. For a pull request, record the CI check names and results on the reviewed head from GitHub Actions. `PASS` requires the required CI checks on the reviewed head to be green; gate 6 of `scripts/harness/check-merge-gates.py` checks the `harness-checks` CI result.
6. Write the verdict: `PASS` or `CHANGES NEEDED`, the reviewed commit hash, and the CI check names and results you observed.

For a pull request, post the review as a PR comment with `gh pr comment`. The comment must follow this layout:

- The first line is exactly `PASS` or `CHANGES NEEDED`, alone on the line, with nothing before or after it.
- One line starts with `Reviewed commit` and gives the full 40-character head hash.
- One `Reviewer:` line naming the reviewer model (such as `Claude Opus 5.6` or `Gemini 4 Neon`).
- When the reviewer is `Gemini 4 Neon`, include `Fallback: Claude has no allowance` on its own line.
- A `CHANGES NEEDED` comment lists its findings under a `## Findings` heading, one finding per line, each in the form from step 4. A `CHANGES NEEDED` comment with no finding in that form is not a valid review.

For a plan review, return the review directly in your reply. Step 5 and the CI check apply only to pull requests.
