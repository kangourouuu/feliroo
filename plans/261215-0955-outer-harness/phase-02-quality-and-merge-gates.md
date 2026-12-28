# Phase 2: quality and merge gates

Goal: the checks a PR must pass, run by the workflow and reusable later in CI.

## Builds

- `pyproject.toml` with ruff and mypy settings, and `.secrets.baseline` with an empty `results` list, reviewed in this PR.
- `quality-gate.py [--base <ref>] [--quick]`. Runs on changed files. Exits 1 on any failure or any missing tool. A check with no matching files is reported as not applicable. Each tool runs through `uv run --with <tool>==<pinned version>`.
  - Full mode, before a PR: lint (`ruff check`), format (`ruff format --check`), types (`mypy scripts/harness`), build (`python3 -m compileall -q scripts/harness`), security (`bandit -q -r scripts/harness`), secrets (below).
  - `--quick`, used by the commit hook in phase 4: format, lint and secrets on staged files.
  - Dependency audit (`pip-audit`) is added when the repo has a dependency file.
  - Secrets: `detect-secrets-hook --baseline <temp copy> <changed files>`. The temp copy is `git show <head>:.secrets.baseline`. `.secrets.baseline` itself is never among the files passed in, because a temp baseline path disables detect-secrets' own baseline filter. The working tree is never touched. Exit 1 means a new secret. Exit 3 means the baseline needs a reviewed update, made with `detect-secrets scan --baseline .secrets.baseline` in its own commit. Both fail the gate.
  - The product checks come with the MVP build.
- `check-merge-gates.py <pr>`. Exits 1 unless all eight gates pass: (1) the newest verdict comment is PASS and names the head commit; (2) base is `develop`; (3) title and commit subjects follow `[type] Short description`; (4) PR body template sections are filled; (5) checks are green, or none exist and the reviewer's PASS counts; (6) `quality-gate.py` passed on the head commit as posted by the reviewer; (7) your approval for this PR and head is in the run log, and says so if the PR changes a protected path; (8) if the run log has a dispatch for this PR, its entry shows `report: ok`. It never merges.
- `cleanup-pr-branches.py <pr> [--apply]`. Dry run by default. Runs `git fetch origin` first. Reads this PR's worktrees from the run log, and for each one the branch it was created on and the branch it has checked out now. If the Orca output has an unexpected shape, it stops and asks you. Runs every check before removing anything: no uncommitted files; ignored files only from an allow-list (`__pycache__`, `.DS_Store`, `node_modules`, `.next`, `.coverage`, `.agent-runs/dispatch.json`, `.agent-runs/report.md`); each listed branch tip is an ancestor of the reviewed head or of `origin/develop`; the merge's `+` and `-` lines match the PR's own. It never deletes `main`, `develop` or an unlisted branch. Only with `--apply` does it run `orca worktree rm --worktree path:<path>` without `--force`, then delete the remote head and the local branches.

## Tests first

- Each quality check has a seeded failing fixture it must catch, including a baseline line shift (exit 3) and a new secret (exit 1).
- A committed non-empty baseline update passes.
- The working tree is unchanged after a run.
- Each of the eight merge gates has a passing and a failing case.
- Cleanup: a worker worktree holding only the two harness files passes the ignored-file check. A worktree that switched to another local branch after logging is still checked. An unexpected Orca output shape stops the run. A dry run changes nothing.
- The first run checks that `detect-secrets` 1.5.0 works on Python 3.14.7. If not, `uv run --python` selects a version it supports.

## People

- Writer: Claude Opus 5.5, because these scripts guard merges and deletions. Reviewer: Gemini 4 Neon.

## Done when

- The scripts pass on the harness itself, and fail on each fixture.
- Branch cleanup runs cleanly on a test repo.
