import subprocess  # nosec B404
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("rule-scope.py")
TIMEOUT_SECONDS = 30
NOT_FOUND = "rules folder not found\n"


def run_match(rules_dir: Path, *paths: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # nosec B603
        [sys.executable, str(SCRIPT), "match", "--rules-dir", str(rules_dir), *paths],
        check=False,
        capture_output=True,
        text=True,
        timeout=TIMEOUT_SECONDS,
    )


def write_rule(directory: Path, name: str, globs: str) -> None:
    text = f"---\ntrigger: glob\nglobs: {globs}\n---\nrule body\n"
    (directory / name).write_text(text, encoding="utf-8")


class MatchTests(unittest.TestCase):
    def test_match_returns_rule_file_for_matching_path(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            rules = Path(directory)
            write_rule(rules, "a-rules.md", "scripts/harness/*.py")
            result = run_match(rules, "scripts/harness/x.py")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "scripts/harness/x.py\ta-rules.md\n")
            self.assertEqual(result.stderr, "")

    def test_match_no_match_prints_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            rules = Path(directory)
            write_rule(rules, "a-rules.md", "scripts/harness/*.py")
            result = run_match(rules, "docs/z.md")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "")
            self.assertEqual(result.stderr, "")

    def test_match_rejected_or_unreadable_rule_file_exits_2(self) -> None:
        rows = {
            "missing_globs": "---\ntrigger: glob\n---\nrule body\n",
            "directory": None,
            "not_utf8": b"\xff\xfe",
        }
        for label, content in rows.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as directory:
                rules = Path(directory)
                write_rule(rules, "a-rules.md", "scripts/harness/*.py")
                broken = rules / "broken.md"
                if content is None:
                    broken.mkdir()
                elif isinstance(content, bytes):
                    broken.write_bytes(content)
                else:
                    broken.write_text(content, encoding="utf-8")
                result = run_match(rules, "scripts/harness/x.py")
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertTrue(result.stderr.startswith("broken.md: "), result.stderr)

    def test_match_missing_or_file_rules_dir_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = run_match(Path(directory) / "missing", "scripts/harness/x.py")
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
            self.assertEqual(result.stderr, NOT_FOUND)
        with tempfile.TemporaryDirectory() as directory:
            plain_file = Path(directory) / "rules.md"
            plain_file.write_text("not a folder\n", encoding="utf-8")
            result = run_match(plain_file, "scripts/harness/x.py")
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
            self.assertEqual(result.stderr, NOT_FOUND)

    def test_match_several_paths_and_rule_files(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            rules = Path(directory)
            write_rule(rules, "b-rules.md", "scripts/harness/*.py,scripts/snapshots/*.py")
            write_rule(rules, "a-rules.md", "scripts/harness/*.py")
            result = run_match(rules, "scripts/snapshots/y.py", "scripts/harness/x.py", "docs/z.md")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                result.stdout,
                "scripts/snapshots/y.py\tb-rules.md\n"
                "scripts/harness/x.py\ta-rules.md\n"
                "scripts/harness/x.py\tb-rules.md\n",
            )

    def test_match_several_globs_one_line_per_pair(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            rules = Path(directory)
            write_rule(rules, "a-rules.md", "scripts/harness/*.py,scripts/harness/*")
            result = run_match(rules, "scripts/harness/x.py")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "scripts/harness/x.py\ta-rules.md\n")

    def test_match_uses_full_path_matching(self) -> None:
        rows = {
            "single_star_does_not_cross_folders": (
                "scripts/harness/*.py",
                "scripts/harness/fixtures/x.py",
                "",
            ),
            "double_star_matches_nested_folders": (
                "scripts/snapshots/fixtures/**",
                "scripts/snapshots/fixtures/a/b.html",
                "scripts/snapshots/fixtures/a/b.html\ta-rules.md\n",
            ),
        }
        for label, (glob, path, expected) in rows.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as directory:
                rules = Path(directory)
                write_rule(rules, "a-rules.md", glob)
                result = run_match(rules, path)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, expected)

    def test_match_ignores_files_without_md_suffix(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            rules = Path(directory)
            write_rule(rules, "a-rules.md", "scripts/harness/*.py")
            (rules / "notes.txt").write_text("not a rule\n", encoding="utf-8")
            result = run_match(rules, "scripts/harness/x.py")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "scripts/harness/x.py\ta-rules.md\n")
            self.assertEqual(result.stderr, "")
