import fcntl
import importlib.util
import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

WRAPPER = Path(__file__).with_name("dev-container-run.py")
ENTRY_REL = Path("scripts/snapshots/refresh-official-snapshots.py")
SHA_A, SHA_B = "a" * 40, "b" * 40
HTTPS_ORIGIN = "https://github.com/kangourouuu/feliroo.git"


def git(repo, *args):
    cmd = ["git", "-C", str(repo), *args]
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()


def init_repo(repo, *bodies):
    repo.mkdir(parents=True, exist_ok=True)
    git(repo, "init")
    git(repo, "remote", "add", "origin", HTTPS_ORIGIN)
    entry = repo / ENTRY_REL
    entry.parent.mkdir(parents=True, exist_ok=True)
    shas = []
    for text in bodies:
        entry.write_text(text, encoding="utf-8")
        git(repo, "add", ".")
        git(repo, "-c", "user.name=T", "-c", "user.email=t@e.com", "commit", "-m", "c")
        shas.append(git(repo, "rev-parse", "HEAD"))
    return shas[0]


def ok(stdout=""):
    return subprocess.CompletedProcess([], 0, stdout=stdout, stderr="")


class DevContainerRunTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.checkout, self.state = self.root / "srv" / "f", self.root / "var" / "lib" / "f"
        self.token, self.sources = self.root / "etc" / "token", self.root / "sources.yaml"
        self.sources.write_text("sources: []\n", encoding="utf-8")
        spec = importlib.util.spec_from_file_location("dev_container_run", WRAPPER)
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)
        self.err = ""

    def write_token(self, value="cred-value"):
        self.token.parent.mkdir(parents=True, exist_ok=True)
        self.token.write_text(value, encoding="utf-8")

    def call(self, args=(), sha=SHA_A, env=None, runner=None):
        argv = ["--checkout-dir", str(self.checkout), "--state-dir", str(self.state)]
        argv += ["--token-file", str(self.token), *args]
        buf, run_env = io.StringIO(), {"FELIROO_APPROVED_COMMIT": sha} if env is None else env
        with redirect_stderr(buf):
            code = self.mod.main(argv, env=run_env, runner=runner or self.mod.run_process)
        self.err = buf.getvalue().strip()
        return code

    def hybrid(self, seen=None):
        def run(cmd, **kw):
            if seen is not None:
                seen.append(cmd)
            return ok() if cmd[0] == "git" and "fetch" in cmd else self.mod.run_process(cmd, **kw)

        return run

    def test_wrapper_refuses_python_older_than_3_14(self):
        calls = []
        with patch.object(sys, "version_info", (3, 13, 9)):
            code = self.call(runner=calls.append)
        locked = (self.state / "run.lock").exists()
        self.assertEqual((True, [], False), (code != 0 and bool(self.err), calls, locked))

    def test_wrapper_refuses_missing_approved_commit(self):
        self.write_token()
        for bad in ({}, {"FELIROO_APPROVED_COMMIT": ""}, {"FELIROO_APPROVED_COMMIT": "-bad"}):
            calls = []
            self.assertNotEqual(0, self.call(env=bad, runner=calls.append))
            locked = (self.state / "run.lock").exists()
            self.assertEqual((True, [], False), (bool(self.err), calls, locked))

    def test_wrapper_refuses_second_run_before_checkout(self):
        calls = []
        self.write_token()
        self.state.mkdir(parents=True, exist_ok=True)
        with open(self.state / "run.lock", "a+", encoding="utf-8") as lock_file:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            code = self.call(runner=calls.append)
        self.assertEqual((True, True, []), (code != 0, bool(self.err), calls))

    def test_wrapper_clones_when_checkout_missing(self):
        calls = []
        self.assertNotEqual(0, self.call(runner=calls.append))
        self.assertEqual(([], True), (calls, bool(self.err)))
        self.write_token("secret-one")

        def fake(cmd, **kw):
            calls.append((cmd, kw.get("cwd"), dict(kw.get("env") or {}), kw.get("pass_fds", ())))
            if "clone" in cmd:
                self.assertTrue(self.checkout.parent.is_dir())
                (self.checkout / ".git").mkdir(parents=True)
                entry = self.checkout / ENTRY_REL
                entry.parent.mkdir(parents=True, exist_ok=True)
                entry.write_text("raise SystemExit(0)\n", encoding="utf-8")
            return ok(f"{HTTPS_ORIGIN}\n") if "get-url" in cmd else ok()

        self.assertEqual(0, self.call(runner=fake))
        git_ops = {"clone", "remote", "reset", "clean", "fetch", "checkout"}
        ops = [next(x for x in c[0] if x in git_ops) for c in calls[:-1]]
        self.assertEqual(["clone", "remote", "reset", "clean", "fetch", "checkout"], ops)
        for cmd, _, env, _ in (calls[0], calls[4]):
            joined = " ".join(cmd)
            self.assertIn("credential.helper=", cmd)
            self.assertTrue("$GH_TOKEN" in joined and "secret-one" not in joined)
            self.assertEqual("secret-one", env.get("GH_TOKEN"))
        ecmd, ecwd, eenv, efds = calls[-1]
        self.assertEqual((self.checkout, 1), (ecwd, len(efds)))
        self.assertEqual(["--lock-fd", str(efds[0])], ecmd[-2:])
        self.assertNotIn("GH_TOKEN", eenv)

    def test_wrapper_refuses_non_https_origin(self):
        self.write_token()
        (self.checkout / ".git").mkdir(parents=True)
        for bad in ("git@g.com:a/b", "http://g.com/a", "file:///b", "https://u:p@g.com/a"):
            calls = []
            code = self.call(runner=lambda cmd, b=bad, c=calls, **kw: c.append(cmd) or ok(f"{b}\n"))
            self.assertEqual((True, True, 1), (code != 0, bool(self.err), len(calls)))

    def test_wrapper_resets_dirty_checkout_before_checkout(self):
        seen = []
        self.write_token()
        sha = init_repo(self.checkout, "import sys\n")
        tracked, stray = self.checkout / ENTRY_REL, self.checkout / "stray.txt"
        tracked.write_text("dirty", encoding="utf-8")
        stray.write_text("junk", encoding="utf-8")
        self.assertEqual(0, self.call(sha=sha, runner=self.hybrid(seen)))
        self.assertEqual(("import sys\n", False), (tracked.read_text(), stray.exists()))
        self.assertTrue(any("fetch" in c for c in seen))

    def test_wrapper_runs_approved_copy_not_develop(self):
        self.write_token()
        marker, lock_path = self.root / "ran.txt", self.state / "run.lock"
        body = (
            f"import fcntl, pathlib\nf = open({str(lock_path)!r}, 'r+')\n"
            "try: fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB); s = 'u'\n"
            "except BlockingIOError: s = 'l'\n"
            f"pathlib.Path({str(marker)!r}).write_text(f'approved:{{s}}')\n"
        )
        sha_a = init_repo(
            self.checkout, body, f"import pathlib\npathlib.Path({str(marker)!r}).write_text('d')\n"
        )
        self.assertEqual(0, self.call(sha=sha_a, runner=self.hybrid()))
        head = git(self.checkout, "rev-parse", "HEAD")
        self.assertEqual((sha_a, "approved:l"), (head, marker.read_text(encoding="utf-8")))

    def test_wrapper_stops_on_unknown_commit(self):
        seen = []
        self.write_token()
        init_repo(self.checkout, "raise SystemExit(0)\n")
        self.assertNotEqual(0, self.call(sha=SHA_B, runner=self.hybrid(seen)))
        self.assertTrue(all(c[0] == "git" for c in seen))

    def test_check_only_refuses_token_mount_or_gh_token(self):
        calls, args = [], ("--check-only", "--sources-file", str(self.sources))
        self.write_token()
        self.assertNotEqual(0, self.call(args, runner=calls.append))
        self.assertTrue(self.err)
        self.token.unlink()
        env = {"FELIROO_APPROVED_COMMIT": SHA_A, "GH_TOKEN": "v"}
        self.assertNotEqual(0, self.call(args, env=env, runner=calls.append))
        with self.assertRaises(SystemExit):
            self.call(("--check-only",), runner=calls.append)
        self.assertEqual([], calls)

    def test_check_only_requires_approved_commit_matching_head(self):
        seen, args = [], ("--check-only", "--sources-file", str(self.sources))
        sha = init_repo(self.checkout, "import sys\n")
        self.assertNotEqual(0, self.call(args, sha=SHA_B, runner=self.hybrid(seen)))
        self.assertEqual((1, True), (len(seen), bool(self.err)))
        seen.clear()
        self.assertEqual(0, self.call(args, sha=sha, runner=self.hybrid(seen)))
        self.assertEqual(2, len(seen))
        self.assertTrue("--check-only" in seen[1] and str(self.sources) in seen[1])
        ops = {a for c in seen for a in c}
        self.assertTrue({"fetch", "reset", "clean", "clone", "checkout"}.isdisjoint(ops))
