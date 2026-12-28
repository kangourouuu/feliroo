import runpy
import unittest
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "cleanup" / "cleanup-test-case.py"
fixture = runpy.run_path(str(FIXTURE_PATH))
CleanupTestCase: Any = fixture["CleanupTestCase"]
put = fixture["put"]


class SavedReportCleanupTests(CleanupTestCase):
    def test_saved_dispatch_reports_do_not_stop_the_cleanup(self):
        put(self.author, ".agent-runs/report-ctx_1.md")
        put(self.author, ".agent-runs/report-pr18_author.md")
        code, output = self.run_cleanup("--apply")
        self.assertEqual(code, 0, output)
        self.assertFalse(self.author.exists())

    def test_other_files_beside_the_saved_reports_are_listed_as_notes(self):
        for name in (".agent-runs/report-ctx_1.md.bak", ".agent-runs/report-a b.md"):
            with self.subTest(name=name):
                put(self.author, ".agent-runs/report-ctx_1.md")
                put(self.author, name)
                code, output = self.run_cleanup()
                self.assertEqual(code, 0, output)
                self.assertIn(f"Notes that would be lost in {self.author}: {name}", output)
                (self.author / name).unlink()
                (self.author / ".agent-runs/report-ctx_1.md").unlink()


if __name__ == "__main__":
    unittest.main()
