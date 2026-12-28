import os
import posixpath
import runpy
from pathlib import Path
from typing import Any
from unittest import mock

HARNESS_DIR = Path(__file__).resolve().parent
FIXTURES = HARNESS_DIR / "fixtures" / "hooks"
HookGuardTestCase: Any = runpy.run_path(str(FIXTURES / "hook-guard-test-case.py"))[
    "HookGuardTestCase"
]
PATHS = runpy.run_path(str(HARNESS_DIR / "hook-git-bash-paths.py"))
PUSH = "'git push origin HEAD:develop'"
REFUSED = "agents do not reach files through /proc or /dev"
REFUSED_PATHS = (
    "/dev/fd/../cwd/.claude",
    "/dev/fd/../../self/cwd/.claude",
    "/proc/self/cwd/.claude",
    "/proc/self/root/proc/self/cwd/.claude",
    "/proc/cygdrive/c/../../self/cwd/.claude",
    "/proc/cygdrive/c/../proc/self/cwd/AGENTS.md",
    "/proc/cygdrive/c/../c/x",
    "/proc/cygdrive/cc/x",
    "/proc/sys/DosDevices/C:/x",
    "/tmp/../proc/self/cwd",  # nosec B108
    "/c/../proc/self/cwd",
    "/./proc//self/cwd",
    "/PROC/self/cwd",
    "/Dev/fd/../cwd",
    "/dev\\fd\\..\\cwd\\.claude",
    "/dev",
    "/proc",
    "/dev/shm/notes.txt",  # nosec B108
    "/dev/null/notes.txt",
    "/dev/null/../../c/x",
    "/dev/fd/3/notes.txt",
    "/dev/fd/three",
    "/dev/nullx",
)
ACCEPTED_PATHS = (
    "/dev/null",
    "/dev/stdin",
    "/dev/stdout",
    "/dev/stderr",
    "/dev/tty",
    "/dev/fd/1",
    "/dev/fd/12",
    "/dev/",
    "/proc/",
    "/device/x",
    "/process/x",
    "docs/dev/x",
    "docs/proc/x",
)


class SpecialFolderRefusalTest(HookGuardTestCase):
    def send_on(self, platform, command):
        with mock.patch("sys.platform", platform):
            return self.send("Bash", {"command": command})

    def assert_denied_on_windows(self, cases):
        for command, reason in cases:
            with self.subTest(command=command):
                code, message = self.send_on("win32", command)
                self.assertEqual(code, 2)
                self.assertIn(reason, message)

    def assert_allowed_on(self, platform, commands):
        for command in commands:
            with self.subTest(platform=platform, command=command):
                self.assertEqual(self.send_on(platform, command), (0, ""))

    def test_paths_that_enter_a_special_folder_are_refused(self):
        repo = self.repo.as_posix()
        from_root = f"/{repo[0].lower()}{repo[2:]}" if os.name == "nt" else repo
        with mock.patch("sys.platform", "win32"):
            for path in (*REFUSED_PATHS, f"/proc/self/cwd/../../..{from_root}"):
                with self.subTest(path=path), self.assertRaisesRegex(ValueError, REFUSED):
                    PATHS["path_readings"](path, "C:/a/b/c/d")

    def test_devices_and_drives_are_accepted(self):
        with mock.patch("sys.platform", "win32"):
            for path in ACCEPTED_PATHS:
                with self.subTest(path=path):
                    self.assertEqual(PATHS["path_readings"](path, "C:/a"), [path])
            for path in ("/proc/cygdrive/c/x", "/proc/cygdrive/c/y/../x", "/PROC/CygDrive/C/x"):
                with self.subTest(path=path):
                    self.assertEqual(PATHS["path_readings"](path, "C:/a")[0], "C:/x")

    def test_every_kind_of_command_refuses_the_special_folders(self):
        folder = "/dev/fd/../cwd"
        commands = [
            f"rm -rf {folder}/.claude",
            f"echo x > {folder}/AGENTS.md",
            f"cp -t {folder} /c/x/AGENTS.md",
            f"git -C {folder} rm -r .",
            f"python3 -c \"open('{folder}/AGENTS.md', 'w')\"",
            f"awk 'BEGIN {{ print 1 > \"{folder}/AGENTS.md\" }}'",
            f"bash {folder}/run.sh",
            f"python3 {folder}/run.py",
        ]
        self.assert_denied_on_windows([(command, REFUSED) for command in commands])
        with mock.patch("sys.platform", "win32"):
            code, message = self.send("Write", {"file_path": f"{folder}/notes.md"})
        self.assertEqual(code, 2)
        self.assertIn(REFUSED, message)

    def test_git_does_not_start_in_a_special_folder(self):
        self.assert_denied_on_windows(
            [
                ("git -C /proc -C self/cwd rm -r .claude", REFUSED),
                ("git -C /dev/ -C fd/../cwd rm -r .claude", REFUSED),
            ]
        )

    def test_harmless_commands_with_devices_and_drives_stay_allowed(self):
        self.assert_allowed_on(
            "win32",
            [
                "echo ok | tee /dev/stderr > /dev/fd/1",
                "rm -rf /proc/cygdrive/c/x",
                "git -C /proc/cygdrive/c/x rm -r old",
                "awk '/dev/ {print $1}' notes.txt",
                "awk '/proc/ {print $1}' notes.txt",
                "cat /proc/version",
            ],
        )

    def test_names_of_standard_input_are_read_in_any_letter_case(self):
        self.assert_denied_on_windows(
            [
                (f"cd /DEV && bash STDIN <<< {PUSH}", "branch develop"),
                (f"cd /PROC && sh Self/FD/0 <<< {PUSH}", "branch develop"),
                (f"bash /DEV/STDIN <<< {PUSH}", "branch develop"),
                (f"bash /DEV/FD/3 3<<< {PUSH}", "cannot read script from /dev/fd/3"),
                ("echo 'print(1)' | python3 /DEV/STDIN", "piped or missing stdin"),
                ("echo 'BEGIN { }' | awk -f /DEV/STDIN", "piped or missing stdin"),
            ]
        )
        self.assert_allowed_on(
            "win32",
            [
                "cd /DEV && bash STDIN <<< 'echo ok'",
                "bash /DEV/STDIN <<< 'echo ok'",
                f"bash STDIN <<< {PUSH}",
            ],
        )

    def test_special_folders_are_ordinary_paths_off_windows(self):
        for platform in ("darwin", "linux"):
            with mock.patch("sys.platform", platform):
                for path in (*REFUSED_PATHS, *ACCEPTED_PATHS):
                    with self.subTest(platform=platform, path=path):
                        self.assertEqual(PATHS["path_readings"](path, "/work"), [path])
                        self.assertEqual(
                            PATHS["normalize_script_path"](path, "/work"),
                            posixpath.normpath(posixpath.join("/work", path)),
                        )
        self.assert_allowed_on(
            "linux",
            [
                "rm -rf /proc/self/cwd/unrelated-folder",
                "git -C /proc/unrelated-folder rm -r old",
                f"bash /DEV/STDIN <<< {PUSH}",
                "bash /proc/self/fd/0 <<< 'echo ok'",
            ],
        )
