import contextlib
import io
import os
import runpy
import subprocess  # nosec B404
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPT_PATH = Path(__file__).resolve().with_name("check-test-strength.py")
SCRIPT = runpy.run_path(str(SCRIPT_PATH))
SUMMARY = "GITHUB_STEP_SUMMARY"
BEAT = """import sys, time
LIMIT = 60
end = time.monotonic() + LIMIT
while time.monotonic() < end:
    open(sys.argv[1], 'a').write('x')
    time.sleep(0.05)
"""
GIT_SETTINGS = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
    "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z",
    "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z",
}
LOAD = """import runpy
import unittest
from pathlib import Path

HARNESS = Path(__file__).resolve().parent
"""


def loading_test(script, *body):
    lines = "".join(f"        {line}\n" for line in body)
    return (
        f'{LOAD}SCRIPT = runpy.run_path(str(HARNESS / "{script}"))\n\n\n'
        f"class ScriptTest(unittest.TestCase):\n    def test_script(self):\n{lines}"
    )


def git(repo, *args):
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    return subprocess.check_output(  # nosec B603, B607
        ["git", *args], cwd=repo, env=env | GIT_SETTINGS, text=True
    )


def write_files(root, files):
    for name, content in files.items():
        path = root / "scripts" / "harness" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")


def commit(repo, files):
    write_files(repo, files)
    git(repo, "add", "--all")
    git(repo, "commit", "--quiet", "--allow-empty", "--message", "Change files")


def make_repo(folder, base, head):
    repo = folder / "repo"
    repo.mkdir()
    git(repo, "init", "--quiet", "--initial-branch", "work")
    commit(repo, {"empty.txt": "", **base})
    git(repo, "update-ref", "refs/remotes/origin/develop", "HEAD")
    commit(repo, head)
    return repo


def read_sections(report):
    sections: dict[str, list[str]] = {}
    for line in report.splitlines():
        if line.startswith("- "):
            sections[next(reversed(sections))].append(line)
        else:
            sections[line.partition(":")[0]] = []
    return sections


def run_check(repo, *args, summary=None):
    output = io.StringIO()
    env = {key: value for key, value in os.environ.items() if key != SUMMARY}
    if summary:
        env[SUMMARY] = str(summary)
    with (
        contextlib.chdir(repo),
        contextlib.redirect_stdout(output),
        mock.patch.dict(os.environ, env, clear=True),
    ):
        code = SCRIPT["main"](["--jobs", "2", *args])
    if code != 0:
        raise AssertionError(f"exit {code}: {output.getvalue()}")
    return output.getvalue()


class StrengthTestCase(unittest.TestCase):
    def make_folder(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        return Path(temp.name).resolve()

    def assert_only_in(self, sections, expected, text):
        found = [name for name, lines in sections.items() if any(text in line for line in lines)]
        self.assertEqual(found, [expected], f"{text}: {sections}")


class TemporaryFolderTestCase(StrengthTestCase):
    def setUp(self):
        self.folder = self.make_folder()
        self.beat = self.folder / "beat.txt"
        self.temporary = self.folder / "temporary"
        self.temporary.mkdir()
        patch = mock.patch.object(tempfile, "tempdir", str(self.temporary))
        patch.start()
        self.addCleanup(patch.stop)

    def beat_grows(self):
        before = self.beat.stat().st_size
        time.sleep(0.6)
        return self.beat.stat().st_size > before
