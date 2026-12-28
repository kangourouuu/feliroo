import subprocess  # nosec B404
import sys
from pathlib import Path

HOOKS_PATH = ".githooks"


def git(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # nosec B603, B607
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=False
    )


def main() -> int:
    found = git("rev-parse", "--show-toplevel")
    if found.returncode != 0:
        print("not inside a git repository", file=sys.stderr)
        return 1
    root = Path(found.stdout.strip())
    if not (root / HOOKS_PATH).is_dir():
        print(f"{root} has no {HOOKS_PATH} directory", file=sys.stderr)
        return 1
    current = git("config", "--local", "--get", "core.hooksPath", cwd=root).stdout.strip()
    if current == HOOKS_PATH:
        print(f"core.hooksPath is already {HOOKS_PATH} in {root}; nothing changed")
        return 0
    done = git("config", "--local", "core.hooksPath", HOOKS_PATH, cwd=root)
    if done.returncode != 0:
        print(done.stderr.strip(), file=sys.stderr)
        return 1
    print(f"core.hooksPath: {current or 'unset'} -> {HOOKS_PATH} in {root}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
