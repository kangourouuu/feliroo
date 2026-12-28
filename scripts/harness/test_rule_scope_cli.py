import subprocess  # nosec B404
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("rule-scope.py")
TIMEOUT_SECONDS = 30
UNREADABLE = "rules folder cannot be read\n"
RULE = "---\ntrigger: glob\nglobs: scripts/harness/*.py\n---\nrule body\n"
RESTORED_MODE = 0o755


def run_rule_scope(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # nosec B603
        [sys.executable, str(SCRIPT), *args],
        check=False,
        capture_output=True,
        text=True,
        timeout=TIMEOUT_SECONDS,
    )


class UnreadableRulesFolderTests(unittest.TestCase):
    def test_unreadable_rules_folder_exits_2_for_match_and_check(self) -> None:
        commands = {
            "match": ["match", "scripts/harness/x.py"],
            "check": ["check"],
        }
        for label, command in commands.items():
            with self.subTest(command=label), tempfile.TemporaryDirectory() as directory:
                rules = Path(directory) / "rules"
                rules.mkdir()
                (rules / "a-rules.md").write_text(RULE, encoding="utf-8")
                rules.chmod(0)
                try:
                    result = run_rule_scope(command[0], "--rules-dir", str(rules), *command[1:])
                finally:
                    rules.chmod(RESTORED_MODE)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertEqual(result.stderr, UNREADABLE)


class CommandLineArgumentTests(unittest.TestCase):
    def test_missing_required_arguments_exit_2_with_empty_stdout(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            rules = str(Path(directory))
            rows = {
                "no_subcommand": [],
                "match_without_rules_dir": ["match", "scripts/harness/x.py"],
                "check_without_rules_dir": ["check"],
                "match_without_paths": ["match", "--rules-dir", rules],
            }
            for label, args in rows.items():
                with self.subTest(label=label):
                    result = run_rule_scope(*args)
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(result.stdout, "")
