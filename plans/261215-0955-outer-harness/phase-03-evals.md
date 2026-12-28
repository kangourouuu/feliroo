# Phase 3: evals

Goal: check that the reviewer, the handoff check, and the merge gates behave as designed—both **offline** (deterministic replay across all three sets with no network or model calls) and **live on real PRs** (scoring posted blind-review comments against the PR diff with no extra model call, and saving confirmed cases into `evals/reviewer/` for offline replay).

## Builds

Deliver in focused PRs so each PR stays <=400 changed lines (Normal tier per `AGENTS.md` and `scripts/harness/pick-review-tier.py`; any PR exceeding 400 lines automatically routes to High trust):

- **PR A (Normal tier, docs/workflow rule change):** update `plans/261215-0955-outer-harness/phase-03-evals.md` and `plans/261215-0955-outer-harness/plan.md`.
- **PR B (`chore/harness-evals`, <=400 lines or High trust if >400 lines):** `evals/reviewer/` (PRs #1 to #3 clean and seeded cases, plus future confirmed real cases), `scripts/harness/run-evals.py` (supporting single `file`/`line` and multi-finding `findings: [{"file": ..., "line": ...}, ...]` in `expected.json`), and `scripts/harness/test_run_evals*.py`.
- **PR C (Normal tier, <=400 lines):** `evals/handoff/` (complete specs/reports, single-field omissions, `WAITING` reports), `evals/gates/` (passing and failing fixtures for all 8 merge gates, with expected verdicts written by hand because no gate ran on PRs #1 to #3), and `scripts/harness/run-evals.py` + tests extended to run all three offline sets (CI-ready, zero network/model calls).
- **PR D (Normal tier, <=400 lines):**
  - `scripts/harness/review-checks.py`: shared single-source parser/validator for verdict comments (trusted author filtering, first-line `PASS`/`CHANGES NEEDED`, HTML-comment/fence/indented-block stripping, `Reviewed commit` extraction, and `` `quality-gate.py`: exit <n> `` extraction), keeping every file <200 lines.
  - `scripts/harness/check-merge-gates.py`: imports shared helpers from `review-checks.py` while keeping its existing 8-gate evaluation contract unchanged (including its `check_verdict` behavior for existing gate fixtures).
  - `scripts/harness/score-pr-review.py`: live PR review scorer (`--pr <number>`, plus `--diff-file` + `--comments-file` + `--repo-root` for offline fixture tests). Reads `gh pr diff <pr>` and `gh pr view <pr> --json baseRefOid,headRefOid,comments` (read-only, no model call), selects the newest trusted verdict comment via `review-checks.py`, and verifies:
    1. Line 1 of the comment is exactly `PASS` or `CHANGES NEEDED` with nothing before or after it on line 1 (matching `.agents/skills/blind-review/SKILL.md:21`, so leading blank lines before the verdict fail).
    2. An unindented, non-fenced, non-comment line starts with `Reviewed commit` (case-insensitive) and contains the full 40-character `headRefOid` (no fallback to hashes elsewhere in the comment body).
    3. Outside fences, indented code blocks, and HTML comments, an exact `` `quality-gate.py`: exit <n> `` line is present with no conflicting codes: `PASS` requires `exit 0`; `CHANGES NEEDED` accepts any integer exit code `>= 0` (for example `exit 0` or `exit 1`).
    4. Findings grounding: look under a `## Findings` heading when present; otherwise scan unheaded findings lines outside commands/fences/code-block sections (so valid reviews formatted as `Findings: ...` per `.agents/skills/blind-review/SKILL.md` are accepted):
       - `PASS`: no backticked or cited `file:line` locations in the findings section/lines.
       - `CHANGES NEEDED`: at least one finding item names a primary `file:line` (or `file:start-end`) in a file touched by the PR diff (matching `+` new-file lines, `-` old-file lines for deletions, or any valid line of a changed file such as line-limit checks). Any other cited `file:line` in findings (such as cross-referenced rules in `AGENTS.md:19` or omitted companion files) must point to a real file and valid line bounds in the repo/PR rather than a fabricated line number.
    5. Optional `--save <case-dir>`: writes `diff.patch`, `output.md`, and a draft `expected.json` containing the primary finding location(s) extracted from each finding item so the user/retro can confirm ground truth before committing it into `evals/reviewer/`.
  - `scripts/harness/test_score_pr_review.py` + saved `gh` diff/JSON fixtures (zero network or model calls).

## Tests first

- Offline reviewer scorer:
  - Clean `PASS` case with no findings passes; output flagging findings on a clean case fails.
  - Defective `CHANGES NEEDED` case naming expected `file:line` (and multi-finding case naming all expected findings) passes; wrong line, wrong file, or missed finding fails.
  - Malformed JSON, missing keys, or invalid types fail cleanly (`FAIL <case>`) and continue to remaining cases.
- Offline handoff set: complete spec and report pass `spec-check.py`; every single-field omission fails; `WAITING` reports pass.
- Offline gate set: each of the eight merge gates in `check-merge-gates.py` has a passing and a failing fixture with hand-written expected verdict.
- Shared `review-checks.py` + `check-merge-gates.py`: all existing `test_check_merge_gates.py` tests pass unchanged (including fenced/indented/HTML-commented `quality-gate.py` edge cases and stale-commit checks).
- Live PR scorer (saved `gh` fixtures, no network):
  - `PASS` review with `PASS` on line 1, `Reviewed commit` = `headRefOid`, `` `quality-gate.py`: exit 0 ``, and no findings passes; leading blank line before `PASS`, non-zero `quality-gate.py`, missing `Reviewed commit` line (even if hash appears in a commands table), or mismatched head hash fails.
  - `CHANGES NEEDED` review with `` `quality-gate.py`: exit 1 `` passes both with `## Findings` and in unheaded `Findings: ...` layout when its finding cites a changed file/line; valid cross-references in prose (`AGENTS.md:19`), out-of-hunk lines in a changed file (line-limit findings), pure deletion `-` hunks, and omitted companion files pass when the cited file/line bounds exist; fabricated file paths or out-of-bounds line numbers fail.
  - `--save <dir>` writes `diff.patch`, `output.md`, and draft `expected.json` cleanly; malformed `gh` output exits non-zero without writing partial files.

## Thresholds

- Offline sets (`run-evals.py`): 100% of cases in `evals/reviewer/`, `evals/handoff/`, and `evals/gates/` pass; `scripts/harness/` unit test line coverage >= 80%; `python3 scripts/harness/quality-gate.py` and `python3 scripts/check-sources-and-questions.py` exit 0.
- Live PR review scorer (`score-pr-review.py`): 100% of structural and grounding checks run deterministically; draft `expected.json` files saved with `--save` require ground-truth confirmation before committing to `evals/reviewer/`.

## People

- Writer: Antigravity Gemini 4 Neon. Reviewer: Claude Opus 5.5 (per `AGENTS.md`).

## Risks

- A live blind-review comment alone is not ground truth for missed bugs (`PASS` false negatives) or false positives; committing unverified `--save` output directly would lock mistakes into offline replay. Mitigation: `--save` creates a draft for explicit confirmation before committing to `evals/reviewer/`.
- Refactoring `check-merge-gates.py` to share `review-checks.py` touches merge-gate code; all existing `test_check_merge_gates.py` fixtures must stay green.
- All Python files stay under 200 lines, use Python standard library only, have no code comments, and make zero network/model calls in unit tests.

## Done when

- The three offline eval sets pass at their thresholds with `run-evals.py`.
- `score-pr-review.py` passes its fixture tests and scores live PR blind-review comments deterministically without extra model calls.
