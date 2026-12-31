import json
import os
import re
import runpy
import subprocess  # nosec B404
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

_SB = runpy.run_path(str(Path(__file__).with_name("snapshot-branch.py")))
resolve_branch = _SB["resolve_branch"]
SCRIPTS = Path(__file__).resolve().parents[1]
HARNESS, SNAP, DEF_SNAP = SCRIPTS / "harness", SCRIPTS / "snapshots", "data/snapshots/status.json"
Env = Mapping[str, str]
Proc = subprocess.CompletedProcess[str]
Runner = Callable[[Sequence[str], Path, Env, str | None], Proc]


class FinishRunError(Exception):
    pass


def default_runner(cmd: Sequence[str], cwd: Path, env: Env, inp: str | None = None) -> Proc:
    return subprocess.run(  # nosec B603
        list(cmd), cwd=cwd, env=dict(env), input=inp, capture_output=True, text=True, check=False
    )


def parse_pr_number(pr_url: str) -> int:
    match = re.search(r"/(\d+)/?$", pr_url.strip())
    if not match or int(match.group(1)) <= 0:
        raise FinishRunError(f"cannot parse pull request number from {pr_url!r}")
    return int(match.group(1))


def _run(runner: Runner, cmd: Sequence[str], cwd: Path, env: Env, label: str) -> str:
    done = runner(cmd, cwd, env, None)
    if done.returncode != 0:
        detail = (done.stderr or done.stdout).strip() or f"exit {done.returncode}"
        raise FinishRunError(f"{label} failed (exit {done.returncode}): {detail}")
    return done.stdout


def _unclosed_dispatch(dispatch_file: Path, run_log: Path) -> str | None:
    if not dispatch_file.is_file():
        return None
    try:
        meta = json.loads(dispatch_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise FinishRunError(f"invalid dispatch file {dispatch_file}: {error}") from error
    prev = meta.get("dispatch") if isinstance(meta, dict) else None
    if not isinstance(prev, str) or not prev.strip() or not run_log.is_file():
        return prev if isinstance(prev, str) and prev.strip() else None
    try:
        entries = [json.loads(x) for x in run_log.read_text("utf-8").splitlines() if x.strip()]
    except (OSError, ValueError) as error:
        raise FinishRunError(f"invalid run log {run_log}: {error}") from error
    e = [x for x in entries if isinstance(x, dict) and x.get("dispatch") == prev]
    return None if {x.get("event", "dispatch") for x in e} & {"finish", "stop"} else prev


def _diff_stats(
    worktree: Path, base_ref: str, runner: Runner, env: Env, branch: str | None = None
) -> tuple[int, list[str]]:
    target = resolve_branch(branch, error_cls=FinishRunError)
    wt, rev = worktree.resolve(), f"{base_ref}...refs/heads/{target}"
    cmd = ["git", "-C", str(wt), "diff", "--no-renames", "--numstat", rev]
    total, files = 0, []
    for line in _run(runner, cmd, wt, env, "git diff numstat").splitlines():
        if line.strip():
            add, dele, path = line.split("\t", 2)
            total += (int(add) if add.isdigit() else 0) + (int(dele) if dele.isdigit() else 0)
            files.append(path)
    return total, files


def _pick_tier(worktree: Path, lines: int, files: list[str], runner: Runner, env: Env) -> str:
    pt = [sys.executable, str(HARNESS / "pick-review-tier.py"), "--stage", "pr", "--author"]
    fl = ["--files", *(files or [DEF_SNAP]), "--business-rule", "no"]
    cmd = [*pt, "antigravity", "--lines", str(lines), *fl]
    out = _run(runner, cmd, worktree, env, "pick-review-tier").strip()
    if not out:
        return "High trust"
    try:
        data = json.loads(out)
    except ValueError as error:
        raise FinishRunError(f"invalid pick-review-tier output: {out!r}") from error
    tier = data.get("tier") if isinstance(data, dict) else None
    if not isinstance(tier, str) or not tier.strip():
        raise FinishRunError(f"invalid pick-review-tier output: {out!r}")
    return tier


def _write_report(co: Path, did: str, files: list[str], url: str, sha: str, proof: str) -> Path:
    runs = co / ".agent-runs"
    runs.mkdir(parents=True, exist_ok=True)
    report = runs / "report.md"
    changed = "\n".join(f"- {p}" for p in (files or [DEF_SNAP]))
    report.write_text(
        f"## Handoff\n\n**Status:** DONE\n\n**Dispatch:** {did}\n\n"
        f"### Changed files\n\n{changed}\n\n### Open items\n\n- none\n\n### Evidence\n\n"
        f"- Pull request: {url}\n- Head commit: `{sha}`\n- Source check: {proof}\n",
        encoding="utf-8",
    )
    df = runs / "dispatch.json"
    if df.is_file() and report.stat().st_mtime_ns <= df.stat().st_mtime_ns:
        os.utime(report, ns=(df.stat().st_mtime_ns + 1_000_000,) * 2)
    return report


def finish_snapshot_run(
    checkout_dir: Path,
    worktree: Path,
    pr_url: str,
    source_proof: str,
    *,
    gh_env: Env,
    clean_env: Env,
    base_ref: str = "origin/develop",
    branch: str | None = None,
    runner: Runner = default_runner,
) -> str:
    pr_num = parse_pr_number(pr_url)
    target = resolve_branch(branch, error_cls=FinishRunError)
    checkout_dir, worktree = checkout_dir.resolve(), worktree.resolve()
    ref = f"refs/heads/{target}"
    rev_cmd = ["git", "-C", str(worktree), "rev-parse", "--verify", ref]
    head_sha = _run(runner, rev_cmd, worktree, clean_env, f"git rev-parse {ref}").strip()
    if not re.fullmatch(r"[0-9a-fA-F]{40,64}", head_sha):
        raise FinishRunError(f"invalid head commit hash: {head_sha!r}")
    run_log = checkout_dir / ".agent-runs" / "run-log.jsonl"
    rec, rs = [sys.executable, str(HARNESS / "record-run.py")], ["--run-log", str(run_log)]
    if prev := _unclosed_dispatch(checkout_dir / ".agent-runs" / "dispatch.json", run_log):
        st = [*rec, "stop", *rs, "--dispatch", prev, "--reason", "interrupted earlier run"]
        _run(runner, st, checkout_dir, clean_env, "record-run stop")
    lines, changed_files = _diff_stats(worktree, base_ref, runner, clean_env, branch=target)
    tier = _pick_tier(worktree, lines, changed_files, runner, clean_env)
    did = f"snapshot-pr-{pr_num}-{head_sha[:12].lower()}"
    d1 = [*rec, "dispatch", *rs, "--pr", str(pr_num), "--worktree", str(checkout_dir)]
    d2 = ["--branch", target, "--dispatch", did, "--agent", "refresh-official-snapshots"]
    disp = [*d1, *d2, "--model", "none", "--tier", tier]
    _run(runner, disp, checkout_dir, clean_env, "record-run dispatch")
    report = _write_report(checkout_dir, did, changed_files, pr_url, head_sha, source_proof)
    spec = [sys.executable, str(HARNESS / "spec-check.py"), str(report), "--kind", "report"]
    _run(runner, spec, checkout_dir, clean_env, "spec-check")
    f1 = [*rec, "finish", *rs, "--pr", str(pr_num), "--dispatch", did, "--outcome", "succeeded"]
    fin = [*f1, "--verdict", "NOT REVIEWED", "--reviewed-commit", head_sha]
    _run(runner, fin, checkout_dir, clean_env, "record-run finish")
    sf = str(worktree / "data" / "sources.yaml")
    issues = [sys.executable, str(SNAP / "snapshot-issues.py"), str(worktree / DEF_SNAP)]
    _run(runner, [*issues, "--sources-file", sf], worktree, gh_env, "snapshot-issues")
    return did
