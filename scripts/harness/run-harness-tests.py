import argparse
import os
import re
import subprocess  # nosec B404
import sys
import time
import unittest
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

HARNESS_DIR = Path(__file__).resolve().parent
RAN_RE = re.compile(r"(?m)^Ran (\d+) tests? in [0-9.]+s$")


class FileResult(NamedTuple):
    path: Path
    returncode: int
    ran: int | None
    output: str


Runner = Callable[[Path, Path], FileResult]


def find_test_files(folder: Path) -> list[Path]:
    return sorted(p for p in folder.glob("test_*.py") if p.is_file())


def count_discovered_tests(folder: Path) -> int:
    return unittest.TestLoader().discover(str(folder), "test_*.py", str(folder)).countTestCases()


def child_env(folder: Path) -> dict[str, str]:
    old = os.environ.get("PYTHONPATH")
    return os.environ | {"PYTHONPATH": f"{folder}{os.pathsep}{old}" if old else str(folder)}


def parse_ran_count(stderr: str) -> int | None:
    matches = RAN_RE.findall(stderr)
    return int(matches[-1]) if matches else None


def run_file(path: Path, folder: Path) -> FileResult:
    cmd = [sys.executable, "-m", "coverage", "run", "-m", "unittest", path.stem]
    done = subprocess.run(  # nosec B603
        cmd, env=child_env(folder), check=False, capture_output=True, text=True
    )
    out = (done.stdout + done.stderr).strip()
    return FileResult(path, done.returncode, parse_ran_count(done.stderr), out)


def run_all(folder: Path, workers: int, runner: Runner, discover: Callable[[Path], int]) -> int:
    files = find_test_files(folder)
    if not files:
        print(f"no test_*.py files found in {folder}", file=sys.stderr)
        return 1
    discovered, start = discover(folder), time.monotonic()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda p: runner(p, folder), files))
    failed = [r for r in results if r.returncode != 0 or r.ran is None]
    if failed:
        for item in failed:
            why = f"exit {item.returncode}" if item.returncode != 0 else "missing test count"
            print(f"FAIL {item.path.name} ({why})\n{item.output}".rstrip(), file=sys.stderr)
        return 1
    total_ran = sum(r.ran for r in results if r.ran is not None)
    if total_ran != discovered:
        print(f"test count mismatch: ran {total_ran}, discovered {discovered}", file=sys.stderr)
        return 1
    print(f"Ran {total_ran} tests across {len(files)} files in {time.monotonic() - start:.2f}s")
    return 0


def main(
    argv: list[str] | None = None,
    folder: Path = HARNESS_DIR,
    runner: Runner = run_file,
    discover: Callable[[Path], int] = count_discovered_tests,
) -> int:
    parser = argparse.ArgumentParser(prog="run-harness-tests.py")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args(argv)
    if args.workers < 1:
        parser.error("--workers must be at least 1")
    return run_all(folder, args.workers, runner, discover)


if __name__ == "__main__":
    sys.exit(main())
