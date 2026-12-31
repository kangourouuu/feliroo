import argparse
import importlib.util
import os
import subprocess  # nosec B404
import sys
import zoneinfo
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

WORKTREE_MODES = {"new_cycle": "new", "delete_leftover": "leftover", "resume": "resume"}
REMOTE_GIT_OPS = frozenset({"ls-remote", "fetch", "push"})

FetchRunner = Callable[[Sequence[str], Mapping[str, str]], int]
ProcRunner = Callable[
    [Sequence[str], Path, Mapping[str, str], str | None], subprocess.CompletedProcess[str]
]


def _load(filename: str) -> Any:
    name = filename.removesuffix(".py").replace("-", "_")
    if name in sys.modules:
        return sys.modules[name]
    path = Path(__file__).resolve().parent / filename
    spec: Any = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Refresh official snapshots.")
    p.add_argument("--lock-fd", type=int, required=True)
    p.add_argument("--check-only", action="store_true")
    p.add_argument("--sources-file", type=Path, default=None)
    p.add_argument("--checkout-dir", type=Path, default=Path("/srv/feliroo"))
    p.add_argument("--state-dir", type=Path, default=Path("/var/lib/feliroo"))
    p.add_argument("--token-file", type=Path, default=Path("/etc/feliroo/snapshot-token"))
    args = p.parse_args(argv)
    if args.check_only and args.sources_file is None:
        p.error("--check-only requires --sources-file")
    if not args.check_only and args.sources_file is not None:
        p.error("--sources-file is only used with --check-only")
    return args


def _verify_lock_fd(lock_fd: int) -> None:
    if lock_fd < 0:
        raise ValueError(f"invalid lock descriptor: {lock_fd}")
    try:
        os.fstat(lock_fd)
    except OSError as error:
        raise ValueError(f"lock descriptor is not open: {lock_fd}") from error


def _with_git_creds(cmd: Sequence[str], cred_args: Sequence[str]) -> list[str]:
    if len(cmd) > 1 and cmd[0] == "git" and any(op in cmd for op in REMOTE_GIT_OPS):
        return ["git", *cred_args, *cmd[1:]]
    return list(cmd)


def _run_checked(
    proc: ProcRunner, cmd: Sequence[str], cwd: Path, env: Mapping[str, str], err: type[Exception]
) -> str:
    done = proc(cmd, cwd, env, None)
    if done.returncode != 0:
        raise err(done.stderr.strip() or f"{cmd[0]} {cmd[1]} failed")
    return done.stdout


def _run_check_only(
    sources_file: Path, base_env: Mapping[str, str], fetch_runner: FetchRunner | None = None
) -> int:
    kw: dict[str, Any] = {"sources_file": sources_file, "check_only": True, "env": base_env}
    if fetch_runner is not None:
        kw["runner"] = fetch_runner
    return int(_load("refresh-fetch-run.py").run_fetch(**kw).exit_code)


def _run_scheduled(
    args: argparse.Namespace,
    base_env: Mapping[str, str],
    fetch_runner: FetchRunner | None,
    process_runner: ProcRunner | None,
    chown_user: Callable[[Path, str], None] | None,
    lstat: Callable[[Path], os.stat_result],
    now: Callable[[], datetime] | None,
) -> int:
    n1 = ("token-and-env", "branch-state", "due-state", "publish-worktree")
    ms = (*n1, "fetch-run", "write-snapshots", "publish-pr", "finish-run")
    tok_m, br_m, due_m, wt_m, f_m, wr_m, pr_m, fin_m = (_load(f"refresh-{s}.py") for s in ms)
    sb_m = _load("snapshot-branch.py")
    e1 = (OSError, ValueError, zoneinfo.ZoneInfoNotFoundError, yaml.YAMLError, tok_m.TokenError)
    e2 = (br_m.BranchStateError, wt_m.WorktreeError, wr_m.SnapshotWriteError, pr_m.PublishError)
    errs = (*e1, *e2, fin_m.FinishRunError)
    try:
        token = tok_m.read_token_file(args.token_file, repo_root=args.checkout_dir, lstat=lstat)
        clean_env, g_env = tok_m.fetcher_env(base_env), tok_m.git_env(token, base_env)
        gh_env, cred = tok_m.gh_env(token, base_env), tok_m.git_credential_args()
        proc_fn = pr_m.run_process if process_runner is None else process_runner

        def br_git(repo: Path, ga: list[str]) -> str:
            cmd = _with_git_creds(["git", *ga], cred)
            return _run_checked(proc_fn, cmd, repo, g_env, br_m.BranchStateError)

        def br_gh(ga: list[str]) -> str:
            err_cls = br_m.BranchStateError
            return _run_checked(proc_fn, ["gh", *ga], args.checkout_dir, gh_env, err_cls)

        def wt_run(c: list[str], cwd: Path, e: Mapping[str, str] | None) -> Any:
            return proc_fn(_with_git_creds(c, cred), cwd, g_env if e is None else e, None)

        br_today = sb_m.branch_name(now() if now else None)
        state = br_m.inspect_branch_state(args.checkout_dir, br_gh, br_git, run_date=br_today[16:])
        sf = args.state_dir / "last-publish-date"
        if state.action != "resume":
            due, today, last = due_m.is_publish_due(sf, now=now)
            if not due:
                print(f"not due: last={last.isoformat() if last else 'none'} today={today}")
                return 0
        wm, wd = WORKTREE_MODES[state.action], args.state_dir / "publish-worktree"
        co, rt = args.checkout_dir, state.remote_tip
        br = state.branch if state.action == "resume" else br_today
        lo = state.branch if state.action == "delete_leftover" else None
        wt = wt_m.prepare_publish_worktree(
            co, wd, mode=wm, remote_tip=rt, branch=br, leftover_branch=lo, env=g_env, runner=wt_run
        )
        sources_file = wt.worktree / "data" / "sources.yaml"
        if state.action != "resume":
            opt = {k: v for k, v in (("runner", fetch_runner), ("chown_user", chown_user)) if v}
            f_res = f_m.run_fetch(
                sources_file=sources_file,
                snapshots_dir=wt.snapshots_dir,
                output_root=args.state_dir / "snapshot-output",
                env=clean_env,
                **opt,
            )
            if not f_res.publish or f_res.output_dir is None:
                print(f"fetch failed with exit code {f_res.exit_code}", file=sys.stderr)
                return int(f_res.exit_code) or 1
            wr_m.publish_snapshots(
                f_res.output_dir,
                wt.snapshots_dir,
                sources_file,
                args.checkout_dir,
                wt.start_tip,
                runner=lambda c, d: proc_fn(_with_git_creds(c, cred), d, g_env, None),
            )
            wt_m.commit_snapshots(wt.worktree, env=g_env, runner=wt_run)
        diff_proof = pr_m.check_pull_request_diff(wt.worktree, branch=wt.branch, runner=proc_fn)
        src = [sys.executable, str(wt.worktree / "scripts" / "check-sources-and-questions.py")]
        src_proof = _run_checked(proc_fn, src, wt.worktree, clean_env, ValueError).strip()
        proof = src_proof or "check-sources-and-questions.py: exit 0"
        body = pr_m.build_pr_body(proof, diff_proof)
        rsm = state.action == "resume"
        res = pr_m.publish_pull_request(
            wt.worktree, sf, body, token, branch=wt.branch, resume=rsm, now=now, runner=proc_fn
        )
        w, ge, ce = wt.worktree, gh_env, clean_env
        fin_m.finish_snapshot_run(
            co, w, res.pr_url, proof, branch=wt.branch, gh_env=ge, clean_env=ce, runner=proc_fn
        )
        print(res.pr_url)
        return 0
    except errs as error:
        print(f"refresh-official-snapshots: {error}", file=sys.stderr)
        return 1


def main(
    argv: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    fetch_runner: FetchRunner | None = None,
    process_runner: ProcRunner | None = None,
    chown_user: Callable[[Path, str], None] | None = None,
    lstat: Callable[[Path], os.stat_result] = os.lstat,
    now: Callable[[], datetime] | None = None,
) -> int:
    args = parse_args(argv)
    base_env = dict(os.environ if env is None else env)
    try:
        _verify_lock_fd(args.lock_fd)
        if args.check_only:
            return _run_check_only(args.sources_file, base_env, fetch_runner)
    except (OSError, ValueError) as error:
        print(f"refresh-official-snapshots: {error}", file=sys.stderr)
        return 2
    return _run_scheduled(args, base_env, fetch_runner, process_runner, chown_user, lstat, now)


if __name__ == "__main__":
    sys.exit(main())
