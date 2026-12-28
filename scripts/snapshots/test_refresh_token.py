import io
import os
import runpy
import stat
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

MOD_PATH = Path(__file__).resolve().with_name("refresh-token-and-env.py")


def fake_stat(mode, uid=0):
    return os.stat_result((mode, 0, 0, 1, uid, 0, 16, 0, 0, 0))


def reg_lstat(mode=0o600):
    return lambda _: fake_stat(stat.S_IFREG | mode)


class RefreshTokenTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.repo, self.outside = self.root / "repo", self.root / "etc"
        self.repo.mkdir()
        self.outside.mkdir()
        self.token_file = self.outside / "snapshot-token"
        self.token_file.write_text("test-token-value\n", encoding="utf-8")
        self.mod = runpy.run_path(str(MOD_PATH))

    def run_cli(self, argv, **kwargs):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = self.mod["main"](argv, **kwargs)
        return code, out.getvalue(), err.getvalue()

    def test_token_is_read_only_from_root_file_outside_repository(self):
        read, err_cls = self.mod["read_token_file"], self.mod["TokenError"]
        in_repo = self.repo / "snapshot-token"
        in_repo.write_text("test-token-value\n", encoding="utf-8")
        link = self.outside / "link-token"
        os.symlink(self.token_file, link)
        bad_cases = (
            (in_repo, reg_lstat()),
            (link, lambda _: fake_stat(stat.S_IFLNK | 0o600)),
            (self.outside, lambda _: fake_stat(stat.S_IFDIR | 0o700)),
            (self.token_file, os.lstat),
            (self.token_file, reg_lstat(0o640)),
            (self.token_file, reg_lstat(0o644)),
            (self.token_file, reg_lstat(0o601)),
        )
        for path, st_fn in bad_cases:
            with self.assertRaises(err_cls):
                read(path, repo_root=self.repo, lstat=st_fn)
        for ok_mode in (0o600, 0o400):
            self.assertEqual(
                read(self.token_file, repo_root=self.repo, lstat=reg_lstat(ok_mode)),
                "test-token-value",
            )

    def test_token_read_from_default_path_when_no_argument(self):
        self.assertEqual(self.mod["DEFAULT_TOKEN_PATH"], Path("/etc/feliroo/snapshot-token"))
        code, _, err = self.run_cli([], repo_root=self.repo)
        self.assertEqual(code, 1)
        self.assertIn("/etc/feliroo/snapshot-token", err)
        code_ok, out, _ = self.run_cli(
            [], token_path=self.token_file, repo_root=self.repo, lstat=reg_lstat()
        )
        self.assertEqual((code_ok, out.strip()), (0, "token file valid"))

    def test_token_only_in_gh_environment(self):
        tok = self.token_file.read_text(encoding="utf-8").strip()
        stale, other = f"stale-{os.getpid()}", f"other-{os.getpid()}"
        base = {"PATH": "/usr/bin", "GITHUB_TOKEN": stale}
        self.assertEqual(self.mod["gh_env"](tok, base), {"PATH": "/usr/bin", "GH_TOKEN": tok})
        self.assertEqual(base["GITHUB_TOKEN"], stale)
        self.assertEqual(
            self.mod["git_env"](tok, base),
            {"PATH": "/usr/bin", "GH_TOKEN": tok, "GIT_TERMINAL_PROMPT": "0"},
        )
        args = self.mod["git_credential_args"]()
        self.assertEqual(args[:3], ["-c", "credential.helper=", "-c"])
        self.assertIn("$GH_TOKEN", args[3])
        self.assertNotIn(tok, " ".join(args))
        with patch.dict(os.environ, {"GH_TOKEN": tok, "GITHUB_TOKEN": other}):
            self.assertNotIn("GH_TOKEN", self.mod["fetcher_env"]())
            self.assertNotIn("GITHUB_TOKEN", self.mod["fetcher_env"]())
            self.assertEqual(self.mod["gh_env"](tok)["GH_TOKEN"], tok)

    def test_missing_unreadable_and_invalid_token_files(self):
        missing, bad_utf8 = self.outside / "missing", self.outside / "bad-utf8"
        empty, spaced = self.outside / "empty", self.outside / "spaced"
        bad_utf8.write_bytes(b"\xff\xfe")
        empty.write_text("   \n", encoding="utf-8")
        spaced.write_text("tok1 tok2\n", encoding="utf-8")
        for target in (missing, bad_utf8, empty, spaced):
            code, _, err = self.run_cli(
                ["--token-file", str(target)],
                repo_root=self.repo,
                lstat=os.lstat if target == missing else reg_lstat(),
            )
            self.assertEqual(code, 1)
            self.assertIn("error:", err)
            self.assertNotIn("tok1", err)
