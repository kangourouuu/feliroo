import runpy
import unittest
from datetime import UTC, date, datetime
from pathlib import Path

MOD = runpy.run_path(str(Path(__file__).resolve().with_name("snapshot-branch.py")))


class SnapshotBranchNameTests(unittest.TestCase):
    def test_branch_name_and_validation(self) -> None:
        self.assertEqual(MOD["BRANCH_PREFIX"], "chore/snapshots-")
        for a in ("2026-12-30", date(2026, 12, 30), datetime(2026, 12, 29, 18, tzinfo=UTC)):
            self.assertEqual(MOD["branch_name"](a), "chore/snapshots-2026-12-30")
        self.assertTrue(MOD["is_valid_branch_name"]("chore/snapshots-2024-02-29"))
        for b in ("chore/snapshots-version-day", "chore/snapshots-", "chore/snapshots-2026-02-30"):
            self.assertFalse(MOD["is_valid_branch_name"](b))
            self.assertRaises(ValueError, MOD["parse_branch_date"], b)
