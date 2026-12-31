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
| `scripts/harness/unchecked-code.py` line 1 | `CODE_DIR = "scripts"`, one folder name. Line 26 `is_checked_python` and line 29 `folders[:1] == [CODE_DIR]` accept only `scripts/...py`. Line 3 `UNCHECKED_SUFFIXES` lists `.sql`. | Every `backend/*.py` and every `.sql` is refused today. `CODE_DIR` must become a list of folders. |
| `scripts/harness/select-tests.py` lines 7 and 52 | Its own `CODE_DIR = "scripts"`. Line 52 walks `scripts` for test selection. | Code-evidence would not select backend tests. |
| `scripts/harness/quality-gate.py` lines 14, 138, 141 and 155 | `CODE_DIR` from `unchecked-code.py` filters changed files (138 and 141) and feeds `compileall` (155). `bandit` and `mypy` get only the `scripts` list (151 and 152). | `backend/` gets no build, type or security check. |
| `scripts/harness/check-test-strength.py` lines 21 and 48 | `CODE_DIR` from `select-tests.py`, used as the `git diff` path (48). | A `backend/` change escapes test strength. |
| `scripts/harness/quality-checks.py` lines 54 and 55 | `find_bad_names` requires `[a-z0-9]+(-[a-z0-9]+)*\.py` and reports `use kebab-case`. Line 9 `MAX_LINES = 199`. The file is 148 lines. | A `backend/` snake_case file fails once it is checked. |
| `scripts/harness/quality-gate.py` | 199 lines, the limit. | Any added line fails the file-length check, so it must shrink first (see Files). |
| `AGENTS.md` line 19 | Section 2: "Python scripts keep their current kebab-case names." No backend exception. | The approved exception is not written yet. This PR adds it. |
| `scripts/harness/test_unchecked_code.py` lines 52 and 99 (names list), 101 (expected unchecked list) | Assert `backend/main.py` is unchecked. | Those `backend/main.py` entries change in the same commit as the rule. |
| `scripts/harness/test_unchecked_code_in_the_gate.py` lines 12 and 23 | Assert `backend/main.py` (line 12) and `backend/run.bash` (line 23) are unchecked. | Only line 12 changes. `backend/run.bash` is not Python, so it stays unchecked. |
| `scripts/harness/secret-scan-scope.py` | Grep finds no `backend` in this file. | Whether it covers `backend/` is read by the implementer before the change. If it limits scope to `scripts/`, this PR adds `backend/`. |
| `pyproject.toml` line 2 | `[tool.coverage.run] source = ["scripts"]`, so coverage measures only `scripts`. | `backend/` tests run with no coverage measure. This PR changes it. |
| `.github/workflows/harness-checks.yml` | Line 46 runs `quality-gate.py --base origin/develop`, so the gate's checks reach CI. Coverage report steps at lines 40, 42 and 44 (`scripts/harness/*`, `scripts/*.py`, `scripts/snapshots/*`). Checkout steps at lines 18 and 58. No PostgreSQL job. | Needs a backend unittest step, a backend coverage report, a PostgreSQL job and a dependency audit. |
| `scripts/harness/test_harness_checks_workflow.py` line 69 and 137 | Line 69 expects 2 checkout steps (`len(steps), 2`). Line 137 expects 3 coverage report steps (`len(lines), 3`). | Both change in this PR (see the test table). |
| `scripts/harness/test_coverage_settings.py` lines 6-14 | `EXPECTED` has `"source": ["scripts"]`. | Changes with `pyproject.toml`. |
| `requirements-snapshots.txt` | Exists on this branch. | The dependency audit covers it now. |

## Files

Change:

- `scripts/harness/unchecked-code.py`: `CODE_DIR` becomes a list of folders, `scripts` and `backend`. `is_checked_python` accepts `backend/...py` as well as `scripts/...py`. `.sql` counts as checked only under `backend/db/`. Other rules stay.
- `scripts/harness/select-tests.py`: lines 7 and 52 use the same folder list, so code-evidence selects backend tests.
- `scripts/harness/quality-gate.py`: at 199 lines, it must shrink before any change. Move the check list built in `run_gate` (lines 142 to 162) into a new helper, `scripts/harness/quality-gate-checks.py`. The helper is loaded by `runpy.run_path` the same way `check-test-strength.py` loads `select-tests.py` (line 19). Then `compileall`, `bandit`, `mypy`, `ruff` and the file checks run on `backend/` as well as `scripts/`.
- `scripts/harness/quality-gate-checks.py` (new): holds the check list. Registered in `GUARDED_HARNESS` in `scripts/harness/protected-paths.py` (line 1), so it needs owner approval like the other guarded harness files.
- `scripts/harness/protected-paths.py`: `GUARDED_HARNESS` gets the new helper's name.
- `scripts/harness/quality-checks.py`: `find_bad_names` (lines 54 and 55) requires `snake_case` for files under `backend/` and keeps kebab-case for `scripts/`. The file stays under 199 lines, at about 150.
- `scripts/harness/check-test-strength.py`: lines 21 and 48 follow the folder list, so the diff includes `backend/`.
- `scripts/harness/secret-scan-scope.py`: includes `backend/` if it limits scope to `scripts/`.
- `pyproject.toml`: `[tool.coverage.run] source` (line 2) becomes `["scripts", "backend"]`. Guardrail path, named in the approval request.
- `AGENTS.md` section 2 (line 19): adds the `backend/` `snake_case` exception, with the reason (Python imports cannot use hyphens). Changes no other rule.
- `.github/workflows/harness-checks.yml`:
  - a backend unittest step, `coverage run -m unittest discover -s backend/tests -p "test_*.py"`, before the `Combine the coverage data` step (line 37);
  - a backend coverage report, `coverage report --fail-under=80 --include="backend/*"`;
  - a PostgreSQL job (see Open item 2 and the design below);
  - a dependency audit step over the hashed requirement files.
- Existing tests that change (each one is a deliberate change, not a weakened guard):
  - `scripts/harness/test_unchecked_code.py` lines 52, 99 and 101: `backend/main.py` moves from unchecked to checked.
  - `scripts/harness/test_unchecked_code_in_the_gate.py` line 12: same.
  - `scripts/harness/test_coverage_settings.py` lines 6-14: `EXPECTED` source becomes `["scripts", "backend"]`.
  - `scripts/harness/test_harness_checks_workflow.py` line 69: checkout steps 2 to 3, because the PostgreSQL job checks out the repository to read the image file.
  - `scripts/harness/test_harness_checks_workflow.py` line 137: coverage report steps 3 to 4.

Create:

- `backend/db/postgres-image.txt`: one line, the image reference with its digest, copied from the Step 2 outline (`docker.io/pgvector/pgvector:1.0.0-pg18@sha256:63e9cea029fb69c2afb405eadc3e39e40d0619028d7745d203c04fd3352d3f2d`, phase-02 line 129). This PR creates only this file under `backend/`. No other backend code is in the PR.
- `scripts/harness/test_backend_gate_rules.py`: the backend rules tests.
- `scripts/harness/quality-gate-checks.py`: see above.

### PostgreSQL job design

The image is not in a `services:` block. A `services:` image is a literal string, so it cannot read `backend/db/postgres-image.txt`. A `${{ ... }}` expression would read it, but the workflow test forbids `${{` (`scripts/harness/test_harness_checks_workflow.py` lines 109 and 110). So the job has a step that reads the file in shell:

1. `actions/checkout@v7` with `persist-credentials: false`, the same version and setting as the other checkouts in the workflow.
2. A step with `IMAGE="$(cat backend/db/postgres-image.txt)"`, then `docker run -d` with the image, on `127.0.0.1:5432`, with a test-only password written in the step.
3. A bounded wait loop (a fixed number of tries) until the database accepts a connection. The loop fails the job when the time runs out.

The job uses the image file, not a literal image name, so the workflow test asserts the step reads the file and the workflow contains no image literal.

## Test cases (write first, run, confirm they fail for the expected reason, commit)

"Guard" means the test describes behavior already on this branch. It passes before the change and is exempt from the fail-first check. The guard rows are listed in the Success check.

| File | Test | Fails today because | Passes after |
| --- | --- | --- | --- |
| `test_unchecked_code.py` | `backend/app/main.py` (and any `backend/` Python) is checked | `is_checked_python` rejects it | checked |
| `test_unchecked_code.py` | `app/main.py`, `web/x.py`, `scripts.py`, `Scripts/a.py`, `backend/scripts/a.py` stay unchecked | none, guard | unchanged |
| `test_unchecked_code.py` | `backend/db/schema.sql` is checked | `.sql` is always unchecked | checked |
| `test_unchecked_code.py` | `backend/schema.sql`, `scripts/a.sql`, `db/a.sql` stay unchecked | none, guard | unchanged |
| `test_unchecked_code.py` | `backend/.hidden/x.py`, `backend/__pycache__/x.py` stay unchecked | none, guard | unchanged |
| `test_quality_checks.py` (names, line 32) | `backend/user_store.py` passes the names check | kebab-case only | passes |
| `test_quality_checks.py` (names) | `backend/user-store.py` fails with "use snake_case" | the hyphen name passes the kebab-case rule today, so the test fails today | fails with "use snake_case" |
| `test_quality_checks.py` (names) | `scripts/user_store.py` still fails with "use kebab-case" | kebab-case rule, guard | still fails, guard |
| `test_quality_checks.py` (names) | `backend/tests/test_user_store.py` passes | `test_*` rule, guard | passes, guard |
| `test_quality_gate.py` | the gate runs `compileall`, `bandit` and `mypy` on `backend/` when a `backend/` Python file changes | `CODE_DIR` is one folder (`quality-gate.py` line 14 and 155) | runs |
| `test_quality_gate.py` | a `backend/` change with a 200-line file fails the line-limit check | not checked | fails with the line-limit message (`quality-checks.py` line 44) |
| `test_quality_gate.py` | a `backend/` change with a `#` comment fails the comments check | not checked | fails |
| `test_check_test_strength.py` | a `backend/` change with no test is reported by `code-evidence` | diff limited to `CODE_DIR` (`check-test-strength.py` line 48) | reported |
| `test_check_test_strength.py` | a `backend/` change with a test that fails when the change is mutated is accepted, and the same change with that test removed is reported | diff excludes `backend/`, so neither case is reported | both as expected |
| `test_backend_gate_rules.py` | the mypy command includes the setting that stops "Duplicate module named" for `backend/a/util.py` and `backend/b/util.py`. The unit test checks the command text only (fake runner). The real result is in Open item 3. | command lacks the setting | command includes the setting |
| `test_backend_gate_rules.py` | `.sql` under `backend/` but outside `backend/db/` is refused, same message | `.sql` is always refused | refused, guard |
| `test_backend_gate_rules.py` | a `backend/db/*.sql` file with no CI job that runs it is refused | not implemented | refused |
| `test_backend_gate_rules.py` | with no backend Python, each gate check prints "not applicable" and the gate exits 0 | the empty-list rule already exists (`quality-gate.py` lines 166 to 169) | "not applicable", guard |
| `test_backend_gate_rules.py` | with backend Python present, a check that returns no result is a failure, not "not applicable" | backend Python is never checked today | failure |
| `test_harness_checks_workflow.py` line 137 | the workflow has 4 coverage report steps, the new one `--fail-under=80 --include="backend/*"` | 3 steps | 4 steps |
| `test_harness_checks_workflow.py` line 69 | the workflow has 3 checkout steps, each with `persist-credentials: false` | 2 steps | 3 steps |
| `test_harness_checks_workflow.py` | the PostgreSQL step reads `backend/db/postgres-image.txt` and the workflow contains no image literal | no step | present |
| `test_harness_checks_workflow.py` | the backend unittest and coverage steps run only when Python files exist under `backend/`, and otherwise print "not applicable" and exit 0 | no step | present |
| `test_harness_checks_workflow.py` | a dependency audit step runs over every hashed requirement file, starting with `requirements-snapshots.txt` | no step | present |
| `test_harness_checks_workflow.py` | every new CI step runs the exact command listed in the test file | no step | matches |
| `test_harness_checks_workflow.py` | permissions stay `contents: read`, checkout has `persist-credentials: false`, no `pull_request_target`, no `${{` in the workflow | none, guard | unchanged |
| `test_coverage_settings.py` lines 6-14 | `EXPECTED` source includes `backend` and `pyproject.toml` line 2 matches it | source is `["scripts"]` | matches |

Changing a guard row is not allowed in this PR. The "is unchecked" assertions for `backend/` that the Files section lists are the only changed rows in the unchecked tests.

## Steps

1. Write the tests above, including the changed assertions with their new values. Run each changed test file with `python3 -m unittest <test file name>`, one file at a time. Confirm each new test fails for the reason in the table. Commit as `[chore] Add tests for the backend gate`. Do not commit code in this commit.
2. Split `quality-gate.py` (move the check list to `quality-gate-checks.py`, register it in `protected-paths.py`). Change `unchecked-code.py`, `select-tests.py`, `quality-checks.py`, `quality-gate.py`, `check-test-strength.py`, `secret-scan-scope.py` and `pyproject.toml` until their tests pass. Update the old "backend is unchecked" assertions in the same commit. Run each changed test file with `python3 -m unittest <test file name>`.
3. Add `backend/db/postgres-image.txt`, the backend CI steps, the PostgreSQL job and the dependency audit step to `harness-checks.yml`. Run `python3 -m unittest <test file name>` for `test_harness_checks_workflow.py` and its siblings.
4. Update AGENTS.md section 2 with the exception. Do not change any other rule in AGENTS.md.
5. Open a PR into `develop` with the template filled in. Name the head commit in the body. Name the `Corrects a defect from PR` line with `none` unless blame finds a PR that introduced a defect this PR fixes.
6. Blind PR review as AGENTS.md section 6 step 7 requires. Owner approval, then squash merge.

## Open items for the blind plan review

1. Empty backend. With no backend code, each step behaves as follows. The reviewer confirms this table.

   | Step | Result with no backend Python | Source |
   | --- | --- | --- |
   | Gate checks (lint, format, types, build, security, file checks, code-evidence) | prints "not applicable" and the gate exits 0 | `quality-gate.py` lines 166 to 169 |
   | CI backend coverage report, `--include="backend/*"` | exits 1 with "No data to report", so the step is wrapped in a shell check that prints "not applicable" when no `backend/**/*.py` exists. This PR has no backend Python, so the wrap is needed here. | Not reproduced here, because `coverage` is not installed on this machine. The reviewer confirms it by running `coverage report` with no data. |
   | CI backend unittest, `discover -s backend/tests` | exit 1 when the folder is missing, exit 5 when it is empty. The same shell check covers both. | Reproduced with `python3 -m unittest discover` on this machine. |
   | PostgreSQL job | starts the container and waits. It runs no test in this PR. | Step design above. |

   The recommendation is "not applicable" with a test for both cases. With backend Python present, a check that returns no result fails (test row above).
2. The PostgreSQL job runs no test in this PR. This PR has no search test, and the outline adds those in Step 2. The job is in this PR because the outline puts it in the gate PR. The reviewer decides whether the job waits for the PR that adds the search tests.
   The `.sql` rule: each `backend/db/*.sql` must be applied by the job or refused by the gate. The job applies every file in `backend/db/` that the gate lists. The reviewer confirms this is enough.
3. Mypy and "Duplicate module named". The unit test checks the command text only, because the stubbed runner never runs mypy. A fake runner passes whether or not the setting is present. The real proof is a real mypy run:
   - on a throwaway tree with `backend/a/util.py` and `backend/b/util.py`, with and without the setting, and the output recorded in the PR body;
   - and CI's `types` step, which runs the real mypy on the PR head.
   The setting is chosen by the implementer from those results (for example `explicit_package_bases`). The reviewer checks the recorded output, not the unit test.
4. Coverage target for backend. The plan uses 80%, the same as the other folders, per the outline. No exception is made.
5. Whether a PR that changes only `AGENTS.md` and no code needs the backend steps. The plan says no change to the set of checks.
6. Dependency audit. The tool is `pip-audit`, a new package, with its version pinned in the PR and its reason stated there (AGENTS.md section 2). The audit covers `requirements-snapshots.txt` now, and `requirements-backend.txt` when Step 2 adds it. The reviewer decides whether a known vulnerability fails the step or only reports it.

## Risks

| Risk | Response |
| --- | --- |
| The gate changes make `scripts/` checks stricter by mistake | Every `scripts/` test that this PR does not name in the Files section stays unchanged and must pass. The named changes are the `test_coverage_settings.py` values and the two workflow counts. |
| `CODE_DIR` is read in several places, and one reader is missed | Each reader is listed in the Current state table, and the test rows cover the gate (`quality-gate.py`), test strength (`check-test-strength.py`) and the unchecked list (`unchecked-code.py`). |
| A CI step runs a different command from the local check | Each new step has a workflow test that compares the command. |
| Test strength does not see `backend/` | The `check-test-strength` rows cover it, with a case that a test notices the change. |
| The image digest drifts from the file | The workflow test checks the step reads the file and that the workflow holds no image literal. |
| `quality-gate.py` grows past 199 lines | The check list moves to `quality-gate-checks.py` before any `backend/` line is added. |

## Success check

- Every test row that is not a guard row passes on the PR head, and each one was seen failing before the code change (recorded in the PR body).
- The guard rows are exempt from the fail-first check, because they describe behavior already on the branch. They are lines 85, 87, 88, 91, 92, 99, 101 and 109 of this file.
- `python3 scripts/harness/quality-gate.py --base origin/develop` passes on the PR head. The output is quoted in the PR body.
- A throwaway branch with `backend/app/user-store.py` (hyphen) is refused by the names check with "use snake_case". The same file with `snake_case` passes. Recorded in the PR body, then deleted.
- The `harness-checks` and `code-evidence` runs are green on the latest head.

## Security

- The PostgreSQL container has no secret. Its password is a test value written in the CI step's shell, not in a secret.
- No new `pull_request_target`, no new write permission, no new secret.
- The audit step is read-only and adds no token.
