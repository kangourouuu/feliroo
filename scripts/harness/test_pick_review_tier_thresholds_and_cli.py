import contextlib
import io
import json
import runpy
import subprocess  # nosec B404
import sys
import unittest
from pathlib import Path

SUPPORT = runpy.run_path(str(Path(__file__).resolve().parent / "pick-review-tier-test-support.py"))
SCRIPT_PATH = SUPPORT["SCRIPT_PATH"]
run_picker = SUPPORT["run_picker"]


class TestPickReviewTier(unittest.TestCase):
    picker = SUPPORT["load_picker_module"]()

    def test_line_threshold_and_doc_data_boundaries(self):
        for files, lines, expected_tier in [
            (["README.md", "data/sources.yaml", "data/pages/page.html"], 400, "Small"),
            (["README.md,data/eval-questions.yaml"], 0, "Small"),
            (["scripts/tool.py"], 400, "Normal"),
            (["data/snapshots/page.html"], 400, "High trust"),
            (["lib/verify-answer.ts"], 400, "High trust"),
        ]:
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
                    *files,
                    "--business-rule",
                    "no",
                ],
            )
            self.assertEqual((code, payload["tier"]), (0, expected_tier))
        expected_split = {
            "action": "split",
            "reason": "PR has 401 changed lines, more than 400; split it into smaller PRs",
        }
        for file_path, rule in [("README.md", "no"), ("lib/verify-answer.ts", "yes")]:
            code, over_limit, _ = run_picker(
                self.picker,
                [
                    "--stage",
                    "pr",
                    "--author",
                    "claude",
                    "--lines",
                    "401",
                    "--files",
                    file_path,
                    "--business-rule",
                    rule,
                ],
            )
            self.assertEqual((code, over_limit), (1, expected_split))
            self.assertNotIn("tier", over_limit)
        for non_small in [
            "data/helper.py",
            ".github/dependabot.yml",
            ".agents/skills/review/SKILL.md",
            "package.json",
        ]:
            _, payload, _ = run_picker(
                self.picker,
                [
                    "--stage",
                    "pr",
                    "--author",
                    "claude",
                    "--lines",
                    "5",
                    "--files",
                    non_small,
                    "--business-rule",
                    "no",
                ],
            )
            self.assertEqual(payload["tier"], "Normal")

    def test_missing_business_rule_flag_counts_as_yes(self):
        _, omitted, _ = run_picker(
            self.picker,
            ["--stage", "pr", "--author", "antigravity", "--lines", "10", "--files", "README.md"],
        )
        _, explicit_yes, _ = run_picker(
            self.picker,
            [
                "--stage",
                "pr",
                "--author",
                "antigravity",
                "--lines",
                "10",
                "--files",
                "README.md",
                "--business-rule",
                "yes",
            ],
        )
        self.assertEqual((omitted["tier"], explicit_yes["tier"]), ("Normal", "Normal"))

    def test_usage_errors_exit_two_and_cli_runs_via_subprocess(self):
        bad_argvs = [
            [],
            ["--stage", "bad", "--author", "claude", "--lines", "1", "--files", "README.md"],
            ["--stage", "pr", "--author", "unknown", "--lines", "1", "--files", "README.md"],
            ["--stage", "pr", "--author", "claude", "--lines", "-1", "--files", "README.md"],
            ["--stage", "pr", "--author", "claude", "--lines", "abc", "--files", "README.md"],
            ["--stage", "pr", "--author", "claude", "--files", "README.md"],
            ["--stage", "pr", "--author", "claude", "--lines", "5"],
            ["--stage", "pr", "--author", "claude", "--lines", "5", "--files", "   "],
            [
                "--stage",
                "pr",
                "--author",
                "claude",
                "--lines",
                "5",
                "--files",
                "README.md",
                "--business-rule",
                "maybe",
            ],
        ]
        for argv in bad_argvs:
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as ctx:
                    self.picker.main(argv)
                self.assertEqual(ctx.exception.code, 2)
        ok = subprocess.run(
            [
                sys.executable,
                str(SCRIPT_PATH),
                "--stage",
                "pr",
                "--author",
                "antigravity",
                "--lines",
                "12",
                "--files",
                "README.md",
                "--business-rule",
                "no",
            ],
            check=False,
            capture_output=True,
            text=True,
        )  # nosec B603
        self.assertEqual((ok.returncode, json.loads(ok.stdout)["tier"]), (0, "Small"))
        split = subprocess.run(
            [
                sys.executable,
                str(SCRIPT_PATH),
                "--stage",
                "pr",
                "--author",
                "antigravity",
                "--lines",
                "401",
                "--files",
                "README.md",
                "--business-rule",
                "no",
            ],
            check=False,
            capture_output=True,
            text=True,
        )  # nosec B603
        self.assertEqual(
            (split.returncode, json.loads(split.stdout)),
            (
                1,
                {
                    "action": "split",
                    "reason": "PR has 401 changed lines, more than 400; split it into smaller PRs",
                },
            ),
        )
        bad = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "--stage", "invalid"],
            check=False,
            capture_output=True,
            text=True,
        )  # nosec B603
        self.assertEqual(bad.returncode, 2)


if __name__ == "__main__":
    unittest.main()
