import runpy
from pathlib import Path
from types import SimpleNamespace
from typing import Any

S = SimpleNamespace(**runpy.run_path(str(Path(__file__).with_name("test_refresh_push_and_pr.py"))))
RefreshCase: Any = S.RefreshCase


class RefreshPublishPrValidationTests(RefreshCase):
    def test_snapshot_branch_diff_checked_when_head_differs(self):
        for mode, args in (("detach", ("--detach",)), ("other", ("-b", "other"))):
            work = self.make_repo(name=mode, rel="README.md")
            S.git(work, "checkout", *args, "origin/develop")
            self.commit_file(work, "data/snapshots/ca-dmv.md", "snapshot\n")
            self.assert_refused(work)

    def test_rejects_non_https_push_url_override_and_userinfo(self):
        non_https = ("HTTP://example.com/f.git", "ssh://git@example.com/f.git", "/srv/local.git")
        cases = (
            ("--push", "http://example.com/feliroo.git", S.NON_HTTPS),
            ("--push", "https://evil.example/f.git", S.OVR_ERR),
            *(("", u, S.NON_HTTPS) for u in non_https),
            *(("", u, err) for u, err in S.BAD_URLS),
        )
        for i, (flag, url, err) in enumerate(cases):
            work = self.make_repo(name=f"u{i}")
            S.git(work, "remote", "set-url", *([flag] if flag else []), "origin", url)
            self.assert_refused(work, err=err)

    def test_rejects_bad_additional_fetch_and_push_origin_urls(self):
        for i, (url, err) in enumerate(S.BAD_URLS):
            work = self.make_repo(name=f"af{i}")
            S.git(work, "remote", "set-url", "--add", "origin", url)
            self.assert_refused(work, err=err)
        for i, (url, err) in enumerate([*S.BAD_URLS, ("https://evil.example/f.git", S.OVR_ERR)]):
            work = self.make_repo(name=f"ap{i}")
            S.git(work, "remote", "set-url", "--push", "origin", S.ORIGIN_URL)
            S.git(work, "remote", "set-url", "--add", "--push", "origin", url)
            self.assert_refused(work, err=err)

    def test_subheadings_clear_label_and_do_not_fill_sections(self):
        work, old_lbl = self.make_repo("tpl"), "Snapshot-only diff and source quote checks pass."
        bads = [self.body.replace("Update official snapshots.", "### Details")]
        bads += [self.body.replace(old_lbl, s) for s in ("\n### Notes\nExtra.", "\n### Notes")]
        for bad in bads:
            self.assertFalse(self.check_template(bad, S.TPL)[0])
            self.assert_refused(work, body=bad)
        ok_sub = self.body.replace("Update official snapshots.", "### Details\n\nUpdated.")
        self.mod.validate_pr_body(ok_sub, S.TPL)
        self.assertTrue(self.check_template(ok_sub, S.TPL)[0])
