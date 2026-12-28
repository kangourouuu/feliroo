import json
import subprocess  # nosec B404
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("rule-scope.py")
TIMEOUT_SECONDS = 30
NO_VERDICT = "no trusted CHANGES NEEDED comment\n"
MALFORMED = "comments file is malformed\n"


def run_trigger(comments_file: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # nosec B603
        [sys.executable, str(SCRIPT), "trigger", str(comments_file)],
        check=False,
        capture_output=True,
        text=True,
        timeout=TIMEOUT_SECONDS,
    )


def comment(body: object, association: str | None = "OWNER") -> dict[str, object]:
    entry: dict[str, object] = {"body": body}
    if association is not None:
        entry["authorAssociation"] = association
    return entry


class TriggerTests(unittest.TestCase):
    def run_payload(self, directory: str, payload: object) -> subprocess.CompletedProcess[str]:
        path = Path(directory) / "comments.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return run_trigger(path)

    def run_raw(self, directory: str, content: bytes) -> subprocess.CompletedProcess[str]:
        path = Path(directory) / "comments.json"
        path.write_bytes(content)
        return run_trigger(path)

    def test_trigger_trusted_changes_needed_exits_0(self) -> None:
        for association in ("OWNER", "MEMBER", "COLLABORATOR"):
            with self.subTest(association=association), tempfile.TemporaryDirectory() as directory:
                result = self.run_payload(
                    directory,
                    {"comments": [comment("CHANGES NEEDED\nfix it", association)]},
                )
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_trigger_untrusted_changes_needed_exits_1(self) -> None:
        for association in ("NONE", "CONTRIBUTOR", None):
            with self.subTest(association=association), tempfile.TemporaryDirectory() as directory:
                result = self.run_payload(
                    directory,
                    {"comments": [comment("CHANGES NEEDED\nfix it", association)]},
                )
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, NO_VERDICT)
                self.assertEqual(result.stderr, "")

    def test_trigger_without_a_verdict_on_the_first_line_exits_1(self) -> None:
        rows = {
            "pass_then_changes_needed_later": {
                "comments": [comment("PASS\nCHANGES NEEDED")],
            },
            "empty_body": {"comments": [comment("")]},
            "no_comments": {"comments": []},
        }
        for label, payload in rows.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as directory:
                result = self.run_payload(directory, payload)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, NO_VERDICT)
                self.assertEqual(result.stderr, "")

    def test_trigger_changes_needed_then_pass_exits_0(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_payload(
                directory,
                {"comments": [comment("CHANGES NEEDED\nfix it"), comment("PASS\nall good")]},
            )
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_trigger_first_line_must_equal_changes_needed(self) -> None:
        rows = {
            "prefix_match": "CHANGES NEEDED was fixed in the last push",
            "leading_space": " CHANGES NEEDED",
            "blank_line_before": "\nCHANGES NEEDED",
        }
        for label, body in rows.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as directory:
                result = self.run_payload(directory, {"comments": [comment(body)]})
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, NO_VERDICT)
                self.assertEqual(result.stderr, "")

    def test_trigger_first_line_trailing_whitespace_exits_0(self) -> None:
        rows = {
            "trailing_space": "CHANGES NEEDED \nfix it",
            "trailing_tab": "CHANGES NEEDED\t\nfix it",
            "trailing_carriage_return": "CHANGES NEEDED\r\nfix it",
        }
        for label, body in rows.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as directory:
                result = self.run_payload(directory, {"comments": [comment(body)]})
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_trigger_empty_file_exits_2(self) -> None:
        rows = {"empty_file": b"", "whitespace_only": b" \t\n\n"}
        for label, content in rows.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as directory:
                result = self.run_raw(directory, content)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertEqual(result.stderr, "comments file is empty\n")

    def test_trigger_malformed_json_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_raw(directory, b"{not json")
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
            self.assertEqual(result.stderr, MALFORMED)

    def test_trigger_unreadable_comments_file_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.json"
            result = run_trigger(missing)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
            self.assertEqual(result.stderr, "cannot read comments file\n")
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_raw(directory, b"\xff\xfe")
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
            self.assertEqual(result.stderr, "cannot read comments file\n")

    def test_trigger_malformed_comments_exits_2(self) -> None:
        rows = {
            "empty_object": {},
            "comments_not_a_list": {"comments": 5},
            "top_level_list": [],
            "comment_is_null": {"comments": [None]},
            "comment_is_text": {"comments": ["text"]},
            "body_is_null": {"comments": [comment(None)]},
            "body_is_number": {"comments": [comment(5)]},
            "body_is_missing": {"comments": [{"authorAssociation": "OWNER"}]},
            "null_after_trusted_verdict": {
                "comments": [comment("CHANGES NEEDED\nfix it"), None],
            },
        }
        for label, payload in rows.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as directory:
                result = self.run_payload(directory, payload)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertEqual(result.stderr, MALFORMED)

    def test_trigger_deeply_nested_json_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_raw(directory, b"[" * 1_000_000)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
            self.assertEqual(result.stderr, MALFORMED)

    def test_trigger_first_line_no_break_space_is_not_stripped(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_payload(
                directory,
                {"comments": [comment("CHANGES NEEDED\u00a0\nfix it")]},
            )
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, NO_VERDICT)
            self.assertEqual(result.stderr, "")
