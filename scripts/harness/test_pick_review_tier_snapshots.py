import runpy
import unittest
from pathlib import Path

SUPPORT = runpy.run_path(str(Path(__file__).resolve().parent / "pick-review-tier-test-support.py"))
run_picker = SUPPORT["run_picker"]


class TestPickReviewTierSnapshots(unittest.TestCase):
    picker = SUPPORT["load_picker_module"]()

    def test_660_line_snapshot_file_is_high_trust(self):
        for author in ("claude", "antigravity"):
            for business_rule in ("no", "yes"):
                with self.subTest(author=author, business_rule=business_rule):
                    code, payload, _ = run_picker(
                        self.picker,
                        [
                            "--stage",
                            "pr",
                            "--author",
                            author,
                            "--lines",
                            "660",
                            "--files",
                            "data/snapshots/foo.md",
                            "--business-rule",
                            business_rule,
                        ],
                    )
                    self.assertEqual(code, 0)
                    self.assertNotIn("action", payload)
                    self.assertEqual(
                        (
                            payload["tier"],
                            payload["reviewer_agent"],
                            payload["reviewer_model"],
                        ),
                        ("High trust", "claude", "claude-opus-5-6"),
                    )

    def test_status_json_is_high_trust_tier(self):
        for lines in (10, 660):
            with self.subTest(lines=lines):
                code, payload, _ = run_picker(
                    self.picker,
                    [
                        "--stage",
                        "pr",
                        "--author",
                        "claude",
                        "--lines",
                        str(lines),
                        "--files",
                        "data/snapshots/status.json",
                        "--business-rule",
                        "no",
                    ],
                )
                self.assertEqual(code, 0)
                self.assertEqual(payload["tier"], "High trust")

    def test_mixed_snapshot_and_non_snapshot_over_400_lines_requires_split(self):
        code, payload, _ = run_picker(
            self.picker,
            [
                "--stage",
                "pr",
                "--author",
                "claude",
                "--lines",
                "401",
                "--files",
                "data/snapshots/foo.md",
                "README.md",
                "--business-rule",
                "no",
            ],
        )
        self.assertEqual(code, 1)
        self.assertEqual(payload["action"], "split")

    def test_non_snapshot_prefix_and_traversal_paths(self):
        code, small_payload, _ = run_picker(
            self.picker,
            [
                "--stage",
                "pr",
                "--author",
                "claude",
                "--lines",
                "10",
                "--files",
                "data/snapshots-extra/foo.md",
                "--business-rule",
                "no",
            ],
        )
        self.assertEqual((code, small_payload["tier"]), (0, "Small"))
        for path in ("data/snapshots-extra/foo.md", "data/snapshots/../sources.yaml"):
            with self.subTest(split_path=path):
                split_code, split_payload, _ = run_picker(
                    self.picker,
                    [
                        "--stage",
                        "pr",
                        "--author",
                        "claude",
                        "--lines",
                        "500",
                        "--files",
                        path,
                        "--business-rule",
                        "no",
                    ],
                )
                self.assertEqual((split_code, split_payload["action"]), (1, "split"))
        ok_code, ok_payload, _ = run_picker(
            self.picker,
            [
                "--stage",
                "pr",
                "--author",
                "claude",
                "--lines",
                "660",
                "--files",
                "./data/snapshots/foo.md",
                "--business-rule",
                "no",
            ],
        )
        self.assertEqual((ok_code, ok_payload["tier"]), (0, "High trust"))

    def test_empty_files_list_over_400_lines_still_splits(self):
        result = self.picker.pick_review_tier("pr", "claude", lines=500, files=[])
        self.assertEqual(result["action"], "split")


if __name__ == "__main__":
    unittest.main()
