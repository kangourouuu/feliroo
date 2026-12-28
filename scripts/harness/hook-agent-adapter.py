import json
from pathlib import Path
from typing import Any

SHELL_TOOL = "run_command"
EDIT_TOOLS = {"edit_file": "Edit", "write_file": "Write"}


def read_payload(text: str) -> dict[str, Any]:
    payload = json.loads(text)
    if not isinstance(payload, dict):
        raise TypeError("the hook payload must be a JSON object")
    return payload


def absolute(path: str) -> Path:
    if not Path(path).is_absolute():
        raise ValueError(f"{path} is not an absolute path")
    return Path(path)


def repository_root(payload: dict[str, Any]) -> Path:
    workspaces = payload.get("workspacePaths")
    if workspaces:
        return absolute(workspaces[0])
    start = absolute(payload["cwd"])
    root = next((path for path in (start, *start.parents) if (path / ".git").exists()), None)
    if root is None:
        raise ValueError(f"no .git directory at or above {start}")
    return root


def tool_payload(payload: dict[str, Any], root: Path) -> dict[str, Any]:
    call = payload["toolCall"]
    name, args = call["name"], call["args"]
    if name == SHELL_TOOL:
        if args.get("Cwd") not in (None, ""):
            raise ValueError("run_command with a Cwd argument is not supported")
        tool, tool_input = "Bash", {"command": args["CommandLine"]}
    elif name in EDIT_TOOLS:
        tool, tool_input = EDIT_TOOLS[name], {"file_path": args["Path"]}
    else:
        raise ValueError(f"no guard is defined for tool {name}")
    return {
        "tool_name": tool,
        "tool_input": tool_input,
        "cwd": payload.get("cwd", str(root)),
    }


def stop_payload(payload: dict[str, Any]) -> dict[str, Any]:
    return {"stop_hook_active": payload.get("continuationActive") is True}


def antigravity_answer(event: object, reason: str | None = None) -> dict[str, str]:
    if event == "Stop":
        return (
            {"decision": "stop"} if reason is None else {"decision": "continue", "reason": reason}
        )
    return {"decision": "allow"} if reason is None else {"decision": "deny", "reason": reason}
