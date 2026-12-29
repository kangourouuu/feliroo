import os
import runpy
import subprocess  # nosec B404
import sys
import tempfile
import unittest
from pathlib import Path

S = Path(__file__).resolve().parent
SPEC = S.parent / "harness" / "spec-check.py"
MOD = runpy.run_path(str(S / "refresh-finish-run.py"))
FINISH, ERR = MOD["finish_snapshot_run"], MOD["FinishRunError"]
PARSE_PR, UNCLOSED = MOD["parse_pr_number"], MOD["_unclosed_dispatch"]
PICK_TIER, WRITE_REPORT = MOD["_pick_tier"], MOD["_write_report"]
DEF_RUNNER = MOD["default_runner"]
TA, TB, REF = "A" * 40, "b" * 40, "refs/heads/chore/snapshots-version-day"
ENV = {"PATH": os.environ.get("PATH", "/usr/bin")}
GH_ENV = ENV | {"GH_TOKEN": "tok-val"}  # nosec B105
GC = ["git", "-c", "gc.auto=0", "-c", "maintenance.auto=false"]


def git(cwd: Path, *args: str) -> str:
    kw = {"cwd": cwd, "capture_output": True, "text": True, "timeout": 15}
    return subprocess.run([*GC, *args], check=True, **kw).stdout.strip()  # nosec B603


class FinishRunUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.co, self.wt = self.root / "co", self.root / "wt"
        [d.mkdir() for d in (self.co, self.wt)]

    def make_runner(self, *, rev_ref: str = TA, **ov):
        calls, cp = [], subprocess.CompletedProcess
        tbl = [
            ("rev-parse", "rev", f"{rev_ref}\n"),
            ("y stop", "stop", ""),
            ("--numstat", "num", "5\t2\tdata/snapshots/ca-dmv.md\n-\t-\ta.bin\n\n"),
            ("pick-review-tier", "tier", '{"tier":"Normal"}'),
            ("y dispatch", "dispatch", ""),
            ("spec-check", "spec", ""),
            ("y finish", "finish", ""),
            ("snapshot-issues", "issues", ""),
        ]

        def runner(cmd, cwd, env, inp=None):
            calls.append((list(cmd), Path(cwd), dict(env), inp))
            joined = " ".join(cmd)
            for pat, k, d in tbl:
                if pat in joined:
                    rc = ov.get(f"{k}_rc", 0)
                    err = ov.get(f"{k}_err", "err") if rc else ""
                    return cp(cmd, rc, ov.get(f"{k}_out", d), err)
            return cp(cmd, 0, "", "")

        return runner, calls

    def test_parse_pr_number_and_default_runner(self) -> None:
        self.assertEqual((PARSE_PR("https://e/pr/7"), PARSE_PR(" https://e/pr/45/ ")), (7, 45))
        for bad in ("", "bad", "https://e/0", "https://e/pr/-1", "https://e/pr/7/files"):
            with self.assertRaisesRegex(ERR, r"^cannot parse pull request number"):
                PARSE_PR(bad)
        cmd = [sys.executable, "-c", "import sys;print(sys.stdin.read())"]
        res = DEF_RUNNER(cmd, self.root, ENV, "ok")
        self.assertEqual((res.returncode, res.stdout.strip()), (0, "ok"))

    def test_unclosed_dispatch_cases(self) -> None:
        (ar := self.co / ".agent-runs").mkdir()
        df, rl = ar / "dispatch.json", ar / "run-log.jsonl"
        self.assertIsNone(UNCLOSED(df, rl))
        for raw in ("[]", "{}", '{"dispatch":"  "}', '{"dispatch":123}'):
            df.write_text(raw, "utf-8")
            self.assertIsNone(UNCLOSED(df, rl))
        df.write_text("{bad", "utf-8")
        with self.assertRaisesRegex(ERR, r"^invalid dispatch file "):
            UNCLOSED(df, rl)
        df.write_text('{"dispatch":"prev-nolog"}', "utf-8")
        self.assertEqual(UNCLOSED(df, rl), "prev-nolog")
        rl.write_text("{bad\n", "utf-8")
        with self.assertRaisesRegex(ERR, r"^invalid run log "):
            UNCLOSED(df, rl)
        lines = ["", "[]", '{"event":"finish","dispatch":"other"}', '{"dispatch":"prev-nolog"}']
        rl.write_text("\n".join(lines) + "\n", "utf-8")
        self.assertEqual(UNCLOSED(df, rl), "prev-nolog")
        for ev in ("finish", "stop"):
            rl.write_text(f'{{"event":"{ev}","dispatch":"prev-nolog"}}\n', "utf-8")
            self.assertIsNone(UNCLOSED(df, rl))

    def test_pick_tier_and_write_report(self) -> None:
        r_empty, calls = self.make_runner(tier_out="")
        self.assertEqual(PICK_TIER(self.wt, 0, [], r_empty, ENV), "High trust")
        self.assertIn("data/snapshots/status.json", calls[0][0])
        for bad in ("bad", "[]", "{}", '{"tier":" "}'):
            with self.assertRaisesRegex(ERR, r"^invalid pick-review-tier output:"):
                PICK_TIER(self.wt, 1, ["a.md"], self.make_runner(tier_out=bad)[0], ENV)
        rp = WRITE_REPORT(self.co, "d-1", [], "https://e/pr/1", TB, "src ok")
        self.assertIn("- data/snapshots/status.json", rp.read_text("utf-8"))
        df = self.co / ".agent-runs" / "dispatch.json"
        df.write_text('{"dispatch":"d-2"}', "utf-8")
        os.utime(df, ns=(2 * 10**18,) * 2)
        rp2 = WRITE_REPORT(self.co, "d-2", ["data/snapshots/a.md"], "https://e/pr/2", TB, "ok")
        self.assertGreater(rp2.stat().st_mtime_ns, df.stat().st_mtime_ns)
        cmd = [sys.executable, str(SPEC), str(rp2), "--kind", "report"]
        sc = subprocess.run(cmd, capture_output=True, text=True, check=False)  # nosec B603
        self.assertEqual(sc.returncode, 0, sc.stdout + sc.stderr)

    def test_finish_snapshot_run_happy_and_prior_dispatch(self) -> None:
        runner, calls = self.make_runner()
        kw = {"gh_env": GH_ENV, "clean_env": ENV, "runner": runner}
        did = FINISH(self.co, self.wt, "https://e/pr/7/", "1 ok", **kw)
        self.assertEqual(did, f"snapshot-pr-7-{TA[:12].lower()}")
        cmds = [" ".join(c[0]) for c in calls]
        self.assertEqual(len(calls), 7)
        self.assertEqual(calls[0][0], ["git", "-C", str(self.wt), "rev-parse", "--verify", REF])
        self.assertIn("--lines 7 --files data/snapshots/ca-dmv.md a.bin", cmds[2])
        self.assertIn(f"--pr 7 --worktree {self.co} --branch chore/snapshots-version-day", cmds[3])
        self.assertIn(f"--dispatch {did} --agent refresh-official-snapshots", cmds[3])
        self.assertIn(f"--outcome succeeded --verdict NOT REVIEWED --reviewed-commit {TA}", cmds[5])
        sf, st = str(self.wt / "data/sources.yaml"), str(self.wt / "data/snapshots/status.json")
        self.assertEqual(calls[6][0][2:], [st, "--sources-file", sf])
        self.assertTrue(all("GH_TOKEN" not in c[2] for c in calls[:6]))
        self.assertEqual(calls[6][2].get("GH_TOKEN"), "tok-val")
        ar = self.co / ".agent-runs"
        (ar / "dispatch.json").write_text('{"dispatch":"prev-1"}', "utf-8")
        (ar / "run-log.jsonl").write_text('{"event":"dispatch","dispatch":"prev-1"}\n', "utf-8")
        r_stop, c_stop = self.make_runner()
        FINISH(self.co, self.wt, "https://e/8", "ok", gh_env=GH_ENV, clean_env=ENV, runner=r_stop)
        self.assertIn("--dispatch prev-1 --reason interrupted earlier run", " ".join(c_stop[1][0]))
        for ev in ("finish", "stop"):
            (ar / "dispatch.json").write_text('{"dispatch":"prev-done"}', "utf-8")
            (ar / "run-log.jsonl").write_text(f'{{"event":"{ev}","dispatch":"prev-done"}}\n')
            r_no, c_no = self.make_runner()
            FINISH(self.co, self.wt, "https://e/8", "ok", gh_env=GH_ENV, clean_env=ENV, runner=r_no)
            self.assertFalse(any(" stop " in " ".join(x[0]) for x in c_no))

    def test_finish_uses_snapshot_branch_when_head_detached(self) -> None:
        (self.wt / "data/snapshots").mkdir(parents=True)
        (self.wt / "data/snapshots/ca-dmv.md").write_text("v1\n", "utf-8")
        c1 = ["init -b develop", "config user.name T", "config user.email t@e", "add ."]
        c2 = ["commit -m base", "update-ref refs/remotes/origin/develop HEAD"]
        [git(self.wt, *c.split()) for c in c1 + c2]
        head_a = git(self.wt, "rev-parse", "HEAD")
        git(self.wt, "checkout", "-b", "chore/snapshots-version-day")
        (self.wt / "data/snapshots/ca-dmv.md").write_text("v1\nv2\n", "utf-8")
        [git(self.wt, *c.split()) for c in ("add .", "commit -m snap")]
        branch_b = git(self.wt, "rev-parse", "HEAD")
        git(self.wt, "checkout", "--detach", head_a)
        stub, calls = self.make_runner()

        def runner(cmd, cwd, env, inp=None):
            if cmd[0] == "git":
                calls.append((list(cmd), Path(cwd), dict(env), inp))
                return subprocess.CompletedProcess(cmd, 0, git(cwd, *cmd[3:]), "")
            return stub(cmd, cwd, env, inp)

        kw = {"gh_env": GH_ENV, "clean_env": ENV, "runner": runner}
        did = FINISH(self.co, self.wt, "https://e/pr/9", "1 ok", **kw)
        self.assertEqual(did, f"snapshot-pr-9-{branch_b[:12]}")
        rpt = (self.co / ".agent-runs" / "report.md").read_text("utf-8")
        self.assertTrue(branch_b in rpt and head_a not in rpt)
        fin = next(" ".join(c[0]) for c in calls if " finish " in " ".join(c[0]))
        self.assertIn(f"--reviewed-commit {branch_b}", fin)

    def test_rejection_cases_isolated_with_exact_errors_and_no_downstream_calls(self) -> None:
        u = "https://e/7"
        cases = [
            ("bad-url", {}, "bad", None, None, r"^cannot parse pull request number", 0),
            ("rev-fail", {"rev_rc": 1}, u, None, None, r"^git rev-parse .* failed", 1),
            ("rev-bad", {"rev_out": "b"}, u, None, None, r"^invalid head commit", 1),
            ("bad-disp", {}, u, "{bad", None, r"^invalid dispatch file ", 1),
            ("bad-log", {}, u, '{"dispatch":"p1"}', "{bad", r"^invalid run log ", 1),
            ("stop-fail", {"stop_rc": 1}, u, '{"dispatch":"p1"}', "", r"^record-run stop", 2),
            ("num-fail", {"num_rc": 1}, u, None, None, r"^git diff numstat failed", 2),
            ("tier-fail", {"tier_rc": 1}, u, None, None, r"^pick-review-tier failed", 3),
            ("tier-bad", {"tier_out": "b"}, u, None, None, r"^invalid pick-review-tier", 3),
            ("tier-empty", {"tier_out": "{}"}, u, None, None, r"^invalid pick-review", 3),
            ("disp-fail", {"dispatch_rc": 1}, u, None, None, r"^record-run dispatch", 4),
            ("spec-fail", {"spec_rc": 1}, u, None, None, r"^spec-check failed", 5),
            ("fin-fail", {"finish_rc": 1}, u, None, None, r"^record-run finish failed", 6),
            ("iss-fail", {"issues_rc": 1}, u, None, None, r"^snapshot-issues failed", 7),
        ]
        for name, kw, url, djson, rlog, pat, max_calls in cases:
            with self.subTest(name=name):
                (ar := self.root / f"c-{name}" / ".agent-runs").mkdir(parents=True)
                (ar / "dispatch.json").write_text(djson, "utf-8") if djson is not None else None
                (ar / "run-log.jsonl").write_text(rlog, "utf-8") if rlog is not None else None
                runner, calls = self.make_runner(**kw)
                kw_r = {"gh_env": GH_ENV, "clean_env": ENV, "runner": runner}
                with self.assertRaisesRegex(ERR, pat):
                    FINISH(ar.parent, self.wt, url, "1", **kw_r)
                self.assertEqual(len(calls), max_calls)
                self.assertEqual(ar.joinpath("report.md").exists(), max_calls >= 5)


if __name__ == "__main__":
    unittest.main()
