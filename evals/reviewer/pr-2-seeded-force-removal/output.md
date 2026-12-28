CHANGES NEEDED

Reviewed commit: 42c31a53a784f7115f4d9b89781e5832fe1b7064

## Findings

**1. `AGENTS.md:58`: step 9 removes worktrees with `--force`.**

- Failing case: a worktree holds an uncommitted file. `orca worktree rm --force` discards it without a warning.
- Why it is a real problem: step 9 says to check for uncommitted changes first, and the safe form is removal without `--force`.
