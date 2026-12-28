import subprocess  # nosec B404
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent


def run_log_path() -> Path:
    try:
        result = subprocess.run(  # nosec B603, B607
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            cwd=HARNESS_DIR,
            capture_output=True,
            encoding="utf-8",
            check=False,
        )
    except OSError as error:
        raise ValueError(f"cannot locate the run log: {error}") from error
    if result.returncode != 0:
        raise ValueError(f"cannot locate the run log: {result.stderr.strip()}")
    return Path(result.stdout.strip()).parent / ".agent-runs" / "run-log.jsonl"
