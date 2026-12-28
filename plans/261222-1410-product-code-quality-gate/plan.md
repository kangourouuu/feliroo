# Quality gate for product code

Status: passed blind plan review on 2026-12-22 (round 3), and approved by the user on the same day. Both PRs are built in parallel, on their own branches. PR 1 is merged first.

## Goal

Code that agents write for the product passes the same checks as the harness code. Code that no check covers fails the gate instead of passing silently.

## Why now

Measured on 2026-12-22 on `develop` at `7385a9f` and `957f3c0`:

- The same bad Python file (wrong return type, `shell=True`, 234 lines, a comment) fails four checks in `scripts/harness/` and passes the whole gate in `scripts/snapshots/`. A broken `.tsx` file next to it passes too. The cause is `HARNESS_DIR` in `scripts/harness/quality-gate.py`.
- CI runs only the tests in `scripts/harness/` and measures no coverage. AGENTS.md section 8 requires 80%.
- `scripts/check-sources-and-questions.py` has 52% line coverage. `scripts/check-source-rules.py` has 100%. Together they have 59%.
- Harness coverage was 89% on Windows, with `quality-checks.py`, `install-git-hooks.py` and `git-hook-checks.py` at 0% because their tests start them as subprocesses. With `patch = subprocess`, `install-git-hooks.py` measured 93%.

## Stack decided by the user on 2026-12-22

| Part | Choice |
|---|---|
| Frontend | React |
| Backend | FastAPI |
| Core AI | Python |
| Database | PostgreSQL with pgvector |
| Contract between frontend and backend | OpenAPI |
| MVP | Calls the AI SDK and the database directly. A framework, a queue and a cache come later. |

What follows from it:

- The backend and the AI code are Python, so this plan's Python checks will cover most of the product. Only the frontend needs new tools.
- Steps 2 to 5 of `plans/261213-1642-san-jose-grounded-chat-mvp/` were rewritten for this stack on 2026-12-24.
- Using user data for training is not in the MVP. It conflicts with rules in force: the server stores the account and the profile (home city, planned city, age group, arrival date), but no question and no answer (MVP Step 5b), logs do not keep the user's chats (MVP Step 3), and prompts are never tuned on `origin: real` questions (AGENTS.md section 5). It needs its own plan and the user's decision.

## Scope

In: Python under `scripts/` and a check for code nobody checks (PR 1), and coverage in CI (PR 2).

Out, for two later plans, one before MVP Step 2 and one before Step 4: the `backend/` folder, the React tools (lint, format, types, tests, build), a check that the OpenAPI file matches the FastAPI code and the generated client, a dependency audit, SQL checks, and the `lib/...` paths in `pick-review-tier.py`, which no longer match the new stack.

## PR 1: check all Python under `scripts/`, and refuse unchecked code

Changes:

- `scripts/harness/quality-gate.py`: types, build, security and the four file checks cover `scripts/` instead of `scripts/harness/`. This includes `scripts/snapshots/` as soon as it exists. mypy and bandit get the name of every tracked `.py` file under `scripts/` in the head commit, not the folder, because each skips some files when it searches a folder. bandit also gets its own `-x` value, which matches no path, because its default exclusions apply to named files too. `compileall` keeps the folder.
- `scripts/harness/unchecked-code.py`, new, because `quality-gate.py` has 196 lines and the limit is 199. It returns every code file that the checks do not select:
  - Python, with the suffix in any case, unless it is under `scripts/`, ends in lowercase `.py`, has no folder or file name starting with a dot, and has no folder named `site-packages`, `node_modules`, `__pycache__` or `CVS`. By default mypy skips the first three folders and bandit skips `CVS`, and the gate selects only lowercase `.py`.
  - Any file ending in `.pyi`, `.pyw`, `.ipynb`, `.js`, `.jsx`, `.mjs`, `.cjs`, `.ts`, `.tsx`, `.mts`, `.cts`, `.vue`, `.svelte`, `.sh`, `.bash`, `.ps1`, `.bat`, `.cmd` or `.sql`, in any case.
- The gate gets a check named `unchecked-code`. Full mode looks at every tracked file in the head commit. Quick mode looks at staged files. It prints each path with "no check covers this code; extend the gate first".
- `scripts/harness/protected-paths.py`: `unchecked-code.py` joins `GUARDED_HARNESS`.
- `scripts/check-sources-and-questions.py`: `# nosec` with the rule numbers on the `subprocess` import and the `curl` call. bandit reports B404 and B603 there, and nothing else in the two top-level scripts.
- `pyproject.toml`:
  - mypy ignores missing stubs for `yaml`, and `files` becomes `scripts`. With that override, mypy passes on all 113 files.
  - ruff also selects `ANN001`, `ANN002`, `ANN003`, `ANN201`, `ANN202`, `ANN204`, `ANN205` and `ANN206`, so every function needs type hints. mypy does not check the body of a function without them. Tests, `fixtures/` and `*-test-support.py` are excluded. So are the five files that break the rule today: `check-source-rules.py`, `check-sources-and-questions.py`, `spec-check.py`, `spec-placeholder-rules.py` and `sync-agent-copies.py`. mypy's own option for this gives 122 errors, 121 of them in tests, so it is not used.
- `plans/261213-1642-san-jose-grounded-chat-mvp/phase-01-collect-official-pages-from-us-server.md`: PR B1 no longer creates `snapshot-gate-folders.py` or widens the gate folders. The secret-scan skip for `data/snapshots/` becomes one constant in `quality-gate.py`, added by B1. If the file would pass 199 lines, B1 moves the skip into its own module.
- `plans/261215-0955-outer-harness/plan.md`: the line saying the stacks are not decided points to this plan.

Tests first, each failing before the change:

- A type error, a syntax error, a `shell=True` call, a 200-line file, a bad name, a comment and a network import in a test each fail in `scripts/other/`, and directly in `scripts/`.
- mypy and bandit get every tracked `.py` file under `scripts/` by name, unchanged ones included, such as `scripts/reader.py` next to `scripts/reader/sample.py`, and `scripts/pages.github/call-a.py`. They get no untracked file and no file outside `scripts/`. bandit's `-x` value matches none of the paths that its defaults would skip.
- `backend/main.py`, `web/app/page.tsx`, `db/schema.sql`, `web/APP.TSX`, `scripts/loader.PY`, `scripts/.hidden/bad.py`, `scripts/site-packages/bad.py`, `scripts/node_modules/bad.py`, `scripts/__pycache__/bad.py`, `scripts/CVS/bad.py`, `scripts/tool.pyw` and `backend/run.bash` each fail `unchecked-code` and are named in the output.
- An unchecked file already on the base branch still fails a full run that did not touch it.
- Quick mode fails on a staged unchecked file and ignores an unstaged one.
- `.md`, `.yaml`, `.json`, `.html` and `.patch` files pass, and so do the `.githooks/` files.
- `pyproject.toml` selects the type-hint rules, and its exceptions are exactly the test patterns and the five named files. Adding a sixth file fails the test.

Existing test that must change, with the reason stated in the PR: in `test_quality_gate.py`, `test_deleted_or_unmatched_files_make_a_check_not_applicable` expects types, build and security to be "not applicable" for `scripts/other.py`. That becomes "pass", because the file is now checked. The other files that test class commits at the repository root stay there, including `-dash.py`, which proves that a name starting with a dash is not read as an option. If another existing expectation breaks, the PR names it and says why.

## PR 2: measure coverage in CI

Changes:

- Tests for `scripts/check-sources-and-questions.py` in new files, until it reaches 80%. 58 of its 121 statements are untested: 18 in `find_errors`, and 40 in `main`, `find_access_changes`, `curl` and `needs_reading`. Testing `find_errors` alone gives 67%. So the tests cover:
  - the remaining rules in `find_errors`;
  - `main` on a temporary data folder: exit code, counts, due rechecks and unused sources;
  - the `--urls` path with a fake `curl`: a page that still works, one that is now refused and one that opened up. No test uses the network.
  - A bug found on the way is reported, not fixed here.
- `pyproject.toml`: coverage settings with `source = ["scripts"]`, `patch = ["subprocess"]`, parallel data files, and `include_namespace_packages = true` for reports. Without the last one, a file in a subfolder that no test runs is missing from the report instead of counting as 0%. Test files, `*-test-support.py` and `fixtures/` are left out.
- `.github/workflows/harness-checks.yml`: the existing unit-test step runs under coverage through `uv run --quiet --no-project --python 3.14 --with coverage==7.18.0 --with pyyaml==6.0.4`, as decided on 2026-12-18, so coverage is not installed into the system Python. One report step per folder then fails under 80%: `--include="scripts/harness/*"` and `--include="scripts/*.py"`. One total would let a new untested file hide behind about 3,400 harness statements.
- `plans/261213-1642-san-jose-grounded-chat-mvp/phase-01-collect-official-pages-from-us-server.md`: B1's test step uses the shared settings, without its own `--source` and `--omit`, and its report step gets `--include="scripts/snapshots/*"`. Its planned command has no `--include`, so it would report one mixed total. Two more B1 lines change to match:
  - B1 replaces `--with pyyaml==6.0.4` in the harness test step with `--with-requirements requirements-snapshots.txt`, so `pyyaml==` is gone from the whole workflow, as B1's test list requires.
  - B1's test list (line 159) expects the shared settings and `--include="scripts/snapshots/*"` instead of `--source=scripts/snapshots` and the `test_*.py` omit. "Exactly one `coverage==` pin" becomes "every `coverage==` pin is 7.18.0", because several steps now carry it.
- `.gitignore`: `.coverage.*`, because parallel data files do not match `.coverage`. A worker runs `coverage erase` before finishing, because `cleanup-pr-branches.py` refuses a worktree that still holds them.
- The PR states the reason for the new package: AGENTS.md section 8 sets a minimum that nothing measures.

Tests first, each failing before the change:

- The workflow runs the unit tests once, under coverage, and has a report step with `--fail-under=80` for each folder.
- Every folder with a tracked `test_*.py` file has a `discover -s` line in the workflow. Every folder under `scripts/` with tracked Python that is neither a test nor a fixture has a report step. A folder added later without them fails this test, so PR B1 cannot forget them.
- Removing a report step or lowering the minimum fails a test.
- The coverage settings include `include_namespace_packages = true`, and removing it fails a test. The PR also shows, in a throwaway clone, an unimported file in a subfolder reported at 0% and failing the report step.

Existing test that must change, with the reason stated in the PR: `test_harness_checks_workflow.py` line 13 requires the exact plain `unittest discover` command. It becomes the command under coverage. The check that it appears once, and before the later steps, stays.

## Setting only the user changes

GitHub, repository Settings, Branches, rule for `develop`: turn on "Require status checks to pass" and pick `harness-checks`. Today an approved PR can merge with red CI. The job keeps its name, so this can be done before or after the two PRs.

## Risks

| Risk | Response |
|---|---|
| The gate passes on Windows and fails in CI, or the reverse | CI on Linux is the reference. Ten guard tests already fail on this Windows machine and pass in CI. They are not part of this plan. |
| Coverage slows CI. The unit tests take 299 to 385 seconds and the job stops at 20 minutes. One gate test file took twice as long under coverage on Windows | Up to 15 minutes for the whole job is accepted. Above that, the worker stops and reports the step times. |
| `patch = subprocess` changes a test that inspects its environment or its folder | It was tried on 7 of the 63 test files, on Windows. PR 2 runs all of them in CI before review. |
| The five excluded files keep functions that mypy does not check | Accepted. They are old and mostly tested. A PR that rewrites one adds the hints and removes the exception. |
| Code with an unlisted suffix or no suffix is not seen | Accepted. The list covers the chosen stack. The reviewer checks new file types. |
| Two Python files with the same name in different folders, such as two files named `router.py`, stop mypy with "Duplicate module named". The `names` check would reject the `__init__.py` files that mypy suggests | It fails loudly, so nothing slips through. The second plan solves it before `backend/` exists. |
| Coverage shows that a line ran, not that a rule was tested | The blind reviewer still checks the business-rule tests, as AGENTS.md section 8 says. |

## People

High trust, because it changes the gate and CI. The author and reviewer follow the table in AGENTS.md section 6. The orchestrator writes no code.

## Done when

- The bad file and the `.tsx` file from "Why now" both fail the gate in a throwaway clone.
- The full gate passes on the repository itself, in the existing CI step.
- CI is green on both PRs, and the log of PR 2 shows each folder at 80% or more.
- `python3 scripts/check-sources-and-questions.py` and `python3 scripts/harness/run-evals.py` exit 0.
