import io
import os
import runpy
import subprocess  # nosec B404
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock

S = Path(__file__).resolve().parent
MAIN = runpy.run_path(str(S / "refresh-official-snapshots.py"))["main"]
NOW = datetime(2026, 12, 20, 2, tzinfo=UTC)
TA, TB = "a" * 40, "b" * 40
LS = os.stat_result((0o100600, 0, 0, 1, 0, 0, 12, 0, 0, 0))
ENV = {
    "PATH": os.environ.get("PATH", "/usr/bin"),
    "GH_TOKEN": "amb-gh",  # nosec B105
    "GITHUB_TOKEN": "amb-ghb",  # nosec B105
}
EXPECTED_FINISH_STEPS = (
    "git rev-parse",
    "git diff --numstat",
    "pick-review-tier.py",
    "record-run.py dispatch",
    "spec-check.py",
    "record-run.py finish",
)


def _step_label(cmd: list[str]) -> str:
    if cmd[0] == "git":
        if "rev-parse" in cmd:
            return "git rev-parse"
        if "--numstat" in cmd:
            return "git diff --numstat"
        return "git"
    if cmd[0] == "gh":
        return "gh"
    script = Path(cmd[1]).name if len(cmd) > 1 else cmd[0]
    if script == "record-run.py" and len(cmd) > 2:
        return f"record-run.py {cmd[2]}"
    return script


class RefreshIssueEnvTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.co, self.st, tok = self.root / "s", self.root / "v", self.root / "tok"
        self.co.mkdir()
        self.st.mkdir()
        tok.write_text("tok-val\n", encoding="utf-8")
        self.addCleanup(os.close, fd := os.open(self.st / "l", os.O_CREAT | os.O_RDWR, 0o600))
        self.args = ["--checkout-dir", str(self.co), "--state-dir", str(self.st)]
        self.args += ["--token-file", str(tok), "--lock-fd", str(fd)]

    def make_proc(self, *, tip: str = ""):
        calls, cp = [], subprocess.CompletedProcess
        snap = f"{tip}\trefs/heads/chore/snapshots-version-day\n" if tip else ""
        replies = [
            ("gh pr list", "[]"),
            ("gh pr create", "https://e/pr/7\n"),
            ("check-snapshot-pull-request", "ok: 1\n"),
            ("check-sources-and-questions", "1 ok\n"),
            ("pick-review-tier", '{"tier":"High trust"}'),
            ("--numstat", "5\t0\tdata/snapshots/ca-dmv.md\n\n"),
            ("rev-parse", f"{TA}\n"),
            ("get-url", "https://x.com/f.git\n"),
        ]

        def proc(cmd, cwd, env, inp=None):
            calls.append((list(cmd), dict(env)))
            s = " ".join(cmd)
            if cmd[0] == "git" and "ls-remote" in cmd:
                out = f"{TA}\trefs/heads/develop\n" if "develop" in s else snap
                return cp(cmd, 0, out, "")
            if cmd[3:5] == ["worktree", "add"]:
                data = Path(cmd[cmd.index("-B") + 2]) / "data"
                data.mkdir(parents=True, exist_ok=True)
                (data / "sources.yaml").write_text("sources: []\n", encoding="utf-8")
            for pat, out in replies:
                if pat in s:
                    return cp(cmd, 0, out, "")
            return cp(cmd, 0, "", "")

        return proc, calls

    def run_entry(self, proc):
        out, err = io.StringIO(), io.StringIO()

        def fetch(cmd, _e):
            (Path(cmd[cmd.index("--output-dir") + 1]) / "status.json").write_text("{}\n")
            return 0

        kw = {
            "env": ENV,
            "fetch_runner": fetch,
            "process_runner": proc,
            "chown_user": lambda *_: None,
            "lstat": lambda _p: LS,
            "now": lambda: NOW,
        }
        with mock.patch("sys.stdout", out), mock.patch("sys.stderr", err):
            rc = MAIN(self.args, **kw)
        return rc, out.getvalue(), err.getvalue()

    def assert_finish_env_isolated(self, calls, expected_steps):
        ip = next(i for i, c in enumerate(calls) if "pr create" in " ".join(c[0]))
        is_ = next(i for i, c in enumerate(calls) if "snapshot-issues.py" in " ".join(c[0]))
        self.assertEqual(is_, len(calls) - 1)
        mid = calls[ip + 1 : is_]
        self.assertEqual(tuple(_step_label(cmd) for cmd, _ in mid), expected_steps)
        for cmd, cenv in mid:
            self.assertNotEqual(cmd[0], "gh")
            self.assertNotIn("GH_TOKEN", cenv)
            self.assertNotIn("GITHUB_TOKEN", cenv)
            self.assertNotIn("tok-val", str(cmd))
        iss_cmd, iss_env = calls[is_]
        self.assertEqual(iss_env.get("GH_TOKEN"), "tok-val")
        self.assertNotIn("GITHUB_TOKEN", iss_env)
        self.assertNotIn("tok-val", str(iss_cmd))

    def test_finish_subprocesses_strip_tokens_while_issue_sync_gets_gh_token(self):
        proc, calls = self.make_proc()
        self.assertEqual(self.run_entry(proc), (0, "https://e/pr/7\n", ""))
        self.assert_finish_env_isolated(calls, EXPECTED_FINISH_STEPS)

    def test_prior_unclosed_dispatch_stop_and_resume_also_strip_tokens(self):
        ar = self.co / ".agent-runs"
        ar.mkdir(parents=True)
        (ar / "dispatch.json").write_text('{"dispatch":"prev-1","pr":1}', encoding="utf-8")
        (ar / "run-log.jsonl").write_text('{"event":"dispatch","dispatch":"prev-1"}\n', "utf-8")
        proc, calls = self.make_proc()
        self.assertEqual(self.run_entry(proc)[0], 0)
        with_stop = (EXPECTED_FINISH_STEPS[0], "record-run.py stop", *EXPECTED_FINISH_STEPS[1:])
        self.assert_finish_env_isolated(calls, with_stop)

        (ar / "run-log.jsonl").write_text('{"event":"finish","dispatch":"prev-1"}\n', "utf-8")
        proc_r, calls_r = self.make_proc(tip=TB)
        self.assertEqual(self.run_entry(proc_r)[0], 0)
        self.assert_finish_env_isolated(calls_r, EXPECTED_FINISH_STEPS)


if __name__ == "__main__":
    unittest.main()
