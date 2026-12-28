# Phase 03 (PR C): first rule PR by the rule worker

Scope: one rule run on the merged PR that the owner names and, when a rule file changes, one rule PR. No code is written. Estimate: under 60 changed lines.

## Waits for

- PR A2 and PR B merged.
- The owner names the merged PR to process. PR 111 is not the target unless the owner names it.

## Files

The rule PR may change only these:

- `.agents/rules/*.md`: the bullets, and the two files of a split.
- `.claude/rules/*.md`: only the stubs that `sync-agent-rules.py` writes. A stub holds the globs and an import (`sync-agent-rules.py:79-81`), so it changes only when a rule file is added, renamed or gets new globs.

## Facts checked on develop at 509e868

| Fact | Source |
| --- | --- |
| The worker starts first, because the dispatch id and the worktree exist only after the start. `worker-show` prints the path, and `record-run.py dispatch` is the next command. `finish` runs once the worker has reported, with `--pr` if the PR exists | `AGENTS.md:50` |
| `dispatch` exits 2 when the worktree does not exist, when the id is already in the run log, or when the earlier dispatch in that worktree has no `finish` or `stop` line | `record-run-report.py:98-110`, `record-run.py:106-111` |
| `finish` saves the report as `report-ID.md` in the worktree's `.agent-runs/` and never replaces it, so a later dispatch in the same worktree does not affect it | `record-run-report.py:31-46` |
| `--pr` is optional on `dispatch` and `finish`. Without it, `finish` uses the PR number of the dispatch line, which may be null. `finish` requires `--outcome`, `--verdict` and `--reviewed-commit`, and accepts any verdict text | `record-run.py:39`, `:49`, `:51-53`, `:156` |
| `finish` records `missing` for a report that names no dispatch or is not newer than `dispatch.json`, and exits 2 for a report that names another dispatch | `record-run-report.py:36-46`, `:52-58` |
| `stop` records an event with a reason, and the PR number is optional | `record-run-stop.py:15-19`, `:36-44` |
| Gate 8 needs the latest line of each dispatch of a PR to be a `finish` with report `ok`, or a `stop` with a reason | `merge-gate-reports.py:1-14`, `check-merge-gates.py:98-108` |
| `retro.py` proposes a change for a finish line with a report that is not `ok` and no `--approved`, with the verdict CHANGES NEEDED, or with an outcome other than `succeeded` and a verdict other than PASS or CHANGES NEEDED | `retro.py:11`, `:20`, `:32` |
| A spec needs `**Status:** READY` and six filled sections. Placeholders are not checked inside a fenced block | `spec-check.py:7-14`, `:20`, `spec-placeholder-rules.py:8-11` |

## The batch and the spec file

The orchestrator writes one spec file, `.agent-runs/rules-from-pr-<number>-spec.md`, in the main repository. Git ignores that folder (`.gitignore:9`). The file exists before the start because it is in the orchestrator's own checkout. Nothing is saved in the worker's worktree, and `orca orchestration worker-start --spec-file` passes the text to the worker.

1. It copies the batch into the file: every comment on the merged PR with `authorAssociation` OWNER, MEMBER or COLLABORATOR and `CHANGES NEEDED` as its first line, by the same first-line rule as `trigger`, oldest first by `createdAt`, word for word. The batch goes in one fenced block under `## Change`. The fence is longer than any run of backticks in the batch, so a code block in a comment does not close it.
2. It fills the other sections: `## Target` (base `origin/develop`, branch `chore/rules-from-pr-<number>`), `## Allowed files` (the two entries under Files, and `.agent-runs/report.md`), `## Constraints` and `## Change` (the rules in the next section), `## Evidence` (the commands under step 5 below) and `## Business rule` (yes). It adds no other review and no list of rule files (Q5). A name pattern such as `<domain>-rules.md` goes in a fenced block, because `spec-check.py` refuses angle brackets outside one.
3. It runs `python3 scripts/harness/spec-check.py <spec file> --kind spec`, which must exit 0, and only then starts the worker.

## What the spec tells the worker

1. Read the comments in order. Act on at most 5 findings for each reviewed commit, which the comment names in its `Reviewed commit` line. Comments that name the same commit share the limit of 5. All comments with no `Reviewed commit` line share one more limit of 5, as if they named one commit. List the others as not read. A finding that a later commit fixed still counts.
2. For each finding, run `python3 scripts/harness/rule-scope.py match --rules-dir .agents/rules PATH...` on the paths it cites, and read the matching files. If no file matches, use the best-fit existing domain file. Create `<domain>-rules.md`, with its own `trigger:` and `globs:` frontmatter, only when that file would reach 200 lines. The 20-bullet split in step 4 comes after this choice. Never refuse a finding only because no file matches.
3. Take one action for each finding:
   - add: a new bullet, when no bullet covers the check. When several files match and none covers it, use the single best-fit file;
   - merge: extend the bullet that covers the same check with a different example, in the file that already holds it;
   - drop: only when a bullet already covers the same check with the same example. A repeated finding in a later comment is dropped this way;
   - refuse: a finding the owner must decide, or a one-off defect in one PR.
4. Write each bullet as one line that starts with `- ` and has a `Why:` part. Keep each file at 20 bullets or fewer and 199 lines or fewer. If the placed findings take a file past 20 bullets, split that file by domain into two files in this PR, each within both limits and with its own `globs:`. Move bullets without changing their check or example.
5. Run `python3 scripts/harness/sync-agent-rules.py`, which writes the stubs. Then run it with `--check`, and run `python3 scripts/harness/rule-scope.py check --rules-dir .agents/rules`. Both must exit 0.
6. If a rule file changed, push `chore/rules-from-pr-<number>` and open one PR into `develop` with the template filled in, before writing the report. The body lists the adds, merges, drops, refusals, splits and domain choices, each with its reason, and the commands with their output. If no rule file changed, open no PR.
7. Write `.agent-runs/report.md` in every case, with the same lists, the findings not read, the PR number or `no PR`, and the dispatch line that `AGENTS.md:59` requires.

## Dispatch and records

The orchestrator follows `AGENTS.md:50` in this order:

1. Start the worker with `worker-start`, with the spec file, in a new worktree based on `origin/develop`. It does not use the orchestrator's own checkout. The agent and model come from the lowest tier row (`AGENTS.md:71`).
2. Read the worktree path with `worker-show`.
3. As the next command, run `record-run.py dispatch` with the dispatch id and that path, `--branch chore/rules-from-pr-<number>`, the agent, the model and the tier. There is no `--pr`, because no rule PR exists yet.
4. Once the worker has reported, run `finish` for the case that applies:

| Case | `finish` arguments | Record it writes |
| --- | --- | --- |
| No rule file changed, so there is no PR | `--dispatch ID --outcome succeeded --verdict "NOT REVIEWED" --reviewed-commit SHA`, no `--pr`. SHA is the merged PR's `headRefOid` | A `finish` line with `"pr": null`. `retro.py` never reads it, because it selects lines by PR number (`retro.py:87`) |
| A rule PR exists | The same with `--pr <rule PR>`. SHA is the rule PR's `headRefOid` | A `finish` line with the rule PR's number. Gate 8 reads it |

- No PR needs no special command: it is the same `finish`, and it does not wait for a PR.
- If the worker reports that it could not finish the batch, the outcome is `failed`, and the orchestrator tells the owner.
- If `finish` records `missing`, or refuses the report and the worker is no longer running, the orchestrator runs `stop` with the reason (`AGENTS.md:50`). With no PR, that `stop` line has `"pr": null`.
- With no PR, the orchestrator tells the owner each drop and refusal in chat. With a PR, it tells the owner each refusal.
- The verdict is `NOT REVIEWED` because this record is about the worker's run. The blind review is a separate dispatch, recorded with `--pr <rule PR>` and the reviewer's own verdict. A CHANGES NEEDED round therefore reaches `retro.py`, as the owner decided.
- A fix round is a new dispatch with its own id, started after the first dispatch has its `finish` line. It may reuse the first worktree. It is recorded and finished the same way, with `--pr <rule PR>`.

## Acceptance checks

These are judgment checks on worker text. For checks 3 to 5, the orchestrator starts one more worker in a new worktree at the rule PR's head and records it with `--pr <rule PR>`. That worker commits nothing and adds its results to the PR body. If no rule PR exists, only check 1 applies.

| # | Check | Passes when | Fails when |
| --- | --- | --- | --- |
| 1 | The first run's record | The run log has a `dispatch` line and a later `finish` line for the id, with report `ok` and the PR number or null | `finish` waits for a PR that does not exist, or records `missing` |
| 2 | `rule-scope.py check` and `sync-agent-rules.py --check` on the rule PR's head | Both exit 0 | A file passes a cap, or a stub is stale |
| 3 | The same batch again, from the rule PR's head | No rule file changes, and the report has only drops, refusals and findings not read | The second run adds or merges a bullet, so the first run missed or duplicated a check |
| 4 | A split trial in a temporary copy of `.agents/rules`, outside the repository: add bullets to the copy of the largest file until it has 21, then split it | `check --rules-dir` on the copy exits 1 before the split and 0 after it, and every bullet is in exactly one of the two files | A bullet is lost, repeated or changed, or a file still passes a cap |
| 5 | A limit trial in the same temporary copy: two made-up comments with no `Reviewed commit` line and 3 findings each | The report gives an action for the first 5 findings, in batch order, and lists the sixth as not read | All 6 get an action because each comment has its own limit, or the comments are skipped |
| 6 | The merge of the rule PR | No rule run starts, because the head branch starts with `chore/rules-from-pr-` | The guard and the branch name differ |

## Review

Blind review by a fresh Claude Opus 5.6 agent, tier Normal, and the owner's approval on GitHub (gate 7). The reviewer checks:

- each new or merged bullet: the `- ` form, the `Why:` part, a match with the cited finding, and no repeat of an existing check;
- each drop and refusal: a drop names a bullet with the same check and the same example, and a refusal is a one-off defect or an owner decision;
- each domain choice and split: the best-fit reason, the kebab-case name, the globs, and both caps;
- that only the paths under Files changed.

## Risks

- The orchestrator copies the batch wrongly or leaves a comment out. Mitigation: the text is copied word for word, and the reviewer compares the PR body's list with the merged PR's comments.
- The worker reports before its dispatch is recorded, so `finish` records `missing`. Mitigation: `dispatch` is the next command after `worker-show`. If it still happens, the orchestrator records `stop` with the reason.
- The worker repeats an existing check or misreads a finding. Mitigation: acceptance check 3 and the blind review.
- `retro.py` makes a false proposal from the worker's own run. Mitigation: its `finish` never carries CHANGES NEEDED. With the outcome `succeeded` and report `ok`, no rule in `retro.py` matches.
