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


class GitBashDrivePathTest(HookGuardTestCase):
    def setUp(self):
        super().setUp()
        home = mock.patch.dict(os.environ, {"HOME": str(self.repo.parent)})
        home.start()
        self.addCleanup(home.stop)

    def move_repo_to_drive_c(self):
        base = self.repo
        windows_form = base.as_posix()
        if os.name != "nt":
            windows_form = "C:/Users/user/Personal/feliroo"
            self.repo = base / windows_form
            self.repo.mkdir(parents=True)
        return base, windows_form, f"/{windows_form[0].lower()}{windows_form[2:]}"

    def send_on(self, platform, cwd, kind, tool_input):
        with mock.patch("sys.platform", platform):
            return self.send(kind, tool_input, cwd=str(cwd))

    def test_git_bash_drive_removal_of_the_repository_is_denied_on_windows(self):
        cwd, windows_form, drive_form = self.move_repo_to_drive_c()
        parent = drive_form.rsplit("/", 1)[0]
        expected = self.send_on("win32", cwd, "Bash", {"command": f"rm -rf {windows_form}"})
        self.assertEqual(expected[0], 2)
        for command in (f"rm -rf {drive_form}", f"cd {parent} && rm -rf {self.repo.name}"):
            with self.subTest(command=command):
                self.assertEqual(self.send_on("win32", cwd, "Bash", {"command": command}), expected)

    def test_git_bash_drive_write_to_protected_file_is_denied_by_resolved_path_on_windows(self):
        cwd, _, drive_form = self.move_repo_to_drive_c()
        target = {"file_path": f"{drive_form}/.agent-runs/run-log.jsonl"}
        code, message = self.send_on("win32", cwd, "Write", target)
        self.assertEqual(code, 2)
        self.assertIn("agents do not edit .agent-runs/run-log.jsonl", message)

    def test_git_bash_drive_form_is_not_rewritten_off_windows(self):
        cwd, _, drive_form = self.move_repo_to_drive_c()
        for kind, tool_input in (
            ("Bash", {"command": f"rm -rf {drive_form}"}),
            ("Write", {"file_path": f"{drive_form}/.agent-runs/run-log.jsonl"}),
        ):
            with self.subTest(tool_input=tool_input):
                self.assertEqual(self.send_on("darwin", cwd, kind, tool_input), (0, ""))

    def test_paths_that_only_look_like_a_drive_are_not_rewritten(self):
        cwd, _, _ = self.move_repo_to_drive_c()
        self.assertEqual(self.send_on("win32", cwd, "Bash", {"command": "rm -rf /c"})[0], 2)
        drive_path = runpy.run_path(str(HARNESS_DIR / "hook-command-dirs.py"))["drive_path"]
        with mock.patch("sys.platform", "win32"):
            self.assertEqual(drive_path("/c/x"), "C:/x")
            for path in ("/cc/x", "/c", "c/x", "/1/x", "a/c/x", "./c/x"):
                with self.subTest(path=path):
                    self.assertEqual(drive_path(path), path)

    def test_git_bash_drive_removal_outside_the_repository_stays_allowed_on_windows(self):
        cwd, _, drive_form = self.move_repo_to_drive_c()
        other = f"{drive_form.rsplit('/', 1)[0]}/other-folder"
        self.assertEqual(
            self.send_on("win32", cwd, "Bash", {"command": f"rm -rf {other}"}), (0, "")
        )

    def test_git_bash_drive_folder_given_to_git_c_is_resolved_on_windows(self):
        cwd, windows_form, drive_form = self.move_repo_to_drive_c()
        other = f"{drive_form.rsplit('/', 1)[0]}/other-folder"
        expected = self.send_on("win32", cwd, "Bash", {"command": f"git -C {windows_form} rm -r ."})
        self.assertEqual(expected[0], 2)
        for folder, result in ((drive_form, expected), (other, (0, ""))):
            with self.subTest(folder=folder):
                command = {"command": f"git -C {folder} rm -r ."}
                self.assertEqual(self.send_on("win32", cwd, "Bash", command), result)

    def test_git_bash_drive_files_read_by_the_guard_are_found_on_windows(self):
        cwd, _, drive_form = self.move_repo_to_drive_c()
        self.write("message.txt", "[fix] Good subject\n")
        self.write("valid.md", (cwd / "valid.md").read_text(encoding="utf-8"))
        commit, spec = f"git commit -F {drive_form}/message.txt", f"{drive_form}/valid.md"
        for command in (commit, f"orca orchestration worker-start --spec-file {spec}"):
            with self.subTest(command=command):
                self.assertEqual(self.send_on("win32", cwd, "Bash", {"command": command}), (0, ""))

    def climb_through_root_commands(self, drive_form, name):
        letter, other_letter = drive_form[1], "e" if drive_form[1] == "d" else "d"
        return (
            f"rm -rf /{letter}/../{letter}/{name}",
            f"rm -rf /{other_letter}/../{letter}/{name}",
            f"cd /{letter}/.. && rm -rf {letter}/{name}",
            f"git -C /{letter}/../{letter}/{name} rm -r .",
        )

    def test_git_bash_paths_through_the_root_to_the_repository_are_denied_on_windows(self):
        cwd, _, drive_form = self.move_repo_to_drive_c()
        for command in self.climb_through_root_commands(drive_form, drive_form[3:]):
            with self.subTest(command=command):
                code, _ = self.send_on("win32", cwd, "Bash", {"command": command})
                self.assertEqual(code, 2)

    def test_git_bash_paths_through_the_root_to_another_folder_are_not_repository_denials(self):
        cwd, _, drive_form = self.move_repo_to_drive_c()
        other = f"{drive_form[3:].rsplit('/', 1)[0]}/other-folder"
        for command in self.climb_through_root_commands(drive_form, other):
            with self.subTest(command=command):
                _, message = self.send_on("win32", cwd, "Bash", {"command": command})
                self.assertNotIn("agents do not", message)

    def test_relative_paths_that_climb_above_the_drive_root_are_denied_on_windows(self):
        _, windows_form, drive_form = self.move_repo_to_drive_c()
        climb = "../" * (windows_form.count("/") + 1)
        other = f"{drive_form[1:].rsplit('/', 1)[0]}/other-folder"
        for name in (drive_form[1:], other):
            with self.subTest(name=name):
                command = {"command": f"rm -rf {climb}{name}"}
                code, message = self.send_on("win32", windows_form, "Bash", command)
                self.assertEqual(code, 2)
                self.assertIn("climbs above the drive root", message)

    def test_cygdrive_forms_of_the_drive_are_resolved_on_windows(self):
        cwd, _, drive_form = self.move_repo_to_drive_c()
        other = f"{drive_form.rsplit('/', 1)[0]}/other-folder"
        expected = self.send_on("win32", cwd, "Bash", {"command": f"rm -rf {drive_form}"})
        self.assertEqual(expected[0], 2)
        for prefix in ("/proc/cygdrive", "/cygdrive", "/CYGDRIVE"):
            for path, result in ((drive_form, expected), (other, (0, ""))):
                with self.subTest(path=f"{prefix}{path}"):
                    command = {"command": f"rm -rf {prefix}{path}"}
                    self.assertEqual(self.send_on("win32", cwd, "Bash", command), result)
        drive_path = runpy.run_path(str(HARNESS_DIR / "hook-command-dirs.py"))["drive_path"]
        with mock.patch("sys.platform", "win32"):
            self.assertEqual(drive_path("/proc/cygdrive/d/../c/x"), "C:/x")
            for path in ("/cygdrive/c", "/proc/cygdrive/c", "/cygdrive/cc/x", "/proc/c/x"):
                with self.subTest(path=path):
                    self.assertEqual(drive_path(path), path)
        with mock.patch("sys.platform", "darwin"):
            self.assertEqual(drive_path("/cygdrive/c/x"), "/cygdrive/c/x")

    def test_home_paths_that_climb_above_the_drive_root_are_denied_on_windows(self):
        cwd, _, drive_form = self.move_repo_to_drive_c()
        home = {"HOME": "C:/Users/user", "USERPROFILE": "C:/Users/user"}
        with mock.patch.dict(os.environ, home):
            for command in (
                f"rm -rf ~/../../../{drive_form[1:]}",
                f"cd ~/../../.. && rm -rf {drive_form[1:]}",
            ):
                with self.subTest(command=command):
                    code, _ = self.send_on("win32", cwd, "Bash", {"command": command})
                    self.assertEqual(code, 2)
            self.assertEqual(self.send_on("win32", cwd, "Bash", {"command": "rm -rf ~/x"}), (0, ""))

    def test_bare_drive_roots_are_denied_on_windows(self):
        cwd, _, _ = self.move_repo_to_drive_c()
        roots = (
            "/c",
            "/c/",
            "/cygdrive/c",
            "/cygdrive/c/",
            "/proc/cygdrive/c",
            "/proc/cygdrive/c/",
        )
        commands = [f"rm -rf {root}" for root in roots]
        commands += ["cd /c && rm -rf .", "cd /c/ && rm -rf Users"]
        for command in commands:
            with self.subTest(platform="win32", command=command):
                code, _ = self.send_on("win32", cwd, "Bash", {"command": command})
                self.assertEqual(code, 2)
            with self.subTest(platform="darwin", command=command):
                self.assertEqual(self.send_on("darwin", cwd, "Bash", {"command": command}), (0, ""))
        for command in ("rm -rf /c/x", "rm -rf ~/x"):
            with self.subTest(platform="win32", command=command):
                self.assertEqual(self.send_on("win32", cwd, "Bash", {"command": command}), (0, ""))
        drive_path = runpy.run_path(str(HARNESS_DIR / "hook-command-dirs.py"))["drive_path"]
        with mock.patch("sys.platform", "win32"):
            for path in ("/cc/x", "/c.x", "c/x", "/1/x"):
                with self.subTest(path=path):
                    self.assertEqual(drive_path(path), path)
