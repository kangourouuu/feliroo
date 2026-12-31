import contextlib
import importlib.util
import io
import os
import stat
import subprocess  # nosec B404
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock

ENTRY_PATH = Path(__file__).resolve().parent / "refresh-official-snapshots.py"
TIP_A, TIP_B, B28 = "a" * 40, "b" * 40, "chore/snapshots-2026-12-28"
NOW, ENV = datetime(2026, 12, 29, 2, tzinfo=UTC), {"PATH": "/usr/bin"}


def load_entry():
    spec = importlib.util.spec_from_file_location("refresh_official_snapshots", ENTRY_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fake_lstat(_path):
    return os.stat_result((stat.S_IFREG | 0o600, 0, 0, 1, 0, 0, 12, 0, 0, 0))


class RefreshEntryCheckOnlyTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.checkout, self.state = self.root / "srv" / "f", self.root / "var" / "lib" / "f"
        self.token, self.sources = self.root / "etc" / "snapshot-token", self.root / "src.yaml"
        for d in (self.checkout, self.state, self.token.parent):
            d.mkdir(parents=True)
        self.sources.write_text("sources: []\n", encoding="utf-8")
        self.lock_fd = os.open(self.state / "run.lock", os.O_CREAT | os.O_RDWR, 0o600)
        self.addCleanup(os.close, self.lock_fd)
        self.sd, self.fcalls = self.state / "last-publish-date", []
        fd_arg = ["--lock-fd", str(self.lock_fd)]
        self.full_args = ["--checkout-dir", str(self.checkout), "--state-dir", str(self.state)]
        self.full_args += ["--token-file", str(self.token), *fd_arg]
        self.check_args = ["--check-only", "--sources-file", str(self.sources), *fd_arg]

    def run_entry(self, argv, *, mod=None, **kwargs):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = (load_entry() if mod is None else mod).main(argv, **kwargs)
        return code, out.getvalue(), err.getvalue()

    def run_full(self, **kw):
        d = {"env": ENV, "lstat": fake_lstat, "chown_user": lambda _p, _u: None, "now": lambda: NOW}
        return self.run_entry(self.full_args, **(d | kw))

    def fetch_ok(self, cmd, env):
        self.fcalls.append((tuple(cmd), dict(env)))
        (Path(cmd[cmd.index("--output-dir") + 1]) / "status.json").write_text("{}\n")
        return 0

    def make_proc(self, *, prs="[]", snap_tip="", source_rc=0, gh_rc=0, ls_rc=0, diff_rc=0):
        calls, cp = [], subprocess.CompletedProcess

        def proc(cmd, cwd, env, input_text=None):
            calls.append((list(cmd), Path(cwd), dict(env), input_text))
            if cmd[:2] == ["gh", "pr"]:
                out = prs if cmd[2] == "list" else "https://example.test/pr/1\n"
                return cp(cmd, gh_rc if cmd[2] == "list" else 0, out, "gh err" if gh_rc else "")
            if cmd[0] == "git" and "ls-remote" in cmd:
                dev, ref = "refs/heads/develop", f"refs/heads/{B28}"
                b = f"{snap_tip}\t{ref}\n" if snap_tip else ""
                out = f"{TIP_A}\t{dev}\n" if dev in cmd else b
                return cp(cmd, ls_rc, "" if ls_rc else out, "ls err" if ls_rc else "")
            if cmd[0] == "git" and "worktree" in cmd and "add" in cmd:
                wt = Path(cmd[cmd.index("-B") + 2])
                (wt / "data").mkdir(parents=True, exist_ok=True)
                (wt / "data" / "sources.yaml").write_text("sources: []\n", encoding="utf-8")
            if cmd[0] == "git" and ("rev-parse" in cmd or "get-url" in cmd):
                return cp(cmd, 0, f"{TIP_A}\n" if "rev-parse" in cmd else "https://g.com/r\n", "")
            if len(cmd) > 1 and "check-sources" in cmd[1]:
                return cp(cmd, source_rc, "1 ok\n", "src err\n" if source_rc else "")
            if len(cmd) > 1 and "check-snap" in cmd[1]:
                return cp(cmd, diff_rc, "" if diff_rc else "ok\n", "bad diff" if diff_rc else "")
            return cp(cmd, 0, "", "")

        return proc, calls

    def test_check_only_runs_as_fetch_user_without_token(self):
        calls, mod, orig = [], load_entry(), os.lstat
        env = ENV | {"GH_TOKEN": "tok", "GITHUB_TOKEN": "t2"}  # nosec B105

        def guarded(path, *a, **kw):
            if "snapshot-token" in str(path):
                raise AssertionError("must not stat token")
            return orig(path, *a, **kw)

        def runner(cmd, child_env):
            calls.append((tuple(cmd), dict(child_env)))
            return 1 if len(calls) == 2 else 0

        with mock.patch("os.lstat", side_effect=guarded):
            r0 = self.run_entry(self.check_args, mod=mod, env=env, fetch_runner=runner)
            r1 = self.run_entry(self.check_args, mod=mod, env=env, fetch_runner=runner)
        self.assertEqual((r0, r1), ((0, "", ""), (1, "", "")))
        self.assertEqual([c[:4] for c, _ in calls], [("runuser", "-u", "snapshot-fetch", "--")] * 2)
        self.assertEqual([e for _, e in calls], [ENV, ENV])
        bad = ["--check-only", "--sources-file", str(self.root / "no"), *self.check_args[3:]]
        c, _, err = self.run_entry(bad, mod=mod, env=env, fetch_runner=runner)
        self.assertEqual((c, "missing sources file" in err), (2, True))

    def test_check_only_never_writes(self):
        self.token.write_text("secret\n", encoding="utf-8")
        (self.checkout / "m.txt").write_text("keep\n", encoding="utf-8")
        self.sd.write_text("2026-12-29\n", encoding="utf-8")
        args = ["--check-only", "--sources-file", str(self.sources), *self.full_args]
        c, _, _ = self.run_entry(args, env=ENV, fetch_runner=lambda _c, _e: 0)
        st, co = [sorted(p.name for p in d.iterdir()) for d in (self.state, self.checkout)]
        self.assertEqual((c, co, st), (0, ["m.txt"], ["last-publish-date", "run.lock"]))

    def test_check_only_passes_sources_file_and_no_output_dir(self):
        ca, calls = self.check_args, []
        r = self.run_entry(ca, env=ENV, fetch_runner=lambda c, _e: calls.append(c) or 0)
        exp = ("--check-only", "--sources-file", str(self.sources))
        self.assertEqual((r[0], calls[0][6:]), (0, exp))
        for bad in (self.check_args[:1] + self.check_args[3:], self.check_args[1:]):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                load_entry().parse_args(bad)
        p = load_entry().parse_args(["--lock-fd", str(self.lock_fd)])
        d = (Path("/srv/feliroo"), Path("/var/lib/feliroo"), Path("/etc/feliroo/snapshot-token"))
        self.assertEqual((p.checkout_dir, p.state_dir, p.token_file), d)

    def test_check_only_skips_due_check_and_state(self):
        self.sd.write_text("bad-date\n", encoding="utf-8")
        calls, args = [], [*self.check_args, "--state-dir", str(self.state)]
        r = self.run_entry(args, env=ENV, fetch_runner=lambda c, _e: calls.append(c) or 0)
        self.assertEqual((r, len(calls), self.sd.read_text()), ((0, "", ""), 1, "bad-date\n"))

    def test_scheduled_command_has_no_manual_flags(self):
        self.token.write_text("tok-val\n", encoding="utf-8")
        proc, pcalls = self.make_proc()
        c, out, err = self.run_full(fetch_runner=self.fetch_ok, process_runner=proc)
        self.assertEqual((c, err, "https://example.test/pr/1" in out), (0, "", True))
        fcmd, fenv = self.fcalls[0]
        src_exp = str((self.state / "publish-worktree").resolve() / "data" / "sources.yaml")
        self.assertEqual(fcmd[:4], ("runuser", "-u", "snapshot-fetch", "--"))
        self.assertEqual(fcmd[fcmd.index("--sources-file") + 1], src_exp)
        bad_flags = {"--accept-shrink", "--from-file", "--retry-manual", "--check-only"}
        self.assertTrue(bad_flags.isdisjoint(fcmd) and "GH_TOKEN" not in fenv and self.sd.is_file())
        for op in ("ls-remote", "fetch"):
            ops = [x[0] for x in pcalls if op in x[0]]
            self.assertTrue(ops and all("credential.helper=" in cmd for cmd in ops))
        self.assertFalse(any("credential.helper=" in x[0] for x in pcalls if "commit" in x[0]))

    def test_script_refuses_without_lock_descriptor(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            load_entry().parse_args(self.check_args[:3])
        closed_fd = os.open(self.state / "closed.lock", os.O_CREAT | os.O_RDWR, 0o600)
        os.close(closed_fd)
        c = self.check_args[:3]
        for bad_fd, needle in (("-1", "invalid lock descriptor"), (str(closed_fd), "not open")):
            r = self.run_entry([*c, "--lock-fd", bad_fd], env=ENV, fetch_runner=self.fetch_ok)
            self.assertEqual((r[0], needle in r[2]), (2, True))

    def test_scheduled_branches_and_failures(self):
        self.token.write_text("tok-val\n", encoding="utf-8")
        self.sd.write_text("2026-12-28\n", encoding="utf-8")
        mk = self.make_proc
        nd_proc, nd_calls = mk()
        r_nd = self.run_full(fetch_runner=lambda *_: self.fail("fetched"), process_runner=nd_proc)
        self.assertEqual((r_nd[0], "not due:" in r_nd[1]), (0, True))
        self.assertFalse(any("worktree" in x[0] or "fetch" in x[0] for x in nd_calls))
        proc_res, rcalls = mk(snap_tip=TIP_B)
        r_res = self.run_full(fetch_runner=lambda _c, _e: 99, process_runner=proc_res)
        self.assertEqual((r_res[0], r_res[2], "example.test/pr/1" in r_res[1]), (0, "", True))
        g = [c[c.index(f) + 1] for c, *_ in rcalls for f in ("-B", "--head", "--branch") if f in c]
        self.assertEqual((g, any("push" in x[0] for x in rcalls)), ([B28] * 3, False))
        self.sd.unlink()
        r_f = self.run_full(fetch_runner=lambda _c, _e: 3, process_runner=mk()[0])
        self.assertEqual((r_f[0], "fetch failed" in r_f[2], self.sd.exists()), (3, True, False))
        cases = (({"source_rc": 1}, "src"), ({"gh_rc": 1}, "gh err"), ({"ls_rc": 1}, "ls err"))
        for o, n in (*cases, ({"diff_rc": 1, "snap_tip": TIP_B}, "bad diff")):
            proc_e, ecalls = mk(**o)
            r = self.run_full(fetch_runner=self.fetch_ok, process_runner=proc_e)
            bad = any("push" in x[0] or x[0][:3] == ["gh", "pr", "create"] for x in ecalls)
            src = any("check-sources" in " ".join(x[0]) for x in ecalls)
            self.assertEqual((r[0], n in r[2], bad, src), (1, True, False, "source_rc" in o))
        merged = f'[{{"number": 5, "state": "MERGED", "headRefOid": "{TIP_B}", '
        merged += f'"headRefName": "{B28}"}}]'
        proc_lo, lcalls = mk(prs=merged, snap_tip=TIP_B)
        self.assertEqual(self.run_full(fetch_runner=self.fetch_ok, process_runner=proc_lo)[0], 0)
        dels = [x[0] for x in lcalls if "push" in x[0] and "--delete" in x[0]]
        self.assertTrue(dels and all("credential.helper=" in cmd for cmd in dels))
        cp_err = subprocess.CompletedProcess([], 1, "", "e")
        with mock.patch("subprocess.run", return_value=cp_err) as sub:
            r = self.run_entry(self.full_args, env=ENV, lstat=fake_lstat)
        self.assertEqual((r[0], "e" in r[2], sub.call_args.kwargs["cwd"]), (1, True, self.checkout))


if __name__ == "__main__":
    unittest.main()
