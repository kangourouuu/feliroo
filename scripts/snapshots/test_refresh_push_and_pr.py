import runpy
import subprocess  # nosec B404
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

SNAPSHOTS = Path(__file__).resolve().parent
REPO_ROOT = SNAPSHOTS.parents[1]
TEMPLATE_PATH = REPO_ROOT / ".github" / "pull_request_template.md"
URL = "https://example.test/pr/1"
OK = [(0, f"{URL}\n", "")]
UTC_EVE = datetime(2026, 12, 28, 18, 30, tzinfo=UTC)


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(  # nosec B603, B607
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=True
    ).stdout.strip()


def has_push(calls: list[dict[str, Any]]) -> bool:
    return any(c["cmd"][0] == "git" and "push" in c["cmd"] for c in calls)


class RefreshPushAndPrTests(unittest.TestCase):
    mod: Any
    check_template: Any

    @classmethod
    def setUpClass(cls):
        cls.mod = SimpleNamespace(**runpy.run_path(str(SNAPSHOTS / "refresh-publish-pr.py")))
        gate = str(REPO_ROOT / "scripts" / "harness" / "check-merge-gates.py")
        cls.check_template = staticmethod(runpy.run_path(gate)["check_template"])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state_file = self.root / "last-publish-date"
        self.body = self.mod.build_pr_body("check-sources: ok", "ok: 1 snapshot file(s) changed")

    def make_repo(self, name="r", rel="data/snapshots/ca-dmv.md", commit=True) -> Path:
        base = self.root / name
        base.mkdir()
        origin, work = base / "origin.git", base / "worktree"
        git(base, "init", "--bare", "--initial-branch=develop", str(origin))
        git(base, "clone", str(origin), str(work))
        (work / "README.md").write_text("seed\n", encoding="utf-8")
        git(work, "config", "user.name", "T")
        git(work, "config", "user.email", "t@e.com")
        git(work, "add", "README.md")
        git(work, "commit", "-m", "[chore] Seed")
        git(work, "push", "origin", "develop")
        git(work, "checkout", "-b", "chore/snapshots-version-day")
        if commit:
            target = work / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("snapshot body\n", encoding="utf-8")
            git(work, "add", rel)
            git(work, "commit", "-m", "[chore] Refresh official snapshots")
        return work

    def make_runner(self, gh_results: list[tuple[int, str, str]], *, fail_push: bool = False):
        calls, queue = [], list(gh_results)

        def runner(cmd, cwd, env, input_text=None):
            idx = cmd.index("--body-file") + 1 if "--body-file" in cmd else -1
            body = Path(cmd[idx]).read_text(encoding="utf-8") if idx > 0 else None
            st = self.state_file.exists()
            calls.append({"cmd": list(cmd), "env": dict(env), "body": body, "state": st})
            if cmd[0] == "gh":
                return subprocess.CompletedProcess(cmd, *queue.pop(0))
            if fail_push and cmd[0] == "git" and "push" in cmd:
                return subprocess.CompletedProcess(cmd, 1, "", "rejected")
            return self.mod.run_process(cmd, cwd, env=env, input_text=input_text)

        return runner, calls

    def call(self, work: Path, runner: Any, **kw: Any) -> Any:
        b, tok = kw.pop("body", self.body), kw.pop("token", "tok-val")
        return self.mod.publish_pull_request(work, self.state_file, b, tok, runner=runner, **kw)

    def assert_fails(self, work: Path, runner: Any, **kw: Any) -> None:
        with self.assertRaises(self.mod.PublishError):
            self.call(work, runner, **kw)

    def test_title_is_publish_snapshots(self):
        work = self.make_repo()
        runner, calls = self.make_runner(OK)
        self.assertEqual(self.call(work, runner).title, "[chore] Publish official snapshots")
        gh_cmd = next(c["cmd"] for c in calls if c["cmd"][0] == "gh")
        self.assertEqual(gh_cmd[gh_cmd.index("--title") + 1], "[chore] Publish official snapshots")
        self.assert_fails(work, runner, title="Bad")

    def test_empty_pr_body_refused_before_push(self):
        work, b = self.make_repo(), self.body
        proof = "check-sources: ok\nok: 1 snapshot file(s) changed"
        instr = (
            "Commands you ran and their real output. "
            "Include the failing test run from before the change."
        )
        b0 = b.replace("Automated official snapshot refresh.", "")
        for bad in (
            "",
            b.replace("## Why", "## X"),
            b.replace("- **Reverts PR:** none", "- **Reverts PR:**"),
            b.replace(f"```text\n{proof}\n```", instr),
            b0.replace(proof, f"## Why\n{proof}"),
        ):
            runner, calls = self.make_runner(OK)
            self.assert_fails(work, runner, body=bad)
            self.assertFalse(has_push(calls) or any(c["cmd"][0] == "gh" for c in calls))
            self.assertFalse(self.state_file.exists())

    def test_pr_body_fills_every_template_section(self):
        tpl = TEMPLATE_PATH.read_text(encoding="utf-8")
        self.mod.validate_pr_body(self.body, tpl)
        self.assertEqual(self.check_template(self.body, tpl), (True, "every section is filled"))
        for args in (("", "ok", "s"), ("ok", "", "s"), ("ok", "ok", " ")):
            with self.assertRaises(self.mod.PublishError):
                self.mod.build_pr_body(*args)

    def test_pull_request_base_is_develop(self):
        work = self.make_repo()
        runner, calls = self.make_runner(OK)
        self.assertEqual(self.call(work, runner).base, "develop")
        gh = next(c for c in calls if c["cmd"][0] == "gh")
        push = next(c for c in calls if c["cmd"][0] == "git" and "push" in c["cmd"])
        diff = next(c for c in calls if c["cmd"][0] == "git" and "diff" in c["cmd"])
        head = ["gh", "pr", "create", "--base", "develop", "--head", "chore/snapshots-version-day"]
        self.assertEqual((gh["cmd"][:7], gh["body"]), (head, self.body))
        self.assertFalse(Path(gh["cmd"][gh["cmd"].index("--body-file") + 1]).exists())
        self.assertEqual((gh["env"].get("GH_TOKEN"), push["env"].get("GH_TOKEN")), ("tok-val",) * 2)
        self.assertEqual(push["env"].get("GIT_TERMINAL_PROMPT"), "0")
        self.assertNotIn("GH_TOKEN", diff["env"])
        self.assertTrue(all("tok-val" not in a for c in calls for a in c["cmd"]))
        self.assertTrue(any("credential.helper=" in a and "$GH_TOKEN" in a for a in push["cmd"]))

    def test_push_refused_when_pull_request_check_fails(self):
        cases = (
            ("README.md", True, "origin/develop"),
            ("data/snapshots/ca-dmv.md", False, "origin/develop"),
            ("data/snapshots/ca-dmv.md", True, "origin/missing"),
        )
        for i, (rel, do_commit, base_ref) in enumerate(cases):
            work = self.make_repo(name=f"b{i}", rel=rel, commit=do_commit)
            runner, calls = self.make_runner(OK)
            self.assert_fails(work, runner, base_ref=base_ref)
            self.assertFalse(has_push(calls) or self.state_file.exists())

    def test_push_failure_leaves_state_unchanged(self):
        work = self.make_repo()
        self.state_file.write_text("2026-12-20\n", encoding="utf-8")
        runner, calls = self.make_runner([], fail_push=True)
        for tok in ("tok-val", "", "  "):
            self.assert_fails(work, runner, token=tok)
        for url in ("http://example.com/feliroo.git", "https://tok-val@example.com/f.git"):
            git(work, "remote", "set-url", "origin", url)
            self.assert_fails(work, runner)
        git(work, "remote", "remove", "origin")
        self.assert_fails(work, runner)
        self.assertEqual(self.state_file.read_text(encoding="utf-8"), "2026-12-20\n")
        self.assertFalse(any(c["cmd"][0] == "gh" for c in calls))

    def test_state_written_only_after_push_succeeds(self):
        work = self.make_repo()
        runner, calls = self.make_runner(OK * 2)
        res = self.call(work, runner, now=lambda: UTC_EVE)
        push = next(c for c in calls if c["cmd"][0] == "git" and "push" in c["cmd"])
        self.assertFalse(push["state"])
        saved = (self.state_file.read_text(encoding="utf-8"), res.state_date.isoformat())
        self.assertEqual(saved, ("2026-12-29\n", "2026-12-29"))
        heads = git(work, "ls-remote", "--heads", "origin", "chore/snapshots-version-day")
        self.assertIn(git(work, "rev-parse", "HEAD"), heads)
        expected = datetime.now(UTC).astimezone(ZoneInfo("Asia/Ho_Chi_Minh")).date()
        self.assertEqual(self.call(work, runner).state_date, expected)

    def test_failure_after_push_is_resumed_next_run(self):
        work = self.make_repo()
        runner, calls = self.make_runner([(1, "", "gh timeout"), *OK])
        self.assert_fails(work, runner, now=lambda: UTC_EVE)
        self.assertEqual(self.state_file.read_text(encoding="utf-8"), "2026-12-29\n")
        calls.clear()
        res = self.call(work, runner, resume=True, now=lambda: datetime(2026, 12, 30, tzinfo=UTC))
        self.assertEqual((res.pr_url, res.pushed, res.state_date), (URL, False, None))
        self.assertFalse(has_push(calls))
        self.assertEqual(self.state_file.read_text(encoding="utf-8"), "2026-12-29\n")

    def test_script_stops_after_opening_pull_request_and_never_merges(self):
        work = self.make_repo()
        runner, calls = self.make_runner(OK)
        self.assertEqual(self.call(work, runner).pr_url, URL)
        gh_calls = [c["cmd"] for c in calls if c["cmd"][0] == "gh"]
        self.assertEqual((len(gh_calls), gh_calls[0][:3]), (1, ["gh", "pr", "create"]))
        self.assertFalse(any("merge" in c["cmd"] or "review" in c["cmd"] for c in calls))
