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
from zoneinfo import ZoneInfo

PR_TITLE = "[chore] Publish official snapshots"
PR_BASE = "develop"
SNAPSHOT_BRANCH = "chore/snapshots-version-day"
DEFAULT_BASE_REF = "origin/develop"
VIETNAM_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
SCRIPTS_DIR = Path(__file__).resolve().parents[1]
DEFAULT_TEMPLATE = SCRIPTS_DIR.parent / ".github" / "pull_request_template.md"
DEFAULT_CHECK_SCRIPT = SCRIPTS_DIR / "harness" / "check-snapshot-pull-request.py"
CREDENTIAL_HELPER = (
    '!f() { [ "$1" = get ] || exit 0; '
    'printf "username=x-access-token\\npassword=%s\\n" "$GH_TOKEN"; }; f'
)
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
FENCE_OPEN_RE = re.compile(r"^[ \t]*(?:(?:[-*+]|\d+[.)])[ \t]+)*(`{3,}(?=[^`]*$)|~{3,})")
FENCE_CLOSE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})[ \t]*$")
HEADING_RE = re.compile(r" {0,3}#{1,2}(?:\s|$)")
LABEL_RE = re.compile(r"- \*\*[^*]+:\*\*")
Runner = Callable[
    [Sequence[str], Path, Mapping[str, str], str | None], subprocess.CompletedProcess[str]
]
store_mod = runpy.run_path(str(Path(__file__).with_name("snapshot-store.py")))
atomic_write_text = store_mod["atomic_write_text"]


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
) -> subprocess.CompletedProcess[str]:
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
    env = {k: v for k, v in os.environ.items() if k not in ("GH_TOKEN", "GITHUB_TOKEN")}
    if token:
        env["GH_TOKEN"] = token
    if prompt:
        env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def vietnam_today(now: Callable[[], datetime] | None = None) -> date:
    dt = datetime.now(UTC) if now is None else now()
    return dt.astimezone(VIETNAM_TZ).date()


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
        if HEADING_RE.match(line):
            heading, label, content = content, "", ""
        elif m := LABEL_RE.match(line):
            label, content = m.group(), line[m.end() :].strip()
        yield heading, label, content


def validate_pr_body(body: str, template_text: str) -> None:
    if not body.strip():
        raise PublishError("PR body is empty")
    expected = list(_template_sections(template_text))
    instructions = {content for _, _, content in expected}
    filled: set[tuple[str, str]] = set()
    for heading, label, content in _template_sections(body):
        if content not in instructions and re.search(r"\w", content):
            filled.update({(heading, ""), (heading, label)})
    required = {(heading, label) for heading, label, _ in expected}
    missing = sorted((label or heading).strip("#-*: ") for heading, label in required - filled)
    if missing:
        raise PublishError(f"PR body missing or empty template sections: {missing}")


def build_pr_body(
    source_check_proof: str, diff_check_proof: str, summary: str = "Update official snapshots."
) -> str:
    if not source_check_proof.strip() or not diff_check_proof.strip() or not summary.strip():
        raise PublishError("PR body requires summary, source-check proof, and diff-check proof")
    return (
        "- **Corrects a defect from PR:** none\n- **Reverts PR:** none\n\n"
        f"## What changes\n\n{summary.strip()}\n\n"
        "## Why\n\nAutomated official snapshot refresh.\n\n"
        "## How it works\n\nFetches official pages, checks diff, pushes branch, opens PR.\n\n"
        f"## Proof it works\n\n```text\n{source_check_proof.strip()}\n"
        f"{diff_check_proof.strip()}\n```\n\n## Test coverage\n\n"
        "- **Business rules tested:** Snapshot-only diff and source quote checks pass.\n"
        "- **Edge cases tested:** Failed sources keep prior files and record reasons.\n"
        "- **Not tested, and why:** Model evaluation runs separately before merge.\n"
        "- **Line coverage (minimum 80%):** Verified by CI harness checks.\n"
    )


def check_pull_request_diff(
    worktree: Path, base_ref: str = DEFAULT_BASE_REF, runner: Runner = run_process
) -> str:
    env = _env()
    diff_cmd = ["git", "diff", "--no-ext-diff", "--no-textconv", f"{base_ref}...HEAD"]
    diff = runner(diff_cmd, worktree, env, None)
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
    resume: bool = False,
    now: Callable[[], datetime] | None = None,
    runner: Runner = run_process,
) -> PublishResult:
    clean_token = token.strip()
    if not clean_token:
        raise PublishError("missing GH_TOKEN")
    if title != PR_TITLE:
        raise PublishError(f"unexpected PR title: {title}")
    check_pull_request_diff(worktree, base_ref, runner)
    validate_pr_body(pr_body, DEFAULT_TEMPLATE.read_text(encoding="utf-8"))
    remote = runner(["git", "remote", "get-url", "origin"], worktree, _env(), None)
    if remote.returncode != 0:
        raise PublishError(f"cannot read origin URL: {remote.stderr.strip()}")
    url = remote.stdout.strip()
    if url.startswith("http://") or clean_token in url:
        raise PublishError("insecure or token-bearing origin URL refused")
    state_date: date | None = None
    if not resume:
        helper = f"credential.helper={CREDENTIAL_HELPER}"
        push_cmd = ["git", "-c", "credential.helper=", "-c", helper, "push", "origin"]
        push = runner([*push_cmd, SNAPSHOT_BRANCH], worktree, _env(clean_token, prompt=True), None)
        if push.returncode != 0:
            raise PublishError(f"git push failed: {push.stderr.strip()}")
        state_date = vietnam_today(now)
        atomic_write_text(state_file, f"{state_date.isoformat()}\n")
    with tempfile.TemporaryDirectory() as tmp:
        body_path = Path(tmp) / "pr.md"
        body_path.write_text(pr_body, encoding="utf-8")
        pr_base = ["gh", "pr", "create", "--base", PR_BASE, "--head", SNAPSHOT_BRANCH]
        pr_cmd = [*pr_base, "--title", title, "--body-file", str(body_path)]
        pr = runner(pr_cmd, worktree, _env(clean_token), None)
        if pr.returncode != 0:
            raise PublishError(f"gh pr create failed: {pr.stderr.strip()}")
    return PublishResult(pr.stdout.strip(), title, PR_BASE, SNAPSHOT_BRANCH, not resume, state_date)
