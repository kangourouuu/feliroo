import os
import runpy
import subprocess  # nosec B404
import tempfile
from pathlib import Path
from typing import Any
from unittest import mock

HARNESS_DIR = Path(__file__).resolve().parent
FIXTURES = HARNESS_DIR / "fixtures" / "hooks"
HookGuardTestCase: Any = runpy.run_path(str(FIXTURES / "hook-guard-test-case.py"))[
    "HookGuardTestCase"
]
IDENTITY = ("-c", "user.name=hook-test", "-c", "user.email=hook-test@example.invalid")
PUSH = "'git push origin HEAD:develop'"


class GitBashSeparatorTest(HookGuardTestCase):
    def send_on(self, platform, command, cwd):
        with mock.patch("sys.platform", platform):
            return self.send("Bash", {"command": command}, cwd=str(cwd))

    def assert_denied_on_windows(self, cwd, commands, reason):
        for command in commands:
            with self.subTest(command=command):
                code, message = self.send_on("win32", command, cwd)
                self.assertEqual(code, 2)
                self.assertIn(reason, message)

    def assert_allowed_on(self, platform, cwd, commands):
        for command in commands:
            with self.subTest(platform=platform, command=command):
                self.assertEqual(self.send_on(platform, command, cwd), (0, ""))

    def set_variables(self, **values):
        variables = mock.patch.dict(os.environ, values)
        variables.start()
        self.addCleanup(variables.stop)

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True)  # nosec B603 B607

    def add_other_checkout(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        other = Path(temp.name).resolve() / "other"
        self.git("init", "-q")
        self.git(*IDENTITY, "commit", "-q", "--allow-empty", "-m", "Initial commit")
        self.git("worktree", "add", "-q", str(other))
        (other / "scripts" / "harness").mkdir(parents=True)
        return other

    def test_files_placed_in_the_process_folder_of_another_checkout_are_denied(self):
        other = self.add_other_checkout()
        self.assert_denied_on_windows(
            other,
            [
                "cp /c/x/AGENTS.md /proc/self/cwd",
                "cp /c/x/AGENTS.md /proc/self/cwd/",
                "cp -t /proc/self/cwd /c/x/AGENTS.md",
                "cp --target-directory=/proc/self/cwd /c/x/AGENTS.md",
                "install /c/x/AGENTS.md /proc/self/cwd",
                "mv /c/x/AGENTS.md /proc/self/cwd",
                "ln /c/x/AGENTS.md /proc/self/cwd",
                "echo x > '/proc/self/cwd\\AGENTS.md'",
                "echo x | tee '/proc/self/cwd\\AGENTS.md'",
            ],
            "agents do not",
        )
        self.assert_denied_on_windows(
            other / "scripts" / "harness",
            ["cp /c/x/hook-guard.py /proc/self/cwd"],
            "through /proc or /dev",
        )
        self.assert_denied_on_windows(
            other,
            [
                "cp /c/x/notes.md /proc/self/cwd",
                "cp -t /proc/self/cwd /c/x/notes.md",
                "install /c/x/notes.md /proc/self/cwd",
            ],
            "through /proc or /dev",
        )

    def test_files_copied_to_the_home_or_temporary_folder_are_checked_there(self):
        other = self.add_other_checkout()
        elsewhere = str(self.repo.parent / "elsewhere")
        self.set_variables(HOME=str(other), USERPROFILE=elsewhere, TMP=str(other))
        self.assert_denied_on_windows(
            self.repo,
            ["cp /c/x/AGENTS.md ~", "cp /c/x/AGENTS.md /tmp", "cp -t /tmp /c/x/AGENTS.md"],
            "in another checkout",
        )
        self.assert_allowed_on("win32", self.repo, ["cp /c/x/notes.md ~", "cp /c/x/notes.md /tmp"])

    def test_backslash_does_not_hide_the_process_or_temporary_folder(self):
        name = self.repo.name
        self.set_variables(TMP=str(self.repo.parent))
        self.assert_denied_on_windows(
            self.repo,
            [
                "rm -rf '/proc/self/cwd\\.claude'",
                "rm -rf '/proc\\self\\cwd\\.claude'",
                "rm -rf /proc/self/cwd\\\\.claude",
                "git -C '/proc/self/cwd\\.claude' rm -r .",
                f"rm -rf '/tmp\\{name}'",
                f"rm -rf '/tmp\\{name}\\.claude'",
                f"rm -rf '/tmp\\{name}/.claude'",
                f"git -C '/tmp\\{name}' rm -r .",
                f"rm -rf '/proc/self/cwd\\..\\..\\..\\tmp\\{name}'",
                f"git -C '/proc/self/cwd\\..\\..\\..\\tmp\\{name}' rm -r .",
            ],
            "agents do not",
        )
        self.assert_denied_on_windows(
            self.repo,
            ["rm '/proc/self/cwd\\notes.md'", "git -C '/proc/self/cwd\\docs' rm old.md"],
            "through /proc or /dev",
        )
        self.assert_allowed_on("win32", self.repo, ["rm '/tmp\\other-folder\\notes.md'"])

    def test_backslash_does_not_hide_a_script_from_standard_input(self):
        self.assert_denied_on_windows(
            "/",
            [
                f"bash 'dev\\stdin' <<< {PUSH}",
                f"bash '/dev\\stdin' <<< {PUSH}",
                f"cd /dev && bash '.\\stdin' <<< {PUSH}",
            ],
            "branch develop",
        )
        self.assert_denied_on_windows(
            "C:/a/b/c/d",
            [f"bash '/proc/self/cwd\\..\\..\\..\\dev\\stdin' <<< {PUSH}"],
            "through /proc or /dev",
        )
        self.assert_allowed_on("win32", "/", ["bash 'dev\\stdin' <<< 'echo ok'"])

    def test_backslash_does_not_hide_a_drive(self):
        self.assert_denied_on_windows(self.repo, ["rm -rf '/c\\'"], "drive root")
        drive_path = runpy.run_path(str(HARNESS_DIR / "hook-command-dirs.py"))["drive_path"]
        with mock.patch("sys.platform", "win32"):
            for path in ("/c\\x\\y", "/c/x\\y", "/cygdrive\\c\\x\\y"):
                with self.subTest(path=path):
                    self.assertEqual(drive_path(path), "C:/x/y")
            self.assertEqual(drive_path("\\c\\x"), "\\c\\x")

    def test_native_windows_reading_keeps_a_repository_under_c_tmp_protected(self):
        self.set_variables(TMP=str(self.repo.parent / "elsewhere"))
        repo = f"/tmp/{self.repo.name}/repo"  # nosec B108
        self.repo = Path(repo).resolve()
        with self.subTest(tool="Write"), mock.patch("sys.platform", "win32"):
            code, message = self.send("Write", {"file_path": f"{repo}/.agent-runs/run-log.jsonl"})
            self.assertEqual(code, 2)
            self.assertIn("agents do not edit .agent-runs/run-log.jsonl", message)
        self.assert_denied_on_windows(self.repo, [f"rm -rf {repo}/.claude"], "agents do not edit")

    def test_backslash_stays_an_ordinary_character_off_windows(self):
        name = self.repo.name
        self.set_variables(TMP=str(self.repo.parent))
        self.assert_allowed_on(
            "darwin", self.repo, [f"rm -rf '/tmp\\{name}'", f"bash 'dev\\stdin' <<< {PUSH}"]
        )
        paths = runpy.run_path(str(HARNESS_DIR / "hook-git-bash-paths.py"))
        with mock.patch("sys.platform", "darwin"):
            path = "/proc/self/cwd\\x"
            self.assertEqual(paths["path_readings"](path, "/work"), [path])
            self.assertEqual(paths["normalize_script_path"]("a\\b", "/work"), "/work/a\\b")
