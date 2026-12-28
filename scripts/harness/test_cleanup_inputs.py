import runpy
import unittest
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "cleanup" / "cleanup-test-case.py"
CleanupTestCase: Any = runpy.run_path(str(FIXTURE_PATH))["CleanupTestCase"]


class CleanupInputTests(CleanupTestCase):
    def test_unexpected_orca_shape_stops_the_run(self):
        def rows(change):
            return lambda data: (
                data
                | {"result": data["result"] | {"worktrees": change(data["result"]["worktrees"])}}
            )

        changes = [
            lambda data: [],
            lambda data: data | {"ok": False},
            lambda data: {"ok": True},
            lambda data: data | {"result": data["result"] | {"truncated": True}},
            rows(lambda found: {}),
            rows(lambda found: []),
            rows(lambda found: [*found, "text"]),
            rows(lambda found: [{"path": row["path"]} for row in found]),
            rows(lambda found: [row | {"path": "relative"} for row in found]),
            rows(
                lambda found: [
                    row | {"branch": row["branch"].removeprefix("refs/heads/")} for row in found
                ]
            ),
        ]
        for index, change in enumerate(changes):
            with self.subTest(index=index):
                self.edit_orca = change
                self.assert_stops("unexpected shape")
        for change in (
            lambda found: found[:1],
            lambda found: [row | {"branch": ""} for row in found],
        ):
            self.edit_orca = rows(change)
            self.assert_stops("Orca and git disagree")

    def test_unexpected_run_log_shape_stops_the_run(self):
        good = self.log
        for bad in (
            ["text"],
            [{}],
            [self.entry("author", "user/author", pr="12")],
            [self.entry("author", 5)],
            [self.entry("author", "user/author", worktree="relative")],
        ):
            with self.subTest(bad=bad):
                self.log = good + bad
                self.assert_stops("unexpected shape")
        self.log = [self.entry("author", "user/author", pr=99)]
        code, output = self.run_cleanup()
        self.assertEqual(code, 0, output)
        self.assertIn("git branch -D chore/sample", output)

    def test_pull_request_that_cannot_be_cleaned_stops_the_run(self):
        good = self.pull
        for change, expected in (
            ({"mergeCommit": None}, "not merged"),
            ({"isCrossRepository": True}, "another repository"),
            ({"headRefName": "develop"}, "protected"),
            ({"headRefName": "main"}, "protected"),
            ({"headRefOid": None}, "unexpected shape"),
            ({"mergeCommit": {}}, "unexpected shape"),
        ):
            with self.subTest(change=change):
                self.pull = good | change
                self.assert_stops(expected)


if __name__ == "__main__":
    unittest.main()
