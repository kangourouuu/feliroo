# Phase 01 (PR A1, then A2): rule-scope.py

Scope: one script and three test files. A1 adds `trigger` and `match` with 18 tests. A2 adds `check` with 6 tests, after A1 merges. Estimate: A1 about 340 changed lines (script 100, tests 240), A2 about 130 (script 30, tests 100). No fixture files: each test builds its input in a temporary directory.

## Files

- `scripts/harness/rule-scope.py`: standard library only, under 150 lines (A1, extended in A2).
- `scripts/harness/test_rule_scope.py`: `trigger` tests, under 200 lines (A1).
- `scripts/harness/test_rule_match.py`: `match` tests, under 200 lines (A1).
- `scripts/harness/test_rule_limits.py`: `check` tests, under 200 lines (A2).

## Facts checked on develop at 509e868

| Fact | Source |
| --- | --- |
| Six rule files, 73 bullets, 115 lines. The largest has 17 bullets, `snapshot-fetch-rules.md`. 58 bullets have `Why:` and 15 do not | `grep -c '^- '`, `grep -c 'Why:'` and `wc -l` on each file under `.agents/rules/` |
| `parse_rule(text, filename)` returns the globs and the body, and raises `RuleParseError`, a `ValueError`, on a file it rejects | `sync-agent-rules.py:18`, `:53-76` |
| The trusted associations are OWNER, MEMBER and COLLABORATOR | `review-checks.py:6` |
| Harness scripts load each other with `runpy.run_path` | `review-checks.py:11`, `check-merge-gates.py:24` |
| A valid review has `CHANGES NEEDED` alone on its first line, and a `Reviewed commit` line | `.agents/skills/blind-review/SKILL.md:21-22` |
| CI uses Python 3.14, which has `PurePosixPath.full_match` | `harness-checks.yml:24` |

## Behavior

### `trigger COMMENTS_FILE` (A1)

- Reads the file as UTF-8 JSON in the shape of `gh pr view N --json comments`: an object with a `comments` list. It takes the trusted associations from `review-checks.py`.
- It validates the whole file before it looks for a verdict, so exit 2 wins over exit 0. Exit 2, with a stderr message:
  - `cannot read comments file`: the file cannot be read or is not UTF-8;
  - `comments file is empty`: the file is empty or only whitespace;
  - `comments file is malformed`: the JSON does not parse, the top level is not an object with a `comments` list, a comment is not an object, or a comment's `body` is missing or not text.
- Exit 0 when at least one trusted comment has a first line equal to `CHANGES NEEDED`, after trailing spaces, tabs and carriage returns are removed. Leading whitespace is kept, so a body that starts with a space or a blank line does not count. A later trusted PASS does not change this.
- Exit 1 otherwise, with exactly `no trusted CHANGES NEEDED comment` on stdout and an empty stderr. An uncaught Python exception also exits 1, so the tests check this output and not only the exit code. A missing or unknown `authorAssociation` counts as untrusted.

### `match --rules-dir RULES_FOLDER PATH...` (A1)

- Exit 2 with `rules folder not found` when the folder is missing or is not a directory.
- Reads each `*.md` entry in the folder, sorted by name, with `parse_rule`. Other files are not read.
- Exit 2 with the file name and the reason, and no stdout, when a rule file is unreadable, is not UTF-8, or is rejected by `parse_rule`.
- For each PATH in argument order, prints one line `PATH<TAB>RULE_FILE` for each rule file, in name order, with at least one glob that matches the path under `PurePosixPath.full_match`. A path with no match prints nothing.
- Exit 0 when every rule file parses, whether or not a path matched.

### `check --rules-dir RULES_FOLDER` (A2)

- Same folder check, file loader and messages as `match`.
- For each rule file in name order, prints `RULE_FILE<TAB>more than 20 bullets` when more than 20 lines start with `- `, then `RULE_FILE<TAB>200 or more lines` when the file has 200 or more lines. The largest allowed file has 20 bullets and 199 lines (owner decision).
- Exit 1 with an empty stderr when it printed a violation, and 0 otherwise.

## Tests

Each method runs `rule-scope.py` as a subprocess with `sys.executable`, a fixed timeout and a temporary directory, and finds the script from `__file__`. Rows are subTest cases, and each row's label names its case. The last column is the change to the script that makes the method fail.

### `test_rule_scope.py` (A1, 10 tests)

| # | Method | Expected result | Fails when |
| --- | --- | --- | --- |
| 1 | `test_trigger_trusted_changes_needed_exits_0` | Rows OWNER, MEMBER, COLLABORATOR: exit 0 | one association is not trusted |
| 2 | `test_trigger_untrusted_changes_needed_exits_1` | Rows NONE, CONTRIBUTOR, no association: exit 1, stdout exactly `no trusted CHANGES NEEDED comment`, empty stderr | the association is not checked, or a missing one crashes |
| 3 | `test_trigger_without_a_verdict_on_the_first_line_exits_1` | Rows: a trusted comment with first line `PASS` and `CHANGES NEEDED` on a later line; a trusted comment with an empty body; an empty `comments` list. Exit 1, stdout exactly `no trusted CHANGES NEEDED comment`, empty stderr, so no traceback | later lines are read, or an empty body crashes |
| 4 | `test_trigger_changes_needed_then_pass_exits_0` | Trusted `CHANGES NEEDED`, then trusted `PASS`: exit 0 | only the newest verdict is read |
| 5 | `test_trigger_first_line_must_equal_changes_needed` | Rows, each a trusted comment: first line `CHANGES NEEDED was fixed in the last push`; one space before `CHANGES NEEDED`; a blank line before `CHANGES NEEDED`. Exit 1, stdout exactly `no trusted CHANGES NEEDED comment`, empty stderr | a prefix match is used, or the line or the whole body is stripped at the start |
| 6 | `test_trigger_first_line_trailing_whitespace_exits_0` | Rows: one space, one tab, one carriage return after the verdict: exit 0 | the trailing strip is removed |
| 7 | `test_trigger_empty_file_exits_2` | Rows: an empty file; only spaces, tabs and newlines. Exit 2, `comments file is empty` | the empty check is removed |
| 8 | `test_trigger_malformed_json_exits_2` | `{not json`: exit 2, `comments file is malformed` | the parse error is not caught |
| 9 | `test_trigger_unreadable_comments_file_exits_2` | Rows: a missing path; bytes `\xff\xfe`. Exit 2, `cannot read comments file` | either read error is not caught |
| 10 | `test_trigger_malformed_comments_exits_2` | Rows: `{}`; `{"comments": 5}`; `[]`; `{"comments": [null]}`; `{"comments": ["text"]}`; a body that is `null`, `5` or missing; a trusted `CHANGES NEEDED` comment followed by `null`. Each exits 2, `comments file is malformed` | one shape check is removed, or the script exits 0 at the first match |

### `test_rule_match.py` (A1, 8 tests)

| # | Method | Expected result | Fails when |
| --- | --- | --- | --- |
| 11 | `test_match_returns_rule_file_for_matching_path` | Glob `scripts/harness/*.py`, path `scripts/harness/x.py`: stdout `scripts/harness/x.py<TAB>rule.md`, exit 0 | the match is not printed |
| 12 | `test_match_no_match_prints_nothing` | A path no glob matches: empty stdout, exit 0 | no match is treated as an error |
| 13 | `test_match_rejected_or_unreadable_rule_file_exits_2` | Rows, each next to a valid `a-rules.md` that matches the path: `broken.md` without `globs:`; `broken.md` as a directory; `broken.md` with bytes `\xff\xfe`. Exit 2, stderr names the file, empty stdout | one error is not caught, or a match is printed first |
| 14 | `test_match_missing_or_file_rules_dir_exits_2` | Rows: a missing folder; a regular file. Exit 2, `rules folder not found` | the folder check is removed |
| 15 | `test_match_several_paths_and_rule_files` | `b-rules.md` (globs `scripts/harness/*.py`, `scripts/snapshots/*.py`) is created before `a-rules.md` (glob `scripts/harness/*.py`). Arguments: `scripts/snapshots/y.py`, `scripts/harness/x.py`, `docs/z.md`. Stdout is exactly `scripts/snapshots/y.py<TAB>b-rules.md`, `scripts/harness/x.py<TAB>a-rules.md`, `scripts/harness/x.py<TAB>b-rules.md` | paths are sorted, or rule files are the outer loop |
| 16 | `test_match_several_globs_one_line_per_pair` | Globs `scripts/harness/*.py` and `scripts/harness/*`, path `scripts/harness/x.py`: exactly one line | one line is printed per glob |
| 17 | `test_match_uses_full_path_matching` | Rows: glob `scripts/harness/*.py`, path `scripts/harness/fixtures/x.py`: no output. Glob `scripts/snapshots/fixtures/**`, path `scripts/snapshots/fixtures/a/b.html`: one line | `fnmatch` or `PurePosixPath.match` is used |
| 18 | `test_match_ignores_files_without_md_suffix` | `a-rules.md` and a `notes.txt` that is not a rule: one line for `a-rules.md`, exit 0 | the `.md` filter is removed |

### `test_rule_limits.py` (A2, 6 tests)

| # | Method | Expected result | Fails when |
| --- | --- | --- | --- |
| 19 | `test_check_within_limits_exits_0` | Rows: exactly 20 bullets; exactly 199 lines with 5 bullets. Exit 0, empty stdout | a limit is one too low |
| 20 | `test_check_too_many_bullets_exits_1` | 21 bullets: exit 1, stdout exactly `broken.md<TAB>more than 20 bullets`, empty stderr | the bullet limit is removed or too high, or `check` raises after it prints |
| 21 | `test_check_200_lines_exits_1` | Exactly 200 lines, 5 bullets: exit 1, stdout exactly `broken.md<TAB>200 or more lines`, empty stderr | the line limit is removed or too high, or `check` raises after it prints |
| 22 | `test_check_missing_or_file_rules_dir_exits_2` | Rows: a missing folder; a regular file. Exit 2, `rules folder not found`, empty stdout | `check` skips the folder check |
| 23 | `test_check_rejected_rule_file_exits_2` | Rows: no `globs:`; bytes `\xff\xfe`. Exit 2, stderr names the file, empty stdout | `check` skips the shared loader |
| 24 | `test_check_prints_each_violation_in_name_order` | Row 1: `b-rules.md` with 21 bullets, created before `a-rules.md` with 200 lines: the `a-rules.md` line, then the `b-rules.md` line. Row 2: `broken.md` with 21 bullets and 200 lines: the bullet line, then the line-limit line. Exit 1, stdout exactly those two lines, empty stderr | it stops at the first violation, or raises after it prints |

## Red and green

- Command: `python3 -m unittest discover -s scripts/harness -p 'test_rule_*.py'` from the repository root.
- Red (A1): run it before `rule-scope.py` exists. All 18 methods fail. Python exits 2 because it cannot open the script, so methods that expect exit 2 fail on their stderr message.
- Red (A2): run it with the 6 `check` tests added. Methods 19 to 24 fail, because argparse rejects the unknown subcommand with exit 2 and a usage message.
- Green: write the subcommands, then run the same command with no change to the tests.

## Acceptance criteria

- A1: methods 1 to 18 pass. A2: methods 1 to 24 pass.
- For each "Fails when" entry, the worker makes that change in a temporary copy and the method fails. The PR body lists the results.
- The full harness test run passes with the command at `harness-checks.yml:34`, and line coverage of `rule-scope.py` is at least 80%.
- `python3 scripts/harness/quality-gate.py` and `python3 scripts/check-sources-and-questions.py` exit 0.
- A2 only: `python3 scripts/harness/rule-scope.py check --rules-dir .agents/rules` exits 0 on the repository's own rules.

## Risks

- One rule file that `parse_rule` rejects stops `match` and `check` for the whole folder. Mitigation: exit 2 names the file (methods 13 and 23), and `sync-agent-rules.py --check` rejects the same file.
- The file order depends on how the filesystem lists a folder. Mitigation: the script sorts by name. Methods 15 and 24 create the files in reverse order.
- A1 grows past 400 changed lines. Mitigation: the worker stops and reports before it opens the PR, and the plan gets a new split.
