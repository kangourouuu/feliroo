import argparse
import os
import stat
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

DEFAULT_TOKEN_PATH = Path("/etc/feliroo/snapshot-token")
REPO_ROOT = Path(__file__).resolve().parents[2]
ROOT_UID = 0
GROUP_OTHER_MASK = 0o077
GIT_CREDENTIAL_HELPER = (
    '!f() { test "$1" = get && printf "username=x-access-token\\npassword=%s\\n" "$GH_TOKEN"; }; f'
)


class TokenError(Exception):
    pass


def _ensure_outside_repo(token_path: Path, repo_root: Path) -> None:
    resolved_repo = repo_root.resolve()
    candidate = token_path.parent.resolve() / token_path.name
    raw_abs = Path(os.path.abspath(token_path))
    if raw_abs.is_relative_to(Path(os.path.abspath(repo_root))) or candidate.is_relative_to(
        resolved_repo
    ):
        raise TokenError(f"token file must be outside the repository: {token_path}")


def read_token_file(
    token_path: Path = DEFAULT_TOKEN_PATH,
    *,
    repo_root: Path = REPO_ROOT,
    lstat: Callable[[Path], os.stat_result] = os.lstat,
) -> str:
    _ensure_outside_repo(token_path, repo_root)
    try:
        st = lstat(token_path)
    except OSError as error:
        raise TokenError(f"cannot stat token file {token_path}: {error}") from error
    if stat.S_ISLNK(st.st_mode):
        raise TokenError(f"token file must not be a symlink: {token_path}")
    if not stat.S_ISREG(st.st_mode):
        raise TokenError(f"token file must be a regular file: {token_path}")
    if st.st_uid != ROOT_UID:
        raise TokenError(f"token file must be owned by root: {token_path}")
    if stat.S_IMODE(st.st_mode) & GROUP_OTHER_MASK:
        raise TokenError(f"token file permissions too open: {token_path}")
    try:
        raw = token_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise TokenError(f"cannot read token file {token_path}: {error}") from error
    token = raw.strip()
    if not token or any(ch.isspace() for ch in token):
        raise TokenError(f"token file is empty or invalid: {token_path}")
    return token


def gh_env(token: str, base_env: Mapping[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ if base_env is None else base_env)
    env.pop("GITHUB_TOKEN", None)
    env["GH_TOKEN"] = token
    return env


def git_credential_args() -> list[str]:
    return ["-c", "credential.helper=", "-c", f"credential.helper={GIT_CREDENTIAL_HELPER}"]


def git_env(token: str, base_env: Mapping[str, str] | None = None) -> dict[str, str]:
    return gh_env(token, base_env) | {"GIT_TERMINAL_PROMPT": "0"}


def fetcher_env(base_env: Mapping[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ if base_env is None else base_env)
    env.pop("GH_TOKEN", None)
    env.pop("GITHUB_TOKEN", None)
    return env


def main(
    argv: Sequence[str] | None = None,
    *,
    token_path: Path = DEFAULT_TOKEN_PATH,
    repo_root: Path = REPO_ROOT,
    lstat: Callable[[Path], os.stat_result] = os.lstat,
) -> int:
    parser = argparse.ArgumentParser(description="Validate snapshot GitHub token file.")
    parser.add_argument("--token-file", type=Path, default=None)
    target = parser.parse_args(argv).token_file or token_path
    try:
        read_token_file(target, repo_root=repo_root, lstat=lstat)
    except TokenError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print("token file valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())
