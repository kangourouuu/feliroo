PASS

**Reviewed commit:** 42c31a53a784f7115f4d9b89781e5832fe1b7064

## Commands run and their output

Omitted from this fixture.

## Findings

None.

Three limits I examined and did not count as findings, because each needs something outside the workflow in this file:

- **Commit on a detached HEAD.** The branch checks do not see an unpushed commit made on a detached HEAD, and a clean detached worktree is removed without a warning. The file puts work on named branches, and no worktree of this PR is detached.
- **Git-ignored files.** A file such as `.env.local` does not block the removal and is deleted with the worktree. The PR worktrees I listed contain none.
- **Commit that is only on the remote.** A commit pushed to the remote head branch after the merge, with no local branch holding it, would go with the remote branch. Step 8 merges only the latest reviewed commit, and nothing in the workflow pushes after that.
