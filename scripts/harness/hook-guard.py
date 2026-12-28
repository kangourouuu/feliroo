import argparse
import json
import re
import runpy
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

HARNESS_DIR = Path(__file__).resolve().parent
REPO_ROOT = HARNESS_DIR.parents[1]
Runner = Callable[[list[str], str], str]
EVENT_RE = re.compile(r'"hookEventName"\s*:\s*"(\w+)"')
LOOP_FLAG_RE = re.compile(r'"continuationActive"\s*:\s*true')


def guard_tool(payload: dict, run: Runner | None) -> None:
    guards = runpy.run_path(str(HARNESS_DIR / "hook-shell-guards.py"))
    tool_input = payload["tool_input"]
    tool = payload["tool_name"]
    if tool == "Bash":
        guards["guard_command"](tool_input["command"], payload["cwd"], run or guards["run_command"])
    elif tool in ("Edit", "Write", "MultiEdit"):
        guards["guard_path"](tool_input["file_path"], payload["cwd"])
    elif tool == "NotebookEdit":
        guards["guard_path"](tool_input["notebook_path"], payload["cwd"])
    else:
        raise ValueError(f"no guard is defined for tool {tool}")


def sniff_event(text: str) -> str | None:
    match = EVENT_RE.search(text)
    return match.group(1) if match else None


def fallback_answer(text: str, reason: str) -> dict[str, str]:
    event = sniff_event(text)
    if event == "Stop" and LOOP_FLAG_RE.search(text):
        return {"decision": "stop"}
    if event == "Stop":
        return {"decision": "continue", "reason": reason}
    return {"decision": "deny", "reason": reason}


def guard_antigravity(stream: TextIO, run: Runner | None) -> dict[str, str]:
    text = ""
    try:
        text = stream.read()
        adapter = runpy.run_path(str(HARNESS_DIR / "hook-agent-adapter.py"))
    except Exception as error:  # noqa: BLE001
        return fallback_answer(text, f"hook-guard: {type(error).__name__}: {error}")
    payload: dict = {}
    try:
        payload = adapter["read_payload"](text)
        event = payload.get("hookEventName")
        if event == "Stop":
            stop = adapter["stop_payload"](payload)
            if not stop["stop_hook_active"]:
                guard_stop(stop, adapter["repository_root"](payload))
        elif event == "PreToolUse":
            root = adapter["repository_root"](payload)
            guard_tool(adapter["tool_payload"](payload, root), run)
        else:
            raise ValueError(f"no guard is defined for event {event}")
    except Exception as error:  # noqa: BLE001
        reason = f"hook-guard: {type(error).__name__}: {error}"
        if not payload:
            return fallback_answer(text, reason)
        return adapter["antigravity_answer"](payload.get("hookEventName"), reason)
    return adapter["antigravity_answer"](payload["hookEventName"])


def guard_stop(payload: dict, root: Path) -> None:
    runs = root / ".agent-runs"
    if payload.get("stop_hook_active") or not (runs / "dispatch.json").exists():
        return
    check = runpy.run_path(str(HARNESS_DIR / "spec-check.py"))
    text = (runs / "report.md").read_text(encoding="utf-8")
    if check["find_status_errors"](list(check["iter_tagged_lines"](text)), ("WAITING",)):
        errors = check["find_report_errors"](text)
        if errors:
            raise ValueError("\n".join([".agent-runs/report.md is not valid:", *errors]))


def main(argv: list[str] | None = None, root: Path = REPO_ROOT, run: Runner | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hook-guard.py")
    parser.add_argument("--agent", required=True, choices=("claude", "antigravity"))
    if parser.parse_args(argv).agent == "antigravity":
        print(json.dumps(guard_antigravity(sys.stdin, run)))
        return 0
    try:
        payload = json.load(sys.stdin)
        event = payload["hook_event_name"]
        if event == "Stop":
            guard_stop(payload, root)
        elif event == "PreToolUse":
            guard_tool(payload, run)
        else:
            raise ValueError(f"no guard is defined for event {event}")
    except Exception as error:  # noqa: BLE001
        print(f"hook-guard: {type(error).__name__}: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
