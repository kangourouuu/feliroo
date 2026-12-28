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


def load_mod():
    return runpy.run_path(str(MOD_PATH))


def fake_stat(mode, uid=0):
    return os.stat_result((mode, 0, 0, 1, uid, 0, 16, 0, 0, 0))


class RefreshTokenTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.repo, self.outside = self.root / "repo", self.root / "etc"
        self.repo.mkdir()
        self.outside.mkdir()
        self.token_file = self.outside / "snapshot-token"
        self.token_file.write_text("test-token-value\n", encoding="utf-8")

    def test_token_is_read_only_from_root_file_outside_repository(self):
        mod = load_mod()
        read, err_cls = mod["read_token_file"], mod["TokenError"]
        in_repo = self.repo / "snapshot-token"
        in_repo.write_text("test-token-value\n", encoding="utf-8")
        link = self.outside / "link-token"
        os.symlink(self.token_file, link)
        bad_cases = (
            (in_repo, lambda _: fake_stat(stat.S_IFREG | 0o600)),
            (link, lambda _: fake_stat(stat.S_IFLNK | 0o600)),
            (self.outside, lambda _: fake_stat(stat.S_IFDIR | 0o700)),
            (self.token_file, os.lstat),
            (self.token_file, lambda _: fake_stat(stat.S_IFREG | 0o640)),
            (self.token_file, lambda _: fake_stat(stat.S_IFREG | 0o644)),
            (self.token_file, lambda _: fake_stat(stat.S_IFREG | 0o601)),
        )
        for path, st_fn in bad_cases:
            with self.assertRaises(err_cls):
                read(path, repo_root=self.repo, lstat=st_fn)
        for ok_mode in (0o600, 0o400):
            tok = read(
                self.token_file,
                repo_root=self.repo,
                lstat=lambda _, m=ok_mode: fake_stat(stat.S_IFREG | m),
            )
            self.assertEqual(tok, "test-token-value")

    def test_token_read_from_default_path_when_no_argument(self):
        mod = load_mod()
        self.assertEqual(mod["DEFAULT_TOKEN_PATH"], Path("/etc/feliroo/snapshot-token"))
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(mod["main"]([], repo_root=self.repo), 1)
        self.assertIn("/etc/feliroo/snapshot-token", err.getvalue())
        out = io.StringIO()
        with redirect_stdout(out):
            code_ok = mod["main"](
                [],
                token_path=self.token_file,
                repo_root=self.repo,
                lstat=lambda _: fake_stat(stat.S_IFREG | 0o600),
            )
        self.assertEqual(code_ok, 0)
        self.assertEqual(out.getvalue().strip(), "token file valid")

    def test_token_only_in_gh_environment(self):
        mod = load_mod()
        base = {"PATH": "/usr/bin", "GITHUB_TOKEN": "stale"}
        self.assertEqual(
            mod["gh_env"]("test-token-value", base),
            {"PATH": "/usr/bin", "GH_TOKEN": "test-token-value"},
        )
        self.assertEqual(base["GITHUB_TOKEN"], "stale")
        self.assertEqual(
            mod["git_env"]("test-token-value", base),
            {"PATH": "/usr/bin", "GH_TOKEN": "test-token-value", "GIT_TERMINAL_PROMPT": "0"},
        )
        args = mod["git_credential_args"]()
        self.assertEqual(args[:3], ["-c", "credential.helper=", "-c"])
        self.assertIn("$GH_TOKEN", args[3])
        self.assertNotIn("test-token-value", " ".join(args))
        with patch.dict(os.environ, {"GH_TOKEN": "test-token-value", "GITHUB_TOKEN": "other"}):
            self.assertNotIn("GH_TOKEN", mod["fetcher_env"]())
            self.assertNotIn("GITHUB_TOKEN", mod["fetcher_env"]())
            self.assertEqual(mod["gh_env"]("test-token-value")["GH_TOKEN"], "test-token-value")

    def test_missing_unreadable_and_invalid_token_files(self):
        mod = load_mod()
        missing, bad_utf8 = self.outside / "missing", self.outside / "bad-utf8"
        empty, spaced = self.outside / "empty", self.outside / "spaced"
        bad_utf8.write_bytes(b"\xff\xfe")
        empty.write_text("   \n", encoding="utf-8")
        spaced.write_text("tok1 tok2\n", encoding="utf-8")
        for target in (missing, bad_utf8, empty, spaced):
            err = io.StringIO()
            st_fn = os.lstat if target == missing else (lambda _: fake_stat(stat.S_IFREG | 0o600))
            with redirect_stderr(err):
                code = mod["main"](["--token-file", str(target)], repo_root=self.repo, lstat=st_fn)
            self.assertEqual(code, 1)
            self.assertIn("error:", err.getvalue())
            self.assertNotIn("tok1", err.getvalue())
