# Phase 04 (PR D): `Why:` backfill for existing bullets (Q8)

Scope: add a `Why:` part to the 15 existing bullets that have none. Rule text only: no script, no stub and no unit test. The checks below run on the PR's head commit. Estimate: about 30 changed lines.

## Waits for

PR A2 merged, because the checks run `rule-scope.py check`. This PR may merge before or after PRs B and C.

## Files

Counted on develop at 509e868 with `grep '^- ' FILE | grep -vc 'Why:'`:

| File | Bullets | Without `Why:` |
| --- | --- | --- |
| `.agents/rules/ci-workflow-rules.md` | 4 | 1 |
| `.agents/rules/harness-hook-rules.md` | 15 | 1 |
| `.agents/rules/harness-test-rules.md` | 11 | 4 |
| `.agents/rules/review-handoff-rules.md` | 13 | 4 |
| `.agents/rules/snapshot-fetch-rules.md` | 17 | 2 |
| `.agents/rules/snapshot-test-rules.md` | 13 | 3 |
| Total | 73 | 15 |

## Edits

- Add `Why:` to each bullet without it, on the same line, as the other bullets do. The reason comes from the bullet's own text. The check, the example and the globs do not change.
- No other line changes. No bullet is added, removed, merged or moved.
- If PR C merged first, the worker counts again on the current develop and lists the new numbers in the PR body.

## Checks

| # | Check | Expected before the edit | Expected after the edit |
| --- | --- | --- | --- |
| 1 | `for f in .agents/rules/*.md; do grep '^- ' "$f" \| grep -vc 'Why:'; done` | Fails: `1`, `1`, `4`, `4`, `2`, `3` | `0` six times |
| 2 | `grep -c '^- '` on each file | The numbers in the Bullets column | The same numbers. A different number means a bullet was added or removed |
| 3 | `python3 scripts/harness/sync-agent-rules.py --check` | Exit 0 | Exit 0. Exit 1 means a glob changed |
| 4 | `python3 scripts/harness/rule-scope.py check --rules-dir .agents/rules` | Exit 0 | Exit 0. Exit 1 means a file passed a cap |
| 5 | `git diff --word-diff=porcelain origin/develop...HEAD -- .agents/rules` | Empty | Only added words, all in `Why:` parts. A removed word means a rule changed |

## Acceptance criteria

- All 5 checks give the result in the last column, and the PR body shows their output.
- `python3 scripts/harness/quality-gate.py` and `python3 scripts/check-sources-and-questions.py` exit 0.
- The PR changes only files in the table above.

## Review

Blind review by a fresh Claude Opus 5.6 agent, tier Normal, and the owner's approval on GitHub (gate 7), because `.agents/` is a guardrail path. The reviewer checks that each `Why:` states a reason taken from its bullet, that no check or example changed, and that all 5 checks ran on the head commit.

## Risks

- A `Why:` gives a reason that is not in the bullet, so the rule's meaning shifts. Mitigation: the review compares each reason with its bullet, and check 5 shows that no existing word changed.
- The backfill changes a glob and moves a rule's scope. Mitigation: check 3 must exit 0.
- The count of 15 goes stale if PR C merges first. Mitigation: check 1 counts on the head commit, and the worker counts again before it edits.
- PRs C and D change the same bullet and conflict. Mitigation: the second PR is updated from develop, its checks run again, and it gets a new review of its new head.
