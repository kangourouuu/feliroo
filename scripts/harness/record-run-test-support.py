import importlib.util
import json
import subprocess  # nosec B404
import sys
import tempfile
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent
SCRIPT_PATH = HARNESS_DIR / "record-run.py"
COMPLETE_REPORT = (
    "## Handoff\n\n**Dispatch:** ctx_1\n\n**Status:** DONE\n\n### Changed files\n- record-run.py\n\n"
    "### Open items\n- None\n\n### Evidence\n- All tests pass.\n"
)
INCOMPLETE_REPORT = (
    "## Handoff\n\n**Dispatch:** ctx_1\n\n### Changed files\n- record-run.py\n\n"
    "### Open items\n- None\n"
)


def load_record_run():
    spec = importlib.util.spec_from_file_location("record_run", SCRIPT_PATH)
    if spec is None or spec.loader is None:
        raise FileNotFoundError(SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)  # nosec B603, B607


def read_entries(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def dispatch_args(
    run_log: Path,
    worktree: Path,
    dispatch_id: str = "ctx_1",
    branch: str = "chore/sample",
    pr: str | None = "12",
) -> list[str]:
    argv = [
        "dispatch",
        "--run-log",
        str(run_log),
        "--dispatch",
        dispatch_id,
        "--worktree",
        str(worktree),
        "--branch",
        branch,
        "--agent",
        "antigravity",
        "--model",
        "gemini-4-neon",
        "--tier",
        "Normal",
    ]
    return argv + (["--pr", pr] if pr is not None else [])


def write_report(worktree: Path, text: str = COMPLETE_REPORT) -> None:
    (worktree / ".agent-runs" / "report.md").write_text(text, encoding="utf-8")


def finish_args(
    run_log: Path,
    dispatch_id: str = "ctx_1",
    outcome: str = "succeeded",
    verdict: str = "PASS",
    reviewed_commit: str = "deadbeef",
    approved: str | None = None,
    pr: str | None = None,
) -> list[str]:
    argv = [
        "finish",
        "--run-log",
        str(run_log),
        "--dispatch",
        dispatch_id,
        "--outcome",
        outcome,
        "--verdict",
        verdict,
        "--reviewed-commit",
        reviewed_commit,
    ]
    return (
        argv
        + (["--approved", approved] if approved is not None else [])
        + (["--pr", pr] if pr is not None else [])
    )


def prepare_case(self):
    self.mod = load_record_run()
    self.temp_dir = tempfile.TemporaryDirectory()
    self.addCleanup(self.temp_dir.cleanup)
    self.root = Path(self.temp_dir.name)
    self.worktree = self.root / "wt"
    self.worktree.mkdir()
    self.run_log = self.root / "run-log.jsonl"


def git_identity_args() -> list[str]:
    return [
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "-c",
        "maintenance.auto=false",
        "-c",
        "gc.auto=0",
    ]


def run_script(argv: list[str]) -> tuple[int, str]:
    done = subprocess.run(  # nosec B603
        [sys.executable, str(SCRIPT_PATH), *argv],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    return done.returncode, done.stderr


def prepare_linked_case(self) -> tuple[Path, Path]:
    prepare_case(self)
    main_repo = self.root / "main"
    main_repo.mkdir()
    git(main_repo, "init", "-b", "main")
    git(main_repo, *git_identity_args(), "commit", "--allow-empty", "-m", "[chore] Start")
    git(main_repo, "worktree", "add", "-b", "chore/sample", str(self.root / "linked"))
    self.worktree = self.root / "linked"
    return self.worktree, self.run_log
