import importlib.util
import io
import json
import runpy
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any
from unittest import mock

import yaml

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
RULES: Any = runpy.run_path(str(SCRIPTS_DIR / "check-source-rules.py"))


def _source(source_id: str) -> dict[str, Any]:
    return {
        "id": source_id,
        "jurisdiction": "us",
        "kind": "regulation",
        "access": "auto",
        "topics": ["housing"],
        "url": f"https://example.gov/{source_id}",
        "must_contain": "within 10 days",
    }


def _row(result: Any = "no-file", reason: Any = "HTTP 403") -> dict[str, Any]:
    row: dict[str, Any] = {"origin": None, "captured_on": None, "last_checked": "2026-12-30"}
    row["result"] = result
    if reason is not ...:
        row["reason"] = reason
    return row


class SnapshotMissingListRuleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.snapshots = self.root / "snapshots"
        self.snapshots.mkdir()

    def write_status(self, payload: Any) -> None:
        text = payload if isinstance(payload, str) else json.dumps(payload)
        (self.snapshots / "status.json").write_text(text, encoding="utf-8")

    def check(self, *ids: str) -> list[str]:
        return RULES["find_snapshot_text_errors"](self.snapshots, [_source(i) for i in ids])

    def test_missing_file_with_skipped_or_no_file_and_reason_passes(self):
        for result, reason in (("skipped", "manual refresh"), ("no-file", "HTTP 403")):
            with self.subTest(result=result):
                self.write_status({"a-page": _row(result, reason)})
                self.assertEqual([], self.check("a-page"))

    def test_missing_file_with_saved_or_invalid_result_still_errors(self):
        for result in ("saved", "kept", "unchanged", "unknown", None, 123, ["skipped"]):
            with self.subTest(result=result):
                self.write_status({"a-page": _row(result, "recorded")})
                want = ["snapshots/a-page.md: missing snapshot file"]
                self.assertEqual(want, self.check("a-page"))

    def test_missing_file_with_empty_absent_or_non_string_reason_still_errors(self):
        for result in ("skipped", "no-file"):
            for reason in ("", "   ", None, 123, ["HTTP 403"], ...):
                with self.subTest(result=result, reason=reason):
                    self.write_status({"a-page": _row(result, reason)})
                    want = ["snapshots/a-page.md: missing snapshot file"]
                    self.assertEqual(want, self.check("a-page"))

    def test_absent_unreadable_or_malformed_status_json_still_errors(self):
        want = ["snapshots/a-page.md: missing snapshot file"]
        self.assertEqual(want, self.check("a-page"))
        for bad in ("{not-json", "[]", {}, {"other": _row()}, {"a-page": "bad"}):
            with self.subTest(bad=bad):
                self.write_status(bad)
                self.assertEqual(want, self.check("a-page"))
        (self.root / "outside.json").write_text(json.dumps({"a-page": _row()}), "utf-8")
        (self.snapshots / "status.json").unlink()
        (self.snapshots / "status.json").symlink_to("../outside.json")
        self.assertEqual(want, self.check("a-page"))

    def test_existing_snapshot_file_still_checked_when_status_is_skipped(self):
        self.write_status({"a-page": _row("skipped", "manual refresh")})
        (self.snapshots / "a-page.md").write_text("404 Not Found", encoding="utf-8")
        want = ["snapshots/a-page.md: missing must_contain 'within 10 days'"]
        self.assertEqual(want, self.check("a-page"))

    def test_check_sources_and_questions_allows_recorded_missing_snapshot(self):
        data = self.root / "data"
        (data / "snapshots").mkdir(parents=True)
        (data / "snapshots" / "status.json").write_text(json.dumps({"a-page": _row()}), "utf-8")
        jur = {"us": {"level": "federal"}}
        catalog = {"topics": ["housing"], "jurisdictions": jur, "sources": [_source("a-page")]}
        q = {
            "id": "q1",
            "topic": "housing",
            "expect": "answer",
            "sources": ["a-page"],
            "must_include": ["within 10 days"],
            "split": "tune",
        }
        ev = {"default_profile": {"jurisdiction": "us"}, "questions": [q]}
        (data / "sources.yaml").write_text(yaml.safe_dump(catalog), "utf-8")
        (data / "eval-questions.yaml").write_text(yaml.safe_dump(ev), "utf-8")
        script_path = SCRIPTS_DIR / "check-sources-and-questions.py"
        spec = importlib.util.spec_from_file_location("check_sources_m", script_path)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load {script_path}")
        mod = importlib.util.module_from_spec(spec)
        sys.path.insert(0, str(SCRIPTS_DIR))
        try:
            spec.loader.exec_module(mod)
        finally:
            sys.path.remove(str(SCRIPTS_DIR))
        code = None
        patch_args = mock.patch.object(sys, "argv", ["c"])
        with mock.patch.object(mod, "DATA", data), patch_args, redirect_stdout(io.StringIO()):
            try:
                mod.main()
            except SystemExit as stop:
                code = stop.code
        self.assertIsNone(code)


if __name__ == "__main__":
    unittest.main()
