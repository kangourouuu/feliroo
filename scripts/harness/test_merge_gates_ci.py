import contextlib
import importlib.util
import io
import json
import subprocess  # nosec B404
import sys
import unittest
from pathlib import Path
from types import ModuleType
from unittest import mock

CI_SCRIPT = Path(__file__).resolve().with_name("merge-gates-ci.py")


def load_ci_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("merge_gates_ci", CI_SCRIPT)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {CI_SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class WithoutOwnCheckTest(unittest.TestCase):
    def test_the_merge_gates_job_does_not_count_its_own_pending_check(self):
        ci = load_ci_module()
        checks = [
            {"name": "merge-gates", "bucket": "pending"},
            {"name": "harness-checks", "bucket": "pass"},
        ]
        self.assertEqual(
            ci.without_own_check(checks), [{"name": "harness-checks", "bucket": "pass"}]
        )

    def test_other_failing_checks_still_reach_the_checks_gate(self):
        ci = load_ci_module()
        checks = [
            {"name": "merge-gates", "bucket": "pass"},
            {"name": "code-evidence", "bucket": "fail"},
        ]
        self.assertEqual(
            ci.without_own_check(checks), [{"name": "code-evidence", "bucket": "fail"}]
        )


class CiResultsTest(unittest.TestCase):
    def test_worker_reports_and_evaluation_gates_are_not_checked_in_ci(self):
        ci = load_ci_module()
        results = ci.ci_results(
            {"worker reports": (False, "no dispatch"), "evaluation": (False, "missing")}
        )
        self.assertEqual(results["worker reports"], (True, ci.NOT_CHECKED))
        self.assertEqual(results["evaluation"], (True, ci.NOT_CHECKED_EVALUATION))

    def test_the_other_gates_keep_their_own_verdicts(self):
        ci = load_ci_module()
        original = {
            "review verdict": (False, "no verdict comment"),
            "worker reports": (False, "no dispatch record for this PR"),
        }
        results = ci.ci_results(original)
        self.assertEqual(results["review verdict"], (False, "no verdict comment"))
        self.assertEqual(original["worker reports"], (False, "no dispatch record for this PR"))

    def test_the_job_name_matches_the_check_name_it_leaves_out(self):
        ci = load_ci_module()
        self.assertEqual(ci.CI_CHECK_NAME, "merge-gates")

    def test_quality_gate_depends_on_harness_checks_not_on_a_comment_line(self):
        ci, head = load_ci_module(), "a" * 40
        pr = {"baseRefName": "develop", "headRefOid": head, "title": "[chore] Sample", "body": ""}
        body = f"PASS\nReviewed commit {head}"
        pr |= {
            "commits": [{"oid": head, "messageHeadline": "[chore] Sample"}],
            "comments": [{"authorAssociation": "OWNER", "createdAt": "1", "body": body}],
            "files": [],
            "changedFiles": 0,
        }
        base = {"pr": pr, "reviews": [], "run_log": [], "template": ""}
        ok_ck = [{"name": "harness-checks", "bucket": "pass"}]
        bad_ck = [{"name": "code-evidence", "bucket": "pass"}]
        passed = ci.gate["evaluate_gates"](base | {"checks": ok_ck})
        missing = ci.gate["evaluate_gates"](base | {"checks": bad_ck})
        self.assertTrue(passed["quality gate"][0] and not missing["quality gate"][0])
        snap_files = [{"path": "data/snapshots/status.json"}]
        snap = pr | {"comments": [], "files": snap_files, "changedFiles": 1}
        snap_res = ci.ci_results(ci.gate["evaluate_gates"](base | {"pr": snap, "checks": []}))
        self.assertEqual((snap_res["evaluation"][0], snap_res["user approval"][0]), (True, False))


def fake_gh_for_facts(*args: str) -> str:
    if args[:2] == ("pr", "checks"):
        return json.dumps(
            [
                {"name": "merge-gates", "bucket": "pending"},
                {"name": "harness-checks", "bucket": "pass"},
            ]
        )
    return json.dumps({"mergeable": "MERGEABLE"})


class BuildFactsTest(unittest.TestCase):
    def build(self, pr: dict, read_gh=fake_gh_for_facts) -> dict:
        ci = load_ci_module()
        with (
            mock.patch.dict(ci.gate, {"read_pr": lambda _n: pr, "read_gh": read_gh}),
            mock.patch.dict(ci.gate, {"read_reviews": lambda _n: []}),
            mock.patch.dict(
                ci.gate, {"merges_cleanly": mock.Mock(side_effect=AssertionError("git used"))}
            ),
        ):
            return ci.build_facts(7)

    def test_facts_leave_out_the_own_check_and_take_mergeability_from_github(self):
        facts = self.build({"baseRefName": "develop", "headRefOid": "abc"})
        self.assertEqual(facts["checks"], [{"name": "harness-checks", "bucket": "pass"}])
        self.assertTrue(facts["merges_cleanly"])
        self.assertEqual(facts["run_log"], [])

    def test_a_pull_request_into_another_base_never_merges_cleanly_for_the_gate(self):
        facts = self.build({"baseRefName": "main", "headRefOid": "abc"})
        self.assertFalse(facts["merges_cleanly"])

    def test_a_conflicting_pull_request_fails_the_base_gate(self):
        def conflicting(*args):
            return json.dumps({"mergeable": "CONFLICTING"}) if args[1] == "view" else "[]"

        facts = self.build({"baseRefName": "develop", "headRefOid": "abc"}, conflicting)
        self.assertFalse(facts["merges_cleanly"])

    def test_an_unknown_mergeability_is_not_a_pass(self):
        def unknown(*args):
            return json.dumps({"mergeable": "UNKNOWN"}) if args[1] == "view" else "[]"

        facts = self.build({"baseRefName": "develop", "headRefOid": "abc"}, unknown)
        self.assertFalse(facts["merges_cleanly"])

    def test_build_facts_gathers_cited_pr_states_via_read_gh(self):
        body = "- **Corrects a defect from PR:** #5\n- **Reverts PR:** none"
        pr = {"number": 7, "baseRefName": "develop", "headRefOid": "abc", "body": body}

        def gh(*args: str) -> str:
            if args[:3] == ("pr", "view", "5"):
                return json.dumps({"number": 5, "state": "MERGED"})
            return fake_gh_for_facts(*args)

        self.assertEqual(self.build(pr, gh)["cited_prs"], {5: {"number": 5, "state": "MERGED"}})


class MainExitCodeTest(unittest.TestCase):
    def run_main(self, results: dict, argv: list[str] | None = None) -> int:
        ci = load_ci_module()
        with (
            mock.patch.object(ci, "build_facts", return_value={}),
            mock.patch.dict(ci.gate, {"evaluate_gates": lambda _facts: results}),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            return ci.main(argv or ["7"])

    def test_exit_is_zero_when_every_gate_passes(self):
        results = {"review verdict": (True, "PASS"), "worker reports": (False, "missing")}
        self.assertEqual(self.run_main(results), 0)

    def test_exit_is_one_when_any_gate_fails(self):
        results = {"review verdict": (False, "no verdict"), "checks": (True, "green")}
        self.assertEqual(self.run_main(results), 1)

    def test_exit_is_one_when_the_facts_cannot_be_read(self):
        ci = load_ci_module()
        with (
            mock.patch.object(ci, "build_facts", side_effect=OSError("gh not found")),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(ci.main(["7"]), 1)

    def test_a_pr_number_must_be_positive(self):
        with self.assertRaises(SystemExit) as raised, contextlib.redirect_stderr(io.StringIO()):
            load_ci_module().main(["0"])
        self.assertEqual(raised.exception.code, 2)

    def test_script_exits_one_when_gh_is_missing(self):
        completed = subprocess.run(  # nosec B603
            [sys.executable, str(CI_SCRIPT), "7"],
            env={"PATH": str(Path(__file__).parent / "no-such-directory")},
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 1)
        self.assertIn("cannot check the merge gates", completed.stderr)


if __name__ == "__main__":
    unittest.main()
