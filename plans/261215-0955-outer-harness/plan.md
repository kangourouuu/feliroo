# Outer harness for Antigravity and Claude

Status: approved by the user, version 16. Phase 3 plan updated (approved) for offline replay and live PR review scoring. Fixes round 14: spec intake goes through `task-create`, because `worker-start --task` reuses a checked task. Round 13 fixes: Stop error contract, Phase 2 builds, Phase 3 tests first, cleanup branch check, worker-start forms, shell writes to protected files, the acceptance check and Phase 0 Stop check.

## Goal

Give both agents the same controls: hooks, guardrails, quality gates, shared rules and skills, observability, evals of output quality (including handoffs), and self-learning that only proposes changes. Orca still runs the workers. Permissions and hooks stay in each agent's own config.

## Hooks first

Where an event exists, the rule is a hook, so both agents get the same enforcement. A rule stays in the workflow only when no event exists for it.

| Rule                                                                                                | Enforced by                                                                                             | Both agents |
| --------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------- | ----------- |
| Merge only after the eight gates pass                                                               | PreToolUse on `gh pr merge`                                                                             | yes         |
| No branch or remote deletion before a clean cleanup check                                           | PreToolUse on `git branch -D`, `git push --delete`                                                      | yes         |
| Commit subject `[type] ...` and branch `<type>/...`                                                 | PreToolUse on `git commit` and `git push`                                                               | yes         |
| Format, lint and secret checks before each commit                                                   | PreToolUse on `git commit`, `quality-gate.py --quick`                                                   | yes         |
| Spec valid when a task is created or a worker starts with a new spec                                | PreToolUse on `orca orchestration task-create` and `worker-start --spec`/`--spec-file`, `spec-check.py` | yes         |
| Protected files not edited by agents (`.claude/settings.json`, `.agents/hooks.json`, plugin folder) | PreToolUse on file edits and on shell writes; approval gate for PRs that change them                    | yes         |
| Worker report valid before the worker stops                                                         | Stop hook, workers only                                                                                 | yes         |
| Full quality gate and merge gates before a merge                                                    | workflow runs the scripts                                                                               | script      |
| Review tier and reviewer choice                                                                     | workflow runs `pick-review-tier.py`                                                                     | script      |
| Blind review, step order, product rules                                                             | AGENTS.md and the reviewer                                                                              | no event    |

The existing user-level commit guard already checks the subject for Claude. The harness makes the same check for both agents.

## Layout

- `scripts/harness/`: all Python code and tests, the single source of the checks. Guard logic lives in separate files; `hook-guard.py` only routes and formats the answer.
- `pyproject.toml` (ruff, mypy) and `.secrets.baseline` (reviewed known findings).
- `.agents/skills/<name>/SKILL.md`: skills, the canonical source. `.claude/skills/` is a committed copy.
- `.claude/settings.json`: Claude hooks and permissions. `.agents/hooks.json`: Antigravity workspace hooks, if phase 0 shows they fire. `agent-config/agy-plugin/`: the plugin fallback.
- `evals/reviewer/`, `evals/handoff/`, `evals/gates/`: eval fixtures.
- `.agent-runs/` (git-ignored): `run-log.jsonl`, `proposals/`, and per worktree `dispatch.json` (orchestrator) and `report.md` (worker).

## Phases

Each phase has its own file with its scripts, tests, writer and reviewer.

- [Phase 0, spike, read-only](phase-00-spike.md): confirm the hook and skill facts before any code.
- [Phase 1, core](phase-01-core.md): run record, tier picker, spec check, skills and copy sync.
- [Phase 2, quality and merge gates](phase-02-quality-and-merge-gates.md): quality gate, eight merge gates, branch cleanup.
- [Phase 3, evals](phase-03-evals.md): three offline eval sets, their runner, and live PR review scoring.
- [Phase 4, hook adapters](phase-04-hook-adapters.md): the guards, Claude and Antigravity config, sync to the plugin.
- [Phase 5, self-learning](phase-05-self-learning.md): retro proposals, never automatic changes.

Every phase writes failing tests first, commits them, then makes them pass. From phase 2 on, every PR passes the quality gate and the merge gates.

## Out of scope for now

- The backend and frontend stacks were decided on 2026-12-22, in the [quality gate plan for product code](../261222-1410-product-code-quality-gate/plan.md). That plan says which checks come now and which come with the MVP build.
- CI in GitHub Actions comes later. It will run the same scripts, so CI and the agents share one set of checks.

## Shared rules

- Tests: `test_*.py` in `scripts/harness/`. Coverage is at least 80%, run through `uv run --with coverage`, so nothing enters the system Python.
- `.gitignore` gets `.coverage`, `.agent-runs/`, `.claude/settings.local.json` and `CLAUDE.local.md`.
- Tests use saved `gh` and Orca output and temporary git repositories. No network, no paid model.
- Tests: the first PR that uses `coverage` states why it is needed.
- Hook failures: a caught error in a guard denies at PreToolUse in both agents, and keeps a worker going at Stop. Claude's `onFailure: block` covers PreToolUse and other tool-blocking events, but not Stop, SubagentStop, TaskCompleted or TeammateIdle. Antigravity fails open on timeouts, missing binaries and crashes, so the workflow runs the gates itself. Phase 0 measures this.
- Orca's `orca-status` group in `~/.gemini/config/hooks.json` stays untouched.

## Acceptance

- `python3 scripts/check-sources-and-questions.py` exits 0, as AGENTS.md section 8 requires.
- Each phase's own acceptance checks pass before its PR merges.

## Risks

- Antigravity hooks fail open, and Claude's Stop hook cannot fail closed. The workflow runs the gates itself, so a merge does not depend on a hook.
- Workspace hooks in `.agents/hooks.json` have one unconfirmed report of not firing. Phase 0 decides, and the plugin is the fallback.
- `detect-secrets` 1.5.0 does not declare Python 3.14 support. Phase 2 checks it.
- The secret scan uses detect-secrets through `uv`, not gitleaks, which needs a system install and your approval.
- Over-building. A new check is added only when a retro shows a repeated finding.
