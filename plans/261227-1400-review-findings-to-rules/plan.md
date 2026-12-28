# Review findings to rules loop

Status: the owner approved the design, answered Q1 to Q8 and additions A and B, and decided the four points under "Owner answers". This revision is written against develop at 509e868. Nothing is built. PR A1 starts after a blind plan review passes and the owner approves this revision, because the plan touches guardrail paths (`AGENTS.md:54`). Every `file:line` in this folder is on develop at 509e868. A script or test named without a folder is in `scripts/harness/`.

## Goal

When a merged PR has trusted CHANGES NEEDED reviews, a rule worker reads them. For each finding it adds a bullet, merges it into an existing bullet, drops it, or refuses it for the owner. The rule worker writes the rule PR. The orchestrator writes no rule.

## Design

1. Trigger (Q1). After each merge, the orchestrator saves `gh pr view N --json comments` to a file and runs `rule-scope.py trigger` on it. Exit 0: dispatch one rule worker. Exit 1: do nothing. Exit 2: stop and tell the owner. The step is skipped for a rule PR, whose head branch starts with `chore/rules-from-pr-`.
2. Batch (Q2). The batch is every trusted CHANGES NEEDED comment on the merged PR, oldest first. The orchestrator copies it word for word into the worker's spec file, in the main repository, and only then starts the worker. The spec file does not depend on the worker's worktree, so it exists before the start. One batch gives at most one rule PR.
3. Limit (Q3). The worker acts on at most 5 findings for each reviewed commit. Comments that name the same commit share that limit, in batch order. All comments in the batch that name no commit share one more limit of 5, as if they named one commit. The report lists the other findings as not read.
4. Match (Q5). The spec lists no rule files. The worker runs `rule-scope.py match` on the paths each finding cites.
5. No match (Q4). The finding goes to the best-fit existing domain file. A new domain file for a finding is created only when that file would reach 200 lines. The 20-bullet split in Design 8 comes after this choice and does not change it. The PR body names the choice. A finding is never refused only because no file matches.
6. Actions. Add, merge, drop or refuse. Refuse only a finding the owner must decide, or a one-off defect in one PR. The worker lists each refusal in its report, and the orchestrator tells the owner in chat.
7. Merge, separate or drop (A). Merge into a bullet that covers the same check with a different example. Write a separate bullet when the check is a different rule. Drop only when a bullet already covers the same check with the same example. When several rule files match, use the one that already holds a bullet for the check. If none does, use the single best-fit file and name it, with the reason, in the PR body.
8. Caps (Q7). `rule-scope.py check` exits 1 when a rule file has more than 20 bullets, or 200 or more lines, so the largest allowed file has 199 lines. Blind review checks the caps too, with the `- ` form and the `Why:` part. Findings are placed by Design 5 and 7 first. If that takes a file past 20 bullets, the worker splits that file into two domain files in the same PR. Each has at most 20 bullets and at most 199 lines, and has its own `globs:`.
9. Records. The rule worker is started, recorded and finished like every other worker (`AGENTS.md:50`). A run with no rule PR finishes without `--pr`. The blind review of a rule PR is a separate dispatch with its own record. [phase-03](phase-03-first-rule-pr.md) gives the commands and the records.
10. Retro. `retro.py` is not changed. It reads each finish line that carries the rule PR's number (`retro.py:87`), so a reviewer's CHANGES NEEDED round on a rule PR still gives a proposal (`retro.py:20`).

## Domain map (B, accepted)

| Domain file | Domain | Globs |
| --- | --- | --- |
| `ci-workflow-rules.md` | CI workflows | `.github/workflows/*.yml`, `scripts/harness/test_harness_checks_workflow*.py` |
| `harness-hook-rules.md` | Harness hooks and run log | `scripts/harness/hook-*.py`, `scripts/harness/record-run*.py` |
| `harness-test-rules.md` | Harness tests | `scripts/harness/test_*.py` |
| `review-handoff-rules.md` | Review handoff, verdicts, PR templates | `scripts/harness/*.py` |
| `snapshot-fetch-rules.md` | Snapshot fetching | `scripts/snapshots/snapshot-*.py` |
| `snapshot-test-rules.md` | Snapshot tests and fixtures | `scripts/snapshots/test_*.py`, `scripts/snapshots/fixtures/**` |

These are the six files and globs on develop. A split adds no row here: the `globs:` of the new files say what they cover.

## Work units

| PR | Scope | Waits for |
| --- | --- | --- |
| A1 | `trigger` and `match`, 18 tests ([phase-01](phase-01-rule-scope.md)) | Owner approves this revision |
| A2 | `check`, 6 tests ([phase-01](phase-01-rule-scope.md)) | A1 merged |
| B | Trigger text in AGENTS.md and the overview, 5 tests ([phase-02](phase-02-trigger-docs.md)) | A2 merged |
| C | First rule PR by the rule worker, 6 acceptance checks ([phase-03](phase-03-first-rule-pr.md)) | A2 and B merged, owner names the PR to process |
| D | `Why:` on the 15 bullets without it, 5 checks ([phase-04](phase-04-why-backfill.md)) | A2 merged |

Each PR stays under 400 changed lines. Each one changes a guardrail path, so gate 7 needs the owner's approval on GitHub (`check-merge-gates.py:90-95`, `protected-paths.py:72-83`). `pick-review-tier.py` gives all five the tier Normal, so a fresh Claude Opus 5.6 agent reviews each one.

## Owner answers

- Q1 automatic after each merge. Q2 one rule PR per merged PR, from all its trusted CHANGES NEEDED comments. Q3 at most 5 findings per reviewed commit. Q5 the spec lists no rule files. Q6 the rule worker writes the rule PR and the orchestrator writes no rule. Q7 caps checked by code and by blind review. Q8 the `Why:` backfill has its own PR, D.
- A: the merge-or-separate rule in Design 7. B: the domain map above, unchanged.
- The four decided points: Q4 is the best-fit existing domain file, with a new file only when that file would reach 200 lines; the six-file domain map; the split at 20 bullets; `retro.py` for rule PRs stays as it is.

## Open for the owner

- None.

## Risks

- A rule run adds a bullet the owner did not want, or drops a finding that a bullet covers only in part. Mitigation: the PR body names every drop, refusal and domain choice, the blind review checks each one, and the owner approves the PR (gate 7).
- A run that changes no rule file has no PR, so nobody reviews its drops. Mitigation: the orchestrator tells the owner each drop and refusal in chat (phase 03).
- Two open rule PRs add bullets to one file, and together they pass 20. Mitigation: the next rule worker's `check` exits 1 until it splits the file. A CI gate in `harness-checks.yml` would catch it before the merge.
- A rule PR starts another run from its own review comments. Mitigation: the branch-name guard in Design 1, with a test in phase 02.
