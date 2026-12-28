import runpy
import tempfile
import unittest
from pathlib import Path

SUPPORT = runpy.run_path(str(Path(__file__).resolve().parent / "sync-agent-copies-test-support.py"))
WINDOWS_SUPPORT = runpy.run_path(
    str(Path(__file__).resolve().parent / "fixtures" / "windows-test-support.py")
)
write_tree = SUPPORT["write_tree"]


class SyncAgentCopiesTest(unittest.TestCase):
    make_dirs = SUPPORT["make_dirs"]
    run_cli = SUPPORT["run_cli"]

    def test_symlinked_target_file_and_subdir_replaced_without_touching_outside(self):
        tmp, source, target = self.make_dirs()
        outside_file, outside_dir = tmp / "AGENTS.md", tmp / "outside"
        outside_file.write_text("original agents rules\n")
        write_tree(outside_dir, {"my-skill/SKILL.md": "keep me\n"})
        write_tree(source, {"blind-review/SKILL.md": "skill content\n"})
        (target / "blind-review").mkdir(parents=True)
        link_path = target / "blind-review/SKILL.md"
        for link_target in (outside_file, source / "blind-review/SKILL.md"):
            if link_path.is_symlink():
                link_path.unlink()
            WINDOWS_SUPPORT["symlink_or_skip"](link_path, link_target)
            code, stdout, _ = self.run_cli(["--check"], source, target)
            self.assertTrue(
                code == 1
                and "blind-review/SKILL.md" in stdout.splitlines()
                and link_path.is_symlink()
            )
        link_path.unlink()
        WINDOWS_SUPPORT["symlink_or_skip"](link_path, outside_file)
        self.assertEqual(self.run_cli([], source, target)[0], 0)
        self.assertEqual(
            (outside_file.read_text(), link_path.read_text()),
            ("original agents rules\n", "skill content\n"),
        )
        self.assertFalse(link_path.is_symlink())

        (target / "blind-review/SKILL.md").unlink()
        (target / "blind-review").rmdir()
        WINDOWS_SUPPORT["symlink_or_skip"](target / "blind-review", outside_dir)
        sub_code, sub_out, _ = self.run_cli(["--check"], source, target)
        self.assertTrue(sub_code == 1 and "blind-review" in sub_out.splitlines())
        self.assertEqual(self.run_cli([], source, target)[0], 0)
        self.assertEqual((outside_dir / "my-skill/SKILL.md").read_text(), "keep me\n")
        self.assertFalse((target / "blind-review").is_symlink())

    def test_symlinked_claude_parent_refused_without_modifying_outside(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        repo, outside = tmp / "repo", tmp / "outside-claude"
        source, target = repo / ".agents/skills", repo / ".claude/skills"
        write_tree(source, {"blind-review/SKILL.md": "repo skill\n"})
        write_tree(outside, {"skills/my-personal-skill/SKILL.md": "personal\n"})
        WINDOWS_SUPPORT["symlink_or_skip"](repo / ".claude", outside)

        sync_code, _, sync_err = self.run_cli([], source, target)
        check_code, _, check_err = self.run_cli(["--check"], source, target)
        self.assertEqual((sync_code, check_code), (1, 1))
        self.assertTrue(sync_err.strip() and check_err.strip())
        self.assertEqual((outside / "skills/my-personal-skill/SKILL.md").read_text(), "personal\n")
        self.assertFalse((outside / "skills/blind-review").exists())

    def test_symlinked_claude_skills_root_refused_without_modifying_outside(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        repo, outside = tmp / "repo", tmp / "outside-skills"
        source, target = repo / ".agents/skills", repo / ".claude/skills"
        write_tree(source, {"blind-review/SKILL.md": "repo skill\n"})
        write_tree(outside, {"my-skill/SKILL.md": "keep me\n"})
        (repo / ".claude").mkdir(parents=True)
        WINDOWS_SUPPORT["symlink_or_skip"](target, outside)
        sync_code, _, sync_err = self.run_cli([], source, target)
        check_code, _, check_err = self.run_cli(["--check"], source, target)
        self.assertEqual((sync_code, check_code), (1, 1))
        self.assertTrue(sync_err.strip() and check_err.strip())
        self.assertEqual((outside / "my-skill/SKILL.md").read_text(), "keep me\n")
        self.assertFalse((outside / "blind-review").exists())


class SymlinkOrSkipTest(unittest.TestCase):
    def assert_error_not_skip(self, error_type, link, target):
        try:
            WINDOWS_SUPPORT["symlink_or_skip"](link, target)
        except unittest.SkipTest as skip:
            self.fail(f"expected {error_type.__name__}, the setup error was skipped: {skip}")
        except error_type:
            return
        self.fail(f"expected {error_type.__name__}, no error was raised")

    def test_missing_parent_folder_raises_instead_of_skipping(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.assert_error_not_skip(
            FileNotFoundError, tmp / "missing-parent" / "link", tmp / "target"
        )

    def test_existing_link_path_raises_instead_of_skipping(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (tmp / "link").write_text("occupied\n")
        self.assert_error_not_skip(FileExistsError, tmp / "link", tmp / "target")

    def test_windows_privilege_refusal_is_skipped_with_reason(self):
        class PrivilegeRefusingLink:
            def symlink_to(self, target, target_is_directory=False):
                error = OSError("A required privilege is not held by the client")
                error.winerror = 1314
                raise error

        with self.assertRaisesRegex(unittest.SkipTest, "Developer Mode"):
            WINDOWS_SUPPORT["symlink_or_skip"](PrivilegeRefusingLink(), "target")


if __name__ == "__main__":
    unittest.main()
