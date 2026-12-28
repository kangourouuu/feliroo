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
REPO_ON_DRIVE_C = "Users/user/Personal/feliroo"


class GitCDriveRootsAndSourcingTest(HookGuardTestCase):
    def setUp(self):
        super().setUp()
        self.base = self.repo
        drive = "" if os.name == "nt" else "C:"
        self.repo = self.base / drive / REPO_ON_DRIVE_C
        self.repo.mkdir(parents=True)
        self.from_drive_root = self.repo.as_posix()[3:] if os.name == "nt" else REPO_ON_DRIVE_C
        home = mock.patch.dict(os.environ, {"HOME": str(self.base / "elsewhere")})
        home.start()
        self.addCleanup(home.stop)

    def send_on(self, platform, command):
        with mock.patch("sys.platform", platform):
            return self.send("Bash", {"command": command}, cwd=str(self.base))

    def test_git_c_bare_drive_root_then_relative_folder_is_denied_on_windows(self):
        for root in ("/c", "/c/", "/cygdrive/c", "/proc/cygdrive/c"):
            for action in ("rm -r .claude", "rm -r .", "checkout -- ."):
                command = f"git -C {root} -C {self.from_drive_root} {action}"
                with self.subTest(command=command):
                    self.assertEqual(self.send_on("win32", command)[0], 2)
        for command in ("git -C /c/x rm -r .", "git -C ~/x rm -r ."):
            with self.subTest(command=command):
                self.assertEqual(self.send_on("win32", command), (0, ""))
        for root in ("/c", "/cygdrive/c", "/proc/cygdrive/c"):
            command = f"git -C {root} -C {self.from_drive_root} rm -r .claude"
            with self.subTest(platform="darwin", command=command):
                self.assertEqual(self.send_on("darwin", command), (0, ""))

    def test_sourcing_a_file_is_denied(self):
        parent = self.repo.parent
        for platform in ("win32", "darwin"):
            for command in (
                ". ./h.sh; rm -rf ~/feliroo",
                "source h.sh; rm -rf ~/feliroo",
                "builtin source h.sh",
                "command . h.sh",
                'eval "$(cat h.sh)"; rm -rf ~/feliroo',
                f"eval 'HOME={parent}'; rm -rf ~/feliroo",
            ):
                with self.subTest(platform=platform, command=command):
                    self.assertEqual(self.send_on(platform, command)[0], 2)
        for command in ("./script.sh", "bash script.sh", "git -C . status"):
            with self.subTest(command=command):
                self.assertEqual(self.send_on("darwin", command), (0, ""))
