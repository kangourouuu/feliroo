import os
import pwd
import shutil
import subprocess  # nosec B404
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

FETCH_USER = "snapshot-fetch"
DEFAULT_OUTPUT_ROOT = Path("/var/lib/feliroo/snapshot-output")
DEFAULT_FETCHER_PATH = Path(__file__).resolve().with_name("fetch-official-pages.py")
STALE_SOURCES_PATH = Path("/srv/feliroo/data/sources.yaml")

Runner = Callable[[Sequence[str], Mapping[str, str]], int]
ChownUser = Callable[[Path, str], None]


@dataclass(frozen=True)
class FetchRunResult:
    exit_code: int
    output_dir: Path | None
    publish: bool
    command: tuple[str, ...]


def _default_runner(command: Sequence[str], env: Mapping[str, str]) -> int:
    completed = subprocess.run(command, env=dict(env), check=False)  # nosec B603
    return int(completed.returncode)


def _default_chown(path: Path, user: str) -> None:
    account = pwd.getpwnam(user)
    os.chown(path, account.pw_uid, account.pw_gid)


def clean_fetcher_env(base_env: Mapping[str, str] | None = None) -> dict[str, str]:
    source = os.environ if base_env is None else base_env
    return {key: value for key, value in source.items() if "TOKEN" not in key.upper()}


def prepare_output_dir(
    output_root: Path,
    chown_user: ChownUser = _default_chown,
    fetch_user: str = FETCH_USER,
) -> Path:
    if output_root.is_symlink():
        raise ValueError(f"output root must not be a symlink: {output_root}")
    output_root.mkdir(parents=True, exist_ok=True)
    output_root.chmod(0o755)
    for entry in output_root.iterdir():
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
        else:
            entry.unlink()
    run_dir = Path(tempfile.mkdtemp(prefix="run-", dir=output_root))
    chown_user(run_dir, fetch_user)
    return run_dir


def _validate_sources_file(sources_file: Path) -> Path:
    if sources_file.resolve() == STALE_SOURCES_PATH.resolve():
        raise ValueError(f"refusing stale sources file: {sources_file}")
    if not sources_file.is_file():
        raise ValueError(f"missing sources file: {sources_file}")
    return sources_file


def build_fetch_command(
    *,
    sources_file: Path,
    snapshots_dir: Path | None = None,
    output_dir: Path | None = None,
    check_only: bool = False,
    fetcher_path: Path = DEFAULT_FETCHER_PATH,
    python_executable: str = sys.executable,
    fetch_user: str = FETCH_USER,
) -> tuple[str, ...]:
    base = ("runuser", "-u", fetch_user, "--", python_executable, str(fetcher_path))
    if check_only:
        return (*base, "--check-only", "--sources-file", str(sources_file))
    if snapshots_dir is None or output_dir is None:
        raise ValueError("full run requires snapshots_dir and output_dir")
    return (
        *base,
        "--snapshots-dir",
        str(snapshots_dir),
        "--output-dir",
        str(output_dir),
        "--sources-file",
        str(sources_file),
    )


def run_fetch(
    *,
    sources_file: Path,
    snapshots_dir: Path | None = None,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    check_only: bool = False,
    fetcher_path: Path = DEFAULT_FETCHER_PATH,
    python_executable: str = sys.executable,
    env: Mapping[str, str] | None = None,
    runner: Runner = _default_runner,
    chown_user: ChownUser = _default_chown,
) -> FetchRunResult:
    valid_sources = _validate_sources_file(sources_file)
    fetcher_env = clean_fetcher_env(env)
    if check_only:
        if snapshots_dir is not None:
            raise ValueError("snapshots_dir cannot be used with check_only")
        command = build_fetch_command(
            sources_file=valid_sources,
            check_only=True,
            fetcher_path=fetcher_path,
            python_executable=python_executable,
        )
        exit_code = runner(command, fetcher_env)
        return FetchRunResult(exit_code=exit_code, output_dir=None, publish=False, command=command)
    if snapshots_dir is None or not snapshots_dir.is_dir():
        raise ValueError(f"missing snapshots directory: {snapshots_dir}")
    resolved_snaps = snapshots_dir.resolve()
    resolved_root = output_root.resolve()
    if resolved_snaps.is_relative_to(resolved_root) or resolved_root.is_relative_to(resolved_snaps):
        raise ValueError("snapshots directory and output root must be separate")
    output_dir = prepare_output_dir(output_root, chown_user=chown_user)
    command = build_fetch_command(
        sources_file=valid_sources,
        snapshots_dir=snapshots_dir,
        output_dir=output_dir,
        check_only=False,
        fetcher_path=fetcher_path,
        python_executable=python_executable,
    )
    exit_code = runner(command, fetcher_env)
    publish = exit_code == 0
    return FetchRunResult(
        exit_code=exit_code,
        output_dir=output_dir if publish else None,
        publish=publish,
        command=command,
    )
