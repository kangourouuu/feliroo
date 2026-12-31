import contextlib
import io
import json
import os
import runpy
import subprocess  # nosec B404
import tempfile
import unittest
from pathlib import Path
from typing import Any

HARNESS_DIR = Path(__file__).resolve().parent
SCRIPT_PATH = HARNESS_DIR / "merge-pr.py"
CLEANUP_INPUTS_PATH = HARNESS_DIR / "cleanup-inputs.py"
fixture = runpy.run_path(str(HARNESS_DIR / "fixtures" / "cleanup" / "cleanup-test-case.py"))
CleanupTestCase: Any = fixture["CleanupTestCase"]
HEAD, PR, git = (fixture[name] for name in ("HEAD", "PR", "git"))
CP = subprocess.CompletedProcess
HEAD_OID, MERGE_OID, PUSHED_OID = "1" * 40, "2" * 40, "3" * 40
MERGE_CMD = ["gh", "pr", "merge", "12", "--squash", "--match-head-commit", HEAD_OID]
RUN_URL = "https://github.com/kangourouuu/feliroo/actions/runs"
PASS_CHECKS = [{"name": "merge-gates", "bucket": "pass", "state": "S", "link": f"{RUN_URL}/10"}]


def porcelain(entries: list[tuple[Path, str]]) -> str:
    lines = [f"worktree {p}\nHEAD {HEAD_OID}\nbranch refs/heads/{b}" for p, b in entries]
    return "\n\n".join(lines) + "\n"


def log_row(event: str, pr: int, worktree: Path, created: str | None) -> dict[str, Any]:
    return {"event": event, "pr": pr, "worktree": str(worktree), "created_on_branch": created}


def merged_record(worktree: str, created: str, **extra: Any) -> dict[str, Any]:
    base = {"event": "merged", "pr": 12, "branch": "chore/sample", "worktree": worktree}
    refs = {"created_on_branch": created, "merge_commit": MERGE_OID, "reviewed_commit": HEAD_OID}
    return base | refs | extra


def cleanup_flags(calls: list[list[str]]) -> list[bool]:
    return ["--apply" in c for c in calls if Path(c[1]).name == "cleanup-pr-branches.py"]


def make_runner(worktrees: list[tuple[Path, str]], **opts: Any) -> tuple[list[list[str]], Any]:
    calls: list[list[str]] = []
    live_head = opts.get("head_oid", HEAD_OID)

    def runner(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        nonlocal live_head
        calls.append(args)
        script = Path(args[1]).name if len(args) >= 2 else ""
        if script == "check-merge-gates.py":
            live_head = opts.get("head_after_gates", live_head)
            codes = opts.get("gate_codes")
            code = codes.pop(0) if codes is not None else opts.get("gate_code", 0)
            return CP(args, code, opts.get("gate_first_stdout", "FAIL\n") if code else "PASS\n", "")
        if args[:3] == ["gh", "pr", "checks"]:
            seq = opts.get("checks_seq")
            item = seq.pop(0) if seq is not None else PASS_CHECKS
            return CP(args, *(item if isinstance(item, tuple) else (0, json.dumps(item), "")))
        if args[:3] == ["gh", "run", "rerun"]:
            return CP(args, 0, "", "")
        if args[:3] == ["gh", "pr", "view"] and "headRefOid,headRefName" in args:
            name = opts.get("head_branch", "chore/sample")
            return CP(args, 0, json.dumps({"headRefOid": live_head, "headRefName": name}), "")
        if args[:3] == ["gh", "pr", "merge"]:
            if "--match-head-commit" in args and args[-1] != live_head:
                return CP(args, 1, "", "Head branch was modified")
            return CP(args, opts.get("merge_code", 0), "", opts.get("merge_stderr", ""))
        if args[:3] == ["gh", "pr", "view"] and "mergeCommit" in args:
            oid = opts.get("merge_oid", MERGE_OID)
            return CP(args, 0, json.dumps({"mergeCommit": {"oid": oid}}), "")
        if args == ["git", "worktree", "list", "--porcelain"]:
            return CP(args, 0, porcelain(worktrees), "")
        if args == ["git", "symbolic-ref", "--quiet", "--short", "HEAD"]:
            b = opts.get("root_branch", worktrees[0][1] if worktrees else "develop")
            return CP(args, 0 if b else 1, f"{b}\n" if b else "", "")
        if args == ["git", "fetch", "origin", "--prune"]:
            return CP(args, opts.get("fetch_code", 0), "", opts.get("fetch_stderr", ""))
        if args == ["git", "merge", "--ff-only", "origin/develop"]:
            return CP(args, opts.get("ff_code", 0), "", opts.get("ff_stderr", ""))
        if script == "cleanup-pr-branches.py":
            if "--apply" in args:
                return CP(args, 0, opts.get("apply_stdout", "Applied\n"), "")
            return CP(args, opts.get("dry_run_code", 0), opts.get("dry_run_stdout", "Dry ok\n"), "")
        raise AssertionError(f"unexpected command: {args}")

    return calls, runner


class MergePrTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "main-repo"
        self.root.mkdir()
        self.run_log = self.root / ".agent-runs" / "run-log.jsonl"
        self.wt = [(self.root, "develop")]

    def run_main(self, runner: Any, pr: int = 12) -> tuple[int, str]:
        mod = runpy.run_path(str(SCRIPT_PATH))
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            return mod["main"]([str(pr)], runner=runner, cwd=self.root), output.getvalue()

    def read_log(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.run_log.read_text(encoding="utf-8").splitlines()]

    def test_gate_failure_stops_before_merge(self) -> None:
        calls, runner = make_runner(self.wt, gate_code=1)
        code, _ = self.run_main(runner)
        self.assertNotEqual(code, 0)
        self.assertEqual([c[0] for c in calls], ["gh", calls[1][0]])
        self.assertEqual(Path(calls[1][1]).name, "check-merge-gates.py")
        self.assertFalse(self.run_log.exists())

    def test_head_change_and_mismatch_stop_before_appending(self) -> None:
        bad_merge = {"merge_code": 1, "merge_stderr": "Head branch was modified"}
        for opts in ({"head_after_gates": PUSHED_OID}, bad_merge):
            calls, runner = make_runner(self.wt, **opts)
            code, out = self.run_main(runner)
            self.assertTrue(code and "Head branch" in out and not self.run_log.exists())
            got = (len(calls), Path(calls[1][1]).name, calls[4])
            self.assertEqual(got, (5, "check-merge-gates.py", MERGE_CMD))

    def test_successful_merge_appends_one_merged_line_per_worktree(self) -> None:
        author, reviewer, extra = (self.root.parent / n for n in ("wt-a", "wt-r", "wt-e"))
        for path in (author, reviewer, extra):
            path.mkdir()
        self.run_log.parent.mkdir(parents=True, exist_ok=True)
        rows = [
            log_row("dispatch", 12, author, "u/a"),
            log_row("finish", 12, author, "u/a"),
            log_row("dispatch", 12, reviewer, None),
            log_row("dispatch", 99, self.root.parent / "o", "u/o"),
        ]
        self.run_log.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        calls, runner = make_runner(self.wt + [(author, "chore/sample"), (extra, "chore/sample")])
        code, output = self.run_main(runner)
        self.assertEqual(code, 0, output)
        self.assertTrue(calls[4] == MERGE_CMD and not ({"--admin", "--force"} & set(calls[4])))
        self.assertIn(["git", "fetch", "origin", "--prune"], calls)
        self.assertIn(["git", "merge", "--ff-only", "origin/develop"], calls)
        merged = [entry for entry in self.read_log() if entry.get("event") == "merged"]
        self.assertEqual(
            merged,
            [
                merged_record(os.path.realpath(author), "u/a"),
                merged_record(os.path.realpath(reviewer), "chore/sample"),
                merged_record(os.path.realpath(extra), "chore/sample"),
            ],
        )

    def test_no_worktree_and_dry_run_cleanup(self) -> None:
        code, output = self.run_main(make_runner(self.wt)[1])
        self.assertEqual(code, 0, output)
        p = str(self.root / ".agent-runs" / "no-worktree-PR-12")
        self.assertEqual(self.read_log(), [merged_record(p, "chore/sample", worktree_missing=True)])
        calls, bad = make_runner(self.wt, dry_run_code=1, dry_run_stdout="STOP: dirty\n")
        c, out = self.run_main(bad)
        msgs = ("STOP: dirty", "already merged", "cleanup dry run")
        self.assertTrue(c and all(t in out for t in msgs) and cleanup_flags(calls) == [False])

    def test_clean_dry_run_runs_apply(self) -> None:
        calls, runner = make_runner(self.wt, apply_stdout="done: cleaned\n")
        code, output = self.run_main(runner)
        self.assertEqual(code, 0, output)
        self.assertIn("done: cleaned", output)
        self.assertEqual(cleanup_flags(calls), [False, True])


class MissingWorktreeCleanupTests(CleanupTestCase):
    def test_missing_worktree_line_passes_cleanup_reader_and_dry_run(self) -> None:
        for wt in (self.author, self.reviewer):
            git(self.repo, "worktree", "remove", str(wt))
        wts = [(self.repo, "develop"), (self.other, "user/other")]
        oid = self.pull["mergeCommit"]["oid"]
        _, runner = make_runner(wts, head_branch=HEAD, head_oid=self.reviewed, merge_oid=oid)
        with contextlib.redirect_stdout(io.StringIO()):
            code = runpy.run_path(str(SCRIPT_PATH))["main"]([str(PR)], runner=runner, cwd=self.repo)
        self.assertEqual(code, 0)
        run_log = self.repo / ".agent-runs" / "run-log.jsonl"
        expected = os.path.realpath(self.repo / ".agent-runs" / f"no-worktree-PR-{PR}")
        read_run_log = runpy.run_path(str(CLEANUP_INPUTS_PATH))["read_run_log"]
        self.assertEqual(read_run_log(run_log, PR), ({expected}, {HEAD}))
        with contextlib.redirect_stdout(out := io.StringIO()), contextlib.redirect_stderr(out):
            self.assertEqual(self.mod.main([str(PR)], external=self.external, cwd=self.repo), 0)
        for line in (f"git push origin --delete {HEAD}", f"git branch -D {HEAD}"):
            self.assertIn(line, out.getvalue())


if __name__ == "__main__":
    unittest.main()
