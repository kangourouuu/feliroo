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
CYGDRIVE_FOLDERS = (
    "/cygdrive",
    "/cygdrive/",
    "/CYGDRIVE",
    "/CygDrive/",
    "/proc/cygdrive",
    "/proc/cygdrive/",
    "/proc/CYGDRIVE",
)
REMOVAL_COMMANDS = (
    "rm -rf {}",
    "rm -rf -- {}",
    "rm -rf --no-preserve-root {}",
    "rmdir {}",
    "mv {} moved",
    "unlink {}",
    "shred {}",
    "ln -sfn target {}",
    "cp -r source {}",
    "rsync -a --delete source/ {}",
)


class CygdriveFolderRemovalTest(HookGuardTestCase):
    def setUp(self):
        super().setUp()
        self.base = self.repo
        drive = "" if os.name == "nt" else "C:"
        self.repo = self.base / drive / "Users/user/Personal/feliroo"
        self.repo.mkdir(parents=True)
        home = mock.patch.dict(os.environ, {"HOME": str(self.base / "elsewhere")})
        home.start()
        self.addCleanup(home.stop)

    def send_on(self, platform, command):
        with mock.patch("sys.platform", platform):
            return self.send("Bash", {"command": command}, cwd=str(self.base))

    def test_removal_of_the_cygdrive_folders_is_denied_on_windows(self):
        for template in REMOVAL_COMMANDS:
            for folder in CYGDRIVE_FOLDERS:
                command = template.format(folder)
                with self.subTest(platform="win32", command=command):
                    self.assertEqual(self.send_on("win32", command)[0], 2)
                with self.subTest(platform="darwin", command=command):
                    self.assertEqual(self.send_on("darwin", command), (0, ""))

    def test_folders_inside_or_beside_the_cygdrive_folders_stay_allowed(self):
        for path in ("/cygdrive/c/x", "/proc/cygdrive/c/x", "/cc", "~/x"):
            for platform in ("win32", "darwin"):
                with self.subTest(platform=platform, path=path):
                    self.assertEqual(self.send_on(platform, f"rm -rf {path}"), (0, ""))
