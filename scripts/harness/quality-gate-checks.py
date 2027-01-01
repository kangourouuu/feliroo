import os
import sys
from collections.abc import Callable
from pathlib import Path

FILE_CHECKS = ("line-limit", "names", "comments", "test-isolation")
LINK_CHECK = "symlinks"
Check = tuple[str, list[str], list[str]]
ToolCommand = Callable[..., list[str]]


def folder_files(names: list[str], folder: str) -> list[str]:
    return [name for name in names if name.startswith(f"{folder}/") and name.endswith(".py")]


def build_checks(
    quick: bool,
    code_dirs: tuple[str, ...],
    linted: list[str],
    python: list[str],
    code: list[str],
    links: list[str],
    tool_command: ToolCommand,
    checks_script: Path,
) -> list[Check]:
    checks: list[Check] = [
        ("lint", linted, tool_command("ruff", "ruff", "check", "--no-cache", "--", *linted)),
        (
            "format",
            linted,
            tool_command("ruff", "ruff", "format", "--check", "--no-cache", "--", *linted),
        ),
    ]
    if not quick:
        bandit = ("bandit", "-q", "-x", "nothing//excluded", "--", *code)
        mypy = ("mypy", f"--cache-dir={os.devnull}", "--", *code)
        checks.append(("types", python, tool_command("mypy", *mypy)))
        checks += [
            (
                "build",
                folder_files(python, folder),
                [sys.executable, "-m", "compileall", "-q", folder],
            )
            for folder in code_dirs
        ]
        checks.append(("security", python, tool_command("bandit", *bandit)))
    script = [sys.executable, str(checks_script)]
    checks += [(check, code, [*script, check, *code]) for check in FILE_CHECKS]
    checks.append((LINK_CHECK, links, [*script, LINK_CHECK, *links]))
    return checks
