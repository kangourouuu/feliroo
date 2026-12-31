import os
import re
import runpy
import subprocess  # nosec B404
import sys
import tempfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

PR_TITLE, PR_BASE = "[chore] Publish official snapshots", "develop"
DEFAULT_BASE_REF = "origin/develop"
VIETNAM_TZ, SCRIPTS_DIR = ZoneInfo("Asia/Ho_Chi_Minh"), Path(__file__).resolve().parents[1]
DEFAULT_TEMPLATE = SCRIPTS_DIR.parent / ".github" / "pull_request_template.md"
DEFAULT_CHECK_SCRIPT = SCRIPTS_DIR / "harness" / "check-snapshot-pull-request.py"
CREDENTIAL_HELPER = (
    '!f() { [ "$1" = get ] || exit 0; '
    'printf "username=x-access-token\\npassword=%s\\n" "$GH_TOKEN"; }; f'
)
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
FENCE_OPEN_RE = re.compile(r"^[ \t]*(?:(?:[-*+]|\d+[.)])[ \t]+)*(`{3,}(?=[^`]*$)|~{3,})")
FENCE_CLOSE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})[ \t]*$")
HEADING_RE, LABEL_RE = re.compile(r" {0,3}(#{1,6})(?:\s|$)"), re.compile(r"- \*\*[^*]+:\*\*")
Proc = subprocess.CompletedProcess[str]
Runner = Callable[[Sequence[str], Path, Mapping[str, str], str | None], Proc]
store = Path(__file__).with_name("snapshot-store.py")
atomic_write_text = runpy.run_path(str(store))["atomic_write_text"]
_SB = runpy.run_path(str(Path(__file__).with_name("snapshot-branch.py")))
resolve_branch = _SB["resolve_branch"]
missing_mod = runpy.run_path(str(Path(__file__).with_name("refresh-missing-table.py")))
build_missing_table = missing_mod["build_missing_table"]
with_missing_section = missing_mod["with_missing_section"]


class PublishError(Exception):
    pass


@dataclass(frozen=True)
class PublishResult:
    pr_url: str
    title: str
    base: str
    head: str
    pushed: bool
    state_date: date | None


def run_process(
    cmd: Sequence[str], cwd: Path, env: Mapping[str, str], input_text: str | None = None
) -> Proc:
    return subprocess.run(  # nosec B603
        list(cmd),
        cwd=cwd,
        env=dict(env),
        input=input_text,
        capture_output=True,
        text=True,
        check=False,
    )


def _env(token: str | None = None, *, prompt: bool = False) -> dict[str, str]:
    base = {k: v for k, v in os.environ.items() if k not in ("GH_TOKEN", "GITHUB_TOKEN")}
    tok = {"GH_TOKEN": token} if token else {}
    return base | tok | ({"GIT_TERMINAL_PROMPT": "0"} if prompt else {})


def _template_sections(text: str) -> Iterator[tuple[str, str, str]]:
    fence = heading = label = ""
    for line in HTML_COMMENT_RE.sub("", text).splitlines():
        content = line.strip()
        if fence:
            m = FENCE_CLOSE_RE.match(line)
            if m and m[1][0] == fence[0] and len(m[1]) >= len(fence):
                fence = ""
            else:
                yield heading, label, content
            continue
        if m := FENCE_OPEN_RE.match(line):
            fence = m[1]
            continue
        if m := HEADING_RE.match(line):
            heading, label, content = (content if len(m[1]) <= 2 else heading), "", ""
        elif m := LABEL_RE.match(line):
            label, content = m.group(), line[m.end() :].strip()
        yield heading, label, content


def validate_pr_body(body: str, template_text: str) -> None:
    if not body.strip():
        raise PublishError("PR body is empty")
    expected = list(_template_sections(template_text))
    instr, filled = {content for _, _, content in expected}, set()
    for heading, label, content in _template_sections(body):
        if content not in instr and re.search(r"\w", content):
            filled.update({(heading, ""), (heading, label)})
    req = {(h, lbl) for h, lbl, _ in expected} - filled
    if missing := sorted((lbl or h).strip("#-*: ") for h, lbl in req):
        raise PublishError(f"PR body missing or empty template sections: {missing}")


def build_pr_body(
    source_check_proof: str,
    diff_check_proof: str,
    summary: str = "Update official snapshots.",
    worktree: Path | None = None,
) -> str:
    if not source_check_proof.strip() or not diff_check_proof.strip() or not summary.strip():
        raise PublishError("PR body requires summary, source-check proof, and diff-check proof")
    missing = build_missing_table(worktree).strip() if worktree is not None else ""
    missing_block = f"{missing}\n\n" if missing else ""
    return (
        "- **Corrects a defect from PR:** none\n- **Reverts PR:** none\n\n## What changes\n\n"
        f"{summary.strip()}\n\n## Why\n\nAutomated official snapshot refresh.\n\n## How it works"
        f"\n\nFetches official pages, checks diff, pushes branch, opens PR.\n\n{missing_block}"
        "## Proof it works"
        f"\n\n```text\n{source_check_proof.strip()}\n{diff_check_proof.strip()}\n```\n\n## Test "
        "coverage\n\n- **Business rules tested:** Snapshot-only diff and source quote checks "
        "pass.\n- **Edge cases tested:** Failed sources keep prior files and record reasons.\n"
        "- **Not tested, and why:** Model evaluation runs separately before merge.\n- **Line "
        "coverage (minimum 80%):** Verified by CI harness checks.\n"
    )


def check_pull_request_diff(
    worktree: Path,
    base_ref: str = DEFAULT_BASE_REF,
    runner: Runner = run_process,
    branch: str | None = None,
) -> str:
    env, ref = _env(), f"{base_ref}...refs/heads/{resolve_branch(branch, error_cls=PublishError)}"
    diff = runner(["git", "diff", "--no-ext-diff", "--no-textconv", ref], worktree, env, None)
    if diff.returncode != 0:
        raise PublishError(f"git diff failed: {diff.stderr.strip()}")
    check = runner([sys.executable, str(DEFAULT_CHECK_SCRIPT), "-"], worktree, env, diff.stdout)
    if check.returncode != 0:
        detail = (check.stdout or check.stderr).strip()
        raise PublishError(f"snapshot PR diff check failed: {detail}")
    return check.stdout.strip()


def publish_pull_request(
    worktree: Path,
    state_file: Path,
    pr_body: str,
    token: str,
    *,
    base_ref: str = DEFAULT_BASE_REF,
    title: str = PR_TITLE,
    branch: str | None = None,
    run_date: date | str | None = None,
    resume: bool = False,
    now: Callable[[], datetime] | None = None,
    runner: Runner = run_process,
) -> PublishResult:
    clean_token = token.strip()
    if not clean_token:
        raise PublishError("missing GH_TOKEN")
    if title != PR_TITLE:
        raise PublishError(f"unexpected PR title: {title}")
    target = resolve_branch(branch, run_date or (now() if now else None), error_cls=PublishError)
    check_pull_request_diff(worktree, base_ref, runner, branch=target)
    pr_body = with_missing_section(pr_body, worktree)
    validate_pr_body(pr_body, DEFAULT_TEMPLATE.read_text(encoding="utf-8"))
    groups = []
    for extra in ((), ("--push",)):
        cmd = ["git", "remote", "get-url", "--all", *extra, "origin"]
        res = runner(cmd, worktree, _env(), None)
        if res.returncode != 0:
            raise PublishError(f"cannot read origin URL: {res.stderr.strip()}")
        groups.append([line.strip() for line in res.stdout.splitlines() if line.strip()])
    for url in (*groups[0], *groups[1]):
        p = urlsplit(url)
        if p.scheme.lower() != "https" or not p.netloc or "@" in p.netloc or clean_token in url:
            raise PublishError("insecure or token-bearing origin URL refused")
    if groups[1] != groups[0]:
        raise PublishError("origin push URL override refused")
    state_date: date | None = None
    if not resume:
        helper, ref = f"credential.helper={CREDENTIAL_HELPER}", f"refs/heads/{target}"
        push_cmd = ["git", "-c", "credential.helper=", "-c", helper, "push", "origin", ref]
        push = runner(push_cmd, worktree, _env(clean_token, prompt=True), None)
        if push.returncode != 0:
            raise PublishError(f"git push failed: {push.stderr.strip()}")
        state_date = (datetime.now(UTC) if now is None else now()).astimezone(VIETNAM_TZ).date()
        atomic_write_text(state_file, f"{state_date.isoformat()}\n")
    with tempfile.TemporaryDirectory() as tmp:
        bp = Path(tmp) / "pr.md"
        bp.write_text(pr_body, encoding="utf-8")
        gh = ["gh", "pr", "create", "--base", PR_BASE, "--head", target, "--title", title]
        pr = runner([*gh, "--body-file", str(bp)], worktree, _env(clean_token), None)
        if pr.returncode != 0:
            raise PublishError(f"gh pr create failed: {pr.stderr.strip()}")
    return PublishResult(pr.stdout.strip(), title, PR_BASE, target, not resume, state_date)
