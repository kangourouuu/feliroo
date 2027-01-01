# Phase 01: Extend the gate to backend/

## Context

- [Plan](./plan.md), [Step 2 outline, "The gate PR" and owner decision 4](../261213-1642-san-jose-grounded-chat-mvp/phase-02-database-and-passage-search.md)
- [AGENTS.md](../../AGENTS.md) sections 2, 6, 7 and 8

## Status

Review and approval history is kept in the PR comments and the run log, not in this plan. The approval requirement for the guardrail paths is in [plan.md](./plan.md), Status.

## Goal

Make every check that covers `scripts/` also cover `backend/`, without weakening the gate for any other folder. Written as the outline requires: the gate refuses every Python file outside `scripts/` and `backend/` that has no check, and refuses every `.sql` file outside `backend/db/`.

## Current state (read on this branch, 2026-12-31)

| Where | What it does today | Effect on this phase |
| --- | --- | --- |
| `scripts/harness/unchecked-code.py` line 1 | `CODE_DIR = "scripts"`, one folder name. Line 26 `is_checked_python` and line 29 `folders[:1] == [CODE_DIR]` accept only `scripts/...py`. `UNCHECKED_SUFFIXES` (line 3) lists `.sql` at line 22, so every `.sql` is refused. | Every `backend/*.py` and every `.sql` is refused today. `CODE_DIR` becomes a list of folders. |
| `scripts/harness/select-tests.py` lines 7 and 52 | Its own `CODE_DIR = "scripts"`. Line 52 walks `scripts` to select tests. | Code-evidence would not select backend tests. |
| `scripts/harness/quality-gate.py` lines 14, 17, 88 | `CODE_DIR` (line 14) comes from `unchecked-code.py`. `LINK_DIRS = ("scripts", ".agents", ".claude")` (line 17) limits the index listing at line 88, which feeds the symlinks check and the file list. | A `backend/` file reaches no check and no symlink test unless both lists include `backend`. |
| `scripts/harness/quality-gate.py` lines 138, 141, 151, 152, 155 | Changed Python under `CODE_DIR` (138) feeds `types`, `build` and `security`. The index list under `CODE_DIR` (141) feeds the file checks. Bandit and mypy (151, 152) take the `scripts` list from line 141, and `compileall` (155) uses `CODE_DIR` directly. | Each use must follow the folder list. |
| `scripts/harness/quality-gate.py` line 199 | 199 lines, the limit (`scripts/harness/quality-checks.py` line 9, `MAX_LINES = 199`). | Any added line fails the file-length check, so the check list moves out before any change (see Files). |
| `scripts/harness/quality-checks.py` lines 54 and 55 | `find_bad_names` requires `[a-z0-9]+(-[a-z0-9]+)*\.py` and reports `use kebab-case`. The file is 148 lines. | A `backend/` snake_case file fails once it is checked. |
| `scripts/harness/check-test-strength.py` lines 19, 21, 48 and 135 | Loads `select-tests.py`, takes its `CODE_DIR` (21), limits the `git diff` to it (48). Prints `no Python code to check` (135) when no checked file changed. | A `backend/` change escapes test strength, and a `backend/` test is not selected. |
| `AGENTS.md` line 19 | Section 2: "Python scripts keep their current kebab-case names." No backend exception. | The exception is written by this PR. |
| `scripts/harness/test_unchecked_code.py` lines 52, 99 and 101 | Line 52 lists `backend/main.py` and `backend/scripts/a.py` as unchecked. Line 99 lists `backend/main.py` among the names, and line 101 expects it in the unchecked result. | These entries change in this PR (see Test cases). |
| `scripts/harness/test_unchecked_code_in_the_gate.py` lines 12 and 23 | Line 12 lists `backend/main.py` as unchecked. Line 23 lists `backend/run.bash`. | Only line 12 changes. `.bash` has no check, so `backend/run.bash` stays unchecked. |
| `scripts/harness/test_quality_checks.py` lines 104 to 108 | The symlink test runs over `scripts/link.py`, `.agents/skills` and `.claude/settings.json`. | `backend/link.py` is added to that list. |
| `scripts/harness/test_quality_gate.py` lines 121 to 126 | Asserts lint and format print "not applicable" only when no Python is tracked at all, using a fake repository. | Confirms that in this repository, where `scripts/` has Python, lint and format always run. |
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

- `scripts/harness/unchecked-code.py`: `CODE_DIR` becomes a tuple, `("scripts", "backend")`. Line 29 becomes `bool(folders) and folders[0] in CODE_DIR`. A top-level name such as `main.py` has empty `folders`, so today's result (unchecked) stays, and `scripts/harness/test_unchecked_code.py:52` covers it. `.sql` is removed from `UNCHECKED_SUFFIXES` and checked only when the file is directly in `backend/db/` (`PurePosixPath(name).parent == PurePosixPath("backend/db")`) and its name ends with lower-case `.sql`. The suffix test is case-sensitive. `unchecked-code.py` line 40 lower-cases the name before it compares suffixes, so the `.sql` rule must not reuse that comparison; otherwise `schema.SQL` would pass the gate and never be applied. Nested `.sql` files and `.SQL` files stay refused.
- `scripts/harness/select-tests.py`: line 7 becomes the same tuple. Line 52 walks every folder in it.
- `scripts/harness/quality-gate.py`: at 199 lines it must shrink first. Move the check list built in `run_gate` (lines 142 to 162) into a new helper, `scripts/harness/quality-gate-checks.py`. The helper is loaded with `runpy.run_path`, the way `check-test-strength.py` loads `select-tests.py` (line 19). `LINK_DIRS` (line 17) gets `backend`. Lines 138, 141, 151, 152 and 155 follow the tuple. The `compileall` call (line 155) gets one call per folder.
- `scripts/harness/quality-gate-checks.py` (new): holds the check list. Registered in `GUARDED_HARNESS` in `scripts/harness/protected-paths.py` (line 1), so it needs owner approval like the other guarded harness files.
- `scripts/harness/protected-paths.py`: `GUARDED_HARNESS` gets the new helper's name.
- `scripts/harness/quality-checks.py`: `find_bad_names` (lines 54 and 55) requires `snake_case` for files under `backend/` and keeps kebab-case for `scripts/`. The file stays under 199 lines, at about 150.
- `scripts/harness/check-test-strength.py`: lines 21 and 48 follow the tuple, so the diff includes `backend/`.
- `scripts/harness/secret-scan-scope.py`: includes `backend/` if it limits scope to `scripts/`.
- `pyproject.toml`: `[tool.coverage.run] source` (line 2) becomes `["scripts", "backend"]`. Guardrail path, named in the approval request.
- `pyproject.toml` `[tool.mypy]` (line 37) gets both settings, and neither one alone is enough:
  - `mypy_path = ["scripts/harness", "scripts/snapshots", "scripts"]`. Needed once `explicit_package_bases` is on. Alone, `explicit_package_bases` stops the sibling test imports in `scripts/` from resolving (`from test_snapshot_issues import ...`) and gives 23 errors in 13 files. `mypy_path` restores those imports.
  - `explicit_package_bases = true`. Needed for "Duplicate module named". Without it, `backend/a/util.py` and `backend/b/util.py` stop mypy with that error. With it, they pass.
  - The runs behind these claims are in Open item 3.
- `scripts/harness/test_harness_checks_workflow_coverage_steps.py` line 36: `is_measured` counts `backend` as well as `scripts`. This PR adds no backend test or report step. The test then requires the backend test step once a tracked `backend/**/test_*.py` exists, and the backend report step once a tracked non-test backend `.py` exists. A test file alone requires no report step (see Design item 5).
- `AGENTS.md` section 2 (line 19): adds the `backend/` `snake_case` exception, with the reason (Python imports cannot use hyphens). Changes no other rule.
- `.github/workflows/harness-checks.yml`: three named steps appended after `Rule caps`, at the end of the `harness-checks` job (see Design).
- `docs/outer-harness-overview.md` line 12 (the CI row): names the PostgreSQL start, the SQL apply and the dependency audit steps. Line 75 is kept, because no backend test runs in CI in this PR.
- Existing tests that change (each change is named. None weakens a guard except two guards in `scripts/harness/test_harness_checks_workflow.py`, the `${{` check at lines 109 to 111 and the `secrets.` check at lines 113 to 115, both relaxed as described in the paragraph that begins "Changing a guard row is not allowed in this PR."):
  - `scripts/harness/test_unchecked_code.py` line 52: `backend/main.py` and `backend/scripts/a.py` move from the unchecked tuple to a checked assertion. Line 101: `backend/main.py` moves from the expected unchecked result to the checked result. Line 99 is the input list and does not change.
  - `scripts/harness/test_unchecked_code_in_the_gate.py` line 12: `backend/main.py` moves out of the unchecked list.
  - `scripts/harness/test_quality_checks.py` lines 104 to 108: `backend/link.py` is added to the symlink list. An added case, not a changed assertion.
  - `scripts/harness/test_coverage_settings.py` lines 6 to 14: `EXPECTED` source becomes `["scripts", "backend"]`, matching `pyproject.toml`.
  - `scripts/harness/test_harness_checks_workflow_parallel.py` line 34: the named-step count goes from 14 to 17. The positions the test asserts (4 to 6, 10 and 13) do not move, because the new steps are last.
  - `scripts/harness/test_harness_checks_workflow.py` lines 109 to 111: the `${{` check changes from no expression to exactly one, `${{ secrets.POSTGRES_CI_PASSWORD }}`, the PostgreSQL password (Design item 2).
  - `scripts/harness/test_harness_checks_workflow.py` lines 113 to 115: the test `test_harness_workflow_needs_no_secret_github_cli_or_agent_runs` is renamed to `test_harness_workflow_reads_no_secret_except_the_postgres_password`. Its `assertNotIn("secrets.", self.text)` becomes `assertEqual(self.text.count("secrets."), 1)` with `assertIn("${{ secrets.POSTGRES_CI_PASSWORD }}", self.text)`. The no-secret guard now allows exactly one `secrets.` reference, and that reference must be the PostgreSQL password. Lines 116 to 118 and the rest of that file are unchanged.
  - `scripts/harness/test_harness_checks_workflow_coverage_steps.py` line 36: `is_measured` includes `backend` (see Files above).
- `.agents/rules/ci-workflow-rules.md` line 11: the rule on workflow test assertions changes from no expression interpolation to exactly one, `${{ secrets.POSTGRES_CI_PASSWORD }}`, matching the named `${{` and `secrets.` test changes above. Rule text only, no code.

Create:

- `backend/db/postgres-image.txt`: one line, the image reference with its digest, copied from the Step 2 outline (`docker.io/pgvector/pgvector:1.0.0-pg18@sha256:63e9cea029fb69c2afb405eadc3e39e40d0619028d7745d203c04fd3352d3f2d`, phase-02 line 129). This PR creates only this file under `backend/`. No other backend code is in the PR.
- `scripts/harness/test_backend_gate_rules.py`: the backend rules tests. Every new test row in Test cases that names this file goes here, and no new test goes in `scripts/harness/test_quality_gate.py` (182 lines) or `scripts/harness/test_harness_checks_workflow_coverage_steps.py` (195 lines), because the 199-line limit applies to test files too. The guard row for the docs-only case (`test_quality_gate.py`) is an existing guard and adds no lines. The new workflow rows also go here, because `scripts/harness/test_harness_checks_workflow.py` is 176 lines.
- `scripts/harness/quality-gate-checks.py`: see above.

## Design

1. **One job for the database and the backend tests.** The PostgreSQL steps and the backend unit tests run in `harness-checks`. `TEST_JOB` (`test_harness_checks_workflow_coverage_steps.py` line 11) scans only that job, so a backend test in another job would fail the coverage-step test. GitHub runs each job on its own machine, so a database in another job could not serve these tests either. The outline (phase-02, line 72) asks for CI to start PostgreSQL and names no job. This PR therefore adds three named steps to `harness-checks`, with no new job and no new checkout.
2. **PostgreSQL start.** The image is not in a `services:` block. The `services:` block is not used. Its image value cannot read `backend/db/postgres-image.txt` in the way this design needs (GitHub's handling of `services:` images was not checked here). A `${{ ... }}` expression would read the file, but the workflow test allows only one expression, `${{ secrets.POSTGRES_CI_PASSWORD }}`, and forbids every other `${{` (`scripts/harness/test_harness_checks_workflow.py` line 109). So the step, named `Start PostgreSQL from the image file`, reads the file in shell, and its password comes from the repository secret `POSTGRES_CI_PASSWORD` through an `env:` block, so no password literal is committed:

   ```
   env:
     POSTGRES_PASSWORD: ${{ secrets.POSTGRES_CI_PASSWORD }}
   run: IMAGE="$(cat backend/db/postgres-image.txt)"; docker run -d --name feliroo-postgres -e POSTGRES_PASSWORD=$POSTGRES_PASSWORD -p 127.0.0.1:5432:5432 "$IMAGE"; for attempt in $(seq 1 30); do docker exec feliroo-postgres pg_isready -h 127.0.0.1 -U postgres && exit 0; sleep 2; done; exit 1
   ```

   This corrects the PostgreSQL password step that #75 (commit 928bb69) specified, which named the password as a test value written in the CI step's shell. The password now comes from the repository secret `POSTGRES_CI_PASSWORD` through the step's `env:` block, and no password value is committed.

   The loop is bounded, so the step fails when the database never accepts a connection. The wait checks for the final server, not the temporary one. The image's entrypoint starts a temporary server during initialisation with no TCP listen address, and that server answers a Unix-socket check. `pg_isready -h 127.0.0.1` uses TCP, so it succeeds only once the final server listens. The temporary-server and TCP behaviour above were not run here (Open item 7). What was run: the command with a fake `docker` and `sleep` on a temporary PATH. A database ready on the third check exits 0 after 3 checks, and one that never becomes ready exits 1 after 30 checks.
3. **SQL apply.** Every `.sql` file directly in `backend/db/` is applied in name order, and the step stops on the first error. The step is named `Apply the SQL files in backend/db`:

   ```
   find backend/db -maxdepth 1 -name '*.sql' | sort | while read -r file; do docker exec -i feliroo-postgres psql -v ON_ERROR_STOP=1 -U postgres -d postgres < "$file" || exit 1; done
   ```

   The gate checks the same set: a `.sql` file is accepted only directly in `backend/db/` and only with a lower-case `.sql` suffix (Files, `unchecked-code.py`). A nested file, or one with another case such as `schema.SQL`, is refused by the gate and never applied, because `find -name '*.sql'` matches only the lower-case suffix. The two rules use one folder, one depth and one case, and a test asserts all three. What was run: the same loop with a fake `docker` on a temporary PATH applied `a.sql` and `b.sql`, skipped `schema.SQL` and `nested/x.sql`, and with the first `psql` call failing it exited 1 after that one call. The real `psql` run is in Open item 7.
4. **Dependency audit.** One step, `uvx --from pip-audit==2.10.1 pip-audit -r requirements-snapshots.txt --no-deps --disable-pip --ignore-vuln CVE-2026-137940`. `uvx` comes with the `uv==0.13.14` that the job already installs (line 26 pins it; that `uvx` ships in 0.13.14 was not checked here). `uvx --from` is not `--with`, so the workflow test (`test_harness_checks_workflow_snapshot_steps.py` line 55) still passes. `--disable-pip` avoids a virtual environment. The one rule: the step passes only for CVE-2026-137940, which the owner accepted as pending (Open item 2). Any other known vulnerability makes pip-audit exit 1 and fails the job. Run in a scratch copy on macOS, the `--no-deps --disable-pip` form reported one finding before the ignore flag was added (see Open items 2). The form without them failed earlier while creating a virtual environment (`ensurepip` aborted), so the flags are part of the command. Run on a copy of base 5c32f35 with pip-audit 2.10.1: the exact command exits 0 with "No known vulnerabilities found, 1 ignored". Without `--ignore-vuln`, it exits 1 with one finding: CVE-2026-137940 in `pillow` 13.0.0, with no fix version listed. Without `--no-deps --disable-pip`, it exits 1 because `ensurepip` aborted (SIGABRT) while creating the virtual environment. The workflow step itself was not run (Open item 7 covers container steps only, and CI runs this step on the PR head).
5. **Backend unit tests and backend coverage report: deferred to the first Step 2 PR that adds backend code.** This PR tracks no backend test and no backend Python other than `backend/db/postgres-image.txt`. A backend unit test step or coverage report step with no backend code would fail. Run here on Python 3.14.7 with coverage 7.18.0 (`uvx --from coverage==7.18.0`): `coverage report --fail-under=80 --include="backend/*"` with no data exits 1 and prints "No data to report.". `unittest discover -s <folder> -p "test_*.py"`, the form the workflow test requires, exits 5 for an empty folder ("NO TESTS RAN") with or without `__init__.py`, and exits 1 for a missing folder. With `-t .` it exits 5 when `__init__.py` is present and 1 when it is absent ("Start directory is not importable"). `coverage run -m unittest discover -s <folder> -p "test_*.py"` on an empty folder without `__init__.py` exits 5. So neither step exists in this PR, and no shell wrapper is needed. `test_harness_checks_workflow_coverage_steps.py` requires a test step for every folder with a tracked `test_*.py` file (`folders_with_tests`, no change needed), and a report step for every folder with a tracked non-test `.py` file that `is_measured` counts. After this PR `is_measured` counts `backend`, so the report step is required from the first backend source file, and the test step from the first backend test file. The Step 2 PR also moves the PostgreSQL start step ahead of the backend unit test step.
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
| `test_backend_gate_rules.py` | a `backend/` change with a 200-line file fails the line-limit check | fails on base on the gate refusal: `unchecked-code: FAIL` and "no check covers this code", so `line-limit` never reports FAIL | fails with the line-limit message (`quality-checks.py` line 44) once the gate covers `backend/` |
| `test_backend_gate_rules.py` | a `backend/` change with a `#` comment fails the comments check | fails on base on the gate refusal: `unchecked-code: FAIL` and "no check covers this code", so `comments` never reports FAIL | fails with the comments message once the gate covers `backend/` |
| `test_quality_gate.py` | a PR that changes only docs prints `types`, `build` and `security` as "not applicable" and exits 0 | no backend Python yet; the rule already exists for `scripts/` (`quality-gate.py` lines 166 and 169) | "not applicable", guard |
| `test_backend_gate_rules.py` | a PR that changes a `backend/` Python file runs `types`, `build` and `security` on it | `CODE_DIR` is one folder | runs |
| `test_check_test_strength.py` | a `backend/` change with no test is reported by `code-evidence` | diff limited to `CODE_DIR` (`check-test-strength.py` line 48) | reported |
| `test_check_test_strength.py` | a `backend/` change with a test that fails when the change is mutated is accepted, and the same change with that test removed is reported | diff excludes `backend/`, so neither case is reported | both as expected |
| `test_backend_gate_rules.py` | `pyproject.toml` `[tool.mypy]` sets `explicit_package_bases = true` and `mypy_path = ["scripts/harness", "scripts/snapshots", "scripts"]` (Files, Open item 3). The test reads the TOML, because a fake runner never runs mypy. | neither key is set | both keys are set to these values |
| `test_quality_gate.py` (lines 121 to 128) | with no tracked Python at all, lint and format print "not applicable" (already tested with a fake repository) | none, guard | unchanged |
| `test_harness_checks_workflow_parallel.py` line 34 | `harness-checks` has 17 named steps. The positions 4 to 6, 10 and 13 are unchanged. | 14 named steps | 17 named steps |
| `test_backend_gate_rules.py` | a tracked non-test `backend/**/x.py` requires a backend report step, and a tracked `backend/**/test_*.py` alone requires no report step (`is_measured` counts `backend`; the test calls `measured_folders` from `test_harness_checks_workflow_coverage_steps.py`) | `is_measured` counts only `scripts`, so no report step is required for `backend/` | report step required for `backend/x.py`; none for a test-only folder |
| `test_backend_gate_rules.py` | the `harness-checks` step named `Start PostgreSQL from the image file` has a `run:` equal to the full command in Design item 2. An exact comparison fails when any part is removed or changed: the `IMAGE="$(cat backend/db/postgres-image.txt)"` read, `-p 127.0.0.1:5432:5432`, `pg_isready -h 127.0.0.1 -U postgres`, `seq 1 30`, `sleep 2`, or the final `exit 1`. The step also must not contain a `pgvector` image literal | no step | equal to the command |
| `test_backend_gate_rules.py` | the `harness-checks` step named `Apply the SQL files in backend/db` has a `run:` equal to the full command in Design item 3. An exact comparison fails when `-maxdepth 1` is removed, the folder or `*.sql` case changes (the same as `unchecked-code.py`), `-v ON_ERROR_STOP=1` is removed from `psql`, or `\|\| exit 1` is removed | no step | equal to the command |
| `test_backend_gate_rules.py` | the audit step runs the exact command in Design item 4, including `--ignore-vuln CVE-2026-137940` and no other ignore | no step | present |
| `test_harness_checks_workflow.py` lines 69, 101 and 137 | checkouts 2, three parts on `persist-credentials: false`, coverage report steps 3 | the same | unchanged, guard |
| `test_harness_checks_workflow.py` | permissions stay `contents: read`, checkout has `persist-credentials: false`, no `pull_request_target` | none, guard | unchanged |
| `test_harness_checks_workflow.py` lines 109 to 111 | the workflow has exactly one `${{` expression, `${{ secrets.POSTGRES_CI_PASSWORD }}` (a named change, see Files) | the check forbids every `${{` | the one expression is allowed and no other |
| `test_coverage_settings.py` lines 6 to 14 | `EXPECTED` source includes `backend` and `pyproject.toml` line 2 matches it | source is `["scripts"]` | matches |

Changing a guard row is not allowed in this PR. The named changes are the rows in Files above, and no other existing assertion changes. The `${{` check in `test_harness_checks_workflow.py` (lines 109 to 111) and the `secrets.` check in the same file (lines 113 to 115, renamed, see Files) are named changes, so neither is a guard row. The `secrets.` change relaxes the no-secret guard from zero references to exactly one, the PostgreSQL password.

## Steps

1. Write the new tests above and commit them as `[chore] Add tests for the backend gate`. This commit holds only new tests. Each changed assertion is committed in the step that changes its value (steps 2 and 3), with that value. Run each new test file with `python3 -m unittest <test file name>`, one file at a time, and confirm each new test fails for the reason in the table. Do not commit code in this commit.
2. Split `quality-gate.py` (move the check list to `quality-gate-checks.py`, register it in `protected-paths.py`). Change `unchecked-code.py`, `select-tests.py`, `quality-checks.py`, `quality-gate.py` (including `LINK_DIRS`), `check-test-strength.py`, `secret-scan-scope.py` and `pyproject.toml` until their tests pass. Change `is_measured` in the coverage-step test. In the same commit, change each assertion this step changes, with its new value: `test_unchecked_code.py` lines 52 and 101, `test_unchecked_code_in_the_gate.py` line 12 and `test_coverage_settings.py` `EXPECTED`, and add the `[tool.mypy]` keys to `pyproject.toml`. Run each changed test file with `python3 -m unittest <test file name>`.
3. Add `backend/db/postgres-image.txt`, the three named steps at the end of `harness-checks`, the docs line 12 change and the count change in `test_harness_checks_workflow_parallel.py` line 34 (14 to 17), all in one commit with the workflow change. Run `python3 -m unittest <test file name>` for `test_backend_gate_rules.py` and for each `test_harness_checks_workflow*.py` file.
4. Update AGENTS.md section 2 with the exception. Do not change any other rule in AGENTS.md.
5. Open a PR into `develop` with the template filled in. Name the head commit in the body. Name the `Corrects a defect from PR` line with `none` unless blame finds a PR that introduced a defect this PR fixes.
6. Blind PR review as AGENTS.md section 6 step 7 requires. Owner approval, then squash merge.

## Open items for the blind plan review

1. Empty backend. With no backend code, each gate check and CI step behaves as follows. The reviewer confirms this table.

   | Check or step | With no backend Python | Source |
   | --- | --- | --- |
   | `lint`, `format` | run over every tracked Python file, which includes `scripts/`. They print `pass` or `FAIL`, not "not applicable". "Not applicable" only when no Python is tracked at all. | `quality-gate.py` lines 136 and 137 (`judged`, `linted`); `test_quality_gate.py` lines 121 to 126 |
   | `types`, `build`, `security` | print "not applicable" when no changed Python file is under `CODE_DIR`. | `quality-gate.py` lines 138, 166 and 169 |
   | `line-limit`, `names`, `comments`, `test-isolation` | run over the index entries under `CODE_DIR`, which include `scripts/`. | `quality-gate.py` line 141 |
   | `symlinks` | runs over the index entries under `LINK_DIRS`. | `quality-gate.py` lines 17 and 88 |
   | `unchecked-code` | prints "not applicable" when the judged file list is empty; otherwise `pass` or `FAIL`. | `unchecked-code.py` `report_unchecked_code` |
   | `code-evidence` | prints "no Python code to check" when no checked file changed. | `check-test-strength.py` line 135 |
   | CI backend unit test and coverage report steps | not in this PR. See Design item 5. | Reproduced with Python 3.14.7 and coverage 7.18.0 (`uvx --from coverage==7.18.0`): `coverage report` with no data exits 1; `unittest discover -s <folder> -p "test_*.py"` exits 1 for a missing folder and 5 for an empty one, with or without `__init__.py`. See Design item 5. |

   The recommendation is to keep these results, with a test for each row that changes.
2. Known vulnerability in the pinned requirements: decided. The audit finds CVE-2026-137940 in the pinned `pillow==13.0.0` in `requirements-snapshots.txt` (line 357), as Design item 4 records from a run on a copy of base 5c32f35. The owner accepted the CVE as pending on 2027-01-01. No `.py` file in this repository mentions PIL or ImageMath (a grep of the tracked tree). The lock file marks `pillow` as `# via pdfplumber` (line 441), so it is a transitive pin. The CVE has no fix version in the audit run above. The CVSS figure (5.7 by one aggregator) was not checked here. The audit step (Design item 4) ignores only this CVE, by its ID, so it passes for this CVE and fails for any other finding. The owner checks, each time the audit step runs in a PR, whether a fixed pillow release exists. When one does, a single PR bumps the pin with new hashes and removes the `--ignore-vuln CVE-2026-137940` entry together, so the ignore never outlives the pin it covers.
3. Mypy and "Duplicate module named". The unit test reads `[tool.mypy]` in `pyproject.toml`, because a stubbed runner never runs mypy. The real proof is a real mypy run, recorded below, and:
   - on a throwaway tree with `backend/a/util.py` and `backend/b/util.py`, with and without the setting, and the output recorded in the PR body;
   - and CI's `types` step, which runs the real mypy on the PR head.
   Recorded runs, all on a temporary copy of base 5c32f35 (the worktree was not used). The gate pins mypy 2.4.1 (`quality-gate.py` line 21) and runs `mypy --cache-dir=/dev/null -- <every scripts/*.py>` (305 files), with the config in `pyproject.toml`:

   | Config | Exit | Output |
   | --- | --- | --- |
   | none (as on base 5c32f35) | 0 | `Success: no issues found in 305 source files` |
   | `explicit_package_bases = true` only | 1 | `Found 23 errors in 13 files (checked 305 source files)` |
   | `mypy_path = ["scripts/harness", "scripts/snapshots", "scripts"]` only | 0 | `Success: no issues found in 305 source files` |
   | both keys | 0 | `Success: no issues found in 305 source files` |

   The 23 errors with `explicit_package_bases` alone are `Cannot find implementation or library stub for module named "test_..."` (`[import-not-found]`), for sibling imports in `scripts/harness` and `scripts/snapshots`. Two more checks with mypy 2.4.1 on a throwaway tree with `backend/a/util.py` and `backend/b/util.py` (no `__init__.py`, `python_version = "3.14"`): with no setting, exit 2 and `Duplicate module named "util"`; with `explicit_package_bases = true`, exit 0 and `Success: no issues found in 2 source files`. So `explicit_package_bases` is the setting that stops "Duplicate module named", and `mypy_path` is the setting that keeps the `scripts/` sibling imports working once it is on. The reviewer checks these recorded outputs and CI's `types` step on the PR head, not the unit test.
4. Coverage target for backend. The plan uses 80%, the same as the other folders, per the outline. No exception is made.
5. Whether a PR that changes only `AGENTS.md` and no code needs the backend steps. The plan says no change to the set of checks, and no backend step exists in this PR (Design item 5).
6. The PostgreSQL steps run no database test in this PR, because no search test exists yet. The outline puts them in this PR. The reviewer decides whether they wait for the Step 2 PR that adds the search tests.
7. Container steps not run. The PostgreSQL start step and the SQL apply step were not run against a real PostgreSQL container. Docker is not on this machine, and Podman (`/opt/podman/bin/podman`) is installed but was not started. The `pgvector` image, the `psql` flags and the `pg_isready` TCP check are therefore unverified, and no pass is claimed for them. To run them on a Docker host, from a clean checkout of the PR head, execute the two `run:` commands of Design items 2 and 3 in that order: first `Start PostgreSQL from the image file`, then `Apply the SQL files in backend/db`. CI runs the same two steps in `harness-checks`, and their result on the PR head is the evidence.

## Risks

| Risk | Response |
| --- | --- |
| The gate changes make `scripts/` checks stricter by mistake | Every `scripts/` test that this PR does not name in Files stays unchanged and must pass. The named changes are listed in Files. |
| `CODE_DIR` or `LINK_DIRS` is read in a place the plan misses | Each reader is in the Current state table, and the test rows cover the gate, test selection, test strength, the unchecked list and the symlinks check. |
| A CI step runs a different command from the local check | Each new step has a workflow test that compares the command. |
| Test strength does not see `backend/` | The `check-test-strength` rows cover it, with a case that a test notices the change. |
| The PostgreSQL password trips the secrets check | Resolved: the password is the `POSTGRES_CI_PASSWORD` secret reference (Design item 2), so no literal is committed. The secrets check result is recorded in the PR body. |
| The pinned `pillow` fails the audit | Open item 2: the audit ignores CVE-2026-137940 by its ID, and no other finding. |
| `quality-gate.py` grows past 199 lines | The check list moves to `quality-gate-checks.py` before any `backend/` line is added. |

## Success check

- Every test row that is not a guard row passes on the PR head, and each one was seen failing before the code change (recorded in the PR body).
- Fail-first, run on a temporary copy of `origin/develop` with this branch's test file copied in. Commands, run from the repository root: `git worktree add --detach /tmp/<new-folder> origin/develop`, then `cp scripts/harness/test_backend_gate_rules.py /tmp/<new-folder>/scripts/harness/`, then `cd /tmp/<new-folder> && python3 scripts/harness/test_backend_gate_rules.py`, which must exit 1. The two gate-level tests must fail with `test_backend_file_of_200_lines_fails_the_line_limit` reporting `'line-limit: FAIL (exit 1)' not found` and `test_backend_comment_fails_the_comments_check` reporting `'comments: FAIL (exit 1)' not found`. The other tests in the file also fail on `origin/develop`, because no backend check exists there yet; the run ends with `FAILED (failures=11)`. Then `git worktree remove --force /tmp/<new-folder>` and `git worktree prune`. The PR body quotes the full output and the exit code.
- The guard rows are exempt from the fail-first check, because they describe behavior already on the branch. They are the rows whose test cell reads: `app/main.py`, `web/x.py`, `scripts.py`, `Scripts/a.py` stay unchanged; `backend/schema.sql`, `backend/db/nested/x.sql`, `backend/db/schema.SQL`, `scripts/a.sql`, `db/a.sql` stay unchanged; `backend/.hidden/x.py`, `backend/__pycache__/x.py` stay unchecked; `backend/run.bash` stays unchecked; `scripts/user_store.py` still fails with "use kebab-case"; `backend/tests/test_user_store.py` passes; the docs-only case in `test_quality_gate.py`; lint and format "not applicable" with no tracked Python (`test_quality_gate.py` lines 121 to 128); the coverage-step lines of `test_harness_checks_workflow.py` (lines 69, 101 and 137); and the permissions, checkout and `pull_request_target` row of `test_harness_checks_workflow.py`.
- Pre-push gate, run on the PR head: `python3 scripts/harness/quality-gate.py --base origin/develop`, from the repository root, must exit 0 with no `FAIL` line. The PR body quotes the full output and the exit code.
- Names check on throwaway files, outside the worktree: create `/tmp/<new-folder>/backend/user-store.py` and `/tmp/<new-folder>/backend/user_store.py`, then `cd /tmp/<new-folder> && python3 <worktree>/scripts/harness/quality-checks.py names backend/user-store.py` must exit 1 and print `backend/user-store.py:1: names: use snake_case`. The same check on `backend/user_store.py` must exit 0 with no output. The PR body quotes both runs with their exit codes, then the `/tmp` folder is deleted.
- The `harness-checks` and `code-evidence` runs are green on the latest head, after Open item 2 is decided.

## Security

- The PostgreSQL container's password comes from the repository secret `POSTGRES_CI_PASSWORD`, which this PR adds as a reference at `.github/workflows/harness-checks.yml` line 55, through the step's `env:` block. No password value is committed.
- No new `pull_request_target` and no new write permission. The workflow reads one secret, `POSTGRES_CI_PASSWORD`, and nothing else.
- The audit step is read-only and adds no token.
