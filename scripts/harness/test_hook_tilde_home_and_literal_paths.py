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


class TildeHomeAndLiteralPathTest(HookGuardTestCase):
    def setUp(self):
        super().setUp()
        home = mock.patch.dict(os.environ, {"HOME": str(self.repo.parent)})
        home.start()
        self.addCleanup(home.stop)

    def send_on(self, platform, command):
        with mock.patch("sys.platform", platform):
            return self.send("Bash", {"command": command}, cwd=str(self.repo))

    def assert_denied_on(self, platform, commands, reason=""):
        for command in commands:
            with self.subTest(platform=platform, command=command):
                code, message = self.send_on(platform, command)
                self.assertEqual(code, 2)
                self.assertIn(reason, message)

    def test_git_c_folder_under_the_home_folder_is_resolved_from_home(self):
        for platform in ("win32", "darwin"):
            self.assert_denied_on(
                platform,
                [f"git -C ~/{self.repo.name} rm -r .", f"git -C ~ rm -r {self.repo.name}"],
                "agents do not",
            )
            with self.subTest(platform=platform):
                self.assertEqual(self.send_on(platform, "git -C ~/other rm -r ."), (0, ""))

    def test_git_c_folder_for_another_users_home_is_denied_as_dynamic(self):
        self.assert_denied_on(
            "win32", ["git -C ~nobody/x rm -r ."], "cannot verify dynamic file target"
        )

    def test_tilde_paths_after_a_home_assignment_are_denied(self):
        parent, name = self.repo.parent, self.repo.name
        with mock.patch.dict(os.environ, {"HOME": str(parent / "elsewhere")}):
            self.assert_denied_on(
                "win32",
                [
                    f"HOME={parent}; rm -rf ~/{name}",
                    f"HOME={parent} && rm -rf ~/{name}",
                    f"HOME={parent} rm -rf ~/{name}",
                    f"USERPROFILE={parent}; rm -rf ~/{name}",
                    f"export USERPROFILE={parent} && rm -rf ~/{name}",
                ],
            )
            self.assertEqual(self.send_on("win32", f"rm -rf ~/{name}; HOME={parent}"), (0, ""))

    def test_pushd_to_a_tilde_folder_after_a_home_assignment_is_denied(self):
        parent, name = self.repo.parent, self.repo.name
        with mock.patch.dict(os.environ, {"HOME": str(parent / "elsewhere")}):
            for platform in ("win32", "darwin"):
                self.assert_denied_on(
                    platform,
                    [
                        f"HOME={parent}; pushd ~/{name} && rm -rf .claude",
                        f"HOME={parent} && pushd ~/{name} && rm -rf .claude",
                        f"HOME={parent}; builtin pushd ~/{name} && rm -rf .claude",
                        f"HOME={parent}; pushd -n ~/{name} && popd && rm -rf .claude",
                    ],
                )

    def test_builtins_that_assign_home_from_input_are_denied(self):
        parent, name = self.repo.parent, self.repo.name
        with mock.patch.dict(os.environ, {"HOME": str(parent / "elsewhere")}):
            for platform in ("win32", "darwin"):
                self.assert_denied_on(
                    platform,
                    [
                        f"readarray -t HOME <<< {parent}; rm -rf ~/{name}",
                        f"mapfile -t HOME <<< {parent}; rm -rf ~/{name}",
                        f"readarray -t HOME <<< {parent}; cd ~/{name} && rm -rf .claude",
                        f"read USERPROFILE <<< {parent}; rm -rf ~/{name}",
                        f"printf -v USERPROFILE {parent}; rm -rf ~/{name}",
                        f"mapfile -t USERPROFILE <<< {parent}; rm -rf ~/{name}",
                        f"sleep 1 & wait -n -p HOME; rm -rf ~/{name}",
                    ],
                )
            for command in (
                "read -r line <<< x; rm -rf ~/x",
                "readarray -t lines <<< x; rm -rf ~/x",
                "sleep 1 & wait -n; rm -rf ~/x",
            ):
                with self.subTest(command=command):
                    self.assertEqual(self.send_on("win32", command), (0, ""))

    def test_coproc_named_after_the_home_folder_is_denied(self):
        parent, name = self.repo.parent, self.repo.name
        with mock.patch.dict(os.environ, {"HOME": str(parent / "elsewhere")}):
            for platform in ("win32", "darwin"):
                self.assert_denied_on(
                    platform,
                    [
                        f"mkdir 63 && coproc HOME {{ cat; }}; rm -rf ~/../../{name}",
                        f"coproc USERPROFILE {{ cat; }}; rm -rf ~/{name}",
                    ],
                    "cannot assign override variable",
                )

    def test_variable_names_attached_to_an_option_that_set_home_are_denied(self):
        parent, name = self.repo.parent, self.repo.name
        with mock.patch.dict(os.environ, {"HOME": str(parent / "elsewhere")}):
            for platform in ("win32", "darwin"):
                self.assert_denied_on(
                    platform,
                    [
                        f"read -aHOME <<< {parent}; rm -rf ~/{name}",
                        f"read -raHOME <<< {parent}; rm -rf ~/{name}",
                        f"read -raHOME <<< {parent}; pushd ~/{name} && rm -rf .claude",
                        f"read -aUSERPROFILE <<< {parent}; rm -rf ~/{name}",
                        f"sleep 1 & wait -pHOME; rm -rf ~/{name}",
                        f"sleep 1 & wait -n -pHOME; rm -rf ~/{name}",
                        f"sleep 1 & wait -npUSERPROFILE; rm -rf ~/{name}",
                        f"read -HOME <<< {parent}; rm -rf ~/{name}",
                        f"read -pHOME line <<< {parent}; rm -rf ~/{name}",
                        f"mapfile -tHOME <<< {parent}; rm -rf ~/{name}",
                    ],
                    "cannot assign override variable",
                )
            for command in (
                "read -ra parts <<< x; rm -rf ~/x",
                "read -rp prompt line <<< x; rm -rf ~/x",
                "sleep 1 & wait -n -ppid; rm -rf ~/x",
            ):
                with self.subTest(command=command):
                    self.assertEqual(self.send_on("win32", command), (0, ""))

    def test_quoted_or_escaped_tilde_is_not_read_as_the_home_folder(self):
        name = self.repo.name
        self.assert_denied_on(
            "win32",
            [
                f"mkdir '~' && rm -rf '~/../../{name}'",
                f"rm -rf \\~/../../{name}",
                f'rm -rf "~"/../../{name}',
                f"rm -rf $'\\x7e'/../../{name}",
                f"mkdir '~' && cd '~' && rm -rf ../../{name}",
            ],
        )

    def test_plain_home_subfolder_stays_allowed_and_home_repository_path_stays_denied(self):
        base = self.repo
        self.repo = base / "Personal" / "feliroo"
        self.repo.mkdir(parents=True)
        with mock.patch.dict(os.environ, {"HOME": str(base)}):
            self.assertEqual(self.send_on("win32", "rm -rf ~/x"), (0, ""))
            self.assert_denied_on("win32", ["rm -rf ~/Personal/feliroo"], "agents do not")
