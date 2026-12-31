import importlib.util
import re
import unittest
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "merge-gates.yml"
CI_SCRIPT = ROOT / "scripts" / "harness" / "merge-gates-ci.py"


def load_ci_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("merge_gates_ci", CI_SCRIPT)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {CI_SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MergeGatesWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_runs_on_pull_requests_to_develop_and_main(self):
        self.assertRegex(
            self.text,
            r"(?m)^  pull_request:\n    branches: \[develop, main\]\n"
            r"    types: \[opened, synchronize, reopened, edited\]$",
        )

    def test_runs_again_when_a_review_is_submitted(self):
        self.assertRegex(
            self.text, r"(?m)^  pull_request_review:\n    types: \[submitted, dismissed\]$"
        )

    def test_runs_again_when_a_pull_request_comment_is_created(self):
        self.assertRegex(self.text, r"(?m)^  issue_comment:\n    types: \[created\]$")

    def test_comment_runs_are_limited_to_pull_requests(self):
        self.assertRegex(
            self.text,
            r"(?m)^    if: github\.event_name != 'issue_comment' \|\| github\.event\.issue\.pull_request$",
        )

    def test_does_not_use_pull_request_target(self):
        self.assertNotIn("pull_request_target", self.text)

    def test_job_is_named_after_the_check_it_leaves_out(self):
        self.assertRegex(self.text, r"(?m)^  merge-gates:$")
        self.assertEqual(load_ci_module().CI_CHECK_NAME, "merge-gates")

    def test_job_has_read_only_access_to_pull_requests_checks_and_actions(self):
        self.assertRegex(self.text, r"(?m)^      pull-requests: read$")
        self.assertRegex(self.text, r"(?m)^      checks: read$")
        self.assertRegex(self.text, r"(?m)^      actions: read$")
        self.assertNotRegex(self.text, r"write")

    def test_checkout_keeps_no_credentials(self):
        self.assertRegex(self.text, r"(?m)^          persist-credentials: false$")

    def test_checkout_takes_the_develop_branch_and_never_the_pull_request(self):
        self.assertRegex(self.text, r"(?m)^          ref: develop$")
        self.assertNotIn("refs/pull", self.text)
        self.assertNotIn("github.head_ref", self.text)
        self.assertNotIn("github.sha", self.text)

    def test_runs_the_ci_gate_script_on_the_pull_request_number(self):
        self.assertRegex(
            self.text,
            r'(?m)^        run: python3 scripts/harness/merge-gates-ci\.py "\$PR_NUMBER"$',
        )
        self.assertRegex(
            self.text,
            r"(?m)^          PR_NUMBER: \$\{\{ github\.event\.pull_request\.number"
            r" \|\| github\.event\.issue\.number \}\}$",
        )

    def test_token_reaches_gh_only_through_an_environment_variable(self):
        self.assertRegex(self.text, r"(?m)^          GH_TOKEN: \$\{\{ github\.token \}\}$")
        self.assertIsNone(re.search(r"run: .*\$\{\{", self.text))

    def test_uses_no_repository_secrets(self):
        self.assertNotIn("secrets.", self.text)


if __name__ == "__main__":
    unittest.main()
