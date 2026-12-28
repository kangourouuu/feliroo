# CI-only blind review and quality-gate merge gate

Status: proposed; needs blind plan review and owner approval. Touches guardrail paths (`AGENTS.md`, `.agents/`, `.claude/skills/`, `scripts/harness/`), `docs/outer-harness-overview.md` and `evals/`.

## Goal

The owner decided that final checks must come only from public GitHub Actions, not from a reviewer running tests and `quality-gate.py` locally and reporting the result from memory. Make blind PR review read the PR's GitHub Actions results instead of running tests or `quality-gate.py` locally, and make merge gate 6 verify that the `harness-checks` CI check passed on the reviewed head instead of parsing a reviewer-posted quality-gate line.

## Facts checked on `origin/develop` at `f10f80704f5c5ff42eeab15b0f79c80b7190324c`

| Fact | Check |
| --- | --- |
| Public repo `kangourouuu/feliroo` has required checks `harness-checks`, `code-evidence`, `merge-gates` on `develop` and `main`; `Harness checks` run `52293390017` passed on `develop` in 11m6s | `gh api repos/kangourouuu/feliroo/branches/develop/protection`, `gh run view 52293390017` |
| `.github/workflows/harness-checks.yml:14` is the `harness-checks` job and line 46 runs `python3 scripts/harness/quality-gate.py --base origin/develop` | Read the file |
| `scripts/harness/check-merge-gates.py:74-78` makes gate 5 pass on a reviewer verdict when no checks exist; lines 81-87 make gate 6 read the reviewer's `quality-gate.py` line; lines 118-127 wire both into the eight gates | Read the file |
| `scripts/harness/review-checks.py:8` and `:42-47` parse the reviewer quality-gate line; `scripts/harness/score-pr-review.py:22-26` also require that line | Read both files and `scripts/harness/test_score_pr_review.py` |
| `scripts/harness/merge-gates-ci.py:29-44` reads `gh pr checks` from GitHub, removes only its own `merge-gates` check, and calls the same `evaluate_gates`; `scripts/harness/test_merge_gates_ci.py` supplies `harness-checks` as a passing check | Read both files |
| `.agents/skills/blind-review/SKILL.md:13` tells the reviewer to run tests and project checks locally; `:16` tells it to run `quality-gate.py`; `:23` requires the quality-gate line; `:26` repeats that for pull requests | Read the file |
| `AGENTS.md:60` says the blind PR reviewer checks out the branch and runs the tests; `.agents/rules/review-handoff-rules.md:8` requires rerunning the scope test and quality gate, and `:15` matches quality-gate result lines | Read both files |
| `docs/outer-harness-overview.md:11`, `:17`, `:26-27`, `:35` and `:48-81` describe the local quality-gate line, reviewer local runs and the private-repo Actions state | Read the file |
| `scripts/harness/check-merge-gates.py` has 197 lines and `scripts/harness/test_check_merge_gates.py` has 199 lines; `quality-checks.py` enforces a 199-line cap | `wc -l` and read `quality-checks.py` |
| `evals/gates/gate-6-quality-gate` checks the old reviewer-line rule; `evals/gates/gate-1-review-verdict` expects gates 1 and 6 to fail; `evals/gates/gate-5-checks` has only a pending `harness-tests` check; `scripts/harness/fixtures/merge-gates/pr-checks.json` has no `harness-checks` check | Read the fixture files |

## Changes

### Gate 6 and gate 5 in `scripts/harness/check-merge-gates.py`

- Keep eight gates in the same order and names. Gate 6 stays `quality gate`.
- Change `check_quality_gate` to take the GitHub checks list, not the verdict text. It returns pass only when a check named `harness-checks` exists with `bucket` `pass`. It fails with a message when the check is missing or has another bucket, including `pending`, `fail`, `cancel` or `skipping`. The CI job `harness-checks` is what runs `quality-gate.py`, so gate 6 now proves the quality gate from CI, not from the reviewer's comment.
- Change `check_checks` to fail closed when the checks list is empty instead of following the reviewer's verdict. All non-empty checks must still be `pass` or `skipping`.
- Keep gate 1 checking the review comment, gate 2 the base branch, gate 3 the title and commits, gate 4 the PR template, gate 7 owner approval, and gate 8 worker reports. No gate numbers or names change.
- Stay within 199 lines in `check-merge-gates.py` and `test_check_merge_gates.py`. If a helper is needed, register a new module in `GUARDED_HARNESS` in `scripts/harness/protected-paths.py` instead of exceeding the cap. Prefer no new module if the change fits.

### Remove the reviewer-reported quality-gate line from the scorer

- Remove `QUALITY_GATE_RE`, `INDENTED_CODE_RE` and `quality_gate_codes` from `scripts/harness/review-checks.py`; remove the quality-gate requirement from `scripts/harness/score-pr-review.py` and keep verdict format, reviewed commit and finding-location checks.
- Update `scripts/harness/test_score_pr_review.py`, `scripts/harness/test_review_grouping.py` and `scripts/harness/fixtures/score-pr-review/shared.json` to stop putting or requiring the quality-gate line. Keep the same coverage of verdict, reviewed commit, findings and malformed data.
- Old saved reviewer outputs in `evals/reviewer/` may keep a quality-gate line; the scorer will ignore that extra line, and no saved expected result changes.

### Blind-review skill and rules

- Update `.agents/skills/blind-review/SKILL.md`:
  - Step 2: for a pull request, check out the branch and inspect the diff and repository; do not run tests or `quality-gate.py` locally. Read the PR's GitHub Actions checks on the reviewed head, for example with `gh pr checks`.
  - Step 5: record the GitHub Actions check names and results for the reviewed head; do not rerun tests or the quality gate locally.
  - Remove the required `quality-gate.py` line from the PR comment layout. The comment keeps the exact first-line `PASS` or `CHANGES NEEDED`, the `Reviewed commit` line with the full 40-character hash, and the `## Findings` layout for `CHANGES NEEDED`. State that `PASS` requires the required CI checks on the reviewed head to be green, and gate 6 of `check-merge-gates.py` checks the `harness-checks` CI result.
  - Update the final plan-review sentence so the CI check step applies only to pull requests.
- Sync `.claude/skills/blind-review/SKILL.md` with `python3 scripts/harness/sync-agent-copies.py`; `.claude/skills/` changes and needs owner approval.
- Update `AGENTS.md:60` so the blind PR reviewer checks out the branch, inspects the diff and repository, reads the PR's GitHub Actions checks on the reviewed commit, does not run tests or the quality gate locally, and posts the verdict with the reviewed commit hash and CI check evidence.
- Update `.agents/rules/review-handoff-rules.md` line 8 to run only the targeted test file for changed behavior and rely on public CI for full checks instead of rerunning the quality gate locally; update line 15 to match trusted review verdicts only (remove the quality-gate result-line clause). Keep `.claude/rules/` stubs consistent; `sync-agent-rules.py --check` must pass.

### Live documentation and eval fixtures

- Update `docs/outer-harness-overview.md`:
  - The blind review step reads CI checks and does not run tests locally.
  - The CI merge gate reads the PR, newest verdict, approval and checks from GitHub, with no quality-gate line.
  - Explain gate 5 fails closed when no checks exist and gate 6 requires the `harness-checks` check to pass.
  - Remove the stale private-repo "Actions jobs do not start" current-state text and record that the public repo has Actions enabled with the three required checks, while gate 8 remains local-run-log only and a PR into `main` still fails gate 2 by design.
- Update `evals/gates/gate-6-quality-gate` to test the CI rule: a passing `PASS` review without a quality-gate line, with checks that pass but omit `harness-checks`, must fail only gate 6. Update its rule text to say the `harness-checks` CI check must pass on the reviewed head.
- Update `evals/gates/gate-1-review-verdict` to expect only gate 1 (a `CHANGES NEEDED` verdict fails review; gate 6 can still pass on green CI).
- Update `evals/gates/gate-5-checks` to keep gate 6 green (include a passing `harness-checks` check) and fail only gate 5 through another failing check.
- Update `scripts/harness/fixtures/merge-gates/pr-checks.json` to include a passing `harness-checks` check. Update `scripts/harness/fixtures/merge-gates/pr-view.json` and `cases.json` for the new rule:
  - Cases where the verdict asks for changes fail only gate 1, not gate 6.
  - A case with no `harness-checks` check fails gate 6.
  - Cases with failed or pending checks fail gate 5; include a case where `harness-checks` itself fails, which fails gates 5 and 6.
  - Cases with no checks fail gates 5 and 6 instead of passing on the reviewer verdict.
  - Remove the old quality-gate result-line cases (inside a sentence, fence, quote, table row, list item, failed run and conflicting runs) and keep at least one case failing each of gates 1 through 8 so `test_saved_cases_fail_exactly_the_expected_gates` still sees all eight.
- Keep `scripts/harness/test_merge_gates_ci.py` aligned with the `harness-checks` fact; update its `fake_gh_for_facts` only if needed, and add no new workflow changes.
- Keep `scripts/harness/test_check_merge_gates.py` under 199 lines by updating its existing tests (`test_no_checks_reported_exits_0` becomes an exit-1 test) and using the JSON cases for new scenarios. Do not add a second full test run or `|| true` to CI.

## Files

- `AGENTS.md`
- `.agents/skills/blind-review/SKILL.md`
- `.claude/skills/blind-review/SKILL.md`
- `.agents/rules/review-handoff-rules.md`
- `docs/outer-harness-overview.md`
- `scripts/harness/check-merge-gates.py`
- `scripts/harness/review-checks.py`
- `scripts/harness/score-pr-review.py`
- `scripts/harness/test_check_merge_gates.py`
- `scripts/harness/test_score_pr_review.py`
- `scripts/harness/test_review_grouping.py`
- `scripts/harness/test_merge_gates_ci.py`
- `scripts/harness/fixtures/merge-gates/cases.json`
- `scripts/harness/fixtures/merge-gates/pr-checks.json`
- `scripts/harness/fixtures/merge-gates/pr-view.json`
- `scripts/harness/fixtures/score-pr-review/shared.json`
- `evals/gates/gate-1-review-verdict/expected.json`
- `evals/gates/gate-1-review-verdict/facts.json`
- `evals/gates/gate-5-checks/expected.json`
- `evals/gates/gate-5-checks/facts.json`
- `evals/gates/gate-6-quality-gate/expected.json`
- `evals/gates/gate-6-quality-gate/facts.json`

## Tests

Write the tests first and commit them before the code:

- In `test_check_merge_gates.py` and `cases.json`: a missing `harness-checks` check fails gate 6; a failing/pending/skipping `harness-checks` check fails gates 5 and 6; a passing `harness-checks` with another failing check fails gate 5 but passes gate 6; no checks fails gates 5 and 6; `CHANGES NEEDED` with green checks fails only gate 1; a `PASS` comment with no quality-gate line passes when checks pass.
- In `test_score_pr_review.py`: a `PASS` comment with no quality-gate line and a `CHANGES NEEDED` comment with no quality-gate line still pass the scorer when their reviewed commit and findings are valid; removing or corrupting the reviewed commit still fails; the old quality-gate line is ignored.
- In `test_merge_gates_ci.py`: the CI gate uses the same checks facts and passes gate 6 when `harness-checks` is green; an empty checks list fails gates 5 and 6.
- In `evals/gates`: the three changed gate cases pass under `run-evals.py`, and the existing reviewer and handoff cases stay unchanged and pass.
- In `test_merge_gates_ci.py` and the JSON fixtures, keep the checks fixture free of `merge-gates` where the CI code removes its own check; do not weaken the existing removal test.

## Acceptance

- `check-merge-gates.py` reports gate 6 as the `harness-checks` CI result and never reads a quality-gate line from the review comment.
- A PR with no CI checks fails gate 5 and gate 6; a PR with a failing `harness-checks` check fails gate 6; a PR with a green `harness-checks` check passes gate 6 even without a quality-gate line in the review.
- `blind-review` skill, `AGENTS.md`, `review-handoff-rules.md`, and `docs/outer-harness-overview.md` do not instruct running tests or `quality-gate.py` locally for a PR review, and the `.claude/skills/blind-review/SKILL.md` copy matches `sync-agent-copies.py`.
- `sync-agent-rules.py --check`, `sync-agent-copies.py --check`, `spec-check.py`, `quality-gate.py`, and the full harness/snapshot/eval checks pass in public GitHub Actions on the PR head; the owner approves the guardrail paths in gate 7.
- `check-merge-gates.py` and `test_check_merge_gates.py` stay under 200 lines and the PR diff stays under 400 changed lines.

## Risks

| Risk | Response |
| --- | --- |
| The CI merge gate runs before `harness-checks` exists, so gate 5 or 6 fails transiently | Fail closed is intended; rerun `merge-gates.yml` after `harness-checks` finishes as `docs/outer-harness-overview.md` already requires. |
| A failing `code-evidence` check also blocks the PR | Gate 5 already requires all checks green; no change beyond keeping the check list strict. |
| A reviewer stops finding defects once it cannot run tests | The reviewer still reads the diff, repository tests and CI check logs; CI must run the full suite on the head. Reviewer follow-up can add targeted checks from reading code without replacing CI. |
| Gate 6 duplicates gate 5's all-green rule | Gate 6 names the specific `harness-checks` check so a PR cannot pass the quality-gate gate merely because another check exists; both fail closed. |
| Historical plans and old `.agent-runs` specs still mention the old quality-gate line | They are historical records; the live AGENTS/skill/rules/docs and active tests are updated, and PR 5's old spec is replaced by new CI-only wording. |
| The public repo `main` branch now requires `merge-gates`, which fails PRs into `main` because gate 2 requires `develop` | This plan does not change branch protection; the owner must decide later whether `merge-gates` stays required on `main` or release PRs use a different rule. Record it as an open owner note, not part of this change. |

## Owner approval needed

This plan changes guardrail paths (`AGENTS.md`, `.agents/skills/blind-review/SKILL.md`, `.claude/skills/`, `scripts/harness/`, `.agents/rules/`) and live docs. After a blind plan review passes, ask the owner to approve the plan before the implementation worker starts. The implementation PR also needs owner approval in gate 7.
