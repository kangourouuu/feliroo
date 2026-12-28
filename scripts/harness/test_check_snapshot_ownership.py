import runpy
import tempfile
import unittest
from pathlib import Path
from typing import Any

from test_check_sources_and_questions import (
    official_source,
    reference_source,
    wiring_catalog,
    wiring_evaluation,
    wiring_question,
    wiring_reference,
)
from test_check_sources_report import MainTestCase, page

RULES: Any = runpy.run_path(str(Path(__file__).resolve().parents[1] / "check-source-rules.py"))


class SnapshotOwnershipRuleTests(unittest.TestCase):
    def test_unowned_reference_and_other_files_fail_while_owned_and_status_pass(self):
        sources = [official_source(id="known-page"), reference_source(id="reference-page")]
        for bad in ("orphan-page.md", "reference-page.md", "notes.txt", "known-page.html"):
            errors = RULES["find_snapshot_errors"]([bad], sources)
            self.assertEqual(1, len(errors))
            self.assertIn(bad, errors[0])
        self.assertEqual(
            [], RULES["find_snapshot_errors"](["known-page.md", "status.json"], sources)
        )

    def test_symlink_entries_fail_ownership_while_regular_paths_pass(self):
        sources = [official_source(id="known-page")]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "sources.yaml").write_text("sources: []\n", encoding="utf-8")
            snapshots = root / "snapshots"
            snapshots.mkdir()
            (snapshots / "known-page.md").symlink_to("../sources.yaml")
            (snapshots / "status.json").symlink_to("../sources.yaml")
            errors = RULES["find_snapshot_errors"](list(snapshots.iterdir()), sources)
            self.assertEqual(2, len(errors))
            self.assertIn("snapshots/known-page.md: not a regular file", errors)
            self.assertIn("snapshots/status.json: not a regular file", errors)
            for name in ("known-page.md", "status.json"):
                (snapshots / name).unlink()
                (snapshots / name).write_text("within 10 days", encoding="utf-8")
            self.assertEqual([], RULES["find_snapshot_errors"](list(snapshots.iterdir()), sources))


class SnapshotOwnershipWiringTests(MainTestCase):
    def make_snapshots(self, *names: str, contents: dict[str, str] | None = None) -> None:
        snapshots = self.data / "snapshots"
        snapshots.mkdir()
        by_name = contents or {}
        for name in names:
            (snapshots / name).write_text(by_name.get(name, "body"), encoding="utf-8")

    def test_main_fails_on_unowned_or_reference_snapshot(self):
        catalog = wiring_catalog(page("federal-page"), wiring_reference())
        self.make_snapshots("unowned-page.md", "reference-page.md")
        code, output = self.run_main(catalog, wiring_evaluation(wiring_question()))
        self.assertIsInstance(code, str)
        self.assertIn("unowned-page.md", str(code))
        self.assertIn("reference-page.md", str(code))
        self.assertEqual("", output)

    def test_main_passes_when_snapshots_is_absent_or_valid(self):
        catalog = wiring_catalog(page("federal-page"), wiring_reference())
        evaluation = wiring_evaluation(wiring_question())
        self.assertIsNone(self.run_main(catalog, evaluation)[0])
        self.make_snapshots(
            "federal-page.md",
            "status.json",
            contents={"federal-page.md": "Report within 10 days."},
        )
        self.assertIsNone(self.run_main(catalog, evaluation)[0])

    def test_find_errors_ignores_unowned_snapshot_files(self):
        self.make_snapshots("unowned-page.md")
        self.script.DATA = self.data
        catalog = wiring_catalog(page("federal-page"))
        self.assertEqual([], self.script.find_errors(catalog, wiring_evaluation(wiring_question())))

    def test_main_fails_when_status_json_is_symlink(self):
        catalog = wiring_catalog(page("federal-page"))
        self.make_snapshots(
            "federal-page.md",
            contents={"federal-page.md": "Report within 10 days."},
        )
        (self.data / "sources.yaml").write_text("sources: []\n", encoding="utf-8")
        (self.data / "snapshots" / "status.json").symlink_to("../sources.yaml")
        code, output = self.run_main(catalog, wiring_evaluation(wiring_question()))
        self.assertIsInstance(code, str)
        self.assertIn("snapshots/status.json: not a regular file", str(code))
        self.assertEqual("", output)


if __name__ == "__main__":
    unittest.main()
