# Phase 0: spike (read-only)

Goal: confirm the hook and skill facts the design depends on, before any code.

## Checks

1. Antigravity `hooks.json`: the per-event shape, and the tool name and argument fields a shell command has in `PreToolUse`.
2. Workspace hooks: a throwaway `.agents/hooks.json` in a temporary copy of the repo fires on a shell command.
3. Skill discovery: a skill under `.agents/skills/` is found in the workspace.
4. Plugin: how a plugin hook finds the repo's scripts, given the read-only install copy.
5. Claude: `onFailure` syntax and version, `${CLAUDE_PROJECT_DIR}`, the `Bash` matcher and its `tool_input.command`, and exit 2 at `Stop` with `stop_hook_active`.
6. Antigravity uncaught failures measured with a throwaway hook: missing binary, timeout, crash, non-zero exit.
7. Which events fire for `orca orchestration task-create` and `orca orchestration worker-start` commands in each agent, so the spec guard hooks the right events.
8. Antigravity `Stop`: the flat handler array under `Stop`, the `continuationActive` input, and the output where `{"decision": "continue", "reason": "..."}` keeps the worker going and any other decision lets it stop.

## Output

- A note, `phase-00-findings.md` in this folder, with each check's result and the command or doc that showed it.
- Throwaway hooks live in a temporary folder outside the repo and are deleted after the run.

## People

- Writer: Antigravity Gemini 4 Hydrogen. Reviewer: Claude Sonnet 5.5, Small tier for an Antigravity author.

## Done when

- The note is merged through its own PR.
- Any surprise becomes a plan change before phase 1 starts.
