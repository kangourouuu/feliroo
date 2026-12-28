import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
FRESHNESS_SENTENCE = (
    "After any dispatch call, including a re-dispatch, the worker rewrites "
    ".agent-runs/report.md, because the report must be newer than "
    ".agent-runs/dispatch.json."
)


class DispatchReportFreshnessTest(unittest.TestCase):
    def assert_states_freshness(self, relative_path):
        text = (REPO_ROOT / relative_path).read_text(encoding="utf-8")
        self.assertIn(FRESHNESS_SENTENCE, text)

    def test_write_dispatch_spec_skill_states_report_freshness(self):
        self.assert_states_freshness(".agents/skills/write-dispatch-spec/SKILL.md")

    def test_agents_workflow_states_report_freshness(self):
        self.assert_states_freshness("AGENTS.md")

    def test_handoff_report_skill_names_its_dispatch(self):
        text = (REPO_ROOT / ".agents/skills/write-handoff-report/SKILL.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("**Dispatch:** <dispatch id>", text.splitlines())
        self.assertIn("`worker_done`", text)


if __name__ == "__main__":
    unittest.main()
