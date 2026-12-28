# Phase 4: hook adapters

Goal: put the rules on hooks, identically in both agents. Starts only after phase 0 is merged.

## Builds

- `hook-guard.py --agent {claude,antigravity}`. Reads the agent's stdin payload, routes to a guard, and answers in that agent's format. A deny at PreToolUse is exit 0 with `{"decision": "deny"}` for Antigravity, and exit 2 with the reason on stderr for Claude. At Stop, a worker is kept going with exit 0 and `{"decision": "continue", "reason": "..."}` for Antigravity, and exit 2 with the reason on stderr for Claude.
- Guards, one file each:
  - Merge: blocks `gh pr merge` unless `check-merge-gates.py` passes for that PR.
  - Branch deletion: blocks `git branch -D` and `git push --delete` unless the cleanup dry run is clean.
  - Commit: blocks a commit whose subject is not `[type] ...`, or a branch not named `<type>/...`, and runs `quality-gate.py --quick` on staged files.
  - Push: blocks a push of a branch not named `<type>/...`.
  - Spec intake: applies to `orca orchestration task-create` and to `worker-start` with `--spec` or `--spec-file`. It runs `spec-check.py --kind spec` on the spec. Inline `--spec` text is written to a temporary file first. `--spec-file -` is denied, because a hook cannot read stdin. `worker-start --task <id>` and `--retry-of <dispatch_id>` (which needs `--task`) pass without a spec, because the task's spec was checked when it was created. The guard cannot verify a task that was created outside Orca. A worker-start with none of `--task`, `--spec` or `--spec-file` is denied.
  - Protected files, two layers: a PreToolUse guard on file-edit tools (`Edit|Write` in Claude, `edit_file|write_file` in Antigravity), and a PreToolUse guard on shell commands that write to protected paths (`>`, `>>`, `tee`, `sed -i`, `cp`, `mv`, or `python -c` naming one). The shell layer is best-effort: a determined shell command can still get around it, so gate 7 of the merge check also requires your approval for any PR that changes a protected path. `sync-agent-copies.py` is the only allowed writer of `agent-config/agy-plugin/`.
  - Output gate, Stop, workers only: applies only when `.agent-runs/dispatch.json` exists in the worktree. It reads `report.md`, never the final message, because Antigravity's Stop payload does not carry it. When the report is missing or invalid, it keeps the worker going. It allows the stop when the status is WAITING, or when the loop flag is set (`stop_hook_active` in Claude, `continuationActive` in Antigravity). Interactive sessions have no `dispatch.json`, so they pass. A caught error here also keeps the worker going.
- `.claude/settings.json`: hooks call `${CLAUDE_PROJECT_DIR}/scripts/harness/hook-guard.py --agent claude`, and permissions are set here. Every PreToolUse hook entry sets `"onFailure": "block"`. The Stop hook does not, because `onFailure` has no effect there.
- `.agents/hooks.json` if phase 0 shows it fires, otherwise the plugin `agent-config/agy-plugin/` with its `plugin.json`, root `hooks.json`, and synced copies. The plugin is validated with `agy plugin validate`.
- `sync-agent-copies.py` extended to copy the skills and guard scripts into the plugin once it exists.

## Tests first

- Saved payloads for each agent and each guard: allow and deny cases.
- Spec intake: `task-create` with `--spec-file <path>` and `--spec <text>` (checked), `--spec-file -` (denied). `worker-start` with `--spec-file <path>` (checked), `--spec-file -` (denied), `--task <id>` (passes), `--retry-of` without `--task` (denied, as Orca requires), and no option (denied).
- A shell write to a protected path is denied; a read of it is allowed; `sync-agent-copies.py` is allowed.
- A forced exception inside a guard produces a deny at PreToolUse in each agent, and a continue at Stop. The Antigravity uncaught cases match the phase 0 measurements.
- The Stop gate: keeps a worker going on a missing report (Antigravity `continue`, never `deny`), allows an interactive session, allows WAITING, and allows a stop when the loop flag is set.
- `.claude/settings.json` test: every PreToolUse hook entry has `"onFailure": "block"`.

## People

- Writer: Claude Opus 5.5, because permissions and guards are high trust. Reviewer: Gemini 4 Neon.

## Done when

- Each rule in the Hooks first table has a hook or is marked as script or instruction.
- Installing the plugin waits for your approval.
