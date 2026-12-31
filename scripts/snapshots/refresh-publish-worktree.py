import runpy
import shutil
import subprocess  # nosec B404
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

_SB = runpy.run_path(str(Path(__file__).with_name("snapshot-branch.py")))
resolve_branch = _SB["resolve_branch"]
BASE_REF = "origin/develop"
SNAPSHOT_AUTHOR_NAME = "quockhanhnguyenn20"
SNAPSHOT_AUTHOR_EMAIL = "370515639+quockhanhnguyenn20@users.noreply.github.com"
COMMIT_SUBJECT = "[chore] Refresh official snapshots"
DEFAULT_REPO = Path("/srv/feliroo")
DEFAULT_WORKTREE = Path("/var/lib/feliroo/publish-worktree")
SNAPSHOTS_SUBDIR = Path("data") / "snapshots"
WORKTREE_MODES = ("new", "resume", "leftover")

Runner = Callable[
    [list[str], Path, Mapping[str, str] | None],
    subprocess.CompletedProcess[str],
]


class WorktreeError(RuntimeError):
    pass


@dataclass(frozen=True)
class PublishWorktreeResult:
    worktree: Path
    branch: str
    start_tip: str
    snapshots_dir: Path


def _default_runner(
    cmd: list[str], cwd: Path, env: Mapping[str, str] | None
) -> subprocess.CompletedProcess[str]:
    del cwd
    return subprocess.run(  # nosec B603
        cmd, env=env, capture_output=True, text=True, check=False
    )


def _run_git(
    repo: Path,
    args: Sequence[str],
    *,
    env: Mapping[str, str] | None = None,
    runner: Runner | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    cmd = ["git", "-C", str(repo), *args]
    run = _default_runner if runner is None else runner
    done = run(cmd, repo, env)
    if check and done.returncode != 0:
        detail = done.stderr.strip() or done.stdout.strip() or f"exit {done.returncode}"
        raise WorktreeError(f"git {' '.join(args)} failed: {detail}")
    return done


def _validate_worktree_path(repo: Path, worktree: Path) -> tuple[Path, Path]:
    repo_path, worktree_path = repo.resolve(), worktree.resolve()
    if worktree_path.is_relative_to(repo_path) or repo_path.is_relative_to(worktree_path):
        raise ValueError("worktree must be separate from repo")
    return repo_path, worktree_path


def remove_publish_worktree(
    repo: Path,
    worktree: Path,
    *,
    env: Mapping[str, str] | None = None,
    runner: Runner | None = None,
) -> None:
    repo, worktree = _validate_worktree_path(repo, worktree)
    if worktree.exists():
        shutil.rmtree(worktree)
    _run_git(repo, ["worktree", "prune"], env=env, runner=runner)


def delete_snapshot_branch(
    repo: Path,
    branch: str | None = None,
    *,
    env: Mapping[str, str] | None = None,
    runner: Runner | None = None,
) -> None:
    short = resolve_branch(branch)
    ref = f"refs/heads/{short}"
    remote = _run_git(repo, ["ls-remote", "--heads", "origin", ref], env=env, runner=runner)
    if remote.stdout.strip():
        _run_git(repo, ["push", "origin", "--delete", ref], env=env, runner=runner)
    local = _run_git(
        repo,
        ["show-ref", "--verify", "--quiet", ref],
        env=env,
        runner=runner,
        check=False,
    )
    if local.returncode == 0:
        _run_git(repo, ["branch", "-D", short], env=env, runner=runner)


def prepare_publish_worktree(
    repo: Path,
    worktree: Path = DEFAULT_WORKTREE,
    *,
    mode: str = "new",
    remote_tip: str | None = None,
    branch: str | None = None,
    leftover_branch: str | None = None,
    run_date: date | str | None = None,
    base_ref: str = BASE_REF,
    env: Mapping[str, str] | None = None,
    runner: Runner | None = None,
) -> PublishWorktreeResult:
    if mode not in WORKTREE_MODES:
        raise ValueError(f"unknown worktree mode: {mode}")
    if mode == "resume" and not remote_tip:
        raise ValueError("resume mode requires remote_tip")
    target = resolve_branch(branch, run_date)
    repo, worktree = _validate_worktree_path(repo, worktree)
    _run_git(repo, ["fetch", "origin"], env=env, runner=runner)
    remove_publish_worktree(repo, worktree, env=env, runner=runner)
    if mode == "leftover":
        delete_snapshot_branch(repo, leftover_branch or target, env=env, runner=runner)
    start_point = str(remote_tip) if mode == "resume" else base_ref
    worktree.parent.mkdir(parents=True, exist_ok=True)
    _run_git(
        repo,
        ["worktree", "add", "-B", target, str(worktree), start_point],
        env=env,
        runner=runner,
    )
    start_tip = _run_git(worktree, ["rev-parse", "HEAD"], env=env, runner=runner).stdout.strip()
    snapshots_dir = worktree / SNAPSHOTS_SUBDIR
    snapshots_dir.mkdir(parents=True, exist_ok=True)
    return PublishWorktreeResult(
        worktree=worktree,
        branch=target,
        start_tip=start_tip,
        snapshots_dir=snapshots_dir,
    )


def commit_snapshots(
    worktree: Path,
    *,
    author_name: str = SNAPSHOT_AUTHOR_NAME,
    author_email: str = SNAPSHOT_AUTHOR_EMAIL,
    subject: str = COMMIT_SUBJECT,
    env: Mapping[str, str] | None = None,
    runner: Runner | None = None,
) -> str:
    _run_git(worktree, ["add", "-A", "--", str(SNAPSHOTS_SUBDIR)], env=env, runner=runner)
    _run_git(
        worktree,
        [
            "-c",
            f"user.name={author_name}",
            "-c",
            f"user.email={author_email}",
            "commit",
            "-m",
            subject,
        ],
        env=env,
        runner=runner,
    )
    return _run_git(worktree, ["rev-parse", "HEAD"], env=env, runner=runner).stdout.strip()
