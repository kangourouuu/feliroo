import re
import runpy
import subprocess  # nosec B404
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
TPL = (REPO_ROOT / ".github" / "pull_request_template.md").read_text(encoding="utf-8")
URL, OK = "https://example.test/pr/1", [(0, "https://example.test/pr/1\n", "")]
SNAPSHOT_BRANCH, ORIGIN_URL = "chore/snapshots-version-day", "https://example.com/feliroo.git"
UTC_EVE = datetime(2026, 12, 28, 18, 30, tzinfo=UTC)
NON_HTTPS, NO_NETLOC = "non-HTTPS origin URL refused", "origin URL missing netloc"
CREDS_ERR = "origin URL with embedded credentials refused"
TOK_ERR, OVR_ERR = "token-bearing origin URL refused", "origin push URL override refused"
BAD_URLS = (
    ("http://evil.example/feliroo.git", NON_HTTPS),
    ("https:///feliroo.git", NO_NETLOC),
    (f"https://u:{'other-secret'}@evil.example/f.git", CREDS_ERR),
    ("https://evil.example/tok-val/feliroo.git", TOK_ERR),
)


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(  # nosec B603, B607
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=True
    ).stdout.strip()


def has_push(calls: list[dict[str, Any]]) -> bool:
    return any(c["cmd"][0] == "git" and "push" in c["cmd"] for c in calls)


class RefreshCase(unittest.TestCase):
    mod = SimpleNamespace(**runpy.run_path(str(Path(__file__).with_name("refresh-publish-pr.py"))))
    gate = str(REPO_ROOT / "scripts/harness/check-merge-gates.py")
    check_template = staticmethod(runpy.run_path(gate)["check_template"])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state_file = self.root / "last-publish-date"
        self.body = self.mod.build_pr_body("check-sources: ok", "ok: 1 snapshot file(s) changed")

    def commit_file(self, w: Path, rel: str, text: str = "snapshot body\n") -> None:
        (w / rel).parent.mkdir(parents=True, exist_ok=True)
        (w / rel).write_text(text, encoding="utf-8")
        git(w, "add", rel)
        git(w, "commit", "-m", f"[chore] Update {rel}")

    def make_repo(self, name="r", rel="data/snapshots/ca-dmv.md", commit=True) -> Path:
        w = self.root / name / "worktree"
        w.mkdir(parents=True)
        cmds = ("init|-b|develop", "config|user.name|T", "config|user.email|t@e")
        cmds += ("commit|--allow-empty|-m|Seed", "update-ref|refs/remotes/origin/develop|HEAD")
        for c in (*cmds, f"remote|add|origin|{ORIGIN_URL}", f"checkout|-b|{SNAPSHOT_BRANCH}"):
            git(w, *c.split("|"))
        if commit:
            self.commit_file(w, rel)
        return w

    def make_runner(self, gh_results: list[tuple[int, str, str]], *, fail_push: bool = False):
        calls, queue, cp = [], list(gh_results), subprocess.CompletedProcess

        def runner(cmd, cwd, env, input_text=None):
            bf = cmd[cmd.index("--body-file") + 1] if "--body-file" in cmd else ""
            body = Path(bf).read_text(encoding="utf-8") if bf else None
            st = self.state_file.exists()
            calls.append({"cmd": list(cmd), "env": dict(env), "body": body, "state": st})
            if cmd[0] == "gh":
                return cp(cmd, *queue.pop(0))
            if cmd[0] == "git" and "push" in cmd:
                bare = cwd.parent / "origin.git"
                if fail_push or not bare.exists():
                    return cp(cmd, int(fail_push), "", "rejected" * fail_push)
                cmd = [str(bare) if a == "origin" else a for a in cmd]
            return self.mod.run_process(cmd, cwd, env=env, input_text=input_text)

        return runner, calls

    def call(self, work: Path, runner: Any, **kw: Any) -> Any:
        b, tok = kw.pop("body", self.body), kw.pop("token", "tok-val")
        return self.mod.publish_pull_request(work, self.state_file, b, tok, runner=runner, **kw)

    def assert_fails(self, work: Path, runner: Any, err: str = "", **kw: Any) -> None:
        pat = f"^{re.escape(err)}" if err else ""
        with self.assertRaisesRegex(self.mod.PublishError, pat):
            self.call(work, runner, **kw)

    def assert_refused(self, work: Path, body: str | None = None, err: str = "", **kw: Any) -> None:
        runner, calls = self.make_runner(OK)
        self.assert_fails(work, runner, err=err, body=self.body if body is None else body, **kw)
        self.assertFalse(has_push(calls) or any(c["cmd"][0] == "gh" for c in calls))
        self.assertFalse(self.state_file.exists())


class RefreshPushAndPrTests(RefreshCase):
    def test_title_is_publish_snapshots(self):
        work, (runner, calls) = self.make_repo(), self.make_runner(OK)
        self.assertEqual(self.call(work, runner).title, "[chore] Publish official snapshots")
        gh = next(c["cmd"] for c in calls if c["cmd"][0] == "gh")
        self.assertEqual(gh[gh.index("--title") + 1], "[chore] Publish official snapshots")
        self.assert_fails(work, runner, title="Bad")

    def test_empty_pr_body_refused_before_push(self):
        work, b = self.make_repo(), self.body
        p, i = "check-sources: ok\nok: 1 snapshot file(s) changed", TPL.splitlines()[13]
        b0 = b.replace("Automated official snapshot refresh.", "")
        bads = ["", b.replace("## Why", "## X"), b.replace(" none\n", "\n")]
        for bad in [*bads, b.replace(f"```text\n{p}\n```", i), b0.replace(p, f"## Why\n{p}")]:
            self.assert_refused(work, body=bad)

    def test_pr_body_fills_every_template_section(self):
        self.mod.validate_pr_body(self.body, TPL)
        self.assertEqual(self.check_template(self.body, TPL), (True, "every section is filled"))
        for args in (("", "ok", "s"), ("ok", "", "s"), ("ok", "ok", " ")):
            self.assertRaises(self.mod.PublishError, self.mod.build_pr_body, *args)

    def test_pull_request_base_is_develop(self):
        work, (runner, calls) = self.make_repo(), self.make_runner(OK)
        res = self.call(work, runner)
        gh, push, diff = (next(c for c in calls if k in c["cmd"]) for k in ("gh", "push", "diff"))
        head = ["gh", "pr", "create", "--base", "develop", "--head", SNAPSHOT_BRANCH]
        self.assertEqual((res.base, gh["cmd"][:7], gh["body"]), ("develop", head, self.body))
        self.assertFalse(Path(gh["cmd"][gh["cmd"].index("--body-file") + 1]).exists())
        ge, pe = gh["env"], push["env"]
        self.assertEqual((ge.get("GH_TOKEN"), pe.get("GH_TOKEN")), ("tok-val",) * 2)
        self.assertEqual((pe.get("GIT_TERMINAL_PROMPT"), "GH_TOKEN" in diff["env"]), ("0", False))
        self.assertFalse(any("tok-val" in a for c in calls for a in c["cmd"]))
        self.assertTrue(any("credential.helper=" in a and "$GH_TOKEN" in a for a in push["cmd"]))

    def test_push_refused_when_pull_request_check_fails(self):
        s, d = "data/snapshots/ca-dmv.md", "origin/develop"
        for i, (r, cm, ref) in enumerate((("README.md", 1, d), (s, 0, d), (s, 1, "origin/x"))):
            self.assert_refused(self.make_repo(f"b{i}", r, cm), base_ref=ref)

    def test_push_failure_leaves_state_unchanged(self):
        work = self.make_repo()
        self.state_file.write_text("2026-12-20\n", encoding="utf-8")
        fr, fc = self.make_runner([], fail_push=True)
        self.assert_fails(work, fr, err="git push failed:")
        runner, calls = self.make_runner([])
        for tok in ("", "  "):
            self.assert_fails(work, runner, err="missing GH_TOKEN", token=tok)
        for u, err in (*BAD_URLS, ("", "cannot read origin URL:")):
            git(work, "remote", *(["set-url", "origin", u] if u else ["remove", "origin"]))
            self.assert_fails(work, runner, err=err)
        self.assertTrue(has_push(fc) and not has_push(calls))
        self.assertEqual(self.state_file.read_text("utf-8"), "2026-12-20\n")

    def test_state_written_only_after_push_succeeds(self):
        work, (runner, calls) = self.make_repo(), self.make_runner(OK * 2)
        bare = str(work.parent / "origin.git")
        git(work.parent, "init", "--bare", "--initial-branch=develop", bare)
        res = self.call(work, runner, now=lambda: UTC_EVE)
        self.assertFalse(next(c for c in calls if "push" in c["cmd"])["state"])
        saved = self.state_file.read_text("utf-8")
        self.assertEqual((saved, res.state_date.isoformat()), ("2026-12-29\n", "2026-12-29"))
        heads = git(work, "ls-remote", "--heads", bare, SNAPSHOT_BRANCH)
        self.assertIn(git(work, "rev-parse", "HEAD"), heads)
        today = datetime.now(UTC).astimezone(self.mod.VIETNAM_TZ).date()
        self.assertEqual(self.call(work, runner).state_date, today)

    def test_failure_after_push_is_resumed_next_run(self):
        work, (runner, calls) = self.make_repo(), self.make_runner([(1, "", "gh timeout"), *OK])
        self.assert_fails(work, runner, now=lambda: UTC_EVE)
        self.assertEqual(self.state_file.read_text("utf-8"), "2026-12-29\n")
        calls.clear()
        res = self.call(work, runner, resume=True, now=lambda: datetime(2026, 12, 30, tzinfo=UTC))
        self.assertEqual((res.pr_url, res.pushed, res.state_date), (URL, False, None))
        self.assertFalse(has_push(calls))
        self.assertEqual(self.state_file.read_text("utf-8"), "2026-12-29\n")

    def test_script_stops_after_opening_pull_request_and_never_merges(self):
        work, (runner, calls) = self.make_repo(), self.make_runner(OK)
        self.assertEqual(self.call(work, runner).pr_url, URL)
        gh = [c["cmd"] for c in calls if c["cmd"][0] == "gh"]
        self.assertEqual((len(gh), gh[0][:3]), (1, ["gh", "pr", "create"]))
        self.assertFalse(any("merge" in c["cmd"] or "review" in c["cmd"] for c in calls))
