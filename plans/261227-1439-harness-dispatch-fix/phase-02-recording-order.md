# PR 2: refuse an unsafe order, and document the order that works

Branch `chore/dispatch-recording-order` from `origin/develop`, after PR 1 is merged. Title `[chore] Record a dispatch after its worker starts`.

## Behavior

**`dispatch`** saves no report. It exits 2, names the id on stderr and writes nothing in two cases:

- The new id is already in the run log.
- The worktree's `dispatch.json` names a dispatch that has no `finish` or `stop` record in the run log.

A run log that cannot be parsed also makes it exit 2, as `finish` and `stop` do today. A `dispatch.json` that is missing or cannot be read names no dispatch, so it does not stop the new one.

## The procedure

1. **Close the earlier dispatch.** Before a follow-up in the same worktree, run `record-run.py finish` for the finished dispatch. If it records `missing` or refuses the report, run `record-run.py stop` with the reason.
2. **Start.** Use `orca orchestration worker-start` for a new worker, or `orca orchestration send --to dispatch:<id>` to continue a finished one. The receipt names the new dispatch id.
3. **Read the path.** `orca orchestration worker-show --dispatch <id> --json` prints `workspace`. The worktree path is the part after `::`. This works the same for both ways to start.
4. **Record.** Run `record-run.py dispatch` with that id and path, as the next command.
5. **Finish.** When the worker has reported, run `record-run.py finish`. If the PR does not exist yet, run it again with `--pr <number>` once it does. Do not run `dispatch` again to add the number.

If step 1 was missed and the follow-up has already written its report, `finish` for the earlier dispatch exits 2 and names the follow-up's id. Record `stop` for the earlier dispatch, then `dispatch` for the follow-up. The follow-up's report is now older than its record, so the follow-up rewrites it if it is still running.

`--pr` is still needed at some point: cleanup finds the worktrees of a PR only through records that hold its number. `stop` accepts `--pr` too.

## Files

### `scripts/harness/record-run-report.py` (75 to 110 lines)

```python
def marked_dispatch(worktree: Path) -> str | None:
    try:
        text = (worktree / ".agent-runs" / "dispatch.json").read_text(encoding="utf-8")
        return json.loads(text)["dispatch"]
    except OSError, ValueError, KeyError, TypeError:
        return None


def recorded_events(run_log: Path, dispatch_id: str) -> set[str]:
    if not run_log.is_file():
        return set()
    lines = run_log.read_text(encoding="utf-8").splitlines()
    entries = [json.loads(line) for line in lines if line.strip()]
    return {
        entry.get("event", "dispatch")
        for entry in entries
        if isinstance(entry, dict) and entry.get("dispatch") == dispatch_id
    }


def dispatch_refusal(worktree: Path, dispatch_id: str, run_log: Path) -> str | None:
    if not worktree.is_dir():
        hint = "start the worker first, then record it with its worktree path"
        return f"worktree does not exist: {worktree}; {hint}"
    try:
        if recorded_events(run_log, dispatch_id):
            return f"dispatch is already in the run log: {dispatch_id}; add a PR with finish --pr"
        previous = marked_dispatch(worktree)
        if previous and not recorded_events(run_log, previous) & {"finish", "stop"}:
            return f"finish or stop the earlier dispatch in this worktree first: {previous}"
    except ValueError as exc:
        return f"invalid run log json: {exc}"
    return None
```

### `scripts/harness/record-run.py` (196 to 197 lines)

`handle_dispatch` calls `REPORT_CHECKS["dispatch_refusal"](worktree, args.dispatch, Path(args.run_log))` in place of its own worktree check, before it creates `.agent-runs`. If the result is not `None`, it prints it on stderr and returns 2.

### `scripts/harness/test_record_run_stop.py` (11 changed lines)

`test_given_pr_number_replaces_the_dispatch_value` records `ctx_1` twice, which is now refused. It uses `ctx_1` and `ctx_2` instead, and its assertions stay the same. The `dispatch` helper gets a dispatch id parameter. The changed test passes before and after the change. The PR body gives this reason.

### `.agents/rules/harness-hook-rules.md`

In the rule that PR 1 changes, replace "refuse a missing worktree path with exit 2," with "refuse a missing worktree path, an id that is already recorded or a worktree whose earlier dispatch has no finish or stop record with exit 2,".

### `AGENTS.md`, section 6, the paragraph on recording

Replace the paragraph that starts with "The orchestrator also records every worker." with the text below. Its last two sentences are today's text.

> The orchestrator also records every worker. It starts the worker first, because the dispatch id and the worktree exist only after the start. A follow-up to a finished worker is a new dispatch with its own id. The start receipt names the dispatch id, and `orca orchestration worker-show --dispatch <id> --json` prints the worktree path in `workspace`, after `::`. As the next command, the orchestrator runs `python3 scripts/harness/record-run.py dispatch` with that id and path. The recorder refuses it while the earlier dispatch in that worktree has no `finish` or `stop` record. Once the worker has reported, and before any follow-up in the same worktree starts, it runs `python3 scripts/harness/record-run.py finish`, with `--pr <number>` if the PR exists. If the PR is opened later, it runs `finish` again with `--pr <number>`, never `dispatch`. The recorder saves one report for each dispatch at `finish` and never replaces it. If `finish` records `missing`, or refuses the report and the worker is no longer running, the orchestrator runs `python3 scripts/harness/record-run.py stop` with the reason. It never edits a report, and it does not ask for a rewrite under a new dispatch id, because a new dispatch does not close the earlier one. A PR with no dispatch record fails the merge gates. After each merge it runs `python3 scripts/harness/retro.py <number>` in the main repository, because the script refuses to run in a worktree.

### `AGENTS.md`, section 6, step 8

Today's last sentence stays word for word, because `test_dispatch_report_freshness.py` checks it. Add three sentences after it, so that the end of step 8 reads:

> After any dispatch call, including a re-dispatch, the worker rewrites .agent-runs/report.md, because the report must be newer than .agent-runs/dispatch.json. The report also names its dispatch, once and outside a code block, on a line of its own: `**Dispatch:** <dispatch id>`. The id is the `--dispatch-id` value in the `worker_done` command of the worker's newest Orca preamble, and a follow-up brings a new preamble with a new id. `record-run.py finish` refuses a report that names another dispatch, and records `missing` for a report that names none.

### `docs/outer-harness-overview.md`

In "One task, end to end":

- Step 2, last sentence: "Once the worker has started, `record-run.py dispatch` writes `.agent-runs/dispatch.json` and appends a `dispatch` line to the run log. It exits 2 and writes nothing if the earlier dispatch in that worktree has no `finish` or `stop` line, or if the id is already in the run log."
- Step 3, second sentence: the worker must write `.agent-runs/report.md` "with a status, its dispatch id and the handoff sections".
- Step 4, first sentence: "`record-run.py finish --pr N` exits 2 and records nothing if the report names another dispatch. Otherwise it saves a fresh report that names this dispatch once as `.agent-runs/report-<dispatch id>.md`, checks that copy and appends a `finish` line with `ok`, `missing` or the list of problems."

In "Known gaps", line 70, the item that starts with "The stop hook checks a report only on the first stop attempt.":

- The sentence "`finish` records the problem and still exits 0." is no longer true once `finish` can refuse a report. This PR replaces it with: "`finish` records `missing` or the list of problems and still exits 0, but it exits 2 and records nothing if the report names another dispatch." The rest of the line stays true.

## Red step

Commit the tests first. D, F, "refused" and the temporary repository are as in [PR 1](phase-01-saved-reports.md). S(id) is `python3 scripts/harness/record-run.py stop --run-log <tmp>/run-log.jsonl --dispatch <id> --reason "no fresh report"`.

**`scripts/harness/test_record_run_dispatch_order.py`**, 116 lines.

| Test | Steps and result | Before the change |
| --- | --- | --- |
| `test_dispatch_is_refused_while_the_earlier_one_is_open` | D(ctx_1), a report, D(ctx_2) is refused and names ctx_1 | `0 != 2` |
| `test_dispatch_id_already_in_the_run_log_is_refused` | D(ctx_1), a report, D(ctx_1 --pr) is refused. F(ctx_1), D(ctx_1 --pr) is refused again | `0 != 2` |
| `test_dispatch_before_the_worktree_exists_says_to_start_the_worker_first` | D(ctx_1) with no worktree: exit 2, path and hint in the message, no run log | The hint is not found |
| `test_unreadable_run_log_refuses_the_dispatch` | Run log `{broken`, D(ctx_1) is refused | `0 != 2` |
| `test_dispatch_after_a_finished_or_stopped_one_is_accepted` | D(ctx_1), F(ctx_1), D(ctx_2), S(ctx_2), D(ctx_3): each exits 0, and the log holds these five records in order | Passes |
| `test_run_log_line_that_is_not_an_object_is_skipped` | Run log `[]`, D(ctx_1) exits 0 and is recorded | Passes |
| `test_marker_that_names_no_dispatch_does_not_stop_the_next_one` | `dispatch.json` holds `{`, `[]` or `{}`, then D exits 0 | Passes |

**`scripts/harness/test_dispatch_record_order.py`**, 49 lines. It resolves paths from `__file__`. Each test fails before the change because the text is not found.

| Test | Text it requires |
| --- | --- |
| `test_workflow_starts_the_worker_before_recording_it` | Section 6: "It starts the worker first, because the dispatch id and the worktree exist only after the start." and not "before a worker starts" |
| `test_workflow_finishes_a_dispatch_before_a_follow_up` | Section 6: "before any follow-up in the same worktree starts" |
| `test_workflow_stops_a_dispatch_without_its_own_fresh_report` | Section 6: the sentence that starts with "If `finish` records `missing`, or refuses the report" |
| `test_workflow_tells_the_worker_to_name_its_dispatch` | Step 8: "on a line of its own: `**Dispatch:** <dispatch id>`." and "the `--dispatch-id` value in the `worker_done` command" |
| `test_overview_records_the_dispatch_after_the_start` | The overview: "Once the worker has started, `record-run.py dispatch`" and not "before the worker starts" |
| `test_overview_says_when_finish_records_nothing` | The overview: "it exits 2 and records nothing if the report names another dispatch." and not "`finish` records the problem and still exits 0" |

10 of the 13 new tests fail. The 3 marked "Passes" guard against refusing too much or a crash.

## Green step

Write the code and change the documents. Run the new and changed test files, `test_dispatch_report_freshness.py`, the full `scripts/harness` suite, `sync-agent-rules.py --check` and `quality-gate.py`. Remove each new rule in a temporary copy and confirm that a test fails.

## Prototype result

The code, the tests and the document texts above ran in a temporary copy, on top of the PR 1 prototype. 10 of the 13 new tests failed before the change and all 13 passed after it. 12 parts of the code were removed or loosened, one at a time, and a test failed each time. The full `scripts/harness` suite passed with both PRs applied: 1072 tests, run file by file. `ruff`, `mypy` and `bandit` passed. Not run: coverage.

Size: 230 changed lines. 40 are in the scripts, 176 in tests and 14 in the documents and the rule file.

## Check with a real dispatch

The orchestrator follows the new text word for word for the blind reviewer of this PR, and posts the commands and their output on the PR. This also shows the receipt that the planning task could not see. If the receipt does not name the dispatch id, the text is corrected before the merge.

## After the merge

On 2026-12-27, 30 of the 38 worktrees with a `dispatch.json` held a dispatch with no `finish` or `stop` record. That blocks nothing until a follow-up is recorded there. The recorder then asks for `finish` or `stop` first.
