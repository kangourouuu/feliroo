import runpy
from pathlib import Path
from types import SimpleNamespace
from typing import Any

S = SimpleNamespace(**runpy.run_path(str(Path(__file__).with_name("test_refresh_push_and_pr.py"))))
RefreshCase: Any = S.RefreshCase


class RefreshPublishPrValidationTests(RefreshCase):
    def assert_refused(self, work: Path, body: str | None = None) -> None:
        runner, calls = self.make_runner(S.OK)
        self.assert_fails(work, runner, body=self.body if body is None else body)
        self.assertFalse(S.has_push(calls) or any(c["cmd"][0] == "gh" for c in calls))
        self.assertFalse(self.state_file.exists())

    def test_snapshot_branch_diff_checked_when_head_differs(self):
        rel = "data/snapshots/ca-dmv.md"
        for mode, args in (("detach", ("--detach",)), ("other", ("-b", "other"))):
            work = self.make_repo(name=mode, rel="README.md")
            S.git(work, "checkout", *args, "origin/develop")
            (work / rel).parent.mkdir(parents=True, exist_ok=True)
            (work / rel).write_text("snapshot\n", encoding="utf-8")
            S.git(work, "add", rel)
            S.git(work, "commit", "-m", "[chore] Snapshot on head")
            self.assert_refused(work)

    def test_rejects_non_https_push_url_override_and_userinfo(self):
        secret = f"https://user:{'other-secret'}@example.com/feliroo.git"
        push_urls = ("http://example.com/feliroo.git", "https://other.example.com/feliroo.git")
        for i, url in enumerate(push_urls):
            work = self.make_repo(name=f"p{i}")
            S.git(work, "remote", "set-url", "--push", "origin", url)
            self.assert_refused(work)
        urls = ["HTTP://example.com/feliroo.git", "ssh://git@example.com/feliroo.git"]
        urls += [secret, "/tmp/local-origin.git"]
        for i, url in enumerate(urls):
            work = self.make_repo(name=f"u{i}")
            S.git(work, "remote", "set-url", "origin", url)
            self.assert_refused(work)

    def test_subheadings_clear_label_and_do_not_fill_sections(self):
        tpl = S.TEMPLATE_PATH.read_text(encoding="utf-8")
        work, old_lbl = self.make_repo("tpl"), "Snapshot-only diff and source quote checks pass."
        bads = [self.body.replace("Update official snapshots.", "### Details")]
        bads.append(self.body.replace(old_lbl, "\n### Notes\nExtra."))
        bads.append(self.body.replace(old_lbl, "\n### Notes"))
        for bad in bads:
            self.assertFalse(self.check_template(bad, tpl)[0])
            self.assert_refused(work, body=bad)
        ok_sub = self.body.replace("Update official snapshots.", "### Details\n\nUpdated.")
        self.mod.validate_pr_body(ok_sub, tpl)
        self.assertTrue(self.check_template(ok_sub, tpl)[0])
