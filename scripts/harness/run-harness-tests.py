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
    stdout: str
    stderr: str


Runner = Callable[[Path, Path], FileResult]


def find_test_files(folder: Path) -> list[Path]:
    return sorted(path for path in folder.glob("test_*.py") if path.is_file())


def count_discovered_tests(folder: Path) -> int:
    suite = unittest.TestLoader().discover(
        str(folder), pattern="test_*.py", top_level_dir=str(folder)
    )
    return suite.countTestCases()


def child_env(folder: Path) -> dict[str, str]:
    env = dict(os.environ)
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = f"{folder}{os.pathsep}{existing}" if existing else str(folder)
    return env


def parse_ran_count(stderr: str) -> int | None:
    matches = RAN_RE.findall(stderr)
    return int(matches[-1]) if matches else None


def run_file(path: Path, folder: Path) -> FileResult:
    command = [sys.executable, "-m", "coverage", "run", "-m", "unittest", path.stem]
    done = subprocess.run(  # nosec B603
        command, env=child_env(folder), check=False, capture_output=True, text=True
    )
    return FileResult(path, done.returncode, parse_ran_count(done.stderr), done.stdout, done.stderr)


def report_failures(failed: list[FileResult], missing_counts: list[FileResult]) -> None:
    for item in failed:
        print(f"FAIL {item.path.name} (exit {item.returncode})", file=sys.stderr)
        output = (item.stdout + item.stderr).strip()
        if output:
            print(output, file=sys.stderr)
    for item in missing_counts:
        print(f"FAIL {item.path.name}: missing test count", file=sys.stderr)


def run_all(
    folder: Path,
    workers: int,
    runner: Runner = run_file,
    discover: Callable[[Path], int] = count_discovered_tests,
) -> int:
    files = find_test_files(folder)
    if not files:
        print(f"no test_*.py files found in {folder}", file=sys.stderr)
        return 1
    discovered = discover(folder)
    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda path: runner(path, folder), files))
    failed = [item for item in results if item.returncode != 0]
    missing_counts = [item for item in results if item.returncode == 0 and item.ran is None]
    if failed or missing_counts:
        report_failures(failed, missing_counts)
        return 1
    total_ran = sum(item.ran for item in results if item.ran is not None)
    if total_ran != discovered:
        print(f"test count mismatch: ran {total_ran}, discovered {discovered}", file=sys.stderr)
        return 1
    elapsed = time.monotonic() - start
    print(f"Ran {total_ran} tests across {len(files)} files in {elapsed:.2f}s")
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="run-harness-tests.py")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args(argv)
    if args.workers < 1:
        parser.error("--workers must be at least 1")
    return args


def main(
    argv: list[str] | None = None,
    folder: Path = HARNESS_DIR,
    runner: Runner = run_file,
    discover: Callable[[Path], int] = count_discovered_tests,
) -> int:
    args = parse_args(argv)
    return run_all(folder, args.workers, runner=runner, discover=discover)


if __name__ == "__main__":
    sys.exit(main())
