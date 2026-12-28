# Record each dispatch in an order that works, and keep its report

Status: waiting for a blind plan review, then for the owner's approval. Nothing is built.

## Goal

The orchestrator can follow the documented recording order, the recorder refuses an unsafe order, a report counts only for the dispatch it names, and a follow-up in the same worktree no longer makes an earlier finished dispatch fail gate 8.

## What was checked

Rows without another source were run or read on `e4f2766`, in a temporary git repository with a worktree from `git worktree add`.

| Fact | How it was checked |
| --- | --- |
| `record-run.py dispatch` before the worktree exists exits 2 and records nothing | Ran it |
| Dispatch A, report, dispatch B in the same worktree, `finish` A: `missing`, and gate 8 fails. A second `finish` of A after B, for example to add the PR number, does the same | Ran it |
| On PR 113, `ctx_7d81c0da50dc` was `missing` for this reason. Its worker had written a report | Run log, file times |
| `ctx_f6dd9d46784a` on PR 113 was `missing` because its worker never rewrote the report. Such a report must still not pass | File times |
| A follow-up gets a new dispatch id and reuses the worktree. `worker-show --json` prints `followUpOf`, `dispatchId`, and `workspace` as `<repo id>::<path>` | `orca skills get orchestration`; ran it |
| A worker is told its own dispatch id before it starts work: its preamble holds `--dispatch-id <id>` in the `worker_done` command | `orca orchestration brief --dispatch ctx_d84814b64aaa`, line 33 |
| A follow-up brings "a fresh preamble", and the worker must use "that preamble's --task-id and --dispatch-id" | The same brief, lines 48 and 49 |
| All 106 ids with a `dispatch` record in the run log start with `ctx_`, Orca's form. Four older `finish` records, on PRs 18 and 19, have other ids | Read the run log |
| Orca started three real dispatches 5, 6 and 11 seconds before they were recorded, so a worker cannot rely on `dispatch.json` for its id | `dispatchedAt` against the time of `dispatch.json` |
| `cleanup-pr-branches.py` stops at any file in `.agent-runs/` except `dispatch.json` and `report.md` | Read it; a prototype test confirms it |
| Without a change to `evals/handoff/`, PR 1 makes `run-evals.py`, a CI step, fail: `report-done` and `report-waiting` have no dispatch line, 30 of 32 cases pass | Ran it on the prototype |

Not checked: the JSON of a `worker-start` or `send` receipt, because this task may not start workers. The preamble of a real follow-up and of an Antigravity worker, because Orca shows a brief only to its own worker or coordinator. A real worktree on an old branch: the prototype only ran `finish` on a report without the line.

## Decisions

1. **The orchestrator passes the path; `record-run.py` does not read receipts.** Reading a receipt would tie the recorder to Orca's JSON format.
2. **Only `finish` saves a report.** It copies `report.md` to `.agent-runs/report-<dispatch id>.md` once and never replaces that copy.
3. **`dispatch` refuses an unsafe order.** It exits 2 and writes nothing when the worktree's earlier dispatch has no `finish` or `stop` record, or when the new id is already in the run log.
4. **A dispatch without its own fresh report is stopped, not repaired.** The orchestrator records `stop` with the reason. A rewrite under a new dispatch id would not close the earlier one.
5. **Workers name their dispatch id (owner decision).** Each worker writes its own dispatch id into its report. `finish` exits 2 only for a report that names another dispatch id, and writes nothing. A report that names no dispatch id is not saved and is recorded as `missing` with exit 0. This changes the worker instruction in AGENTS.md section 6 step 8, and replaces the earlier decision "no worker instruction changes".
   - **What the worker writes:** one line in `.agent-runs/report.md`, under `**Status:**`: `**Dispatch:** ctx_d84814b64aaa`.
   - **Where the id comes from:** the `--dispatch-id` value in the `worker_done` command of its newest Orca preamble.
   - **How `finish` reads it:** it takes the id from each whole line of that form outside code blocks. If any of them is another id, it exits 2, prints the ids it found and writes nothing.
   - **No id in the report:** `finish` does not save the report and records `missing`, and the orchestrator then records `stop` with the reason. This is the case for a worker started before this change, because nothing asked it for the line.
6. **Only gate 8 is affected, and its code does not change.** `finish` writes the correct `report` value into the records it reads.

## PRs

| PR | Phase | Branch | Estimate | Files |
| --- | --- | --- | --- | --- |
| 1 | [Saved reports](phase-01-saved-reports.md) | `chore/saved-dispatch-reports` | 337 changed lines | 4 scripts, `write-handoff-report` and its copy, 1 rule line, 3 new and 7 changed test files, 8 saved reports in `evals/handoff/` |
| 2 | [Recording order](phase-02-recording-order.md) | `chore/dispatch-recording-order` | 230 changed lines | 2 scripts, AGENTS.md, overview, 1 rule line, 2 new and 1 changed test files |

Both sizes come from a working prototype. Together they are over 400 lines, so the refusals in decision 3 moved from PR 1 to PR 2, next to the text that describes them. PR 2 starts after PR 1 is merged. Each test file is under 200 lines.

## Owner items

1. **Approve this plan before any work on PR 1 starts**, after a blind review. `scripts/harness/`, `.agents/`, `evals/` and `AGENTS.md` are guarded. The owner also approves each PR on GitHub at its last commit (gate 7). `pick-review-tier.py` gives both PRs the tier Normal, so the reviewer is a fresh Claude Opus 5.6 agent.
2. **Before PR 1 starts, the orchestrator runs `orca orchestration brief --dispatch <id>`** for one follow-up (`ctx_51d0ff97c065`) and one Antigravity dispatch (`ctx_fa5951404f4c`). Each brief must hold its own id in the `worker_done` command. If one does not, that kind of worker has no verified source, and work stops until the owner decides.

## What stays unchanged

Gates 1 to 8 and their scripts, the fields of the run log, `dispatch.json`, `hook-guard.py`, `record-run-stop.py`, `retro.py` and `write-dispatch-spec`. All 125 ids in the run log are plain names that `plain_id` accepts.

## Risks

A is the earlier dispatch and B is the follow-up in the same worktree. Every row was run on the prototype, except the last one and the row about a preamble without an id.

| Risk | What catches it | Response |
| --- | --- | --- |
| A was never finished, B writes its report, then A is finished | `finish` A refuses a report that names another id: exit 2, `report.md names ctx_b, not ctx_a` | Record `stop` for A, then `dispatch` for B |
| A was finished as `missing`, B writes its report, and A is finished again before B is recorded | The same check in `finish` | Record `stop` for A |
| B never rewrites the report | The same check in `finish` B: the report names A | B adds its report while it runs, or record `stop` for B |
| A worker forgets the line | `spec-check.py` at the worker's first stop, then `finish` records `missing` | The worker adds it, and `finish` runs again. If it has ended, record `stop` |
| A worktree's commit does not contain PR 1, so its worker is not asked for the line. This includes a new worktree on an old branch | `finish` records `missing`, and gate 8 fails | The orchestrator asks for the line in the task. Otherwise record `stop`. See "After the merge" in phase 1 |
| A worker finds no id in its preamble | The skill tells it not to guess and to ask the coordinator. `finish` records `missing` | The orchestrator sends the id |
| B's report names A's id and is written after A's `dispatch.json` but before B is recorded, and A is then finished with no saved copy (for example `finish --pr` after a `missing` finish) | `finish` A saves a copy that holds B's text under A's id, because the report names only A and is newer than A's marker. The copy never names B's id, since `finish` refuses that with exit 2. If B does not rewrite its report, `finish` B exits 2 with `report.md names ctx_a, not ctx_b`, and gate 8 fails for B. If B rewrites it with its own id, gate 8 passes and no check catches A's copy | If `finish` B refuses, record `stop` for B and tell the user that A's copy holds B's text. If B rewrote its report, tell the user only: a saved copy is never replaced, so the user decides |
| A report is written in the seconds before its dispatch is recorded | Gate 8: `finish` records `missing` | The worker rewrites it while it runs, or record `stop` |
| B is recorded while A is open, or an id is recorded twice | `dispatch` exits 2 (PR 2) | Finish or stop A first. Add a PR number with `finish --pr` |
| A's first saved copy is incomplete, and the worker corrects `report.md` later | Gate 8: the copy is never replaced | Record `stop` |
| `dispatch.json` names an id that the run log does not hold | `dispatch` exits 2, and no command clears it | Ask the user before deleting that `dispatch.json` |
| PR 1 is reverted while saved reports exist | The older cleanup stops at those files. Nothing is lost | Ask the user |

After this merges, PR 112 needs a new look: its plan gives each fix round a new worktree because of the behavior corrected here.
