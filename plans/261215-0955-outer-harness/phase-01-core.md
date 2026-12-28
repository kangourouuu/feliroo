# Phase 1: core

Goal: the scripts and skills every later phase depends on.

## Builds

- `pick-review-tier.py --stage {plan,pr} --author {antigravity,claude} --lines N --files <list> --business-rule {yes,no}`. Prints the tier and reviewer from AGENTS.md section 6. `--stage plan` always returns the Normal tier for the author. `--stage pr` returns High trust when a path contains `quote`, `number`, `city`, `county`, `security` or `auth`, or is `lib/jurisdictions`, `lib/search-passages`, `lib/verify-answer`, `.claude/settings.json`, `.agents/hooks.json`, `agent-config/agy-plugin/`, or is under `.github/workflows/`. Otherwise the highest tier that fits wins. A missing business-rule flag counts as yes.
- `record-run.py`. Appends one JSON line to `.agent-runs/run-log.jsonl`: PR, head branch, dispatch, agent, model, tier, outcome, verdict, reviewed commit, each worktree with its created-on and checked-out branch, approval, and `report` (`ok` or the failing fields). At dispatch it writes `.agent-runs/dispatch.json` into the new worktree, with the dispatch id. That file marks the worktree as a worker's.
- `spec-check.py <file> --kind {spec,report}`. A spec needs target, change, allowed files, constraints, evidence, status line and business-rule flag. A report needs the handoff block and a status line: DONE, DONE_WITH_CONCERNS, BLOCKED, NEEDS_CONTEXT, or WAITING when the worker has sent an `orca orchestration ask` and must pause.
- `sync-agent-copies.py`, phase-1 mode: copies `.agents/skills/` into `.claude/skills/`. Phase 4 extends it.
- Skills in `.agents/skills/`: `write-dispatch-spec` (with its spec template beside it, which tells the worker to write `report.md` at the end of every turn), `write-handoff-report` (the report format and WAITING), `blind-review`.
- `.gitignore` lines from the shared rules.

## Tests first

- The tier table test parses AGENTS.md section 6 and fails on an unparseable change.
- Spec and report fixtures, each complete or missing one field.
- `record-run.py` writes `dispatch.json` and a run-log line, and records `report` from a saved report.
- The sync test fails on drift between `.agents/skills/` and `.claude/skills/`.

## People

- Writer: Antigravity Gemini 4 Neon. Reviewer: Claude Opus 5.5.

## Done when

- Tests pass and coverage meets the shared threshold.
- The skills are discovered in a test workspace, and the phase 0 result is cited.
