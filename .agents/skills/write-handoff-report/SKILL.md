---
name: write-handoff-report
description: Use when a worker finishes a turn or pauses and must write .agent-runs/report.md.
---

# Write a handoff report

Write `.agent-runs/report.md` at the end of every turn. Do not stop until the report is complete.

Use this exact structure:

```markdown
## Handoff

**Status:** DONE

**Dispatch:** <dispatch id>

### Changed files

- path/to/file

### Open items

- none

### Evidence

- command and real output
```

Replace `<dispatch id>` with the `--dispatch-id` value in the `worker_done` command of your newest Orca preamble. A follow-up brings a new preamble with a new id. Write the line once, outside a code block. `record-run.py finish` refuses a report that names another dispatch, and records `missing` for a report that names none. If your preamble has no id, do not guess and do not copy an id from another file. Ask the coordinator for it and use `WAITING`.

Choose one status value for `**Status:**`:

- `DONE`: work is finished and all checks pass.
- `DONE_WITH_CONCERNS`: work is finished, with risks or caveats listed under `### Open items`.
- `BLOCKED`: progress cannot continue without outside action; explain the blocker under `### Open items`.
- `NEEDS_CONTEXT`: required facts are missing; list the needed facts under `### Open items`.
- `WAITING`: you sent an `orca orchestration ask` and must pause for the answer. Write `**Status:** WAITING` to `.agent-runs/report.md` before you pause, and record the question under `### Open items`.

Run `python3 scripts/harness/spec-check.py .agent-runs/report.md --kind report` and fix every missing item until it exits 0.
