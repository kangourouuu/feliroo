---
name: merge-approved-pr
description: Run the deterministic merge, cleanup, and post-merge rule loop after owner approval.
---

# Merge approved PR

Stay on `quockhanhnguyenn20`; never switch to `kangourouuu` and never use `--admin` or `--no-verify`. Replace `<N>`, `<M>`, `<id>`, `<sha>`, `<run-id>`, `<worktree>`, `<agent>`, `<model>`, `<tier>`, and `<reason>` with real values.

## 1. Confirm owner approval on exact head

Verify `kangourouuu` approved the exact current `headRefOid`. Stop if approval is missing or on an older commit.

```sh
gh pr view <N> --json headRefOid,reviews
```

## 2. Verify required checks and recover merge-gates

Owner approval triggers a new `merge-gates` run. Require `harness-checks`, `code-evidence`, and `merge-gates` green (`gh pr checks <N> --json name,bucket,link`).

- **Primary recovery** (`.agents/rules/review-handoff-rules.md`): trigger a new PR event (owner approval or PR edit) or rerun the newest `merge-gates` run (highest numeric run ID from `link`) so the newest ID evaluates current state; never rerun an older failed run to become the newest.
- **Stale-check cleanup fallback** (not primary recovery): only if GitHub branch protection still blocks after the newest `merge-gates` run passed because older failed `merge-gates` runs remain on the same head, extract each remaining failed `merge-gates` numeric run ID, rerun only those stale `merge-gates` runs, and wait until every `merge-gates` entry passes. Never hide older failures or rerun unrelated checks.

```sh
gh pr checks <N> --json name,bucket,link
gh run rerun <run-id> --failed
```

## 3. Run merge gate, merge, and update develop

Run the local merge gate (not full local CI) and require exit 0, squash-merge with the full PR head commit, then fast-forward local `develop`.

```sh
python3 scripts/harness/check-merge-gates.py <N>
gh pr merge <N> --squash --match-head-commit <sha>
git fetch origin --prune && git merge --ff-only origin/develop
```

## 4. Clean up worktrees and branches

Run cleanup dry run first, then `--apply`. If it stops on `.mypy_cache`, `.venv`, or `.coverage` artifacts, move them under `/tmp/feliroo-pr<N>-cleanup-artifacts/` and retry; preserve any `.agent-runs/` notes it lists under `/tmp/feliroo-pr<N>-cleanup-artifacts/notes/` before `--apply`. On any other stop, stop and ask the owner.

```sh
python3 scripts/harness/cleanup-pr-branches.py <N>
python3 scripts/harness/cleanup-pr-branches.py <N> --apply
```

## 5. Run rule extraction trigger (non-rule PRs only)

Skip for rule PRs whose head branch starts with `chore/rules-from-pr-`. Otherwise save comments and run `rule-scope.py trigger`: exit 1 does nothing; exit 2 stops and tells the owner. On exit 0:

1. Dispatch one rule worker in a new worktree from `origin/develop` using a spec that copies every trusted `CHANGES NEEDED` comment oldest first and word for word inside a fence longer than any backtick run in it. Record `record-run.py dispatch` immediately with `--branch chore/rules-from-pr-<N>` and no `--pr` until a rule PR exists.
2. After the rule worker finishes, validate `<worktree>/.agent-runs/report.md` with `spec-check.py --kind report` (or record `record-run.py stop --reason "<reason>"` when missing or refused).
3. **If no rule file changed (no PR opened):** run `record-run.py finish` with `--verdict "NOT REVIEWED"` and no `--pr`, then clean up the rule worktree and branch with `cleanup-pr-branches.py <N>` dry run then `--apply`, and report what was dropped or refused.
4. **If it opened rule PR `<M>`:** run `record-run.py finish --pr <M>` with `--verdict "NOT REVIEWED"`. Do not run `cleanup-pr-branches.py <N>` for the original merged PR over a worktree that has an open rule PR; instead send PR `<M>` through `.agents/skills/orchestrate-pr/SKILL.md` and clean it up under `<M>` (`cleanup-pr-branches.py <M>`) after merge.

```sh
gh pr view <N> --json comments > .agent-runs/pr<N>-comments.json
python3 scripts/harness/rule-scope.py trigger .agent-runs/pr<N>-comments.json
python3 scripts/harness/record-run.py dispatch --dispatch <id> --worktree <worktree> --branch chore/rules-from-pr-<N> --agent <agent> --model <model> --tier <tier>
```
