import contextlib
import io
import runpy
import unittest
from pathlib import Path

SUPPORT = runpy.run_path(str(Path(__file__).resolve().parent / "pick-review-tier-test-support.py"))
run_picker = SUPPORT["run_picker"]


class TestPickReviewTier(unittest.TestCase):
    picker = SUPPORT["load_picker_module"]()

    def test_newline_separated_files_with_high_trust_and_doc_returns_high_trust(self):
        for raw, expected_list in [
            (
                "AGENTS.md\nlib/verify-answer.ts\nplans/notes.md",
                ["AGENTS.md", "lib/verify-answer.ts", "plans/notes.md"],
            ),
            ("lib/verify-answer.ts\nREADME.md", ["lib/verify-answer.ts", "README.md"]),
        ]:
            _, payload, _ = run_picker(
                self.picker,
                [
                    "--stage",
                    "pr",
                    "--author",
                    "antigravity",
                    "--lines",
                    "10",
                    "--files",
                    raw,
                    "--business-rule",
                    "no",
                ],
            )
            self.assertEqual(
                (payload["tier"], payload["reviewer_agent"], payload["reviewer_model"]),
                ("High trust", "claude", "claude-opus-5-6"),
            )
            self.assertEqual(self.picker.parse_file_list([raw]), expected_list)
            self.assertNotIn("\n", payload["reason"])

    def test_newline_list_with_trailing_newline_and_blank_lines(self):
        docs_raw, mixed_raw = (
            "\n\nREADME.md\n\ndata/sources.yaml\n\n",
            "\n\nscripts/tool.py\n\nREADME.md\n\n",
        )
        self.assertEqual(
            self.picker.parse_file_list([docs_raw]), ["README.md", "data/sources.yaml"]
        )
        _, docs_payload, _ = run_picker(
            self.picker,
            [
                "--stage",
                "pr",
                "--author",
                "antigravity",
                "--lines",
                "5",
                "--files",
                docs_raw,
                "--business-rule",
                "no",
            ],
        )
        _, mixed_payload, _ = run_picker(
            self.picker,
            [
                "--stage",
                "pr",
                "--author",
                "antigravity",
                "--lines",
                "5",
                "--files",
                mixed_raw,
                "--business-rule",
                "no",
            ],
        )
        self.assertEqual((docs_payload["tier"], mixed_payload["tier"]), ("Small", "Normal"))
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
            self.picker.main(
                ["--stage", "pr", "--author", "antigravity", "--lines", "5", "--files", "\n\n  \n"]
            )
        self.assertEqual(ctx.exception.code, 2)

    def test_each_tier_and_reviewer_for_both_authors(self):
        cases = [
            ("antigravity", ["README.md"], 10, "no", "Small", "claude", "claude-opus-5-6"),
            (
                "claude",
                ["data/sources.yaml"],
                10,
                "no",
                "Small",
                "claude",
                "claude-opus-5-6",
            ),
            ("antigravity", ["scripts/tool.py"], 20, "no", "Normal", "claude", "claude-opus-5-6"),
            ("claude", ["scripts/tool.py"], 20, "no", "Normal", "claude", "claude-opus-5-6"),
            (
                "antigravity",
                ["lib/verify-answer.ts"],
                5,
                "no",
                "High trust",
                "claude",
                "claude-opus-5-6",
            ),
            (
                "claude",
                ["lib/verify-answer.ts"],
                5,
                "no",
                "High trust",
                "claude",
                "claude-opus-5-6",
            ),
        ]
        for author, files, lines, rule, tier, agent, model in cases:
            with self.subTest(author=author, tier=tier):
                code, payload, _ = run_picker(
                    self.picker,
                    [
                        "--stage",
                        "pr",
                        "--author",
                        author,
                        "--lines",
                        str(lines),
                        "--files",
                        *files,
                        "--business-rule",
                        rule,
                    ],
                )
                self.assertEqual(
                    (code, set(payload)),
                    (0, {"tier", "reviewer_agent", "reviewer_model", "reason"}),
                )
                self.assertEqual(
                    (payload["tier"], payload["reviewer_agent"], payload["reviewer_model"]),
                    (tier, agent, model),
                )
                self.assertTrue(payload["reason"])


if __name__ == "__main__":
    unittest.main()
