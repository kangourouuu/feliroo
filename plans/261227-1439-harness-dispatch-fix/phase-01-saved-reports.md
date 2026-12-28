# PR 1: keep one report for each dispatch, and check whose report it is

Branch `chore/saved-dispatch-reports` from `origin/develop`. Title `[chore] Save each dispatch's own report`. This phase starts only after the owner approves the plan and the preamble check in `plan.md`, "Owner items", has passed.

## Behavior

**The worker** writes `.agent-runs/report.md`, as today, with one more line, under `**Status:**`:

```
**Dispatch:** ctx_d84814b64aaa
```

The id is the `--dispatch-id` value in the `worker_done` command of the worker's newest Orca preamble.

**`finish`** is the only command that saves a report. It works in this order:

1. If `.agent-runs/report-<dispatch id>.md` exists, it checks that copy again and does not read `report.md`. A copy is never replaced, so a second `finish`, for example with `--pr`, is safe.
2. If there is no copy and no `report.md`, it records `missing`.
3. It collects the id from every line of `report.md` that holds only `**Dispatch:** <id>` and is outside a code block. If any of them is another id, it exits 2, prints for example `report.md names ctx_b, not ctx_a`, and writes nothing.
4. If the report names no id, it records `missing` and saves nothing. This is the case for a worker started before this change. If the worker adds the line later, `finish` can run again.
5. If the report is fresh, it saves the copy and checks it. If not, it records `missing`. "Fresh" keeps today's meaning: `dispatch.json` names this dispatch, and `report.md` is newer than that file.

A report that names another id or none is never saved and never counts as `ok`, so the owner's rule has no exception. Exit 2 is only for another id, because that text belongs to another dispatch. One result changes: when a follow-up never rewrites the report, `finish` for the follow-up used to record `missing`. It now exits 2 and names the earlier id. Gate 8 still fails, because the follow-up has no `finish` record.

**`spec-check.py --kind report`** reports `missing dispatch: **Dispatch:**` when no line names an id. The stop hook runs this check, so a worker that forgets the line is told at its first stop, while it can still add it. It cannot tell whether the id is right; `finish` does that.

Smaller rules: a report that is not UTF-8 is refused with exit 2 and not saved, so the worker can still correct it. `dispatch` and `finish` accept only ids of letters, digits, `_` and `-`, because the id becomes part of a file name.

## Files

### `scripts/harness/spec-check.py` (191 to 199 lines)

The gate allows 199 lines. Make this change in one edit, because the stop hook loads this file.

```python
DISPATCH_RE = re.compile(r"^ {0,3}\*\*Dispatch:\*\*[ \t]+([A-Za-z0-9_-]+)[ \t]*$")


def named_dispatches(text):
    lines = [line for line, in_fence in iter_tagged_lines(text) if not in_fence]
    return [match.group(1) for line in lines if (match := DISPATCH_RE.match(line))]
```

In `find_report_errors`, before the status check:

```python
    if not named_dispatches(text):
        errors.append("missing dispatch: **Dispatch:**")
```

### `scripts/harness/record-run-report.py` (42 to 75 lines)

Add `argparse`, `re` and `runpy` to the imports, and:

```python
SPEC_CHECK = runpy.run_path(str(Path(__file__).with_name("spec-check.py")))


def plain_id(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise argparse.ArgumentTypeError("value must hold only letters, digits, _ and -")
    return value


def save_report(worktree: Path, dispatch_id: str) -> str | None:
    report_path = worktree / ".agent-runs" / "report.md"
    saved = worktree / ".agent-runs" / f"report-{dispatch_id}.md"
    if saved.exists() or not report_path.is_file():
        return None
    fresh = report_is_fresh(worktree, dispatch_id, report_path)
    content = report_path.read_bytes()
    try:
        named = set(SPEC_CHECK["named_dispatches"](content.decode("utf-8")))
    except UnicodeDecodeError:
        return f"report is not UTF-8: {report_path}"
    if named - {dispatch_id}:
        return f"report.md names {', '.join(sorted(named))}, not {dispatch_id}"
    if named and fresh:
        saved.write_bytes(content)
    return None
```

`evaluate_report` starts with the lines below. The rest of it and `report_is_fresh` do not change. `handle_finish` already returns a non-zero code before it writes a record.

```python
    refusal = save_report(worktree, dispatch_id)
    if refusal:
        print(refusal, file=sys.stderr)
        return 2, ""
    report_path = worktree / ".agent-runs" / f"report-{dispatch_id}.md"
    if not report_path.is_file():
        return 0, "missing"
```

### Other files

- `scripts/harness/record-run.py` (196 lines): `dispatch` and `finish` use `type=plain_id` for `--dispatch`.
- `scripts/harness/cleanup-pr-branches.py` (161 to 162 lines): `ALLOWED_IGNORED_PATHS` becomes `re.compile(r"\.agent-runs/(dispatch\.json|report(-[A-Za-z0-9_-]+)?\.md)")`, and `check_worktree_files` uses `fullmatch`. Without this, `merge-pr.py` would merge and then stop at its cleanup.
- `.agents/skills/write-handoff-report/SKILL.md`: add `**Dispatch:** <dispatch id>` under `**Status:** DONE` in the example, and this paragraph after it. Then run `sync-agent-copies.py`, which updates the copy in `.claude/skills/`.

  > Replace `<dispatch id>` with the `--dispatch-id` value in the `worker_done` command of your newest Orca preamble. A follow-up brings a new preamble with a new id. Write the line once, outside a code block. `record-run.py finish` refuses a report that names another dispatch, and records `missing` for a report that names none. If your preamble has no id, do not guess and do not copy an id from another file. Ask the coordinator for it and use `WAITING`.

- `.agents/rules/harness-hook-rules.md`: in the rule that starts with "Allow dispatch recording before a pull request exists", replace "and treat a report older than the current dispatch marker as missing" with ", refuse to finish a dispatch whose unsaved report names another dispatch, and treat a report that names no dispatch or was not newer than its own dispatch's marker when it was saved as missing".
- `evals/handoff/report-*/input.md`, all eight files: add `**Dispatch:** ctx_1` under the `**Status:**` line. `report-missing-status` has no such line, so there it goes under `## Handoff`, with a blank line after it. `expected.json` does not change. `report-done` and `report-waiting` need the line to stay accepted. The six others need it so that each is still rejected for its own reason and not for the missing line.

The skill is in this PR, not in PR 2, so that the worker is told about the line in the same merge that starts to require it. `write-dispatch-spec` and its template do not change: they already make the worker run `spec-check.py --kind report`.

### Changes to existing tests

- These existing tests cover the eval cases, do not change, and must pass after PR 1 alone: `test_saved_sets_and_multi_finding_case` in `test_run_evals.py` and `test_saved_sets_have_case_and_set_summaries` in `test_run_evals_sets.py`. CI also runs `run-evals.py` as its own step, which must print `32 of 32 cases passed across 3 sets`.
- The sample reports in `record-run-test-support.py`, `spec-check-test-support.py` and `fixtures/hooks/hook-guard-test-case.py` get the line `**Dispatch:** ctx_1`. They are hand-written test data.
- `test_finish_with_missing_or_stale_report_records_missing` in `test_record_run_finish.py`: its stale report names `ctx_2`, the dispatch it finishes. Its assertions stay the same.

The changed tests pass before and after the code change. The PR body gives the reason for each.

## Red step

Commit the tests first. They use `unittest` and a temporary folder, run no `gh`, no Orca and no network, and never touch the repository's `.agent-runs/`. The two `test_record_run_*` files create a git repository with one commit in `<tmp>/main`, and `git worktree add` creates `<tmp>/linked`. Each step runs the real script as a separate process:

```
D(id): python3 scripts/harness/record-run.py dispatch --run-log <tmp>/run-log.jsonl --dispatch <id> --worktree <tmp>/linked --branch chore/sample --agent antigravity --model gemini-4-neon --tier Normal [--pr 12]
F(id): python3 scripts/harness/record-run.py finish --run-log <tmp>/run-log.jsonl --dispatch <id> --outcome succeeded --verdict PASS --reviewed-commit deadbeef [--pr 12]
W(id): write <tmp>/linked/.agent-runs/report.md with the line **Dispatch:** <id>
```

"Refused" means exit 2, the message shown, and the same bytes as before in the run log and in every file of `.agent-runs/`.

**`scripts/harness/test_record_run_report_names.py`**, 107 lines. `setUp` runs D(ctx_1).

| Test | Steps and result | Before the change |
| --- | --- | --- |
| `test_report_that_names_its_dispatch_is_accepted` | The line twice, and another id in a code block. F(ctx_1): `ok`, and the copy exists | No copy |
| `test_report_that_names_another_dispatch_is_refused` | W(ctx_2), then a report with both ids. F(ctx_1): `report.md names ctx_2, not ctx_1`, then `names ctx_1, ctx_2` | `0 != 2` |
| `test_report_that_names_no_dispatch_is_recorded_as_missing` | No line, the line only in a code block, `<id>` as the value, and the line inside a sentence. F(ctx_1): exit 0, `missing`, no copy. Then W(ctx_1), F(ctx_1): `ok` | `'ok' != 'missing'` |
| `test_early_follow_up_report_is_refused_for_a_dispatch_never_finished` | W(ctx_2), F(ctx_1): `names ctx_2, not ctx_1` | `0 != 2` |
| `test_early_follow_up_report_is_refused_for_a_dispatch_finished_as_missing` | F(ctx_1) records `missing`. W(ctx_2), F(ctx_1): `names ctx_2, not ctx_1` | `0 != 2` |
| `test_old_report_is_refused_for_a_follow_up_that_wrote_none` | W(ctx_1), F(ctx_1), D(ctx_2), F(ctx_2): `names ctx_1, not ctx_2` | `0 != 2` |
| `test_report_that_is_not_utf_8_is_refused` | Bytes `ff fe ff`, F(ctx_1): `report is not UTF-8` | `1 != 2` |
| `test_dispatch_id_that_is_not_a_plain_name_is_refused` | D and F with `../ctx_1`, `ctx 1` and `a/b` | `0 != 2` |

**`scripts/harness/test_record_run_saved_reports.py`**, 91 lines. The gate 8 result comes from `check_reports` in `check-merge-gates.py`.

| Test | Steps and result | Before the change |
| --- | --- | --- |
| `test_second_finish_with_a_pr_keeps_the_first_copy` | D(ctx_1), W(ctx_1), F(ctx_1), W(ctx_1) with other text, F(ctx_1 --pr): `ok`, and the copy holds the first text | No copy |
| `test_second_finish_after_a_follow_up_keeps_both_reports` | D(ctx_1), W(ctx_1), F(ctx_1), D(ctx_2), W(ctx_2), F(ctx_2 --pr), F(ctx_1 --pr): both `ok`, each copy holds its own text, gate 8 is `(True, "2 dispatches ok")` | `('ok', 'missing') != ('ok', 'ok')` |
| `test_early_follow_up_report_is_not_saved_for_a_dispatch_finished_as_missing` | D(ctx_1), F(ctx_1), W(ctx_2), D(ctx_2), W(ctx_2), F(ctx_2 --pr): ctx_1 has no copy, and gate 8 fails and names it | No copy for ctx_2 |
| `test_report_written_before_its_dispatch_is_recorded_fails_gate_eight` | W(ctx_1), D(ctx_1), F(ctx_1 --pr): `missing`, no copy, and gate 8 fails and names it | Passes; it guards the freshness check |

**Other new tests**

| Test | Before the change |
| --- | --- |
| `test_report_that_names_no_dispatch_fails` in `test_spec_check_report.py`: no line, `<dispatch id>`, or the line in a code block: exit 1, `missing dispatch: **Dispatch:**` | Exit 0 |
| `test_saved_report_cases_name_their_dispatch` in `test_run_evals_sets.py` (72 to 80 lines): each of the eight `evals/handoff/report-*` inputs holds the line `**Dispatch:** ctx_1` | The line is not found |
| `test_handoff_report_skill_names_its_dispatch` in `test_dispatch_report_freshness.py`: the skill holds the line and names the `worker_done` command | The line is not found |
| `test_saved_dispatch_reports_do_not_stop_the_cleanup` in the new `test_cleanup_saved_reports.py` (32 lines): `report-ctx_1.md` and `report-pr18_author.md`; `--apply` removes the worktree | Exit 1, `ignored file outside the allow-list` |
| `test_other_files_beside_the_saved_reports_still_stop_the_cleanup`, same file: `report-ctx_1.md.bak` and `report-a b.md` each stop it by name | It stops at `report-ctx_1.md` instead |

16 of the 17 new tests fail for the reasons above. The one marked "Passes" keeps behavior that must not change.

## Green step

Write the code above. Run each new or changed test file with `python3 -m unittest discover -s scripts/harness -p <file>`, then the full run for `scripts/harness`, `run-evals.py`, `sync-agent-rules.py --check`, `sync-agent-copies.py --check` and `quality-gate.py`. Remove each new rule in a temporary copy and confirm that a test fails.

## Prototype result

This code and these tests ran in a temporary copy of the repository's harness files. Nothing from it is committed.

- Before the change, 16 of the 17 new tests failed as in the tables. After it, all 17 passed.
- `run-evals.py` with the code change alone: 30 of 32 cases, exit 1. With the eight changed reports: 32 of 32, exit 0, and each rejected case lists only its own problem.
- 19 parts of the change were removed or loosened, one at a time. Each time at least one new test failed.
- The full `scripts/harness` suite passed: 1059 tests, run file by file. `ruff`, `mypy` and `bandit` passed.
- Not run: coverage.

Size: 337 changed lines. 56 are in the scripts, 264 in tests and test data, 9 in the saved eval reports, and 8 in the skill copies and the rule file.

## After the merge

Two commits decide which rule applies:

| Side | Old rule | New rule |
| --- | --- | --- |
| `finish`, run from the main checkout | Until that checkout is updated to contain PR 1: the line is not read | After the update, for every dispatch in every worktree |
| The worker's skill and `spec-check.py`, read from its worktree | The worktree's commit does not contain PR 1: nothing asks for the line | The worktree's commit contains PR 1 |

The date a worktree was created does not matter. A worktree made after the merge on an old branch, such as a review of PR 112 or 113, still has the old skill. `git -C <worktree> merge-base --is-ancestor <PR 1 merge commit> HEAD` exits 0 only when the worktree has the new rule.

- Before the update, run `finish` for every dispatch whose worker has reported, with `--pr` if the PR exists. A dispatch finished before the update has no saved copy, so a later `finish --pr` can record `missing` over its `ok`. Then record `stop --pr` with that reason.
- After the update, for a worktree with the old rule, the orchestrator asks for the line in the task, or in a message while the worker runs. Otherwise `finish` records `missing`, and the orchestrator records `stop` with that reason.
