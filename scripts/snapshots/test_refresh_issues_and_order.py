import io
import json
import os
import runpy
import subprocess  # nosec B404
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock

S, TA, TB = Path(__file__).resolve().parent, "a" * 40, "b" * 40
M, L = (E := runpy.run_path(str(S / "refresh-official-snapshots.py")))["main"], E["_load"]
NOW, ENV = datetime(2026, 12, 20, 2, tzinfo=UTC), {"PATH": os.environ.get("PATH", "/usr/bin")}
GC = ["git", "-c", "gc.auto=0", "-c", "maintenance.auto=false"]
LS = os.stat_result((0o100600, 0, 0, 1, 0, 0, 12, 0, 0, 0))
GH = (
    "#!PY\nimport json,os,sys\nfrom pathlib import Path\np=Path(os.environ['GH_ST'])\n"
    "a=sys.argv[1:]\nd=json.loads(p.read_text()) if os.environ.get('GH_TOKEN') else sys.exit(1)\n"
    "if a[1]=='list':print(json.dumps(d[a[0]+'s']))\nelif a[0]=='pr':d['prs']+=[{'number':"
    "len(d['prs'])+1,'state':'OPEN'}];print(f'https://e/pr/{len(d[\"prs\"])}')\nelif a[1]=="
    "'create':d['issues']+=[{'number':1,'state':'OPEN','title':a[a.index('--title')+1]}]\n"
    "else:d['issues'][0]['state']='CLOSED'\np.write_text(json.dumps(d))\n"
)


def _p(ev, m, a, lbl):
    fn = getattr(sys.modules[m], a)
    return mock.patch(f"{m}.{a}", side_effect=lambda *x, **k: (ev.append(lbl), fn(*x, **k))[1])


def git(cwd, *a):
    kw = {"cwd": cwd, "capture_output": True, "text": True, "timeout": 15}
    return subprocess.run([*GC, *a], check=True, **kw).stdout.strip()  # nosec B603


class RefreshIssuesAndOrderTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.co, self.st, tok = self.root / "s", self.root / "v", self.root / "tok"
        [d.mkdir() for d in (self.co, self.st)]
        tok.write_text("tok-val\n", "utf-8")
        self.addCleanup(os.close, fd := os.open(self.st / "l", os.O_CREAT | os.O_RDWR, 0o600))
        self.args = ["--checkout-dir", str(self.co), "--state-dir", str(self.st)]
        self.args += ["--token-file", str(tok), "--lock-fd", str(fd)]

    def run_e(self, ev=None, **kw):
        o, e = io.StringIO(), io.StringIO()
        d = {"env": ENV, "chown_user": lambda *_: None, "now": lambda: NOW, "lstat": lambda _p: LS}
        ft = lambda c, _e: (
            ev.append("fetch-run") if ev is not None else None,
            (Path(c[c.index("--output-dir") + 1]) / "status.json").write_text("{}\n"),
            0,
        )[2]
        with mock.patch("sys.stdout", o), mock.patch("sys.stderr", e):
            return M(self.args, **(d | {"fetch_runner": ft} | kw)), o.getvalue(), e.getvalue()

    def make_proc(self, *, tip="", url="https://e/pr/7", ev=None, **rcs):
        calls, cp, log = [], subprocess.CompletedProcess, (ev if ev is not None else []).append
        t = f"{tip}\trefs/heads/chore/snapshots-version-day\n" if tip else ""
        r1 = f"gh pr list|gh-pr-list|ghl|[];gh pr create|gh-pr-create|gh|{url}\n;pull-request|"
        r2 = "diff-check|diff|ok: 1\n;sources-and|source-check|src|1 ok\n;review-tier|tier|tier|"
        r3 = '{"tier":"High trust"};spec-check|spec-check|spec|;issues.py|issue-sync|issues|;'
        r4 = f"--numstat||num|5\t0\tdata/snapshots/ca-dmv.md\n\n;rev-parse||rev|{TA}\n;get-url|"
        r5 = "|url|https://x.com/f.git\n;y stop|stop|stop|;y dispatch|dispatch|dispatch|"
        tbl = [r.split("|") for r in f"{r1}{r2}{r3}{r4}{r5};y finish|finish|finish|".split(";")]

        def proc(cmd, cwd, env, inp=None):
            calls.append((list(cmd), dict(env)))
            s = " ".join(cmd)
            if cmd[0] == "git":
                for k in ("fetch", "commit", "push"):
                    log("fetch-git" if k == "fetch" else k) if k in cmd else None
                if "ls-remote" in cmd:
                    log("ls-remote" if not ev else "write-tip")
                    return cp(cmd, 0, f"{TA}\trefs/heads/develop\n" if "develop" in s else t, "")
                if cmd[3:5] == ["worktree", "add"]:
                    log(f"worktree-add:{cmd[cmd.index('-B') + 3]}")
                    (w := Path(cmd[cmd.index("-B") + 2]) / "data").mkdir(0o755, True, True)
                    (w / "sources.yaml").write_text("sources: []\n")
            for p, en, k, ov in tbl:
                if p in s:
                    log(en) if en else None
                    return cp(cmd, rcs.get(f"{k}_rc", 0), rcs.get(f"{k}_out", ov), "err")
            return cp(cmd, 0, "", "")

        return proc, calls

    def test_issue_sync_runs_after_pull_request_opens(self):
        proc, calls = self.make_proc(url="https://e/pr/7/")
        self.assertEqual(self.run_e(process_runner=proc), (0, "https://e/pr/7/\n", ""))
        keys = ("pr create", "finish", "snapshot-issues")
        ip, fi, is_ = [next(i for i, x in enumerate(calls) if k in " ".join(x[0])) for k in keys]
        self.assertTrue(ip < fi < is_ and calls[is_][1].get("GH_TOKEN") == "tok-val")
        self.assertTrue("GITHUB_TOKEN" not in calls[is_][1] and "tok-val" not in str(calls[is_][0]))
        (self.st / "last-publish-date").unlink()
        rc, _, err = self.run_e(process_runner=self.make_proc(issues_rc=1)[0])
        self.assertEqual((rc, "snapshot-issues failed" in err), (1, True))

    def test_issue_sync_passes_worktree_sources_file(self):
        proc, calls = self.make_proc(tier_out="", src_out="")
        self.assertEqual(self.run_e(process_runner=proc)[0], 0)
        ic = next(x[0] for x in calls if "snapshot-issues" in " ".join(x[0]))
        wt = f"{(self.st / 'publish-worktree').resolve()}/data"
        want = [f"{wt}/snapshots/status.json", "--sources-file", f"{wt}/sources.yaml"]
        self.assertEqual((ic[2:], str(self.co / "data/sources.yaml") in ic), (want, False))
        self.assertTrue(any("--tier High trust" in " ".join(c[0]) for c in calls))
        self.assertIn("exit 0", (self.co / ".agent-runs/report.md").read_text("utf-8"))

    def test_dispatch_and_finish_recorded_after_pull_request_opens(self):
        (ar := self.co / ".agent-runs").mkdir(parents=True)
        (dp := ar / "dispatch.json").write_text('{"dispatch":"prev-1","pr":1}')
        os.utime(dp, ns=(2 * 10**18,) * 2)
        (ar / "run-log.jsonl").write_text('{"event":"dispatch","dispatch":"prev-1"}\n')
        proc, calls = self.make_proc(tier_out='{"tier":"Normal"}')
        self.assertEqual(self.run_e(process_runner=proc)[0], 0)
        cmds, by = [" ".join(x[0]) for x in calls], lambda k: next(c for c in cmds if k in c)
        did = (disp := by(" dispatch ")).split("--dispatch ")[1].split()[0]
        self.assertLess(cmds.index(by(" stop ")), cmds.index(disp))
        self.assertRegex(did, r"^[A-Za-z0-9_-]+$")
        self.assertIn("--dispatch prev-1 --reason interrupted earlier run", by(" stop "))
        self.assertRegex(by("--stage"), r"pr .*antigravity --lines 5 .*dmv\.md --business-rule no")
        self.assertIn(f"--branch chore/snapshots-version-day --dispatch {did}", disp)
        self.assertIn("--agent refresh-official-snapshots --model none --tier Normal", disp)
        self.assertRegex(by(" finish "), rf"succeeded .*NOT REVIEWED .*--reviewed-commit {TA}")
        t = (rp := ar / "report.md").read_text("utf-8")
        ms = (f"\n**Dispatch:** {did}\n", "ca-dmv.md", "https://e/pr/7", TA, "1 ok")
        self.assertTrue(rp.stat().st_mtime_ns > dp.stat().st_mtime_ns and all(s in t for s in ms))
        dp.write_text('{"dispatch":"prev-c"}')
        (ar / "run-log.jsonl").write_text('{"event":"finish","dispatch":"prev-c"}\n')
        p_r, c_r = self.make_proc(tip=TB)
        r = self.run_e(fetch_runner=lambda *_: 99, process_runner=p_r)[0]
        self.assertEqual((r, any("stop" in x[0] for x in c_r)), (0, False))

    def test_run_order_matches_design(self):
        ev, d = [], "diff-check"
        [L(n) for n in ("refresh-due-state.py", "refresh-publish-pr.py")]
        a = ["ls-remote", "gh-pr-list", "due-check", "fetch-git", "worktree-add:origin/develop"]
        b = ["fetch-run", "write-tip", "commit", d, "source-check", "pr-body", d, "push"]
        c = ["state-write", "gh-pr-create", "tier", "dispatch", "spec-check", "finish"]
        w1, w2 = a + b + [*c, "issue-sync"], [*a[:2], "fetch-git", f"worktree-add:{TB}"]
        w2 += [*b[3:7], *c[1:], "issue-sync"]
        p1 = _p(ev, "refresh_due_state", "is_publish_due", "due-check")
        p2 = _p(ev, "refresh_publish_pr", "atomic_write_text", "state-write")
        p3 = _p(ev, "refresh_publish_pr", "build_pr_body", "pr-body")
        with p1, p2, p3:
            r1, ev1 = self.run_e(ev=ev, process_runner=self.make_proc(ev=ev)[0])[0], list(ev)
            ev.clear()
            r2 = self.run_e(ev=ev, process_runner=self.make_proc(tip=TB, ev=ev)[0])[0]
            self.assertEqual((r1, ev1, r2, ev), (0, w1, 0, w2))

    def test_two_cycles_on_real_clone_second_succeeds(self):
        bare, gh_st = self.root / "o.git", self.root / "gh.json"
        gh_st.write_text('{"prs":[],"issues":[]}')
        (gh := self.root / "gh").write_text(GH.replace("PY", sys.executable))
        gh.chmod(0o755)
        git(self.root, "init", "--bare", "--initial-branch=develop", str(bare))
        [(self.co / d).mkdir() for d in ("data", "scripts")]
        (self.co / "data/sources.yaml").write_text("sources:\n  - id: a\n    url: https://e/a\n")
        (self.co / "scripts/check-sources-and-questions.py").write_text("print('1 ok')\n")
        inst = f"url.{bare.as_uri()}.insteadOf=https://e/f.git"
        i1 = ["init -b develop", "add .", "-c user.name=T -c user.email=t@e commit -m s"]
        i2 = ["remote add origin https://e/f.git", f"-c {inst} push -u origin develop"]
        [git(self.co, *c.split()) for c in i1 + i2]
        approved, cur = git(self.co, "rev-parse", "HEAD"), [NOW, True]
        env = {"PATH": f"{self.root}:{os.environ['PATH']}", "GH_ST": str(gh_st)}

        def proc(cmd, cwd, cenv, inp=None):
            g = cmd[0] == "git" and bool({"ls-remote", "fetch", "push"} & set(cmd))
            c = [*GC, *(["-c", inst] if g else []), *cmd[1:]] if cmd[0] == "git" else cmd
            kw = {"cwd": cwd, "env": dict(cenv) | env, "input": inp, "text": True, "timeout": 15}
            return subprocess.run(c, check=False, capture_output=True, **kw)  # nosec B603

        def fetch(cmd, _e):
            od, d = Path(cmd[cmd.index("--output-dir") + 1]), str(cur[0].date())
            (od / "a.md").write_text(f"ok {d}\n") if not cur[1] else None
            r = {"origin": "u", "captured_on": None if cur[1] else d, "last_checked": d}
            u = r | {"result": "no-file" if cur[1] else "saved", "reason": "ok"}
            return ((od / "status.json").write_text(json.dumps({"a": u})), 0)[1]

        kw = {"env": env, "fetch_runner": fetch, "process_runner": proc, "now": lambda: cur[0]}
        self.assertEqual(self.run_e(**kw)[0], 0)
        tip1 = git(bare, "rev-parse", "refs/heads/chore/snapshots-version-day")
        git(bare, "branch", "-f", "develop", tip1)
        pr1 = {"prs": [{"number": 1, "state": "MERGED", "headRefOid": tip1}]}
        gh_st.write_text(json.dumps(pr1 | {"issues": json.loads(gh_st.read_text())["issues"]}))
        cur[:] = [datetime(2026, 12, 24, 2, tzinfo=UTC), False]
        self.assertEqual(self.run_e(**kw)[0], 0)
        raw = (self.co / ".agent-runs/run-log.jsonl").read_text().splitlines()
        log = [(e["event"], e["pr"]) for e in map(json.loads, raw)]
        st = json.loads(gh_st.read_text())["issues"][0]["state"]
        want = [("dispatch", 1), ("finish", 1), ("dispatch", 2), ("finish", 2)]
        self.assertEqual((git(self.co, "rev-parse", "HEAD"), log, st), (approved, want, "CLOSED"))
        self.assertEqual((self.st / "last-publish-date").read_text("utf-8"), "2026-12-24\n")


if __name__ == "__main__":
    unittest.main()
