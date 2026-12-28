import runpy
import unittest
from pathlib import Path

SUPPORT = runpy.run_path(str(Path(__file__).resolve().parent / "pick-review-tier-test-support.py"))
run_picker = SUPPORT["run_picker"]


class TestPickReviewTier(unittest.TestCase):
    picker = SUPPORT["load_picker_module"]()

    def test_plan_stage_always_returns_normal_for_both_authors(self):
        extras = [
            [],
            ["--lines", "5", "--files", "README.md", "--business-rule", "no"],
            ["--lines", "900", "--files", ".github/workflows/ci.yml", "--business-rule", "yes"],
        ]
        for author, agent, model in [
            ("antigravity", "claude", "claude-opus-5-6"),
            ("claude", "claude", "claude-opus-5-6"),
        ]:
            for extra in extras:
                with self.subTest(author=author, extra=extra):
                    code, payload, _ = run_picker(
                        self.picker, ["--stage", "plan", "--author", author, *extra]
                    )
                    self.assertEqual(
                        (
                            code,
                            payload["tier"],
                            payload["reviewer_agent"],
                            payload["reviewer_model"],
                        ),
                        (0, "Normal", agent, model),
                    )

    def test_high_trust_paths_and_partial_keyword_matches(self):
        high_trust_paths = [
            "scripts/check-quotes.py",
            "docs/phone-numbers.md",
            "data/multi-city.yaml",
            "docs/county-rules.md",
            "docs/cybersecurity.md",
            "lib/oauth-client.ts",
            "lib/jurisdictions",
            "lib/jurisdictions.ts",
            "lib/jurisdictions/ca.py",
            "lib/search-passages",
            "lib/search-passages.ts",
            "lib/verify-answer",
            "lib/verify-answer.ts",
            ".claude/settings.json",
            ".agents/hooks.json",
            "agent-config/agy-plugin/",
            "agent-config/agy-plugin/plugin.json",
            ".github/workflows/test-official-site-access.yml",
            "./lib/verify-answer.py",
        ]
        for path in high_trust_paths:
            with self.subTest(high_trust=path):
                _, payload, _ = run_picker(
                    self.picker,
                    [
                        "--stage",
                        "pr",
                        "--author",
                        "antigravity",
                        "--lines",
                        "1",
                        "--files",
                        "README.md",
                        path,
                        "--business-rule",
                        "no",
                    ],
                )
                self.assertEqual(payload["tier"], "High trust")
        for path in [
            "lib/count-rows.py",
            "lib/sec-helper.py",
            "lib/num-helper.py",
            "lib/cit-list.py",
        ]:
            with self.subTest(not_high_trust=path):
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
                        path,
                        "--business-rule",
                        "no",
                    ],
                )
                self.assertEqual(payload["tier"], "Normal")


if __name__ == "__main__":
    unittest.main()
