**Status:** READY

## Target

- Repository: Feliroo
- Base commit: <commit-hash>
- Branch: <type>/<short-description>
- Goal: <one-sentence outcome>

## Change

- <exact behavior to add or change>

## Allowed files

- <path/to/file>

## Constraints

- Edit only the files listed under Allowed files.
- Write `.agent-runs/report.md` at the end of every turn.
- Do not stop or leave the task until `.agent-runs/report.md` is complete and passes `python3 scripts/harness/spec-check.py .agent-runs/report.md --kind report`.

## Evidence

- Failing test run before the change.
- Passing test run and coverage report after the change.
- Exit code from `python3 scripts/check-sources-and-questions.py`.

## Business rule

<yes or no>
