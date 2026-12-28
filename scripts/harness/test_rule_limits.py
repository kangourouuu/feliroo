import subprocess  # nosec B404
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("rule-scope.py")
TIMEOUT_SECONDS = 30
FRONTMATTER = ["---", "trigger: glob", "globs: scripts/harness/*.py", "---"]
NOT_FOUND = "rules folder not found\n"


def run_check(rules_dir: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # nosec B603
        [sys.executable, str(SCRIPT), "check", "--rules-dir", str(rules_dir)],
        check=False,
        capture_output=True,
        text=True,
        timeout=TIMEOUT_SECONDS,
    )


def rule_text(bullets: int, lines: int) -> str:
    body = [f"- bullet {index}" for index in range(bullets)]
    filler = ["plain text"] * (lines - len(FRONTMATTER) - bullets)
    return "\n".join([*FRONTMATTER, *body, *filler]) + "\n"


def write_rule(directory: Path, name: str, bullets: int, lines: int) -> None:
    (directory / name).write_text(rule_text(bullets, lines), encoding="utf-8")


class CheckTests(unittest.TestCase):
    def test_check_within_limits_exits_0(self) -> None:
        rows = {
            "twenty_bullets": (20, 24),
            "199_lines_five_bullets": (5, 199),
        }
        for label, (bullets, lines) in rows.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as directory:
                rules = Path(directory)
                write_rule(rules, "broken.md", bullets, lines)
                result = run_check(rules)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertEqual(result.stderr, "")

    def test_check_too_many_bullets_exits_1(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            rules = Path(directory)
            write_rule(rules, "broken.md", 21, 25)
            result = run_check(rules)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, "broken.md\tmore than 20 bullets\n")
            self.assertEqual(result.stderr, "")

    def test_check_200_lines_exits_1(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            rules = Path(directory)
            write_rule(rules, "broken.md", 5, 200)
            result = run_check(rules)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, "broken.md\t200 or more lines\n")
            self.assertEqual(result.stderr, "")

    def test_check_missing_or_file_rules_dir_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            regular_file = base / "rules"
            regular_file.write_text("", encoding="utf-8")
            rows = {"missing_folder": base / "missing", "regular_file": regular_file}
            for label, rules in rows.items():
                with self.subTest(label=label):
                    result = run_check(rules)
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(result.stderr, NOT_FOUND)

    def test_check_rejected_rule_file_exits_2(self) -> None:
        rows = {
            "missing_globs": (
                b"---\ntrigger: glob\n---\nrule body\n",
                "broken.md: missing required key 'globs'\n",
            ),
            "not_utf8": (b"\xff\xfe", "broken.md: cannot read rule file\n"),
        }
        for label, (content, stderr) in rows.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as directory:
                rules = Path(directory)
                (rules / "broken.md").write_bytes(content)
                result = run_check(rules)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertEqual(result.stderr, stderr)

    def test_check_prints_each_violation_in_name_order(self) -> None:
        rows = {
            "two_files": (
                [("b-rules.md", 21, 25), ("a-rules.md", 5, 200)],
                "a-rules.md\t200 or more lines\nb-rules.md\tmore than 20 bullets\n",
            ),
            "one_file_both_limits": (
                [("broken.md", 21, 200)],
                "broken.md\tmore than 20 bullets\nbroken.md\t200 or more lines\n",
            ),
        }
        for label, (files, expected) in rows.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as directory:
                rules = Path(directory)
                for name, bullets, lines in files:
                    write_rule(rules, name, bullets, lines)
                result = run_check(rules)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, expected)
                self.assertEqual(result.stderr, "")


if __name__ == "__main__":
    unittest.main()
