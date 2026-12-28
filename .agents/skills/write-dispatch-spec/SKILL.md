---
name: write-dispatch-spec
description: Use when writing a dispatch spec before assigning a task to a worker.
---

# Write a dispatch spec

Start from `spec-template.md` beside this skill.

Fill every required item so none are empty:

- `**Status:** READY`: keep a non-empty status line at the top of the spec.
- `## Target`: name the repository, base commit, branch, and goal.
- `## Change`: state the exact behavior to add or fix.
- `## Allowed files`: list every file the worker may create or edit.
- `## Constraints`: state rules, limits, and out-of-scope work. Keep the requirement that the worker writes `.agent-runs/report.md` at the end of every turn and does not leave until the report is complete.
- After any dispatch call, including a re-dispatch, the worker rewrites .agent-runs/report.md, because the report must be newer than .agent-runs/dispatch.json.
- When a previous PR for the same kind of task failed review, copy each failing reviewer finding into `## Constraints` with its file, its line and the case that failed.
- `## Evidence`: list the test commands, coverage checks, and outputs the worker must include.
- Each shell command in a worker's spec does one purpose and uses literal paths: no shell variables and no redirect into a computed path.
- `## Business rule`: write `yes` if the change touches a product or workflow rule, or `no` if it does not.
- Put every command template in a fenced block. Outside a fenced block, no unfilled placeholder in angle brackets and no `TBD` may appear, not even in a code span, a sentence, a label, a table cell or a blockquote.
- The one exemption is a `Base commit` or `Branch` line written as `TBD: ` followed by a reason, optionally with a list marker or bold markers. The reason must not be empty and must not contain another `TBD`.

Before dispatching, run this command with the placeholder replaced by the spec file path:

```
python3 scripts/harness/spec-check.py <spec-file> --kind spec
```

Fix every reported item until the command exits 0.
