import re
import runpy
import shlex
import subprocess  # nosec B404
import sys
from collections.abc import Callable
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent
TIMEOUT_SECONDS = 100
Runner = Callable[[list[str], str], str]
gates = runpy.run_path(str(HARNESS_DIR / "check-merge-gates.py"))


def require(condition: object, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def run_command(command: list[str], cwd: str) -> str:
    done = subprocess.run(  # nosec B603
        command, cwd=cwd, capture_output=True, text=True, check=False, timeout=TIMEOUT_SECONDS
    )
    require(done.returncode == 0, f"{shlex.join(command)} failed:\n{done.stdout}{done.stderr}")
    return done.stdout


def run_script(run: Runner, cwd: str, name: str, *args: str) -> str:
    return run([sys.executable, str(HARNESS_DIR / name), *args], cwd)


UNLITERAL = re.compile(r"[$`]|[<>]\(")


def require_literal(args: list[str], dynamic: list[bool] | None = None) -> None:
    if dynamic is not None and len(dynamic) == len(args):
        unclear = [arg for arg, is_dyn in zip(args, dynamic, strict=True) if is_dyn]
    else:
        unclear = [arg for arg in args if UNLITERAL.search(arg)]
    require(not unclear, f"use literal arguments instead of {', '.join(unclear)}")
