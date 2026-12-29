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
        bad = (*S.BAD_URLS, "HTTP://x/f", "ssh://git@x/f", "/srv/local")
        cases = [("--push", "http://x/f", S.URL_ERR), ("--push", "https://evil.test/f", S.OVR_ERR)]
        for i, (flag, url, err) in enumerate([*cases, *(("", u, S.URL_ERR) for u in bad)]):
            work = self.make_repo(name=f"u{i}")
            S.git(work, "remote", "set-url", *([flag] if flag else []), "origin", url)
            self.assert_refused(work, err=err)

    def test_rejects_bad_additional_fetch_and_push_origin_urls(self):
        for i, url in enumerate(S.BAD_URLS):
            work = self.make_repo(name=f"af{i}")
            S.git(work, "remote", "set-url", "--add", "origin", url)
            self.assert_refused(work, err=S.URL_ERR)
        for i, url in enumerate([*S.BAD_URLS, "https://evil.example/f.git"]):
            work = self.make_repo(name=f"ap{i}")
            S.git(work, "remote", "set-url", "--push", "origin", S.ORIGIN_URL)
            S.git(work, "remote", "set-url", "--add", "--push", "origin", url)
            self.assert_refused(work, err=S.OVR_ERR if i == len(S.BAD_URLS) else S.URL_ERR)

    def test_subheadings_clear_label_and_do_not_fill_sections(self):
        work, lbl = self.make_repo("tpl"), "Snapshot-only diff and source quote checks pass."
        b0 = self.body.replace("Update official snapshots.", "### Details")
        for bad in (b0, *(self.body.replace(lbl, s) for s in ("\n### Notes\nX.", "\n### Notes"))):
            self.assertFalse(self.check_template(bad, S.TPL)[0])
            self.assert_refused(work, body=bad)
        ok_sub = self.body.replace("Update official snapshots.", "### Details\n\nUpdated.")
        self.mod.validate_pr_body(ok_sub, S.TPL)
        self.assertTrue(self.check_template(ok_sub, S.TPL)[0])
