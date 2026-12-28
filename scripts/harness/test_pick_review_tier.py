import runpy
import unittest
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent
AGENTS_PATH = HARNESS_DIR.parent.parent / "AGENTS.md"
SUPPORT = runpy.run_path(str(Path(__file__).resolve().parent / "pick-review-tier-test-support.py"))


REVIEWER_LABELS = {
    "Claude Sonnet 5.6": ("claude", "claude-sonnet-5-6"),
    "Claude Opus 5.6": ("claude", "claude-opus-5-6"),
    "Gemini 4 Hydrogen": ("antigravity", "gemini-4-hydrogen"),
    "Gemini 4 Neon": ("antigravity", "gemini-4-neon"),
}
EXPECTED_HEADERS = [
    "Tier",
    "What it covers",
    "Reviewer if the author is Antigravity",
    "Reviewer if the author is Claude",
]


def parse_agents_review_table(markdown_text):
    lines, in_section_six, header_index = markdown_text.splitlines(), False, None
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("## 6."):
            in_section_six = True
            continue
        if in_section_six and stripped.startswith("## "):
            break
        if (
            in_section_six
            and stripped.startswith("|")
            and [c.strip() for c in stripped.strip("|").split("|")] == EXPECTED_HEADERS
        ):
            header_index = idx
            break
    if header_index is None or header_index + 2 >= len(lines):
        raise ValueError("review tier table not found in section 6")
    separator = lines[header_index + 1].strip()
    if not separator.startswith("|") or "---" not in separator:
        raise ValueError("malformed markdown table separator")
    mapping = {}
    for line in lines[header_index + 2 :]:
        stripped = line.strip()
        if not stripped.startswith("|"):
            break
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if len(cells) != 4:
            raise ValueError(f"unexpected column count in row: {line}")
        tier, _, agy_label, claude_label = cells
        if agy_label not in REVIEWER_LABELS or claude_label not in REVIEWER_LABELS:
            raise ValueError(f"unrecognized reviewer in row: {line}")
        mapping[(tier, "antigravity")] = REVIEWER_LABELS[agy_label]
        mapping[(tier, "claude")] = REVIEWER_LABELS[claude_label]
    if not mapping:
        raise ValueError("review tier table has no rows")
    return mapping


class TestPickReviewTier(unittest.TestCase):
    picker = SUPPORT["load_picker_module"]()

    def test_reviewer_mapping_matches_agents_section_six_table(self):
        expected = parse_agents_review_table(AGENTS_PATH.read_text(encoding="utf-8"))
        self.assertEqual({tier for tier, _ in expected}, {"Small", "Normal", "High trust"})
        self.assertEqual(self.picker.REVIEWERS, expected)

    def test_agents_section_six_requires_splitting_over_400_lines(self):
        text = AGENTS_PATH.read_text(encoding="utf-8")
        section_six = text.split("## 6.", 1)[1].split("## 7.", 1)[0]
        high_trust_lines = [
            line for line in section_six.splitlines() if line.strip().startswith("| High trust |")
        ]
        self.assertEqual(len(high_trust_lines), 1)
        self.assertNotIn("400", high_trust_lines[0])
        self.assertIn(
            "more than 400 changed lines (additions plus deletions) is not sent to review",
            section_six,
        )
        self.assertIn("Split it into smaller PRs first", section_six)

    def test_pr_stage_rejects_missing_or_negative_line_counts(self):
        for lines in [None, -1]:
            with self.subTest(lines=lines), self.assertRaises(ValueError):
                self.picker.pick_review_tier("pr", "claude", lines=lines, files=["README.md"])

    def test_table_parser_rejects_unparseable_or_changed_table(self):
        header = "| Tier | What it covers | Reviewer if the author is Antigravity | Reviewer if the author is Claude |\n|---|---|---|---|\n"
        bad_tables = [
            "## 6. Workflow\nNo table here\n## 7. Next",
            f"## 6. Workflow\n{header}| Small | Docs | Unknown Model | Gemini 4 Hydrogen |\n",
            f"## 6. Workflow\n{header}| Small | Docs | Claude Sonnet 5.6 |\n",
        ]
        for text in bad_tables:
            with self.assertRaises(ValueError):
                parse_agents_review_table(text)


if __name__ == "__main__":
    unittest.main()
