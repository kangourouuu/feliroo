# Phase 01: Extend the gate to backend/

## Context

- [Plan](./plan.md), [Step 2 outline, "The gate PR" and owner decision 4](../261213-1642-san-jose-grounded-chat-mvp/phase-02-database-and-passage-search.md)
- [AGENTS.md](../../AGENTS.md) sections 2, 6, 7 and 8

## Status

Not yet reviewed. Blind plan review: a fresh Claude Opus 5.6 agent, given this folder and the repository but not the author's reasoning. It posts `PASS` or `CHANGES NEEDED` on the plan. Owner approval follows, because the phase touches guardrail paths.

## Goal

Make every check that covers `scripts/` also cover `backend/`, without weakening the gate for any other folder. Written as the outline requires: the gate refuses every Python file outside `scripts/` and `backend/` that has no check, and refuses every `.sql` file outside `backend/db/`.

## Current state (read on this branch, 2026-12-31)

| Where | What it does today | Effect on this phase |
| --- | --- | --- |
| `scripts/harness/unchecked-code.py` | `is_checked_python` accepts only `scripts/...py`. `.sql` is in `UNCHECKED_SUFFIXES` everywhere. | Every `backend/*.py` and every `.sql` is refused today. |
| `scripts/harness/quality-checks.py` `find_bad_names` | Every checked file must match `[a-z0-9]+(-[a-z0-9]+)*\.py`. | A `backend/` snake_case file fails once it is checked. |
| `scripts/harness/quality-gate.py` | `CODE_DIR = "scripts"` drives `compileall`, `bandit` and the file checks. | `backend/` gets no build or security check. |
| `scripts/harness/check-test-strength.py` line 21 and 48 | The `code-evidence` diff is limited to `CODE_DIR`, which is `scripts`. | A `backend/` change escapes test strength. |
| `AGENTS.md` line 19 | Section 2: "Python scripts keep their current kebab-case names." No backend exception. | The approved exception is not written yet. This PR adds it. |
| `scripts/harness/test_unchecked_code.py` lines 52 and 99 | Assert `backend/main.py` is unchecked. | Must change in the same commit as the rule. |
| `scripts/harness/test_unchecked_code_in_the_gate.py` lines 12 and 23 | Assert `backend/main.py` and `backend/run.bash` are unchecked. | Same. |
| `.github/workflows/harness-checks.yml` | Coverage steps include only `scripts/harness/*`, `scripts/*.py` and `scripts/snapshots/*`. No PostgreSQL service. | Needs backend coverage and a PostgreSQL job. |

Not checked in this phase: whether `secret-scan-scope.py` already includes `backend/`. The implementer reads it first and states the result in the PR.

## Files

Change:

- `scripts/harness/unchecked-code.py`: `backend/` Python counts as checked, the other rules stay. `.sql` counts as checked only under `backend/db/`.
- `scripts/harness/quality-checks.py`: `find_bad_names` allows `snake_case` for files under `backend/` only. `scripts/` stays kebab-case. If the file would pass 199 lines, the new rule moves to a helper module and is registered.
- `scripts/harness/quality-gate.py`: `compileall`, `bandit`, `mypy`, `ruff` and the file checks run on `backend/` as well as `scripts/`.
- `scripts/harness/check-test-strength.py`: the diff includes `backend/`.
- `scripts/harness/secret-scan-scope.py`: includes `backend/` if it does not already.
- `AGENTS.md` section 2: adds the backend `snake_case` exception, with the reason (Python imports cannot use hyphens).
- `.github/workflows/harness-checks.yml`: adds backend lint, format, mypy, build, bandit, coverage at 80%, and a PostgreSQL service job. The image is read from `backend/db/postgres-image.txt`.
- Existing tests that assert `backend/` is unchecked: `scripts/harness/test_unchecked_code.py`, `scripts/harness/test_unchecked_code_in_the_gate.py`, and the test that matches the quality-gate command list.

Create:

- `backend/db/postgres-image.txt`: one line, the image reference with its digest, copied from the Step 2 outline (`docker.io/pgvector/pgvector:1.0.0-pg18@sha256:63e9cea029fb69c2afb405eadc3e39e40d0619028d7745d203c04fd3352d3f2d`). This PR creates only this file under `backend/`. No other backend code is in the PR.
- A new test file for the backend rules, named by what it checks (for example `scripts/harness/test_backend_gate_rules.py`).

## Test cases (write first, run, confirm they fail for the expected reason, commit)

| File | Test | Fails today because | Passes after |
| --- | --- | --- | --- |
| `test_unchecked_code.py` | `backend/app/main.py` (and any `backend/` Python) is checked | `is_checked_python` rejects it | checked |
| `test_unchecked_code.py` | `app/main.py`, `web/x.py`, `scripts.py`, `Scripts/a.py`, `backend/scripts/a.py` stay unchecked | none, a guard test | unchanged |
| `test_unchecked_code.py` | `backend/db/schema.sql` is checked | `.sql` is always unchecked | checked |
| `test_unchecked_code.py` | `backend/schema.sql`, `scripts/a.sql`, `db/a.sql` stay unchecked | none, a guard test | unchanged |
| `test_unchecked_code.py` | `backend/.hidden/x.py`, `backend/__pycache__/x.py` stay unchecked | none, a guard test | unchanged |
| `test_quality_checks` (names) | `backend/user_store.py` passes the names check | kebab-case only | passes |
| `test_quality_checks` (names) | `backend/user-store.py` fails with "use kebab-case" | not yet tested | fails |
| `test_quality_checks` (names) | `scripts/user_store.py` still fails | kebab-case rule | still fails |
| `test_quality_checks` (names) | `backend/tests/test_user_store.py` passes | `test_*` rule | passes |
| `test_quality_gate` | `quality-gate.py` runs `compileall` and `bandit` on `backend/` when a `backend/` Python file changes | `CODE_DIR` is `scripts` | runs |
| `test_quality_gate` | a `backend/` change with a 200-line file fails the line-limit check | not checked | fails with the line-limit message |
| `test_quality_gate` | a `backend/` change with a `#` comment fails the comments check | not checked | fails |
| `test_check_test_strength` | a `backend/` change with no test is reported by `code-evidence` | diff limited to `scripts` | reported |
| `test_backend_gate_rules` | two modules `backend/a/util.py` and `backend/b/util.py` pass the mypy command | not yet configured | passes (mypy "Duplicate module" would fail) |
| `test_backend_gate_rules` | `.sql` under `backend/` but outside `backend/db/` is refused | `.sql` is always refused | refused, same message |
| `test_backend_gate_rules` | a `backend/db/*.sql` file with no CI job that runs it is refused | not implemented | refused |
| `test_backend_gate_rules` | with no backend Python at all, the backend checks report "not applicable" and exit 0 | not implemented | "not applicable" |
| `test_backend_gate_rules` | with backend Python present, a missing check result is a failure, not "not applicable" | not implemented | failure |
| `test_harness_checks_workflow*.py` | the workflow has a backend coverage step with `--fail-under=80 --include="backend/*"` | no step | present |
| `test_harness_checks_workflow*.py` | the PostgreSQL service image equals the content of `backend/db/postgres-image.txt` | no service | equal |
| `test_harness_checks_workflow*.py` | permissions stay `contents: read`, checkout has `persist-credentials: false`, no `pull_request_target`, no expression interpolation in new steps | none, a guard test | unchanged |
| `test_harness_checks_workflow*.py` | every new CI step runs the same command as the local check | no step | same command |

Changing a guard test (the "unchanged" rows) is not allowed in this PR. Only the "is unchecked" assertions for `backend/` change.

## Steps

1. Write the tests above. Run the targeted test files. Confirm each new test fails for the reason in the table. Commit as `[chore] Add tests for the backend gate`. Do not commit code in this commit.
2. Change `unchecked-code.py`, `quality-checks.py`, `quality-gate.py` and `check-test-strength.py` until their tests pass. Update the old "backend is unchecked" assertions in the same commit.
3. Add `backend/db/postgres-image.txt`, the backend CI steps and the PostgreSQL service job. Run `scripts/harness/run-harness-tests.py` for the changed test files.
4. Update AGENTS.md section 2 with the exception. Do not change any other rule in AGENTS.md.
5. Open a PR into `develop` with the template filled in. Name the head commit in the body. Name the `Corrects a defect from PR` line with `none` unless blame finds a PR that introduced a defect this PR fixes.
6. Blind PR review as AGENTS.md section 6 step 7 requires. Owner approval, then squash merge.

## Open items for the blind plan review

1. Empty backend. With no backend Python, should the backend checks report "not applicable" (recommended, matching `quality-gate.py`'s existing pattern) or fail? The plan recommends "not applicable" and a test for both cases.
2. `.sql` rule. The plan says each `backend/db/*.sql` must be run by a check or test. Recommended: the PostgreSQL CI job applies every file in `backend/db/` to the service, and the gate refuses a `.sql` file that the job does not list. The reviewer should confirm this is enough.
3. Mypy and "Duplicate module named". The fix is a configuration choice (`explicit_package_bases` or equivalent). The implementer picks the setting that the test proves. The reviewer checks that the test would fail without it.
4. Coverage target for backend. The plan uses 80%, the same as the other folders, per the outline. No exception is made.
5. Whether a PR that changes only `AGENTS.md` and no code needs the backend steps. The plan says no change to the set of checks.

## Risks

| Risk | Response |
| --- | --- |
| The gate changes make `scripts/` checks stricter by mistake | Every existing `scripts/` test stays unchanged and must pass. |
| A CI step runs a different command from the local check | Each new step has a workflow test that compares the command. |
| Test strength does not see `backend/` | The `check-test-strength` test in the table covers it. |
| The image digest drifts from the file | The workflow test compares the service image with the file. |
| `find_bad_names` rule grows the file past 199 lines | Move the rule to a helper module, registered per the merge-gate rules. |

## Success check

- Every test in the table passes on the PR head, and each new test was seen failing before the code change (recorded in the PR body).
- `python3 scripts/harness/quality-gate.py --base origin/develop` passes on the PR head. The output is quoted in the PR body.
- A throwaway branch with `backend/app/user-store.py` (hyphen) is refused by the names check. The same file with `snake_case` passes. Recorded in the PR body, then deleted.
- The `harness-checks` and `code-evidence` runs are green on the latest head.

## Security

- The PostgreSQL service has no secret. Its password is a test value inside the CI job only.
- No new `pull_request_target`, no new write permission, no new secret.
