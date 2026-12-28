import shutil
import subprocess  # nosec B404
import sys
import tempfile
import unittest
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent
REPO_ROOT = HARNESS_DIR.parents[1]
IDENTITY = ("-c", "user.name=hook-test", "-c", "user.email=hook-test@example.invalid")
SUBJECT_ERROR = "is not '[feature|bug|fix|chore] Description'"
FAKE_GATE = (
    "import sys\n"
    "open('gate-calls.log', 'a').write(' '.join(sys.argv[1:]) + '\\n')\n"
    "sys.exit({code})\n"
)


def git(cwd: Path, *args: str, check: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(  # nosec B603, B607
        ["git", *IDENTITY, *args], cwd=cwd, capture_output=True, text=True, check=check
    )


def commit_file(repo: Path, name: str, subject: str) -> subprocess.CompletedProcess:
    (repo / name).write_text(f"{subject}\n", encoding="utf-8")
    git(repo, "add", name, check=True)
    return git(repo, "commit", "-q", "-m", subject)


def head_subject(repo: Path) -> str:
    return git(repo, "log", "-1", "--format=%s").stdout.strip()


def set_gate(repo: Path, code: int) -> None:
    (repo / "scripts" / "harness" / "quality-gate.py").write_text(
        FAKE_GATE.format(code=code), encoding="utf-8"
    )


def make_repo(temp: Path, gate_code: int) -> Path:
    repo = temp / "work"
    repo.mkdir()
    git(repo, "init", "--quiet", "-b", "chore/sample", check=True)
    commit_file(repo, "seed.txt", "[chore] Seed")
    shutil.copytree(REPO_ROOT / ".githooks", repo / ".githooks")
    shutil.copytree(
        HARNESS_DIR,
        repo / "scripts" / "harness",
        ignore=shutil.ignore_patterns("__pycache__", "fixtures", "test_*.py"),
    )
    set_gate(repo, gate_code)
    subprocess.run(  # nosec B603
        [sys.executable, str(repo / "scripts" / "harness" / "install-git-hooks.py")],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    return repo


def gate_ran(repo: Path) -> bool:
    return (repo / "gate-calls.log").exists()


class CommitHooksTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = make_repo(Path(temp.name).resolve(), gate_code=0)

    def test_commit_subject_without_a_type_is_rejected(self):
        done = commit_file(self.repo, "thing.txt", "fix the thing")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(SUBJECT_ERROR, done.stderr)
        self.assertEqual(head_subject(self.repo), "[chore] Seed")

    def test_commit_subject_with_a_type_is_accepted(self):
        done = commit_file(self.repo, "thing.txt", "[fix] Fix the thing")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(head_subject(self.repo), "[fix] Fix the thing")

    def test_commit_subject_with_leading_spaces_is_rejected(self):
        message_file = self.repo.parent / "COMMIT_MSG"
        message_file.write_text("  [fix] Fix the thing\n", encoding="utf-8")
        done = subprocess.run(  # nosec B603
            [
                sys.executable,
                str(self.repo / "scripts" / "harness" / "git-hook-checks.py"),
                "commit-msg",
                str(message_file),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(SUBJECT_ERROR, done.stderr)

    def test_commit_subject_with_control_or_nbsp_first_line_is_rejected(self):
        for prefix in ("\x0b", "\x0c", "\xa0\n"):
            with self.subTest(prefix=prefix):
                done = commit_file(self.repo, "thing.txt", f"{prefix}[fix] Fix the thing")
                self.assertNotEqual(done.returncode, 0)
                self.assertIn(SUBJECT_ERROR, done.stderr)
                self.assertEqual(head_subject(self.repo), "[chore] Seed")

    def test_failing_quick_gate_stops_the_commit(self):
        set_gate(self.repo, 1)
        done = commit_file(self.repo, "thing.txt", "[fix] Fix the thing")
        self.assertNotEqual(done.returncode, 0)
        self.assertEqual(head_subject(self.repo), "[chore] Seed")
        calls = (self.repo / "gate-calls.log").read_text(encoding="utf-8")
        self.assertEqual(calls.strip(), "--quick")


class PrePushHooksTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.remote = root / "remote.git"
        git(root, "init", "--quiet", "--bare", str(self.remote), check=True)
        self.repo = make_repo(root, gate_code=0)
        git(self.repo, "remote", "add", "origin", str(self.remote), check=True)

    def push(self, refspec: str) -> subprocess.CompletedProcess:
        return git(self.repo, "push", "origin", refspec)

    def remote_branches(self) -> list[str]:
        return git(self.remote, "for-each-ref", "--format=%(refname)", "refs/heads").stdout.split()

    def checkout_new_branch(self, name: str) -> None:
        git(self.repo, "checkout", "-q", "-b", name, check=True)

    def test_branch_without_a_type_prefix_is_refused(self):
        self.checkout_new_branch("main-work")
        done = self.push("main-work")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("branch main-work is not named <type>/<description>", done.stderr)
        self.assertEqual(self.remote_branches(), [])

    def test_typed_branch_is_pushed(self):
        self.checkout_new_branch("chore/x")
        done = self.push("chore/x")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.remote_branches(), ["refs/heads/chore/x"])

    def test_direct_push_to_develop_or_main_is_refused(self):
        self.checkout_new_branch("chore/x")
        for protected in ("develop", "main"):
            with self.subTest(branch=protected):
                done = self.push(f"HEAD:refs/heads/{protected}")
                self.assertNotEqual(done.returncode, 0)
                self.assertIn(f"direct push to {protected} is refused", done.stderr)
        self.assertEqual(self.remote_branches(), [])

    def test_deleting_develop_or_main_is_refused(self):
        self.checkout_new_branch("chore/x")
        self.assertEqual(self.push("chore/x").returncode, 0)
        sha = git(self.repo, "rev-parse", "HEAD").stdout.strip()
        for protected in ("develop", "main"):
            git(self.remote, "update-ref", f"refs/heads/{protected}", sha, check=True)
            with self.subTest(branch=protected):
                done = self.push(f":refs/heads/{protected}")
                self.assertNotEqual(done.returncode, 0)
                self.assertIn(f"direct push to {protected} is refused", done.stderr)
                self.assertIn(f"refs/heads/{protected}", self.remote_branches())

    def test_deleting_an_ordinary_branch_is_allowed(self):
        self.checkout_new_branch("chore/x")
        self.assertEqual(self.push("chore/x").returncode, 0)
        done = self.push(":refs/heads/chore/x")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.remote_branches(), [])

    def test_the_pushed_branch_name_is_checked_not_the_current_branch(self):
        self.checkout_new_branch("chore/x")
        done = self.push("chore/x:refs/heads/main-work")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("branch main-work is not named <type>/<description>", done.stderr)
        self.assertEqual(self.remote_branches(), [])

    def test_a_commit_other_than_the_checked_out_head_is_refused(self):
        self.checkout_new_branch("chore/x")
        commit_file(self.repo, "second.txt", "[chore] Second")
        done = self.push("HEAD~1:refs/heads/chore/old")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("checked-out HEAD", done.stderr)
        self.assertEqual(self.remote_branches(), [])

    def test_failing_full_gate_stops_the_push(self):
        set_gate(self.repo, 1)
        self.checkout_new_branch("chore/x")
        done = self.push("chore/x")
        self.assertNotEqual(done.returncode, 0)
        self.assertTrue(gate_ran(self.repo))
        self.assertEqual(self.remote_branches(), [])
