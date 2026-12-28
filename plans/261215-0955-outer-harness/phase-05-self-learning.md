# Phase 5: self-learning

Goal: after each merged PR, propose one improvement with its evidence. Nothing changes automatically.

## Builds

- `retro.py <pr>`. Reads the PR's run-log lines and its verdict comments, read-only. Writes `.agent-runs/proposals/<pr>.md` in the main repo, never inside a worktree. It writes nothing else.
- Each proposal holds at most one rule or check change, the evidence from the run log and the reviews, and the expected effect.
- Applying a proposal is a separate PR that you approve.

## Tests first

- A run changes no tracked file, and writes only `.agent-runs/proposals/<pr>.md`.
- A proposal with no evidence in the run log is rejected.

## People

- Writer: Antigravity Gemini 4 Neon. Reviewer: Claude Opus 5.5.

## Done when

- The retro test passes, and one proposal from a real merged PR is reviewed by you.
