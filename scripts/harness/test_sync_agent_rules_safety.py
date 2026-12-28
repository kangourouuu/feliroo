import contextlib
import importlib.util
import io
import shutil
import tempfile
import unittest
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent
GENERATOR = "sync-agent-rules.py"
SAFETY = "sync-agent-rules-safety.py"
SYMLINK_CHECK = "require_unlinked_paths(source_dir, target_dir)"
VALID_RULE = "---\ntrigger: glob\nglobs: scripts/*.py\n---\n\n- Body.\n"


def run_generator(argv, source, target, script=HARNESS_DIR / GENERATOR):
    spec = importlib.util.spec_from_file_location("sync_agent_rules", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = module.main(argv, source=source, target=target)
    return code, stdout.getvalue(), stderr.getvalue()


class SyncAgentRulesSafetyTest(unittest.TestCase):
    def make_dirs(self, rule=VALID_RULE):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        source, target = self.root / ".agents" / "rules", self.root / ".claude" / "rules"
        source.mkdir(parents=True)
        (source / "sample.md").write_text(rule, encoding="utf-8")
        return source, target

    def link_claude_folder_outside(self):
        source, target = self.make_dirs()
        outside = Path(self.enterContext(tempfile.TemporaryDirectory()))
        unrelated = outside / "rules" / "keep.md"
        unrelated.parent.mkdir()
        unrelated.write_text("unrelated\n", encoding="utf-8")
        target.parent.symlink_to(outside, target_is_directory=True)
        return source, target, unrelated

    def assert_refused(self, source, target, message, modes=([], ["--check"])):
        for argv in modes:
            with self.subTest(argv=argv):
                code, stdout, stderr = run_generator(argv, source, target)
                self.assertEqual((code, stdout), (2, ""))
                self.assertIn(message, stderr)
                self.assertEqual(len(stderr.splitlines()), 1)

    def test_symlinked_parent_of_target_is_refused_and_outside_file_survives(self):
        source, target, unrelated = self.link_claude_folder_outside()
        self.assert_refused(source, target, f"{target.parent}: symlinked target path")
        self.assertEqual(unrelated.read_text(encoding="utf-8"), "unrelated\n")
        self.assertEqual(list(unrelated.parent.iterdir()), [unrelated])

    def test_copy_without_the_symlink_check_deletes_the_outside_file(self):
        source, target, unrelated = self.link_claude_folder_outside()
        copy_dir = self.root / "scripts" / "harness"
        copy_dir.mkdir(parents=True)
        for name in (GENERATOR, SAFETY, "sync-agent-copies.py"):
            shutil.copy2(HARNESS_DIR / name, copy_dir / name)
        text = (copy_dir / GENERATOR).read_text(encoding="utf-8")
        self.assertEqual(text.count(SYMLINK_CHECK), 1)
        (copy_dir / GENERATOR).write_text(text.replace(SYMLINK_CHECK, "pass"), encoding="utf-8")
        self.assertEqual(run_generator([], source, target, copy_dir / GENERATOR)[0], 0)
        self.assertFalse(unrelated.exists())

    def test_symlinked_target_folder_is_refused(self):
        source, target = self.make_dirs()
        real = self.root / "real"
        real.mkdir()
        target.parent.mkdir()
        target.symlink_to(real, target_is_directory=True)
        self.assert_refused(source, target, f"{target}: symlinked target path")
        self.assertEqual(list(real.iterdir()), [])

    def test_symlinked_source_folder_or_parent_is_refused(self):
        for linked_name in (".agents", ".agents/rules"):
            with self.subTest(linked=linked_name):
                source, target = self.make_dirs()
                linked = self.root / linked_name
                real = linked.rename(self.root / "real")
                linked.symlink_to(real, target_is_directory=True)
                self.assert_refused(source, target, f"{linked}: symlinked source path")
                self.assertFalse(target.exists())

    def test_target_that_is_a_regular_file_is_refused(self):
        source, target = self.make_dirs()
        target.parent.mkdir()
        target.write_text("file\n", encoding="utf-8")
        self.assert_refused(source, target, "target rules path must be a directory")

    def test_missing_source_folder_is_refused(self):
        source, target = self.make_dirs()
        shutil.rmtree(source)
        self.assert_refused(source, target, "source rules directory not found")

    def test_symlinked_rule_file_is_refused(self):
        source, target = self.make_dirs()
        (source / "linked.md").symlink_to(source / "sample.md")
        self.assert_refused(source, target, "linked.md: symlinked rule file is not allowed")

    def test_check_reports_symlinked_stub_with_identical_content(self):
        source, target = self.make_dirs()
        self.assertEqual(run_generator([], source, target), (0, "", ""))
        stub = target / "sample.md"
        real = stub.rename(self.root / "real.md")
        stub.symlink_to(real)
        self.assertEqual(run_generator(["--check"], source, target), (1, "sample.md\n", ""))

    def test_generator_removes_an_orphan_symlink_and_keeps_the_file_it_points_to(self):
        source, target = self.make_dirs()
        outside = self.root / "outside.md"
        outside.write_text("unrelated\n", encoding="utf-8")
        target.mkdir(parents=True)
        orphan = target / "orphan.md"
        orphan.symlink_to(outside)
        self.assertEqual(run_generator([], source, target), (0, "", ""))
        self.assertFalse(orphan.is_symlink())
        self.assertEqual(outside.read_text(encoding="utf-8"), "unrelated\n")
        self.assertEqual(run_generator(["--check"], source, target), (0, "", ""))

    def test_check_does_not_read_imports_through_a_symlinked_stub(self):
        source, target = self.make_dirs()
        outside = Path(self.enterContext(tempfile.TemporaryDirectory())) / "outside.md"
        outside.write_text("@missing.md\n", encoding="utf-8")
        target.mkdir(parents=True)
        (target / "sample.md").symlink_to(outside)
        self.assertEqual(run_generator(["--check"], source, target), (1, "sample.md\n", ""))

    def test_check_names_a_stub_without_read_permission(self):
        source, target = self.make_dirs()
        self.assertEqual(run_generator([], source, target), (0, "", ""))
        stub = target / "sample.md"
        stub.chmod(0)
        self.addCleanup(stub.unlink, missing_ok=True)
        self.assert_refused(source, target, str(stub), modes=(["--check"],))

    def test_generator_names_a_folder_that_has_the_name_of_a_stub(self):
        source, target = self.make_dirs()
        (target / "sample.md").mkdir(parents=True)
        self.assert_refused(source, target, str(target / "sample.md"), modes=([],))
        self.assertEqual([path.name for path in target.iterdir()], ["sample.md"])

    def test_check_reports_a_folder_that_has_the_name_of_a_stub_as_drift(self):
        source, target = self.make_dirs()
        (target / "sample.md").mkdir(parents=True)
        self.assertEqual(run_generator(["--check"], source, target), (1, "sample.md\n", ""))

    def test_source_folder_named_like_a_rule_file_is_ignored(self):
        source, target = self.make_dirs()
        (source / "nested.md").mkdir()
        for argv in ([], ["--check"]):
            with self.subTest(argv=argv):
                self.assertEqual(run_generator(argv, source, target), (0, "", ""))
        self.assertEqual([path.name for path in target.iterdir()], ["sample.md"])

    def test_rule_file_that_is_not_utf8_is_named(self):
        source, target = self.make_dirs()
        (source / "sample.md").write_bytes(b"---\n\xff\n---\n")
        self.assert_refused(source, target, "sample.md: not valid UTF-8")

    def test_malformed_frontmatter_is_refused_with_its_own_reason(self):
        cases = (
            ("", "missing opening frontmatter delimiter"),
            ("# Title\ntrigger: glob\n---\n", "missing opening frontmatter delimiter"),
            ("---\ntrigger: glob\nglobs: a.py\n", "missing closing frontmatter delimiter"),
            ("---\ntrigger glob\nglobs: a.py\n---\n", "invalid frontmatter line"),
            ("---\ntrigger: glob\nother: a.py\n---\n", "unsupported frontmatter key"),
            ("---\ntrigger: glob\nglobs: a.py\nglobs: b.py\n---\n", "duplicate frontmatter key"),
            ("---\ntrigger: glob\n---\n", "missing required key 'globs'"),
            ("---\ntrigger: glob\nglobs:\n---\n", "globs must not be empty"),
            ("---\ntrigger: glob\nglobs: a.py,,b.py\n---\n", "empty glob pattern"),
            ("---\ntrigger: glob\nglobs: 'a.py\n---\n", "unmatched quote in glob"),
            ("---\ntrigger: glob\nglobs: 'a'b', c\n---\n", "invalid quotes in glob"),
        )
        for rule, reason in cases:
            with self.subTest(rule=rule):
                source, target = self.make_dirs(rule)
                self.assert_refused(source, target, f"sample.md: {reason}")
                self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
