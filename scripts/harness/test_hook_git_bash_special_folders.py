import os
import runpy
from pathlib import Path
from typing import Any
from unittest import mock

HARNESS_DIR = Path(__file__).resolve().parent
FIXTURES = HARNESS_DIR / "fixtures" / "hooks"
HookGuardTestCase: Any = runpy.run_path(str(FIXTURES / "hook-guard-test-case.py"))[
    "HookGuardTestCase"
]


class GitBashSpecialFolderTest(HookGuardTestCase):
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

    def move_repo_to_the_temporary_folder(self):
        cwd, temp = self.repo, self.repo.parent.as_posix()
        if os.name != "nt":
            temp = "C:/Users/user/Temp"
            self.repo = cwd / temp / "feliroo"
            self.repo.mkdir(parents=True)
        variables = mock.patch.dict(os.environ, {"TMP": temp, "TEMP": temp})
        variables.start()
        self.addCleanup(variables.stop)
        return cwd, self.repo.name

    def test_repository_named_through_the_temporary_folder_is_denied(self):
        cwd, name = self.move_repo_to_the_temporary_folder()
        self.assert_denied_on_windows(
            cwd,
            [
                f"rm -rf /tmp/{name}",
                f"rm -rf /TMP/{name}",
                f"rm -rf /./tmp//{name}",
                "rm -rf /tmp",
                f"cd /tmp && rm -rf {name}",
                f"cd /tmp/{name} && rm -rf .claude",
                f"git -C /tmp/{name} rm -r .",
                f"git -C /tmp rm -r {name}",
            ],
            "agents do not",
        )

    def test_paths_that_climb_out_of_the_temporary_folder_are_denied(self):
        cwd, name = self.move_repo_to_the_temporary_folder()
        self.assert_denied_on_windows(
            cwd, [f"rm -rf /tmp/../Temp/{name}", "rm -rf /tmp/x/../../other"], "cannot verify"
        )
        drive_path = runpy.run_path(str(HARNESS_DIR / "hook-command-dirs.py"))["drive_path"]
        temp = "C:\\Users\\user\\Temp"
        with (
            mock.patch("sys.platform", "win32"),
            mock.patch.dict(os.environ, {"TMP": temp}),
        ):
            for folder, path in ((temp, "../c/x"), ("C:/Users/user/temp/a", "../../x")):
                with self.subTest(folder=folder), self.assertRaisesRegex(ValueError, "climbs"):
                    drive_path(path, folder)
            self.assertEqual(drive_path("../b", f"{temp}\\a"), "../b")
            self.assertEqual(drive_path("../b", "C:/Users/user/Temporary"), "../b")

    def test_harmless_temporary_paths_stay_allowed(self):
        cwd, name = self.move_repo_to_the_temporary_folder()
        self.write("message.txt", "[fix] Good subject\n")
        self.assert_allowed_on(
            "win32",
            cwd,
            [
                "cd /tmp && ls 2>/dev/null",
                "cd /tmp && rm -rf other-folder",
                "rm -rf /tmp/other-folder",
                "echo ok > /tmp/out.txt",
                "git -C /tmp/other-folder rm -r .",
                f"git commit -F /tmp/{name}/message.txt",
            ],
        )

    def test_only_the_null_device_may_be_written_after_an_unknown_folder(self):
        self.assert_allowed_on("win32", self.repo, ["cd /opt && ls 2>/dev/null"])
        self.assert_denied_on_windows(
            self.repo, ["cd /opt && ls 2>dev/null", "cd /opt && ls 2>null"], "cannot verify"
        )

    def test_temporary_folder_is_not_mapped_off_windows(self):
        cwd, name = self.move_repo_to_the_temporary_folder()
        self.assert_allowed_on("darwin", cwd, [f"rm -rf /tmp/{name}", "rm -rf /tmp/x/../../y"])

    def test_repository_folders_named_through_the_process_folder_are_denied(self):
        name = self.repo.name
        self.assert_denied_on_windows(
            self.repo,
            [
                "rm -rf /proc/self/cwd/.claude",
                "rm -rf /proc/self/cwd",
                "rm -rf /proc/./self//cwd/.claude",
                f"rm -rf /proc/self/cwd/../{name}",
                "cp -r docs /proc/self/cwd/.claude",
                "git -C /proc/self/cwd rm -r .",
                "git -C docs -C /proc/self/cwd/.claude rm -r .",
                "cd docs; git -C /proc/self/cwd/../.claude rm -r .",
            ],
            "agents do not",
        )

    def test_process_folder_after_an_unknown_folder_is_denied(self):
        self.assert_denied_on_windows(
            self.repo, ['cd "$FOLDER" && rm -rf /proc/self/cwd/x'], "cannot verify"
        )

    def test_git_through_the_process_folder_after_an_unknown_folder_is_denied(self):
        self.assert_denied_on_windows(
            self.repo,
            [
                'cd "$FOLDER" && git -C /proc/self/cwd/ push',
                "cd /opt; git -C /proc/self/cwd push origin chore/sample",
                'cd "$FOLDER" && git -C /proc/self/cwd/ commit -m "[fix] Good subject"',
                'cd "$FOLDER" && git -C /proc/self/cwd/ branch -D chore/sample',
                'cd "$FOLDER" && git -C /proc/self/cwd/ -C docs push',
                'cd "$FOLDER" && git -C /proc/self/cwd/ -C /c/other push origin chore/sample',
            ],
            "cannot verify the folder",
        )

    def test_git_through_the_process_folder_is_denied_in_the_known_folder(self):
        self.assert_denied_on_windows(
            self.repo,
            ["git -C /proc/self/cwd/ push", "cd docs && git -C /proc/self/cwd/.. push"],
            "through /proc or /dev",
        )

    def test_temporary_folder_without_its_variables_is_not_guessed(self):
        drive_path = runpy.run_path(str(HARNESS_DIR / "hook-command-dirs.py"))["drive_path"]
        with (
            mock.patch("sys.platform", "win32"),
            mock.patch("os.name", "nt"),
            mock.patch.dict(os.environ, {"TMP": "", "TEMP": ""}),
        ):
            for name in ("tmp", "TMP"):
                with self.assertRaisesRegex(ValueError, "cannot verify the folder"):
                    drive_path(f"/{name}/x", "C:/work")
            self.assertEqual(drive_path("../x", "C:/work/sample"), "../x")

    def test_harmless_process_folder_paths_are_only_read(self):
        self.assert_denied_on_windows(
            self.repo,
            [
                "git -C /proc/self/cwd/ status",
                "rm -rf /proc/self/cwd/build",
                "echo ok > /proc/self/cwd/notes.txt",
                "git -C /proc/self/cwd/docs rm -r old",
            ],
            "through /proc or /dev",
        )
        self.assert_allowed_on("win32", self.repo, ["cat /proc/self/cwd/.claude/notes.md"])

    def test_process_folder_is_not_mapped_off_windows(self):
        self.assert_allowed_on("darwin", self.repo, ["rm -rf /proc/self/cwd/unrelated-folder"])

    def test_home_folder_is_read_from_home_when_the_profile_differs(self):
        parent, name = self.repo.parent, self.repo.name
        homes = {"HOME": str(parent), "USERPROFILE": str(parent / "elsewhere")}
        with mock.patch.dict(os.environ, homes):
            self.assert_denied_on_windows(
                self.repo,
                [f"rm -rf ~/{name}", f"cd ~ && rm -rf {name}", f"mv ~/{name}/.claude ~/x"],
                "agents do not",
            )
            self.assert_allowed_on(
                "win32", self.repo, ["rm -rf ~/other-folder", "cd ~ && ls 2>/dev/null"]
            )
