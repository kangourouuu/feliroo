import io
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "harness-checks.yml"
RULE_CAPS_COMMAND = "python3 scripts/harness/rule-scope.py check --rules-dir .agents/rules"
RULE_CAPS_STEP = f"        run: {RULE_CAPS_COMMAND}\n"
SOURCE_CHECK_STEP = "        run: python3 scripts/check-sources-and-questions.py\n"


class RuleCapsStepTest(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_rule_caps_step_runs_the_check_as_its_whole_command(self):
        self.assertEqual(self.text.count(RULE_CAPS_STEP), 1)

    def test_rule_caps_step_runs_after_the_source_check(self):
        self.assertIn(SOURCE_CHECK_STEP, self.text)
        self.assertIn(RULE_CAPS_STEP, self.text)
        self.assertLess(self.text.index(SOURCE_CHECK_STEP), self.text.index(RULE_CAPS_STEP))


class RuleCapsMutationTest(unittest.TestCase):
    def run_mutated_suite(self, mutated: str) -> unittest.TestResult:
        class MutatedRuleCapsStepTest(RuleCapsStepTest):
            def setUp(self):
                self.text = mutated

        suite = unittest.defaultTestLoader.loadTestsFromTestCase(MutatedRuleCapsStepTest)
        return unittest.TextTestRunner(stream=io.StringIO()).run(suite)

    def test_workflow_with_rule_caps_step_removed_fails_the_workflow_tests(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn(RULE_CAPS_STEP, text)
        result = self.run_mutated_suite(text.replace(RULE_CAPS_STEP, "", 1))
        self.assertFalse(result.wasSuccessful())

    def test_workflow_with_or_true_appended_to_rule_caps_step_fails_the_workflow_tests(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn(RULE_CAPS_STEP, text)
        mutated = text.replace(RULE_CAPS_STEP, f"        run: {RULE_CAPS_COMMAND} || true\n", 1)
        result = self.run_mutated_suite(mutated)
        self.assertFalse(result.wasSuccessful())


if __name__ == "__main__":
    unittest.main()
