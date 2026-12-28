import argparse
import fcntl
import os
import subprocess  # nosec B404
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from urllib.parse import urlsplit

ENTRY_REL = Path("scripts/snapshots/refresh-official-snapshots.py")
HELPER = (
    '!f() { if [ "$1" = get ]; then '
    'printf "username=x-access-token\\npassword=%s\\n" "$GH_TOKEN"; fi; }; f'
)
CREDENTIAL_ARGS = ("-c", "credential.helper=", "-c", f"credential.helper={HELPER}")
Runner = Callable[..., subprocess.CompletedProcess[str]]


def run_process(
    command: list[str],
    *,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
    capture_output: bool = False,
    pass_fds: Sequence[int] = (),
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # nosec B603
        command,
        check=False,
        cwd=cwd,
        env=env,
        capture_output=capture_output,
        text=True,
        pass_fds=pass_fds,
    )


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Prepare checkout and run snapshot refresh.")
    p.add_argument("--check-only", action="store_true")
    p.add_argument("--sources-file", type=Path, default=None)
    p.add_argument("--checkout-dir", type=Path, default=Path("/srv/feliroo"))
    p.add_argument("--state-dir", type=Path, default=Path("/var/lib/feliroo"))
    p.add_argument("--token-file", type=Path, default=Path("/etc/feliroo/snapshot-token"))
    p.add_argument("--repo-url", default="https://github.com/kangourouuu/feliroo.git")
    args = p.parse_args(argv)
    if args.check_only and args.sources_file is None:
        p.error("--check-only requires --sources-file")
    if not args.check_only and args.sources_file is not None:
        p.error("--sources-file is only used with --check-only")
    return args


def _fail(message: str, code: int = 1) -> int:
    print(message, file=sys.stderr)
    return code


def _is_https_origin(url: str) -> bool:
    parts = urlsplit(url.strip())
    return parts.scheme == "https" and bool(parts.netloc) and not (parts.username or parts.password)


def _read_token(token_file: Path, env: Mapping[str, str]) -> str:
    if token_file.is_file():
        return token_file.read_text(encoding="utf-8").strip()
    return env.get("GH_TOKEN", "").strip()


def _run_git(
    git_args: list[str], env: Mapping[str, str], runner: Runner
) -> subprocess.CompletedProcess[str]:
    return runner(["git", *git_args], capture_output=True, env=env)


def _run_entry(
    checkout_dir: Path, entry_args: list[str], env: Mapping[str, str], lock_fd: int, runner: Runner
) -> int:
    entry = checkout_dir / ENTRY_REL
    if not entry.is_file():
        return _fail(f"missing entry script: {entry}")
    cmd = [sys.executable, str(entry), *entry_args, "--lock-fd", str(lock_fd)]
    return runner(cmd, cwd=checkout_dir, env=env, pass_fds=(lock_fd,)).returncode


def _run_check_only(
    args: argparse.Namespace, approved: str, base_env: dict[str, str], lock_fd: int, runner: Runner
) -> int:
    if args.token_file.exists() or "GH_TOKEN" in base_env:
        return _fail("--check-only refuses token file or GH_TOKEN", 2)
    git_env = {**base_env, "GIT_TERMINAL_PROMPT": "0"}
    head = _run_git(["-C", str(args.checkout_dir), "rev-parse", "HEAD"], git_env, runner)
    if head.returncode != 0 or head.stdout.strip() != approved:
        return _fail("checkout HEAD does not match FELIROO_APPROVED_COMMIT")
    entry_args = ["--check-only", "--sources-file", str(args.sources_file)]
    return _run_entry(args.checkout_dir, entry_args, base_env, lock_fd, runner)


def _run_full(
    args: argparse.Namespace, approved: str, base_env: dict[str, str], lock_fd: int, runner: Runner
) -> int:
    token = _read_token(args.token_file, base_env)
    if not token:
        return _fail("missing snapshot token", 2)
    clean_env = {**base_env, "GIT_TERMINAL_PROMPT": "0"}
    clean_env.pop("GH_TOKEN", None)
    git_env, checkout = {**clean_env, "GH_TOKEN": token}, str(args.checkout_dir)
    if not (args.checkout_dir / ".git").exists():
        if not _is_https_origin(args.repo_url):
            return _fail("origin must use https:// without credentials", 2)
        args.checkout_dir.parent.mkdir(parents=True, exist_ok=True)
        cloned = _run_git([*CREDENTIAL_ARGS, "clone", args.repo_url, checkout], git_env, runner)
        if cloned.returncode != 0:
            return cloned.returncode
    origin = _run_git(["-C", checkout, "remote", "get-url", "origin"], clean_env, runner)
    if origin.returncode != 0 or not _is_https_origin(origin.stdout):
        return _fail("origin must use https:// without credentials")
    for git_args, step_env in (
        (["-C", checkout, "reset", "--hard"], clean_env),
        (["-C", checkout, "clean", "-fd"], clean_env),
        ([*CREDENTIAL_ARGS, "-C", checkout, "fetch", "origin"], git_env),
        (["-C", checkout, "checkout", "--detach", approved], clean_env),
    ):
        done = _run_git(git_args, step_env, runner)
        if done.returncode != 0:
            return done.returncode
    entry_args = ["--checkout-dir", checkout, "--state-dir", str(args.state_dir)]
    entry_args += ["--token-file", str(args.token_file)]
    return _run_entry(args.checkout_dir, entry_args, clean_env, lock_fd, runner)


def main(
    argv: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    runner: Runner = run_process,
) -> int:
    if sys.version_info < (3, 14):  # noqa: UP036
        return _fail("Python 3.14 or newer is required", 2)
    args = parse_args(argv)
    base_env = dict(os.environ if env is None else env)
    approved = base_env.get("FELIROO_APPROVED_COMMIT", "").strip()
    if not approved or approved.startswith("-"):
        return _fail("FELIROO_APPROVED_COMMIT must be set", 2)
    args.state_dir.mkdir(parents=True, exist_ok=True)
    lock_fd = os.open(args.state_dir / "run.lock", os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return _fail(f"another run holds {args.state_dir / 'run.lock'}")
        fn = _run_check_only if args.check_only else _run_full
        return fn(args, approved, base_env, lock_fd, runner)
    finally:
        os.close(lock_fd)


if __name__ == "__main__":
    sys.exit(main())
