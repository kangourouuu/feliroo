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


def reg_lstat(mode=0o600, uid=0):
    return lambda _: fake_stat(stat.S_IFREG | mode, uid=uid)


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
        f, r = self.token_file, self.repo
        in_repo, link = r / "snapshot-token", self.outside / "link-token"
        in_repo.write_text("test-token-value\n", encoding="utf-8")
        os.symlink(f, link)
        for path, st_fn, msg in (
            (in_repo, reg_lstat(), "must be outside the repository"),
            (link, lambda _: fake_stat(stat.S_IFLNK | 0o600), "must not be a symlink"),
            (f, lambda _: fake_stat(stat.S_IFIFO | 0o600), "must be a regular file"),
            (f, reg_lstat(0o600, uid=1000), "must be owned by root"),
            *((f, reg_lstat(m), "permissions too open") for m in (0o640, 0o644, 0o601)),
        ):
            with self.assertRaises(err_cls) as ctx:
                read(path, repo_root=r, lstat=st_fn)
            self.assertEqual(str(ctx.exception), f"token file {msg}: {path}")
        for ok_mode in (0o600, 0o400):
            self.assertEqual(read(f, repo_root=r, lstat=reg_lstat(ok_mode)), "test-token-value")

    def test_token_read_from_default_path_when_no_argument(self):
        default_path, seen = Path("/etc/feliroo/snapshot-token"), []
        self.assertEqual(self.mod["DEFAULT_TOKEN_PATH"], default_path)

        def missing_lstat(path):
            seen.append(path)
            raise FileNotFoundError(path)

        code, _, err = self.run_cli([], repo_root=self.repo, lstat=missing_lstat)
        self.assertEqual((code, seen), (1, [default_path]))
        self.assertTrue(err.startswith(f"error: cannot stat token file {default_path}:"), err)
        ok = self.run_cli([], token_path=self.token_file, repo_root=self.repo, lstat=reg_lstat())
        self.assertEqual((ok[0], ok[1].strip()), (0, "token file valid"))

    def test_token_only_in_gh_environment(self):
        tok = self.token_file.read_text(encoding="utf-8").strip()
        stale, other = f"stale-{os.getpid()}", f"other-{os.getpid()}"
        base = {"PATH": "/usr/bin", "GITHUB_TOKEN": stale}
        exp = {"PATH": "/usr/bin", "GH_TOKEN": tok}
        self.assertEqual(self.mod["gh_env"](tok, base), exp)
        self.assertEqual(base["GITHUB_TOKEN"], stale)
        self.assertEqual(self.mod["git_env"](tok, base), exp | {"GIT_TERMINAL_PROMPT": "0"})
        args = self.mod["git_credential_args"]()
        self.assertEqual(args[:3], ["-c", "credential.helper=", "-c"])
        self.assertIn("$GH_TOKEN", args[3])
        self.assertNotIn(tok, " ".join(args))
        with patch.dict(os.environ, {"GH_TOKEN": tok, "GITHUB_TOKEN": other}):
            self.assertFalse({"GH_TOKEN", "GITHUB_TOKEN"} & self.mod["fetcher_env"]().keys())
            self.assertEqual(self.mod["gh_env"](tok)["GH_TOKEN"], tok)

    def test_missing_unreadable_and_invalid_token_files(self):
        missing, bad_utf8 = self.outside / "missing", self.outside / "bad-utf8"
        empty, spaced = self.outside / "empty", self.outside / "spaced"
        bad_utf8.write_bytes(b"\xff\xfe")
        empty.write_text("   \n", encoding="utf-8")
        spaced.write_text("tok1 tok2\n", encoding="utf-8")
        for p, st_fn, prefix in (
            (missing, os.lstat, f"error: cannot stat token file {missing}:"),
            (bad_utf8, reg_lstat(), f"error: cannot read token file {bad_utf8}:"),
            (empty, reg_lstat(), f"error: token file is empty or invalid: {empty}\n"),
            (spaced, reg_lstat(), f"error: token file is empty or invalid: {spaced}\n"),
        ):
            code, _, err = self.run_cli(["--token-file", str(p)], repo_root=self.repo, lstat=st_fn)
            self.assertEqual(code, 1)
            self.assertTrue(err.startswith(prefix) and "tok1" not in err, err)
