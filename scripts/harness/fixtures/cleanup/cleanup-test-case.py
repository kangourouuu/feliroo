import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess  # nosec B404
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT_PATH = Path(__file__).resolve().parents[2] / "cleanup-pr-branches.py"
GIT = shutil.which("git") or "git"
PR = 12
HEAD = "chore/sample"
GITIGNORE = ".env*\nnode_modules/\n.next/\n__pycache__/\n.DS_Store\n.coverage\n.agent-runs/\n"
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull} | {
    f"GIT_{role}_{key}": value
    for role in ("AUTHOR", "COMMITTER")
    for key, value in (("NAME", "Test"), ("EMAIL", "test@example.invalid"))
}


def git(cwd: Path, *args: str) -> str:
    command = [GIT, *args]
    done = subprocess.run(command, cwd=cwd, check=True, capture_output=True, text=True)  # nosec B603
    return done.stdout.strip()


def put(root: Path, name: str, text: str = "x\n") -> None:
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(text, encoding="utf-8")


def commit(root: Path, name: str, text: str = "x\n") -> str:
    put(root, name, text)
    git(root, "add", "--", name)
    git(root, "commit", "-m", f"[chore] Change {name}")
    return git(root, "rev-parse", "HEAD")


class CleanupTestCase(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("cleanup_pr_branches", SCRIPT_PATH)
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)
        patched = mock.patch.dict(os.environ, GIT_ENV)
        patched.start()
        self.addCleanup(patched.stop)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.origin, self.repo = self.root / "origin.git", self.root / "repo"
        git(self.root, "init", "--bare", "-b", "main", str(self.origin))
        git(self.root, "init", "-b", "main", str(self.repo))
        git(self.repo, "remote", "add", "origin", str(self.origin))
        commit(self.repo, ".gitignore", GITIGNORE)
        git(self.repo, "switch", "-c", "develop")
        commit(self.repo, "notes.sql", "-- old note\n-- kept note\nselect 1;\n")
        self.author = self.add_worktree("author", "user/author")
        git(self.author, "switch", "-c", HEAD)
        commit(self.author, "notes.sql", "-- new note\n-- kept note\nselect 1;\n")
        self.reviewed = commit(self.author, "pages/[id].txt")
        self.reviewer = self.add_worktree("reviewer", "user/reviewer", self.reviewed)
        self.other = self.add_worktree("other", "user/other")
        commit(self.repo, "unrelated.txt")
        git(self.repo, "merge", "--squash", HEAD)
        git(self.repo, "commit", "-m", "[chore] Sample (#12)")
        self.log = [self.entry("author", "user/author"), self.entry("reviewer", "user/reviewer")]
        git(self.repo, "push", "origin", "main", "develop", HEAD)
        self.pull = {
            "headRefName": HEAD,
            "headRefOid": self.reviewed,
            "isCrossRepository": False,
            "mergeCommit": {"oid": git(self.repo, "rev-parse", "HEAD")},
        }
        self.edit_orca, self.calls, self.fail_removal = (lambda data: data), [], False
        self.archive_root = self.root / "cleanup-notes"

    def add_worktree(self, name: str, branch: str, start: str = "develop") -> Path:
        git(self.repo, "worktree", "add", "-b", branch, str(self.root / name), start)
        put(self.root / name, ".agent-runs/dispatch.json")
        put(self.root / name, ".agent-runs/report.md")
        return self.root / name

    def entry(self, name: str, created: str | None, pr: int | None = PR, **extra) -> dict:
        path = str(self.root / name)
        return {
            "event": "dispatch",
            "pr": pr,
            "dispatch": f"ctx_{name}",
            "worktree": path,
            "created_on_branch": created,
        } | extra

    def external(self, args: list[str], cwd: Path) -> bytes:
        self.calls.append(args)
        if args[:3] == ["gh", "pr", "view"]:
            return json.dumps(self.pull).encode()
        if args[:3] == ["orca", "worktree", "list"]:
            blocks = [
                block.splitlines()
                for block in git(self.repo, "worktree", "list", "--porcelain").split("\n\n")
            ]
            rows = [
                {"path": b[0].removeprefix("worktree "), "branch": b[2].partition(" ")[2]}
                for b in blocks
            ]
            return json.dumps(
                self.edit_orca({"ok": True, "result": {"worktrees": rows, "truncated": False}})
            ).encode()
        self.assertEqual(args[:4], ["orca", "worktree", "rm", "--worktree"])
        self.assertEqual(len(args), 5)
        if self.fail_removal:
            raise self.mod.StopCleanup("orca refused")
        git(self.repo, "worktree", "remove", args[4].removeprefix("path:"))
        return b""

    def state(self) -> tuple:
        refs = "for-each-ref", "refs/heads"
        files = sorted(
            str(path)
            for path in self.root.rglob("*")
            if ".git" not in path.parts and self.origin not in path.parents
        )
        return (
            git(self.repo, *refs),
            git(self.origin, *refs),
            git(self.repo, "worktree", "list"),
            files,
        )

    def run_cleanup(self, *flags: str, cwd: Path | None = None) -> tuple[int, str]:
        put(
            self.repo,
            ".agent-runs/run-log.jsonl",
            "".join(json.dumps(entry) + "\n" for entry in self.log),
        )
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = self.mod.main(
                [str(PR), *flags],
                external=self.external,
                cwd=cwd or self.repo,
                archive_root=self.archive_root,
            )
        return code, output.getvalue()

    def assert_stops(self, expected: str, cwd: Path | None = None) -> None:
        put(self.repo, ".agent-runs/run-log.jsonl")
        before = self.state()
        code, output = self.run_cleanup("--apply", cwd=cwd)
        self.assertEqual(code, 1, output)
        self.assertIn(expected, output)
        self.assertIn("Ask the user", output)
        self.assertEqual(self.state(), before)
        self.assertFalse([call for call in self.calls if call[:3] == ["orca", "worktree", "rm"]])

    def branches(self, repo: Path) -> set[str]:
        return set(git(repo, "for-each-ref", "--format=%(refname:short)", "refs/heads").split())
