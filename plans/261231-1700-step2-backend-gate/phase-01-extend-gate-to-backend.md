# Phase 01: Extend the gate to backend/

## Context

- [Plan](./plan.md), [Step 2 outline, "The gate PR" and owner decision 4](../261213-1642-san-jose-grounded-chat-mvp/phase-02-database-and-passage-search.md)
- [AGENTS.md](../../AGENTS.md) sections 2, 6, 7 and 8

## Status

Not yet reviewed. Blind plan review: a fresh Claude Opus 5.6 agent, given this folder and the repository but not the author's reasoning. It posts `PASS` or `CHANGES NEEDED` on the plan. Owner approval follows, because the phase touches guardrail paths (`AGENTS.md`, `scripts/harness/`, `.github/workflows/`, `pyproject.toml`).

## Goal

Make every check that covers `scripts/` also cover `backend/`, without weakening the gate for any other folder. Written as the outline requires: the gate refuses every Python file outside `scripts/` and `backend/` that has no check, and refuses every `.sql` file outside `backend/db/`.

## Current state (read on this branch, 2026-12-31)

| Where | What it does today | Effect on this phase |
| --- | --- | --- |
| `scripts/harness/unchecked-code.py` line 1 | `CODE_DIR = "scripts"`, one folder name. Line 26 `is_checked_python` and line 29 `folders[:1] == [CODE_DIR]` accept only `scripts/...py`. Line 3 `UNCHECKED_SUFFIXES` lists `.sql`, so every `.sql` is refused. | Every `backend/*.py` and every `.sql` is refused today. `CODE_DIR` becomes a list of folders. |
| `scripts/harness/select-tests.py` lines 7 and 52 | Its own `CODE_DIR = "scripts"`. Line 52 walks `scripts` to select tests. | Code-evidence would not select backend tests. |
| `scripts/harness/quality-gate.py` lines 14, 17, 88 | `CODE_DIR` (line 14) comes from `unchecked-code.py`. `LINK_DIRS = ("scripts", ".agents", ".claude")` (line 17) limits the index listing at line 88, which feeds the symlinks check and the file list. | A `backend/` file reaches no check and no symlink test unless both lists include `backend`. |
| `scripts/harness/quality-gate.py` lines 138, 141, 151, 152, 155 | Changed Python under `CODE_DIR` (138) feeds `types`, `build` and `security`. The index list under `CODE_DIR` (141) feeds the file checks. Bandit and mypy (151, 152) and `compileall` (155) use `CODE_DIR` directly. | Each use must follow the folder list. |
| `scripts/harness/quality-gate.py` line 199 | 199 lines, the limit (`scripts/harness/quality-checks.py` line 9, `MAX_LINES = 199`). | Any added line fails the file-length check, so the check list moves out before any change (see Files). |
| `scripts/harness/quality-checks.py` lines 54 and 55 | `find_bad_names` requires `[a-z0-9]+(-[a-z0-9]+)*\.py` and reports `use kebab-case`. The file is 148 lines. | A `backend/` snake_case file fails once it is checked. |
| `scripts/harness/check-test-strength.py` lines 19, 21, 48 and 135 | Loads `select-tests.py`, takes its `CODE_DIR` (21), limits the `git diff` to it (48). Prints `no Python code to check` (135) when no checked file changed. | A `backend/` change escapes test strength, and a `backend/` test is not selected. |
| `AGENTS.md` line 19 | Section 2: "Python scripts keep their current kebab-case names." No backend exception. | The exception is written by this PR. |
| `scripts/harness/test_unchecked_code.py` lines 52, 99 and 101 | Line 52 lists `backend/main.py` and `backend/scripts/a.py` as unchecked. Lines 99 and 101 expect `backend/main.py` in the unchecked result. | These entries change in this PR (see Test cases). |
| `scripts/harness/test_unchecked_code_in_the_gate.py` lines 12 and 23 | Line 12 lists `backend/main.py` as unchecked. Line 23 lists `backend/run.bash`. | Only line 12 changes. `.bash` has no check, so `backend/run.bash` stays unchecked. |
| `scripts/harness/test_quality_checks.py` lines 104 to 108 | The symlink test runs over `scripts/link.py`, `.agents/skills` and `.claude/settings.json`. | `backend/link.py` is added to that list. |
| `scripts/harness/test_quality_gate.py` lines 122 to 124 | Asserts lint and format print "not applicable" only when no Python is tracked at all, using a fake repository. | Confirms that in this repository, where `scripts/` has Python, lint and format always run. |
| `scripts/harness/secret-scan-scope.py` | Grep finds no `backend` in this file. | The implementer reads its scope logic before changing it. |
| `pyproject.toml` line 2 | `[tool.coverage.run] source = ["scripts"]`. | Coverage measures only `scripts`. This PR changes it. |
| `.github/workflows/harness-checks.yml` | The `harness-checks` job runs from line 14 to line 52 (`Rule caps` is its last step). `code-evidence` starts at line 53. Checkout steps at lines 18 and 58. Coverage report steps at lines 40, 42 and 44. Line 46 runs `quality-gate.py --base origin/develop`. No PostgreSQL step. | New steps go at the end of `harness-checks`, after `Rule caps`, so the existing step positions do not move. |
| `scripts/harness/test_harness_checks_workflow_coverage_steps.py` line 11 and line 36 | `TEST_JOB` scans only the `harness-checks` job. `is_measured` (line 36) counts only `scripts`. | Backend tests and their database must be in `harness-checks`. `is_measured` changes in this PR. |
| `scripts/harness/test_harness_checks_workflow_parallel.py` line 34 | `self.assertEqual(len(names), 14)` counts named steps in `harness-checks`. Positions 4 to 6, 10 and 13 are asserted. | New named steps change the count (see Test cases). Positions do not move. |
| `scripts/harness/test_harness_checks_workflow.py` lines 69, 101 and 137 | Line 69 counts 2 checkout steps. Line 101 splits the text on `persist-credentials: false` into three parts. Line 137 expects 3 coverage report steps. | None of these change, because this PR adds no checkout and no report step. |
| `scripts/harness/test_harness_checks_workflow_snapshot_steps.py` line 55 | `WITH_OPTION` allows only `--with coverage==7.18.0` in the workflow. | The audit uses `uvx --from`, not `--with`. |
| `docs/outer-harness-overview.md` lines 12 and 75 | Line 12 lists the CI steps. Line 75 says "Tests outside `scripts/` do not run in CI." | Line 12 names the new steps. Line 75 stays accurate, because no backend test runs in CI in this PR (see Files). |
| `requirements-snapshots.txt` line 357 | `pillow==13.0.0`, hashed. | `pip-audit` reports a known vulnerability in this pin (see Open items). |

## Files

Change:

- `scripts/harness/unchecked-code.py`: `CODE_DIR` becomes a tuple, `("scripts", "backend")`. `is_checked_python` checks `folders[0] in CODE_DIR` in place of line 29. `.sql` is removed from `UNCHECKED_SUFFIXES` and checked only when the file is directly in `backend/db/` (`PurePosixPath(name).parent == PurePosixPath("backend/db")`) and its name ends with lower-case `.sql`. The suffix test is case-sensitive. `unchecked-code.py` line 40 lower-cases the name before it compares suffixes, so the `.sql` rule must not reuse that comparison; otherwise `schema.SQL` would pass the gate and never be applied. Nested `.sql` files and `.SQL` files stay refused.
- `scripts/harness/select-tests.py`: line 7 becomes the same tuple. Line 52 walks every folder in it.
- `scripts/harness/quality-gate.py`: at 199 lines it must shrink first. Move the check list built in `run_gate` (lines 142 to 162) into a new helper, `scripts/harness/quality-gate-checks.py`. The helper is loaded with `runpy.run_path`, the way `check-test-strength.py` loads `select-tests.py` (line 19). `LINK_DIRS` (line 17) gets `backend`. Lines 138, 141, 151, 152 and 155 follow the tuple. The `compileall` call (line 155) gets one call per folder.
- `scripts/harness/quality-gate-checks.py` (new): holds the check list. Registered in `GUARDED_HARNESS` in `scripts/harness/protected-paths.py` (line 1), so it needs owner approval like the other guarded harness files.
- `scripts/harness/protected-paths.py`: `GUARDED_HARNESS` gets the new helper's name.
- `scripts/harness/quality-checks.py`: `find_bad_names` (lines 54 and 55) requires `snake_case` for files under `backend/` and keeps kebab-case for `scripts/`. The file stays under 199 lines, at about 150.
- `scripts/harness/check-test-strength.py`: lines 21 and 48 follow the tuple, so the diff includes `backend/`.
- `scripts/harness/secret-scan-scope.py`: includes `backend/` if it limits scope to `scripts/`.
- `pyproject.toml`: `[tool.coverage.run] source` (line 2) becomes `["scripts", "backend"]`. Guardrail path, named in the approval request.
- `scripts/harness/test_harness_checks_workflow_coverage_steps.py` line 36: `is_measured` counts `backend` as well as `scripts`. This PR adds no backend test or report step. The test then requires both as soon as a tracked `backend/**/test_*.py` or backend Python exists (see Design).
- `AGENTS.md` section 2 (line 19): adds the `backend/` `snake_case` exception, with the reason (Python imports cannot use hyphens). Changes no other rule.
- `.github/workflows/harness-checks.yml`: three named steps appended after `Rule caps`, at the end of the `harness-checks` job (see Design).
- `docs/outer-harness-overview.md` line 12 (the CI row): names the PostgreSQL start, the SQL apply and the dependency audit steps. Line 75 is kept, because no backend test runs in CI in this PR.
- Existing tests that change (each change is named, and none weakens a guard):
  - `scripts/harness/test_unchecked_code.py` line 52: `backend/main.py` and `backend/scripts/a.py` move from the unchecked tuple to a checked assertion. Lines 99 and 101: `backend/main.py` moves from the unchecked result to the checked result.
  - `scripts/harness/test_unchecked_code_in_the_gate.py` line 12: `backend/main.py` moves out of the unchecked list.
  - `scripts/harness/test_quality_checks.py` lines 104 to 108: `backend/link.py` is added to the symlink list. An added case, not a changed assertion.
  - `scripts/harness/test_coverage_settings.py` lines 6 to 14: `EXPECTED` source becomes `["scripts", "backend"]`, matching `pyproject.toml`.
  - `scripts/harness/test_harness_checks_workflow_parallel.py` line 34: the named-step count goes from 14 to 17. The positions the test asserts (4 to 6, 10 and 13) do not move, because the new steps are last.
  - `scripts/harness/test_harness_checks_workflow_coverage_steps.py` line 36: `is_measured` includes `backend` (see Files above).

Create:

- `backend/db/postgres-image.txt`: one line, the image reference with its digest, copied from the Step 2 outline (`docker.io/pgvector/pgvector:1.0.0-pg18@sha256:63e9cea029fb69c2afb405eadc3e39e40d0619028d7745d203c04fd3352d3f2d`, phase-02 line 129). This PR creates only this file under `backend/`. No other backend code is in the PR.
- `scripts/harness/test_backend_gate_rules.py`: the backend rules tests. Every new test row in Test cases that names this file goes here, and no new test goes in `scripts/harness/test_quality_gate.py` (182 lines) or `scripts/harness/test_harness_checks_workflow_coverage_steps.py` (195 lines), because the 199-line limit applies to test files too. Row 114 is an existing guard and adds no lines. The new workflow rows also go here, because `scripts/harness/test_harness_checks_workflow.py` is 176 lines.
- `scripts/harness/quality-gate-checks.py`: see above.

## Design

1. **One job for the database and the backend tests.** The PostgreSQL steps and the backend unit tests run in `harness-checks`. `TEST_JOB` (`test_harness_checks_workflow_coverage_steps.py` line 11) scans only that job, so a backend test in another job would fail the coverage-step test. GitHub runs each job on its own machine, so a database in another job could not serve these tests either. The outline's PostgreSQL job therefore becomes three named steps in `harness-checks`, with no new job and no new checkout.
2. **PostgreSQL start.** The image is not in a `services:` block. A `services:` image is a literal string, so it cannot read `backend/db/postgres-image.txt`. A `${{ ... }}` expression would read it, but the workflow test forbids `${{` (`scripts/harness/test_harness_checks_workflow.py` lines 109 and 110). So the start step reads the file in shell:

   ```
   IMAGE="$(cat backend/db/postgres-image.txt)"; docker run -d --name feliroo-postgres -e POSTGRES_PASSWORD=$POSTGRES_PASSWORD -p 127.0.0.1:5432:5432 "$IMAGE"; for attempt in $(seq 1 30); do docker exec feliroo-postgres pg_isready -h 127.0.0.1 -U postgres && exit 0; sleep 2; done; exit 1
   ```

   The loop is bounded, so the step fails when the database never accepts a connection. The wait checks for the final server, not the temporary one. The image's entrypoint starts a temporary server during initialisation with no TCP listen address, and that server answers a Unix-socket check. `pg_isready -h 127.0.0.1` uses TCP, so it succeeds only once the final server listens.
3. **SQL apply.** Every `.sql` file directly in `backend/db/` is applied in name order, and the step stops on the first error:

   ```
   find backend/db -maxdepth 1 -name '*.sql' | sort | while read -r file; do docker exec -i feliroo-postgres psql -v ON_ERROR_STOP=1 -U postgres -d postgres < "$file" || exit 1; done
   ```

   The gate checks the same set: a `.sql` file is accepted only directly in `backend/db/` and only with a lower-case `.sql` suffix (Files, `unchecked-code.py`). A nested file, or one with another case such as `schema.SQL`, is refused by the gate and never applied, because `find -name '*.sql'` matches only the lower-case suffix. The two rules use one folder, one depth and one case, and a test asserts all three.
4. **Dependency audit.** One step, `uvx --from pip-audit==2.10.1 pip-audit -r requirements-snapshots.txt --no-deps --disable-pip --ignore-vuln CVE-2026-137940`. `uvx` comes with the `uv==0.13.14` that the job already installs. `uvx --from` is not `--with`, so the workflow test (`test_harness_checks_workflow_snapshot_steps.py` line 55) still passes. `--disable-pip` avoids a virtual environment. The one rule: the step passes only for CVE-2026-137940, which the owner accepted as pending (Open item 2). Any other known vulnerability makes pip-audit exit 1 and fails the job. Run in a scratch copy on macOS, the `--no-deps --disable-pip` form reported one finding before the ignore flag was added (see Open items 2). The form without them failed earlier while creating a virtual environment (`ensurepip` aborted), so the flags are part of the command.
5. **Backend unit tests and backend coverage report: deferred to the first Step 2 PR that adds backend code.** This PR tracks no backend test and no backend Python other than `backend/db/postgres-image.txt`. A backend unit test step or coverage report step with no backend code would exit 1 (`coverage report` prints "No data to report"; `unittest discover` exits 1 for a missing folder and 5 for an empty one, reproduced here). So neither step exists in this PR, and no shell wrapper is needed. `test_harness_checks_workflow_coverage_steps.py` enforces both steps from the first backend file, because `is_measured` now counts `backend`. The Step 2 PR also moves the PostgreSQL start step ahead of the backend unit test step.
6. **Coverage config.** `pyproject.toml` (`source`) includes `backend`, so the first backend run measures it.

## Test cases (write first, run, confirm they fail for the expected reason, commit)

"Guard" means the test describes behavior already on this branch. It passes before the change and is exempt from the fail-first check. The guard rows are listed in the Success check.

| File | Test | Fails today because | Passes after |
| --- | --- | --- | --- |
| `test_unchecked_code.py` | `backend/app/main.py` (and any `backend/` Python, including `backend/scripts/a.py`) is checked | `is_checked_python` rejects it | checked |
| `test_unchecked_code.py` | `app/main.py`, `web/x.py`, `scripts.py`, `Scripts/a.py` stay unchecked | none, guard | unchanged |
| `test_unchecked_code.py` | `backend/db/schema.sql` is checked | `.sql` is always unchecked | checked |
| `test_unchecked_code.py` | `backend/schema.sql`, `backend/db/nested/x.sql`, `backend/db/schema.SQL`, `scripts/a.sql`, `db/a.sql` stay unchecked | none, guard | unchanged |
| `test_unchecked_code.py` | `backend/.hidden/x.py`, `backend/__pycache__/x.py` stay unchecked | none, guard | unchanged |
| `test_unchecked_code_in_the_gate.py` | `backend/run.bash` stays unchecked | none, guard | unchanged |
| `test_quality_checks.py` (names, line 32) | `backend/user_store.py` passes the names check | kebab-case only | passes |
| `test_quality_checks.py` (names) | `backend/user-store.py` fails with "use snake_case" | the hyphen name passes the kebab-case rule today, so the test fails today | fails with "use snake_case" |
| `test_quality_checks.py` (names) | `scripts/user_store.py` still fails with "use kebab-case" | kebab-case rule, guard | still fails, guard |
| `test_quality_checks.py` (names) | `backend/tests/test_user_store.py` passes | `test_*` rule, guard | passes, guard |
| `test_quality_checks.py` (symlinks, lines 104 to 108) | a symlink `backend/link.py` in the index fails the symlinks check | `LINK_DIRS` does not list `backend` | fails |
| `test_backend_gate_rules.py` | the gate runs `compileall`, `bandit` and `mypy` on `backend/` when a `backend/` Python file changes | `CODE_DIR` is one folder (`quality-gate.py` lines 14 and 155) | runs |
| `test_backend_gate_rules.py` | a `backend/` change with a 200-line file fails the line-limit check | not checked | fails with the line-limit message (`quality-checks.py` line 44) |
| `test_backend_gate_rules.py` | a `backend/` change with a `#` comment fails the comments check | not checked | fails |
| `test_quality_gate.py` | a PR that changes only docs prints `types`, `build` and `security` as "not applicable" and exits 0 | no backend Python yet; the rule already exists for `scripts/` (`quality-gate.py` lines 166 and 169) | "not applicable", guard |
| `test_backend_gate_rules.py` | a PR that changes a `backend/` Python file runs `types`, `build` and `security` on it | `CODE_DIR` is one folder | runs |
| `test_check_test_strength.py` | a `backend/` change with no test is reported by `code-evidence` | diff limited to `CODE_DIR` (`check-test-strength.py` line 48) | reported |
| `test_check_test_strength.py` | a `backend/` change with a test that fails when the change is mutated is accepted, and the same change with that test removed is reported | diff excludes `backend/`, so neither case is reported | both as expected |
| `test_backend_gate_rules.py` | the mypy command includes the setting that stops "Duplicate module named" for `backend/a/util.py` and `backend/b/util.py`. The unit test checks the command text only (fake runner). The real result is in Open item 3. | command lacks the setting | command includes the setting |
| `test_backend_gate_rules.py` | with no tracked Python at all, lint and format print "not applicable" (already tested with a fake repository) | none, guard | unchanged |
| `test_harness_checks_workflow_parallel.py` line 34 | `harness-checks` has 17 named steps. The positions 4 to 6, 10 and 13 are unchanged. | 14 named steps | 17 named steps |
| `test_backend_gate_rules.py` | a tracked `backend/**/test_*.py` requires a backend unit test step and a backend report step (`is_measured` counts `backend`) | `is_measured` counts only `scripts` | required |
| `test_backend_gate_rules.py` | the workflow has a `Start PostgreSQL from the image file` step that reads `backend/db/postgres-image.txt`, waits with `pg_isready -h 127.0.0.1`, and contains no image literal | no step | present |
| `test_backend_gate_rules.py` | the SQL apply step uses the same folder, depth and case as `unchecked-code.py` (`backend/db`, `-maxdepth 1`, `*.sql`) | no step | same |
| `test_backend_gate_rules.py` | the audit step runs the exact command in Design item 4, including `--ignore-vuln CVE-2026-137940` and no other ignore | no step | present |
| `test_harness_checks_workflow.py` lines 69, 101 and 137 | checkouts 2, three parts on `persist-credentials: false`, coverage report steps 3 | the same | unchanged, guard |
| `test_harness_checks_workflow.py` | permissions stay `contents: read`, checkout has `persist-credentials: false`, no `pull_request_target`, no `${{` in the workflow | none, guard | unchanged |
| `test_coverage_settings.py` lines 6 to 14 | `EXPECTED` source includes `backend` and `pyproject.toml` line 2 matches it | source is `["scripts"]` | matches |

Changing a guard row is not allowed in this PR. The named changes are the rows in Files above, and no other existing assertion changes.

## Steps

1. Write the tests above, including the changed assertions with their new values. Run each changed test file with `python3 -m unittest <test file name>`, one file at a time. Confirm each new test fails for the reason in the table. Commit as `[chore] Add tests for the backend gate`. Do not commit code in this commit.
2. Split `quality-gate.py` (move the check list to `quality-gate-checks.py`, register it in `protected-paths.py`). Change `unchecked-code.py`, `select-tests.py`, `quality-checks.py`, `quality-gate.py` (including `LINK_DIRS`), `check-test-strength.py`, `secret-scan-scope.py` and `pyproject.toml` until their tests pass. Change `is_measured` in the coverage-step test. Update the old "backend is unchecked" assertions in the same commit. Run each changed test file with `python3 -m unittest <test file name>`.
3. Add `backend/db/postgres-image.txt`, the three named steps at the end of `harness-checks` and the docs line 12 change. Run `python3 -m unittest <test file name>` for each `test_harness_checks_workflow*.py` file.
4. Update AGENTS.md section 2 with the exception. Do not change any other rule in AGENTS.md.
5. Open a PR into `develop` with the template filled in. Name the head commit in the body. Name the `Corrects a defect from PR` line with `none` unless blame finds a PR that introduced a defect this PR fixes.
6. Blind PR review as AGENTS.md section 6 step 7 requires. Owner approval, then squash merge.

## Open items for the blind plan review

1. Empty backend. With no backend code, each gate check and CI step behaves as follows. The reviewer confirms this table.

   | Check or step | With no backend Python | Source |
   | --- | --- | --- |
   | `lint`, `format` | run over every tracked Python file, which includes `scripts/`. They print `pass` or `FAIL`, not "not applicable". "Not applicable" only when no Python is tracked at all. | `quality-gate.py` lines 136 and 137 (`judged`, `linted`); `test_quality_gate.py` lines 122 to 124 |
   | `types`, `build`, `security` | print "not applicable" when no changed Python file is under `CODE_DIR`. | `quality-gate.py` lines 138, 166 and 169 |
   | `line-limit`, `names`, `comments`, `test-isolation` | run over the index entries under `CODE_DIR`, which include `scripts/`. | `quality-gate.py` line 141 |
   | `symlinks` | runs over the index entries under `LINK_DIRS`. | `quality-gate.py` lines 17 and 88 |
   | `unchecked-code` | prints "not applicable" when the change lists no names; otherwise `pass` or `FAIL`. | `unchecked-code.py` `report_unchecked_code` |
   | `code-evidence` | prints "no Python code to check" when no checked file changed. | `check-test-strength.py` line 135 |
   | CI backend unit test and coverage report steps | not in this PR. See Design item 5. | Reproduced: unittest exits 1 for a missing folder and 5 for an empty one. The coverage exit 1 is not reproduced here, because `coverage` is not installed on this machine. |

   The recommendation is to keep these results, with a test for each row that changes.
2. Known vulnerability in the pinned requirements: decided. The audit finds CVE-2026-137940 in the pinned `pillow==13.0.0` in `requirements-snapshots.txt` (line 357). The owner accepted the CVE as pending on 2027-01-01. Nothing in this repository imports PIL or ImageMath; the pin is a transitive dependency. The CVE is rated Medium (CVSS 4.0 5.7 by one aggregator) and has no published fix. The audit step (Design item 4) ignores only this CVE, by its ID, so it passes for this CVE and fails for any other finding. The owner checks, each time the audit step runs in a PR, whether a fixed pillow release exists. When one does, a single PR bumps the pin with new hashes and removes the `--ignore-vuln CVE-2026-137940` entry together, so the ignore never outlives the pin it covers.
3. Mypy and "Duplicate module named". The unit test checks the command text only, because the stubbed runner never runs mypy. A fake runner passes whether or not the setting is present. The real proof is a real mypy run:
   - on a throwaway tree with `backend/a/util.py` and `backend/b/util.py`, with and without the setting, and the output recorded in the PR body;
   - and CI's `types` step, which runs the real mypy on the PR head.
   The setting is chosen by the implementer from those results (for example `explicit_package_bases`). The reviewer checks the recorded output, not the unit test.
4. Coverage target for backend. The plan uses 80%, the same as the other folders, per the outline. No exception is made.
5. Whether a PR that changes only `AGENTS.md` and no code needs the backend steps. The plan says no change to the set of checks, and no backend step exists in this PR (Design item 5).
6. The PostgreSQL steps run no database test in this PR, because no search test exists yet. The outline puts them in this PR. The reviewer decides whether they wait for the Step 2 PR that adds the search tests.

## Risks

| Risk | Response |
| --- | --- |
| The gate changes make `scripts/` checks stricter by mistake | Every `scripts/` test that this PR does not name in Files stays unchanged and must pass. The named changes are listed in Files. |
| `CODE_DIR` or `LINK_DIRS` is read in a place the plan misses | Each reader is in the Current state table, and the test rows cover the gate, test selection, test strength, the unchecked list and the symlinks check. |
| A CI step runs a different command from the local check | Each new step has a workflow test that compares the command. |
| Test strength does not see `backend/` | The `check-test-strength` rows cover it, with a case that a test notices the change. |
| The `$POSTGRES_PASSWORD` password literal trips the secrets check | The implementer runs the secrets check on the workflow change and records the result. If it trips, the value is moved to a named variable and the finding is recorded in the PR body. |
| The pinned `pillow` fails the audit | Open item 2: the audit ignores CVE-2026-137940 by its ID, and no other finding. |
| `quality-gate.py` grows past 199 lines | The check list moves to `quality-gate-checks.py` before any `backend/` line is added. |

## Success check

- Every test row that is not a guard row passes on the PR head, and each one was seen failing before the code change (recorded in the PR body).
- The guard rows are exempt from the fail-first check, because they describe behavior already on the branch. They are lines 101, 103, 104, 105, 108, 109, 114, 119, 125 and 126 of this file.
- `python3 scripts/harness/quality-gate.py --base origin/develop` passes on the PR head. The output is quoted in the PR body.
- A throwaway branch with `backend/app/user-store.py` (hyphen) is refused by the names check with "use snake_case". The same file with `snake_case` passes. Recorded in the PR body, then deleted.
- The `harness-checks` and `code-evidence` runs are green on the latest head, after Open item 2 is decided.

## Security

- The PostgreSQL container has no secret. Its password is a test value written in the CI step's shell, not in a secret.
- No new `pull_request_target`, no new write permission, no new secret.
- The audit step is read-only and adds no token.
