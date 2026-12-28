import contextlib
import importlib.util
import io
import subprocess  # nosec B404
import tempfile
import unittest
from pathlib import Path, PurePosixPath

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "harness" / "sync-agent-rules.py"
RULES_DIR = REPO_ROOT / ".agents" / "rules"


def load_generator():
    spec = importlib.util.spec_from_file_location("sync_agent_rules", SCRIPT_PATH)
    if spec is None or spec.loader is None:
        raise FileNotFoundError(SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def tracked_repo_files():
    result = subprocess.run(  # nosec B603, B607
        ["git", "ls-files", "-z"], cwd=REPO_ROOT, check=True, capture_output=True, text=True
    )
    return [entry for entry in result.stdout.split("\0") if entry]


class SyncAgentRulesTest(unittest.TestCase):
    def make_dirs(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        source, target = root / ".agents" / "rules", root / ".claude" / "rules"
        source.mkdir(parents=True)
        return source, target

    def run_cli(self, argv, source=None, target=None):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = load_generator().main(argv, source=source, target=target)
        return code, stdout.getvalue(), stderr.getvalue()

    def write_rule(self, folder, name, content):
        path = folder / name
        path.write_text(content, encoding="utf-8")
        return path

    def write_glob_rule(self, folder, name, globs, body="- Body.\n"):
        return self.write_rule(folder, name, f"---\ntrigger: glob\nglobs: {globs}\n---\n\n{body}")

    def read_rule(self, folder, name):
        return (folder / name).read_text(encoding="utf-8")

    def assert_check_reports(self, source, target, names):
        code, stdout, _ = self.run_cli(["--check"], source, target)
        self.assertEqual((code, stdout.splitlines()), (1, names))

    def assert_rule_globs_match(self, rules_dir, tracked):
        generator = load_generator()
        rule_files = sorted(p for p in rules_dir.iterdir() if p.is_file() and p.suffix == ".md")
        self.assertTrue(rule_files, f"Expected canonical rule files under {rules_dir}")
        unmatched = []
        for rule_file in rule_files:
            text = rule_file.read_text(encoding="utf-8")
            self.assertIn("\ntrigger: glob\n", text)
            patterns, _ = generator.parse_rule(text, rule_file.name)
            for pattern in patterns:
                if not any(PurePosixPath(path).full_match(pattern) for path in tracked):
                    unmatched.append(f"{rule_file.name}: {pattern}")
        self.assertEqual(unmatched, [], f"No tracked file matches: {', '.join(unmatched)}")

    def test_generator_writes_stub_with_paths_and_import_without_body(self):
        source, target = self.make_dirs()
        globs = "scripts/snapshots/test_*.py, scripts/snapshots/fixtures/**"
        self.write_glob_rule(
            source, "sample-rules.md", globs, "# Sample\n\n- Keep tests offline.\n"
        )
        self.assertEqual(self.run_cli([], source, target), (0, "", ""))
        actual = self.read_rule(target, "sample-rules.md")
        expected = (
            '---\npaths:\n  - "scripts/snapshots/test_*.py"\n'
            '  - "scripts/snapshots/fixtures/**"\n---\n\n@../../.agents/rules/sample-rules.md\n'
        )
        self.assertEqual(actual, expected)
        self.assertNotIn("Keep tests offline", actual)
        self.assertEqual([p.name for p in target.iterdir()], ["sample-rules.md"])

    def test_check_exits_one_when_stub_import_target_is_missing(self):
        source, target = self.make_dirs()
        self.write_glob_rule(source, "sample-rules.md", "scripts/*.py")
        self.assertEqual(self.run_cli([], source, target), (0, "", ""))
        broken = '---\npaths:\n  - "scripts/*.py"\n---\n\n@../../.agents/rules/missing-rules.md\n'
        self.write_rule(target, "sample-rules.md", broken)
        code, stdout, _ = self.run_cli(["--check"], source, target)
        self.assertEqual(code, 1)
        self.assertIn("../../.agents/rules/missing-rules.md", stdout)
        self.assertEqual(self.read_rule(target, "sample-rules.md"), broken)

    def test_check_exits_one_when_stub_is_stale_and_zero_after_regeneration(self):
        source, target = self.make_dirs()
        self.write_glob_rule(source, "sample-rules.md", "scripts/*.py", "- Fresh.\n")
        self.assert_check_reports(source, target, ["sample-rules.md"])
        self.assertFalse(target.exists())
        self.assertEqual(self.run_cli([], source, target), (0, "", ""))
        self.write_rule(target, "sample-rules.md", "stale content\n")
        self.assert_check_reports(source, target, ["sample-rules.md"])
        self.assertEqual(self.read_rule(target, "sample-rules.md"), "stale content\n")
        self.assertEqual(self.run_cli([], source, target), (0, "", ""))
        self.assertEqual(self.run_cli(["--check"], source, target), (0, "", ""))

    def test_check_exits_one_when_stub_is_missing_in_existing_target_dir(self):
        source, target = self.make_dirs()
        self.write_glob_rule(source, "keep-rules.md", "scripts/*.py", "# Keep\n")
        self.assertEqual(self.run_cli([], source, target), (0, "", ""))
        self.write_glob_rule(source, "missing-rules.md", "scripts/*.py", "# Missing\n")
        self.assert_check_reports(source, target, ["missing-rules.md"])
        self.assertFalse((target / "missing-rules.md").exists())
        self.assertEqual(self.run_cli([], source, target), (0, "", ""))
        self.assertEqual(self.run_cli(["--check"], source, target), (0, "", ""))

    def test_check_exits_one_when_stub_has_no_canonical_source(self):
        source, target = self.make_dirs()
        self.write_glob_rule(source, "keep-rules.md", "scripts/*.py", "# Keep\n")
        self.assertEqual(self.run_cli([], source, target), (0, "", ""))
        stub = '---\npaths:\n  - "*.py"\n---\n\n@../../.agents/rules/keep-rules.md\n'
        orphan = self.write_rule(target, "orphan-rules.md", stub)
        self.assert_check_reports(source, target, ["orphan-rules.md"])
        self.assertTrue(orphan.exists())
        self.assertEqual(self.run_cli([], source, target), (0, "", ""))
        self.assertFalse(orphan.exists())
        self.assertEqual(self.run_cli(["--check"], source, target), (0, "", ""))

    def test_non_glob_trigger_exits_two_with_filename(self):
        source, target = self.make_dirs()
        bad = "---\ntrigger: always_on\nglobs: scripts/*.py\n---\n\n# Bad\n"
        self.write_rule(source, "bad-trigger.md", bad)
        code, _, stderr = self.run_cli([], source, target)
        self.assertEqual(code, 2)
        self.assertIn("bad-trigger.md", stderr)
        self.assertFalse(target.exists())
        check_code, _, check_err = self.run_cli(["--check"], source, target)
        self.assertEqual(check_code, 2)
        self.assertIn("bad-trigger.md", check_err)

    def test_subdirectories_and_non_markdown_files_are_ignored(self):
        source, target = self.make_dirs()
        self.write_glob_rule(source, "top-rule.md", "scripts/*.py", "# Top\n")
        (source / "nested").mkdir()
        self.write_rule(source / "nested", "ignored.md", "not frontmatter\n")
        self.write_rule(source, "notes.txt", "ignored\n")
        self.assertEqual(self.run_cli([], source, target), (0, "", ""))
        self.assertEqual([p.name for p in target.iterdir()], ["top-rule.md"])
        self.assertEqual(self.run_cli(["--check"], source, target), (0, "", ""))

    def test_quoted_globs_are_parsed_into_quoted_paths(self):
        source, target = self.make_dirs()
        cases = (
            ("quoted-whole.md", '"a/*.py, b/**"', '"a/*.py"\n  - "b/**"'),
            ("quoted-each.md", "'c/*.py', \"d/*.yml\"", '"c/*.py"\n  - "d/*.yml"'),
        )
        for name, globs, _ in cases:
            self.write_glob_rule(source, name, globs, "# Quoted\n")
        self.assertEqual(self.run_cli([], source, target), (0, "", ""))
        for name, _, paths in cases:
            expected = f"---\npaths:\n  - {paths}\n---\n\n@../../.agents/rules/{name}\n"
            self.assertEqual(self.read_rule(target, name), expected)

    def test_invalid_frontmatter_exits_two_with_filename(self):
        cases = (
            ("extra-key.md", "---\ntrigger: glob\nglobs: a.py\ndescription: x\n---\n\n# Extra\n"),
            ("empty-globs.md", "---\ntrigger: glob\nglobs: \n---\n\n# Empty\n"),
            ("unclosed.md", "---\ntrigger: glob\nglobs: scripts/*.py\n# Unclosed\n"),
        )
        for name, content in cases:
            with self.subTest(name=name):
                source, target = self.make_dirs()
                self.write_rule(source, name, content)
                code, _, stderr = self.run_cli([], source, target)
                self.assertEqual(code, 2)
                self.assertIn(name, stderr)
                self.assertFalse(target.exists())

    def test_rule_glob_matching_no_tracked_file_fails_validation(self):
        source, _ = self.make_dirs()
        self.write_glob_rule(source, "mixed-rules.md", "scripts/a.py, scripts/missing.py")
        with self.assertRaises(AssertionError) as raised:
            self.assert_rule_globs_match(source, ["scripts/a.py"])
        self.assertIn("mixed-rules.md: scripts/missing.py", str(raised.exception))

    def test_every_repo_rule_glob_matches_a_tracked_file(self):
        self.assert_rule_globs_match(RULES_DIR, tracked_repo_files())

    def test_repo_claude_rules_match_generator(self):
        self.assertEqual(self.run_cli(["--check"]), (0, "", ""))


if __name__ == "__main__":
    unittest.main()
