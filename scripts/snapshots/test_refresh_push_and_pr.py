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
URL, OK = "https://example.test/pr/1", [(0, "https://example.test/pr/1\n", "")]
SNAPSHOT_BRANCH = "chore/snapshots-version-day"
UTC_EVE = datetime(2026, 12, 28, 18, 30, tzinfo=UTC)


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(  # nosec B603, B607
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=True
    ).stdout.strip()


def has_push(calls: list[dict[str, Any]]) -> bool:
    return any(c["cmd"][0] == "git" and "push" in c["cmd"] for c in calls)


class RefreshCase(unittest.TestCase):
    mod: Any
    check_template: Any

    @classmethod
    def setUpClass(cls):
        cls.mod = SimpleNamespace(**runpy.run_path(str(SNAPSHOTS / "refresh-publish-pr.py")))
        gate = REPO_ROOT / "scripts/harness/check-merge-gates.py"
        cls.check_template = staticmethod(runpy.run_path(str(gate))["check_template"])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state_file = self.root / "last-publish-date"
        self.body = self.mod.build_pr_body("check-sources: ok", "ok: 1 snapshot file(s) changed")

    def make_repo(self, name="r", rel="data/snapshots/ca-dmv.md", commit=True) -> Path:
        origin, work = self.root / name / "origin.git", self.root / name / "worktree"
        git(self.root, "init", "--bare", "--initial-branch=develop", str(origin))
        git(self.root, "clone", str(origin), str(work))
        (work / "README.md").write_text("seed\n", encoding="utf-8")
        cmds = ["config|user.name|T", "config|user.email|t@e", "add|README.md"]
        cmds += ["commit|-m|[chore] Seed", "push|origin|develop", f"checkout|-b|{SNAPSHOT_BRANCH}"]
        cmds.append("remote|set-url|origin|https://example.com/feliroo.git")
        for c in cmds:
            git(work, *c.split("|"))
        if commit:
            (work / rel).parent.mkdir(parents=True, exist_ok=True)
            (work / rel).write_text("snapshot body\n", encoding="utf-8")
            git(work, "add", rel)
            git(work, "commit", "-m", "[chore] Refresh official snapshots")
        return work

    def make_runner(self, gh_results: list[tuple[int, str, str]], *, fail_push: bool = False):
        calls, queue = [], list(gh_results)

        def runner(cmd, cwd, env, input_text=None):
            bf = cmd[cmd.index("--body-file") + 1] if "--body-file" in cmd else ""
            body = Path(bf).read_text(encoding="utf-8") if bf else None
            st = self.state_file.exists()
            calls.append({"cmd": list(cmd), "env": dict(env), "body": body, "state": st})
            if cmd[0] == "gh":
                return subprocess.CompletedProcess(cmd, *queue.pop(0))
            if cmd[0] == "git" and "push" in cmd:
                if fail_push:
                    return subprocess.CompletedProcess(cmd, 1, "", "rejected")
                cmd = [str(cwd.parent / "origin.git") if a == "origin" else a for a in cmd]
            return self.mod.run_process(cmd, cwd, env=env, input_text=input_text)

        return runner, calls

    def call(self, work: Path, runner: Any, **kw: Any) -> Any:
        b, tok = kw.pop("body", self.body), kw.pop("token", "tok-val")
        return self.mod.publish_pull_request(work, self.state_file, b, tok, runner=runner, **kw)

    def assert_fails(self, work: Path, runner: Any, **kw: Any) -> None:
        with self.assertRaises(self.mod.PublishError):
            self.call(work, runner, **kw)


class RefreshPushAndPrTests(RefreshCase):
    def test_title_is_publish_snapshots(self):
        work, (runner, calls) = self.make_repo(), self.make_runner(OK)
        self.assertEqual(self.call(work, runner).title, "[chore] Publish official snapshots")
        gh = next(c["cmd"] for c in calls if c["cmd"][0] == "gh")
        self.assertEqual(gh[gh.index("--title") + 1], "[chore] Publish official snapshots")
        self.assert_fails(work, runner, title="Bad")

    def test_empty_pr_body_refused_before_push(self):
        work, b = self.make_repo(), self.body
        p = "check-sources: ok\nok: 1 snapshot file(s) changed"
        i = "Commands you ran and their real output. "
        i += "Include the failing test run from before the change."
        b0 = b.replace("Automated official snapshot refresh.", "")
        bads = ["", b.replace("## Why", "## X"), b.replace(" none\n", "\n")]
        bads += [b.replace(f"```text\n{p}\n```", i), b0.replace(p, f"## Why\n{p}")]
        for bad in bads:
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
        work, (runner, calls) = self.make_repo(), self.make_runner(OK)
        self.assertEqual(self.call(work, runner).base, "develop")
        gh = next(c for c in calls if c["cmd"][0] == "gh")
        push, diff = (next(c for c in calls if k in c["cmd"]) for k in ("push", "diff"))
        bf = Path(gh["cmd"][gh["cmd"].index("--body-file") + 1]).exists()
        head = ["gh", "pr", "create", "--base", "develop", "--head", SNAPSHOT_BRANCH]
        self.assertEqual((gh["cmd"][:7], gh["body"], bf), (head, self.body, False))
        self.assertEqual((gh["env"].get("GH_TOKEN"), push["env"].get("GH_TOKEN")), ("tok-val",) * 2)
        self.assertEqual(push["env"].get("GIT_TERMINAL_PROMPT"), "0")
        self.assertNotIn("GH_TOKEN", diff["env"])
        self.assertTrue(all("tok-val" not in a for c in calls for a in c["cmd"]))
        self.assertTrue(any("credential.helper=" in a and "$GH_TOKEN" in a for a in push["cmd"]))

    def test_push_refused_when_pull_request_check_fails(self):
        cases = [("README.md", True, "origin/develop")]
        cases.append(("data/snapshots/ca-dmv.md", False, "origin/develop"))
        cases.append(("data/snapshots/ca-dmv.md", True, "origin/missing"))
        for i, (r, cm, ref) in enumerate(cases):
            work, (runner, calls) = self.make_repo(f"b{i}", r, cm), self.make_runner(OK)
            self.assert_fails(work, runner, base_ref=ref)
            self.assertFalse(has_push(calls) or self.state_file.exists())

    def test_push_failure_leaves_state_unchanged(self):
        work = self.make_repo()
        self.state_file.write_text("2026-12-20\n", encoding="utf-8")
        fr, fc = self.make_runner([], fail_push=True)
        self.assert_fails(work, fr, token="tok-val")
        runner, calls = self.make_runner([])
        for tok in ("", "  "):
            self.assert_fails(work, runner, token=tok)
        for u in ("http://example.com/feliroo.git", "https://tok-val@example.com/f.git"):
            git(work, "remote", "set-url", "origin", u)
            self.assert_fails(work, runner)
        git(work, "remote", "remove", "origin")
        self.assert_fails(work, runner)
        self.assertTrue(has_push(fc) and not has_push(calls))
        self.assertFalse(any(c["cmd"][0] == "gh" for c in calls + fc))
        self.assertEqual(self.state_file.read_text(encoding="utf-8"), "2026-12-20\n")

    def test_state_written_only_after_push_succeeds(self):
        work, (runner, calls) = self.make_repo(), self.make_runner(OK * 2)
        res = self.call(work, runner, now=lambda: UTC_EVE)
        self.assertFalse(next(c for c in calls if "push" in c["cmd"])["state"])
        saved = self.state_file.read_text(encoding="utf-8")
        self.assertEqual((saved, res.state_date.isoformat()), ("2026-12-29\n", "2026-12-29"))
        bare = str(work.parent / "origin.git")
        heads = git(work, "ls-remote", "--heads", bare, SNAPSHOT_BRANCH)
        self.assertIn(git(work, "rev-parse", "HEAD"), heads)
        tz_today = datetime.now(UTC).astimezone(ZoneInfo("Asia/Ho_Chi_Minh")).date()
        self.assertEqual(self.call(work, runner).state_date, tz_today)

    def test_failure_after_push_is_resumed_next_run(self):
        work, (runner, calls) = self.make_repo(), self.make_runner([(1, "", "gh timeout"), *OK])
        self.assert_fails(work, runner, now=lambda: UTC_EVE)
        self.assertEqual(self.state_file.read_text(encoding="utf-8"), "2026-12-29\n")
        calls.clear()
        res = self.call(work, runner, resume=True, now=lambda: datetime(2026, 12, 30, tzinfo=UTC))
        self.assertEqual((res.pr_url, res.pushed, res.state_date), (URL, False, None))
        self.assertFalse(has_push(calls))
        self.assertEqual(self.state_file.read_text(encoding="utf-8"), "2026-12-29\n")

    def test_script_stops_after_opening_pull_request_and_never_merges(self):
        work, (runner, calls) = self.make_repo(), self.make_runner(OK)
        self.assertEqual(self.call(work, runner).pr_url, URL)
        gh = [c["cmd"] for c in calls if c["cmd"][0] == "gh"]
        self.assertEqual((len(gh), gh[0][:3]), (1, ["gh", "pr", "create"]))
        self.assertFalse(any("merge" in c["cmd"] or "review" in c["cmd"] for c in calls))
