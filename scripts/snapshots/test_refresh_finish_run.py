import contextlib
import os
import runpy
import subprocess  # nosec B404
import sys
import tempfile
import unittest
from pathlib import Path

S = Path(__file__).resolve().parent
SPEC, MOD = S.parent / "harness" / "spec-check.py", runpy.run_path(str(S / "refresh-finish-run.py"))
FINISH, ERR = MOD["finish_snapshot_run"], MOD["FinishRunError"]
PARSE_PR, UNCLOSED = MOD["parse_pr_number"], MOD["_unclosed_dispatch"]
PICK_TIER, WRITE_REPORT = MOD["_pick_tier"], MOD["_write_report"]
DIFF_STATS, DEF_RUNNER = MOD["_diff_stats"], MOD["default_runner"]
TA, TB, U, REF = "A" * 40, "b" * 40, "https://e/7", "refs/heads/chore/snapshots-2026-12-30"
ENV = {"PATH": os.environ.get("PATH", "/usr/bin")}
GH_ENV = ENV | {"GH_TOKEN": "tok-val"}  # nosec B105
GC = ["git", "-c", "gc.auto=0", "-c", "maintenance.auto=false"]


class FinishRunUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.co, self.wt = self.root / "co", self.root / "wt"
        list(map(Path.mkdir, (self.co, self.wt)))

    def call(self, co: Path, url: str, runner, proof: str = "1") -> str:
        kw = {"gh_env": GH_ENV, "clean_env": ENV, "runner": runner, "branch": REF[11:]}
        return FINISH(co, self.wt, url, proof, **kw)

    def make_runner(self, **ov: int | str):
        calls, cp = [], subprocess.CompletedProcess
        tbl = [("rev-parse", "rev", f"{TA}\n"), ("y stop", "stop", ""), ("spec-check", "spec", "")]
        tbl += [("--numstat", "num", "5\t2\tdata/snapshots/ca-dmv.md\n-\t-\ta.bin\n\n")]
        tbl += [("pick-review-tier", "tier", '{"tier":"Normal"}'), ("y dispatch", "dispatch", "")]
        tbl += [("y finish", "finish", ""), ("snapshot-issues", "issues", "")]

        def runner(cmd, cwd, env, inp=None):
            calls.append((list(cmd), Path(cwd), dict(env), inp))
            for pat, k, d in tbl:
                if pat in " ".join(cmd):
                    rc = ov.get(f"{k}_rc", 0)
                    err = ov.get(f"{k}_err", "err") if rc else ""
                    return cp(cmd, rc, ov.get(f"{k}_out", d), err)
            return cp(cmd, 0, "", "")

        return runner, calls

    def test_parse_pr_number_and_default_runner(self) -> None:
        self.assertEqual((PARSE_PR("https://e/pr/7"), PARSE_PR(" https://e/pr/45/ ")), (7, 45))
        for bad in ("", "bad", "https://e/0", "https://e/pr/-1", "https://e/pr/7/files"):
            self.assertRaisesRegex(ERR, r"^cannot parse pull request number", PARSE_PR, bad)
        res = DEF_RUNNER([sys.executable, "-c", "print(input())"], self.root, ENV, "ok\n")
        self.assertEqual((res.returncode, res.stdout.strip()), (0, "ok"))

    def test_unclosed_dispatch_cases(self) -> None:
        (ar := self.co / ".agent-runs").mkdir()
        df, rl = ar / "dispatch.json", ar / "run-log.jsonl"
        self.assertIsNone(UNCLOSED(df, rl))
        for raw in ("[]", "{}", '{"dispatch":"  "}', '{"dispatch":123}'):
            df.write_text(raw, "utf-8")
            self.assertIsNone(UNCLOSED(df, rl))
        df.write_text("{bad", "utf-8")
        self.assertRaisesRegex(ERR, r"^invalid dispatch file ", UNCLOSED, df, rl)
        df.write_text('{"dispatch":"prev-nolog"}', "utf-8")
        self.assertEqual(UNCLOSED(df, rl), "prev-nolog")
        rl.write_text("{bad\n", "utf-8")
        self.assertRaisesRegex(ERR, r"^invalid run log ", UNCLOSED, df, rl)
        rl.write_text('\n[]\n{"event":"finish","dispatch":"o"}\n{"dispatch":"prev-nolog"}\n')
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
        self.assertEqual(subprocess.run(cmd, check=False).returncode, 0)  # nosec B603

    def test_finish_snapshot_run_happy_and_prior_dispatch(self) -> None:
        runner, calls = self.make_runner()
        did = self.call(self.co, "https://e/pr/7/", runner, "1 ok")
        self.assertEqual(did, f"snapshot-pr-7-{TA[:12].lower()}")
        g, py, br = ["git", "-C", str(self.wt)], sys.executable, "chore/snapshots-2026-12-30"
        c, w, ar = self.co, self.wt, self.co / ".agent-runs"
        df, rl, rp = ar / "dispatch.json", ar / "run-log.jsonl", ar / "report.md"
        pt, rec = str(SPEC.with_name("pick-review-tier.py")), str(SPEC.with_name("record-run.py"))
        sf, st = w / "data/sources.yaml", w / "data/snapshots/status.json"
        c0 = [*g, "rev-parse", "--verify", REF]
        c1 = [*g, "diff", "--no-renames", "--numstat", f"origin/develop...{REF}"]
        c2 = [py, pt, "--stage", "pr", "--author", "antigravity", "--lines", "7", "--files"]
        c2 += ["data/snapshots/ca-dmv.md", "a.bin", "--business-rule", "no"]
        c3 = [py, rec, *f"dispatch --run-log {rl} --pr 7 --worktree {c}".split()]
        c3 += ["--branch", br, "--dispatch", did, "--agent", "refresh-official-snapshots"]
        c3 += ["--model", "none", "--tier", "Normal"]
        c4 = [py, str(SPEC), str(rp), "--kind", "report"]
        c5 = [py, rec, *f"finish --run-log {rl} --pr 7 --dispatch {did}".split()]
        c5 += ["--outcome", "succeeded", "--verdict", "NOT REVIEWED", "--reviewed-commit", TA]
        c6 = [py, str(S / "snapshot-issues.py"), str(st), "--sources-file", str(sf)]
        exp = [(c0, w, ENV), (c1, w, ENV), (c2, w, ENV), (c3, c, ENV), (c4, c, ENV), (c5, c, ENV)]
        self.assertEqual([(x[0], x[1], x[2]) for x in calls], [*exp, (c6, w, GH_ENV)])
        df.write_text('{"dispatch":"prev-1"}', "utf-8")
        rl.write_text('{"event":"dispatch","dispatch":"prev-1"}\n', "utf-8")
        r_stop, c_stop = self.make_runner()
        self.call(c, "https://e/8", r_stop, "ok")
        s_e = [py, rec, *f"stop --run-log {rl} --dispatch prev-1 --reason".split()]
        s_e += ["interrupted earlier run"]
        self.assertEqual((c_stop[1][0], c_stop[1][1], c_stop[1][2]), (s_e, c, ENV))
        df.write_text('{"dispatch":"prev-done"}', "utf-8")
        for ev in ("finish", "stop"):
            rl.write_text(f'{{"event":"{ev}","dispatch":"prev-done"}}\n')
            r_no, c_no = self.make_runner()
            self.call(c, "https://e/8", r_no, "ok")
            self.assertFalse(any(" stop " in " ".join(x[0]) for x in c_no))

    def test_finish_uses_snapshot_branch_when_head_detached(self) -> None:
        def git(cwd: Path, *args: str) -> str:
            res = subprocess.run(  # nosec B603
                [*GC, *args], cwd=cwd, capture_output=True, text=True, timeout=15, check=True
            )
            return res.stdout.strip()

        (w := self.wt).joinpath("data/snapshots").mkdir(parents=True)
        (f := w / "data/snapshots/ca-dmv.md").write_text("v1\n", "utf-8")
        (sf := w / "data/sources.yaml").write_text("sources: []\n", "utf-8")
        (st := w / "data/snapshots/status.json").write_text("{}\n", "utf-8")
        s1 = "init -b develop|config user.name T|config user.email t@e|add .|commit -m base"
        s2 = "update-ref refs/remotes/origin/develop HEAD|checkout -b chore/snapshots-2026-12-30"
        [git(w, *x.split()) for x in f"{s1}|{s2}".split("|")]
        f.write_text("v1\nv2\n", "utf-8")
        s3 = "add .|commit -m snap|checkout --detach origin/develop"
        [git(w, *x.split()) for x in s3.split("|")]
        head_a, branch_b = git(w, "rev-parse", "HEAD"), git(w, "rev-parse", REF)
        calls: list[tuple[list[str], Path]] = []

        def wrap(cmd, cwd, env, inp=None):
            calls.append((list(cmd), Path(cwd)))
            if "snapshot-issues" in cmd[1]:
                return subprocess.CompletedProcess(cmd, 0, "", "")
            return DEF_RUNNER(cmd, cwd, env, inp)

        kw = {"gh_env": GH_ENV, "clean_env": ENV, "runner": wrap}
        with contextlib.chdir(self.root):
            res_ds = DIFF_STATS(Path("wt"), "origin/develop", DEF_RUNNER, ENV, branch=REF[11:])
            self.assertEqual(res_ds, (1, ["data/snapshots/ca-dmv.md"]))
            did = FINISH(Path("co"), Path("wt"), "https://e/pr/9", "1 ok", branch=REF[11:], **kw)
        c, rp, rev = self.co, self.co / ".agent-runs/report.md", f"origin/develop...{REF}"
        self.assertEqual((did, calls[6][0][4]), (f"snapshot-pr-9-{branch_b[:12]}", str(sf)))
        self.assertTrue(all(cwd in (c, w) for _, cwd in calls) and str(c) in calls[3][0])
        self.assertEqual([calls[i][0][2] for i in (0, 4, 6)], [str(w), str(rp), str(st)])
        d_cmd = ["git", "-C", str(w), "diff", "--no-renames", "--numstat", rev]
        self.assertEqual(calls[1][0], d_cmd)
        t_cmd, rpt = " ".join(calls[2][0]), rp.read_text("utf-8")
        self.assertIn("--lines 1 --files data/snapshots/ca-dmv.md --business-rule no", t_cmd)
        self.assertTrue(branch_b in rpt and head_a not in rpt and "status.json" not in t_cmd)
        self.assertTrue("- data/snapshots/ca-dmv.md" in rpt and "status.json" not in rpt)
        self.assertIn(f"--reviewed-commit {branch_b}", " ".join(calls[5][0]))

    def test_rejection_cases_isolated(self) -> None:
        cases: list[tuple[str, dict[str, int | str], str, str | None, str | None, str, int]] = [
            ("bad-url", {}, "bad", None, None, r"^cannot parse pull request number", 0),
            ("rev-fail", {"rev_rc": 1}, U, None, None, r"^git rev-parse .* failed", 1),
            ("rev-bad", {"rev_out": "b"}, U, None, None, r"^invalid head commit", 1),
            ("bad-disp", {}, U, "{bad", None, r"^invalid dispatch file ", 1),
            ("bad-log", {}, U, '{"dispatch":"p1"}', "{bad", r"^invalid run log ", 1),
            ("stop-fail", {"stop_rc": 1}, U, '{"dispatch":"p1"}', "", r"^record-run stop", 2),
            ("num-fail", {"num_rc": 1}, U, None, None, r"^git diff numstat failed", 2),
            ("tier-fail", {"tier_rc": 1}, U, None, None, r"^pick-review-tier failed", 3),
            ("tier-bad", {"tier_out": "b"}, U, None, None, r"^invalid pick-review-tier", 3),
            ("tier-empty", {"tier_out": "{}"}, U, None, None, r"^invalid pick-review", 3),
            ("disp-fail", {"dispatch_rc": 1}, U, None, None, r"^record-run dispatch", 4),
            ("spec-fail", {"spec_rc": 1}, U, None, None, r"^spec-check failed", 5),
            ("fin-fail", {"finish_rc": 1}, U, None, None, r"^record-run finish failed", 6),
            ("iss-fail", {"issues_rc": 1}, U, None, None, r"^snapshot-issues failed", 7),
        ]
        for name, kw, url, djson, rlog, pat, max_calls in cases:
            (ar := self.root / f"c-{name}" / ".agent-runs").mkdir(parents=True)
            (ar / "dispatch.json").write_text(djson, "utf-8") if djson is not None else None
            (ar / "run-log.jsonl").write_text(rlog, "utf-8") if rlog is not None else None
            runner, calls = self.make_runner(**kw)
            self.assertRaisesRegex(ERR, pat, self.call, ar.parent, url, runner)
            self.assertEqual((len(calls), (ar / "report.md").exists()), (max_calls, max_calls >= 5))


if __name__ == "__main__":
    unittest.main()
