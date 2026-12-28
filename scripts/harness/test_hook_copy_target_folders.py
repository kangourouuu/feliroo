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
guard_copies = runpy.run_path(str(HARNESS_DIR / "hook-copy-guards.py"))["guard_copies"]
IDENTITY = ("-c", "user.name=hook-test", "-c", "user.email=hook-test@example.invalid")
PROGRAMS = ("cp", "mv", "ln", "install")


class CopyTargetFolderTest(HookGuardTestCase):
    def checked_paths(self, program, words):
        checked = []

        def record_path(path, cwd, removes=False, dynamic=False, links=False):
            checked.append(path)

        args = words.split()
        guard_copies(program, args, [False] * len(args), ("/work",), record_path)
        return checked

    def assert_target_checked(self, programs, endings):
        for program in programs:
            for words in endings:
                with self.subTest(program=program, words=words):
                    self.assertIn("other/guard.py", self.checked_paths(program, words))

    def send_on(self, platform, command):
        with mock.patch("sys.platform", platform):
            return self.send("Bash", {"command": command})

    def test_target_folder_inside_a_group_is_checked(self):
        self.assert_target_checked(
            PROGRAMS,
            ["-t other guard.py", "-vt other guard.py", "-vtother guard.py", "guard.py -fvt other"],
        )

    def test_shortened_target_directory_is_checked(self):
        self.assert_target_checked(
            PROGRAMS,
            [
                "--target-directory other guard.py",
                "--target-dir other guard.py",
                "--target-dir=other guard.py",
                "--t other guard.py",
            ],
        )

    def test_backup_suffix_is_not_a_target_folder(self):
        self.assert_target_checked(
            PROGRAMS,
            [
                "-S.bat guard.py other",
                "-St guard.py other",
                "-vSt guard.py other",
                "-S -t guard.py other",
                "--suffix -t guard.py other",
                "--suf -t guard.py other",
                "-S .bat -t other guard.py",
            ],
        )

    def test_values_of_install_options_are_not_target_folders(self):
        self.assert_target_checked(
            ["install"],
            [
                "-mt guard.py other",
                "-ot guard.py other",
                "-gt guard.py other",
                "-o -t guard.py other",
                "-m 755 -vt other guard.py",
            ],
        )
        self.assert_target_checked(["cp"], ["-ot other guard.py", "-gt other guard.py"])

    def test_words_after_a_double_dash_are_not_options(self):
        self.assert_target_checked(PROGRAMS, ["-- -t guard.py other"])

    def test_sources_after_a_grouped_target_folder_stay_checked(self):
        for program in PROGRAMS:
            for option in ("-rvt", "--target-dir"):
                with self.subTest(program=program, option=option):
                    checked = self.checked_paths(program, f"{option} docs .claude notes.md")
                    self.assertIn(".claude", checked)

    def test_time_option_of_rsync_is_not_a_target_folder(self):
        self.assert_target_checked(["rsync"], ["-t guard.py other", "-vt guard.py other"])
        self.assertNotIn(".claude", self.checked_paths("rsync", "-t .claude out"))

    def test_target_folder_in_another_checkout_is_denied(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        other = Path(temp.name).resolve() / "other"
        for args in (
            ("init", "-q"),
            (*IDENTITY, "commit", "-q", "--allow-empty", "-m", "Initial commit"),
            ("worktree", "add", "-q", str(other)),
        ):
            subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True)  # nosec B603 B607
        harness = (other / "scripts" / "harness").as_posix()
        for platform in ("win32", "darwin", "linux"):
            for command in (
                f"cp -vt {harness} hook-guard.py",
                f"install --target-dir {harness} hook-guard.py",
                f"cp -St hook-guard.py {harness}",
                f"rsync -t hook-guard.py {harness}",
            ):
                with self.subTest(platform=platform, command=command):
                    code, message = self.send_on(platform, command)
                    self.assertEqual(code, 2)
                    self.assertIn("in another checkout", message)

    def test_harmless_copies_stay_allowed(self):
        for command in (
            "cp -vt docs notes.md",
            "mv --target-dir docs notes.md",
            "cp -S.bat notes.md docs",
            "rsync -t .claude out",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.shell(command), (0, ""))
