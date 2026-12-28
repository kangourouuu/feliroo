# Phase 0: spike findings

Verified on 2026-12-15 against `claude` (`2.1.346 (Claude Code)`), `agy` (`1.5.30`), `agy plugin validate --help`, `agy changelog`, and the official Antigravity and Claude Code documentation. All live tests ran in isolated temporary clones outside the repository, which were deleted afterwards; no user config files were modified.

## 1. Antigravity `hooks.json` shape and shell `PreToolUse` fields

- **Sources:** `https://antigravity.google/docs/hooks`, `agy-customizations/docs/hooks.md`, and live `.agents/hooks.json` stdin capture via `agy --model gemini-4-carbon-low --dangerously-skip-permissions -p ...` in a temporary repo clone.
- **Per-event shape:** Top-level keys in `hooks.json` are named hook groups (with optional `"enabled": true|false` and event arrays).
  - `PreToolUse` and `PostToolUse` are grouped arrays of `{"matcher": "<regex>", "hooks": [{"type": "command", "command": "...", "timeout": 10}]}`.
  - `SessionStart`, `PreInvocation`, `PostInvocation`, and `Stop` are flat arrays of handler objects `[{"type": "command", "command": "...", "timeout": 10}]` (no `matcher` wrapper).
- **Shell tool name and `PreToolUse` stdin payload:**
  - Shell commands use tool name `"run_command"` (lowercased step type without `CORTEX_STEP_TYPE_`).
  - Documented arguments for `run_command`: `CommandLine`, `WaitMsBeforeAsync`, `IsDaemon` (optional), `BypassSandbox` (optional), `NotificationTimeoutSeconds` (optional), `toolSummary`.
  - Observed live `PreToolUse` stdin payload keys: `hookEventName` (`"PreToolUse"`), `stepIdx`, `cwd` (agent working directory), `workspacePaths` (array), `conversationId`, `rootConversationId`, `transcriptPath`, `artifactDirectoryPath`, `modelName`, `lastUserInput`, and `toolCall` (`{"id": "...", "name": "run_command", "args": {"CommandLine": "echo phase0_hello", "WaitMsBeforeAsync": 5000, "toolSummary": "Run echo phase0_hello"}}`).
  - Note: the hook process's OS working directory (`os.getcwd()`) was `<repo>/.agents` (the folder containing `hooks.json`), while `stdin["cwd"]` and `stdin["workspacePaths"][0]` held `<repo>`.

## 2. Workspace hooks (`.agents/hooks.json`)

- **Command:** `agy --model gemini-4-carbon-low --dangerously-skip-permissions -p "Run the shell command 'echo phase0_hello' ..."` inside a temporary `git clone` containing `.agents/hooks.json`.
- **Result:** `.agents/hooks.json` **fired** on `run_command` (`PreToolUse`), logged the full JSON payload on `stdin`, and returned `{"decision": "allow"}` on `stdout`, allowing `echo phase0_hello` to execute.
- **Implication for `plan.md`:** Workspace hooks work in Antigravity CLI `1.5.30`, so `.agents/hooks.json` can be the primary workspace hook location; `agent-config/agy-plugin/` remains optional/secondary or for cross-repo distribution. Scripts invoked from `.agents/hooks.json` must resolve the repo root from `stdin["workspacePaths"]` / `stdin["cwd"]` (or `..` relative to `.agents/`), not assume `os.getcwd()` is the repo root.

## 3. Skill discovery under `.agents/skills/`

- **Sources:** `https://antigravity.google/docs/skills` and live `agy` test in the temporary repo clone with `.agents/skills/phase0-probe/SKILL.md`.
- **Result:** `agy` discovered `phase0-probe` from `.agents/skills/phase0-probe/SKILL.md`, read it, and returned the probe token `PHASE0_SKILL_FOUND`.
- **Additional doc details:** `SKILL.md` requires YAML frontmatter (`description` required, `name` defaults to folder name if omitted). Skills are scanned one level deep under `<workspace-root>/.agents/skills/<skill-folder>/` (and parent `.agents/skills/` folders up to the `.git` root).

## 4. Plugin hook script resolution from a read-only install copy

- **Sources:** `https://antigravity.google/docs/build-plugins/`, `https://antigravity.google/docs/hooks`, `agy-customizations/docs/hooks.md`, and `agy plugin validate --strict --json <tmp-plugin-dir>`.
- **Result:**
  - Installed plugins are unpacked into a read-only directory (`~/.gemini/config/plugins/<plugin-name>`).
  - Plugin `hooks.json` commands run with the process `cwd` set to `<plugin-root>`, not the repo workspace. `PLUGIN_ROOT` and `PLUGIN_DATA` are not substituted into `hooks.json` `command` strings (unlike MCP `args`/`cwd`/`env`), so `hooks.json` references bundled plugin scripts via relative paths such as `"python3 ./scripts/guard.py"`.
  - To locate the **repo's** scripts (`scripts/harness/...`), the bundled plugin bootstrap script reads `stdin` JSON and extracts `workspacePaths` (or walks up from `stdin["cwd"]` to the `.git` root) to find `<repo>/scripts/harness/...`, falling back to a no-op allow when run in repositories without the harness.
  - `agy plugin validate --strict --json` validated a throwaway plugin containing `plugin.json`, `hooks.json` (`"command": "python3 ./scripts/guard.py"`), and `scripts/guard.py` with 0 errors and 0 warnings (only a `note` for a missing `logo` field).

## 5. Claude Code hooks (`onFailure`, `${CLAUDE_PROJECT_DIR}`, `Bash`, `Stop`)

- **Sources:** `https://code.claude.com/docs/en/hooks`, `claude --version` (`2.1.346 (Claude Code)`), and live `claude -p --setting-sources project` / `--settings` tests in a temporary repo clone.
- **`onFailure` syntax and version:** Supports `"onFailure": "block"` or `"continue"` on command/HTTP/MCP hooks; requires Claude Code `v2.1.295` or later (installed `2.1.346` supports it). Verified live: a `PreToolUse` `Bash` hook pointing to `/nonexistent/phase0_missing_hook.py` with `"onFailure": "block"` blocked the `Bash` tool call (marker file was not created). Note from docs: `onFailure` has no effect on `Stop`, `SubagentStop`, `TaskCompleted`, or `TeammateIdle`.
- **`${CLAUDE_PROJECT_DIR}`:** Supported as a path placeholder in `command` and `args`, and exported as the `CLAUDE_PROJECT_DIR` environment variable. Verified live: `"command": "python3 \"${CLAUDE_PROJECT_DIR}/.claude/hooks/pre_bash.py\""` ran and `os.environ["CLAUDE_PROJECT_DIR"]` equaled the temp repo path.
- **`Bash` matcher and `tool_input.command`:** Verified live: `PreToolUse` with `"matcher": "Bash"` fired and received `tool_name: "Bash"` and `tool_input.command` (`"echo claude_phase0_ok"`). (Docs also note matching `"Bash|PowerShell"` on Windows without Git Bash.)
- **Exit 2 at `Stop` with `stop_hook_active`:** Verified live: `Stop` fired first with `stop_hook_active: false`; exiting `2` with a message on `stderr` kept Claude going. On the next stop attempt, `Stop` fired with `stop_hook_active: true`, and exiting `0` let Claude stop. Docs note an 8-consecutive-continuation cap (`CLAUDE_CODE_STOP_HOOK_BLOCK_CAP` to override) and that `Stop` does not fire on user interrupt or API errors (`StopFailure`).

## 6. Antigravity uncaught failures in `PreToolUse` (measured)

- **Command:** Four live `agy --model gemini-4-carbon-low --dangerously-skip-permissions -p ...` runs in a temporary repo clone with a throwaway `.agents/hooks.json` matching `run_command`, where each `run_command` attempted `touch <marker> && echo RAN_<case>`.
- **Results (all 4 failed open and allowed `run_command` to execute):**
  1. **Missing binary** (`/nonexistent/phase0_missing_binary`): `agy` exited `0`; `RAN_missing_binary` ran; marker file created (`TOOL_EXECUTED=yes`).
  2. **Timeout** (`sleep 3` with `"timeout": 1`): `agy` exited `0`; `RAN_timeout` ran; marker file created (`TOOL_EXECUTED=yes`).
  3. **Crash** (`python3 -c 'import os, signal; os.kill(os.getpid(), signal.SIGSEGV)'`): `agy` exited `0`; `RAN_crash` ran; marker file created (`TOOL_EXECUTED=yes`).
  4. **Non-zero exit** (`python3 -c 'import sys; sys.exit(2)'`): `agy` exited `0`; `RAN_nonzero_exit` ran; marker file created (`TOOL_EXECUTED=yes`).
- **Docs alignment:** Matches `https://antigravity.google/docs/hooks` ("Execution failures in user and workspace `hooks.json` hooks ... are logged and fail open"). To block a tool call in Antigravity, the hook must exit `0` and emit `{"decision": "deny", "reason": "..."}` on `stdout`.

## 7. Events firing for `orca orchestration task-create` and `orca orchestration worker-start`

- **Command:** Live runs in temporary repo clones invoking `orca orchestration task-create --help` and `orca orchestration worker-start --help` through each agent while logging all configured hook events.
- **Claude Code (`claude`):** Only `PreToolUse` and `PostToolUse` (with `tool_name: "Bash"` and `tool_input.command` containing the `orca orchestration ...` command) fired. `TaskCreated` and `SubagentStart` did **not** fire, because `TaskCreated` only tracks Claude's internal `TaskCreate` tool and `SubagentStart` only tracks Claude's internal `Agent` tool (`https://code.claude.com/docs/en/hooks`).
- **Antigravity (`agy`):** `SessionStart`, `PreInvocation`, `PreToolUse` (`toolCall.name: "run_command"`, `toolCall.args.CommandLine` containing `orca orchestration task-create ...` / `orca orchestration worker-start ...`), `PostToolUse` (`run_command`), `PostInvocation`, and `Stop` fired.
- **Conclusion:** In both agents, the spec guard (`spec-check.py`) must hook `PreToolUse` on the shell tool (`Bash` in Claude Code, `run_command` in Antigravity) and inspect the command string.

## 8. Antigravity `Stop` contract

- **Sources:** `https://antigravity.google/docs/hooks` and a live `agy` run in a temporary repo clone with a flat handler array under `"Stop"`.
- **Result:**
  - `.agents/hooks.json` used a flat handler array under `"Stop"` (`[{"type": "command", "command": "...", "timeout": 10}]`).
  - First stop attempt (`terminationReason: "NO_TOOL_CALL"`, `fullyIdle: true`, `executionNum: 0`) received `"continuationActive": false`. Outputting `{"decision": "continue", "reason": "..."}` prevented stopping, injected the reason, and continued the turn.
  - Second stop attempt (`executionNum: 1`) received `"continuationActive": true`. Outputting `{"decision": "stop"}` (any decision other than `"continue"`) allowed the agent to stop cleanly.
