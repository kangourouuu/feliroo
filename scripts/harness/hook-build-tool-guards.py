import runpy
from pathlib import Path
from typing import Any

require = runpy.run_path(str(Path(__file__).with_name("hook-guard-tools.py")))["require"]
BUILD_TOOLS = {"make", "gmake", "tar", "gtar", "bsdtar"}


def guard_build_tools(step: Any) -> None:
    require(
        step.program not in BUILD_TOOLS,
        f"agents do not run {step.program}; it can write files the guard cannot see",
    )
