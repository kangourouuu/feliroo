import contextlib
import copy
import importlib.util
import io
import json
import runpy
import subprocess  # nosec B404
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HARNESS_DIR = Path(__file__).resolve().parent
FIXTURES = HARNESS_DIR / "fixtures" / "merge-gates"
REVIEW_CHECKS_PATH = HARNESS_DIR / "review-checks.py"
GATE_PATH = HARNESS_DIR / "check-merge-gates.py"
CI_PATH = HARNESS_DIR / "merge-gates-ci.py"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise FileNotFoundError(path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def make_check(name: str, bucket: str, run: str | None = None) -> dict:
    item = {"name": name, "bucket": bucket}
    if run is not None:
        item["link"] = f"https://github.com/kangourouuu/feliroo/actions/runs/{run}/job/1"
    return item


class LatestChecksTest(unittest.TestCase):
    def setUp(self):
        self.latest_checks = runpy.run_path(str(REVIEW_CHECKS_PATH))["latest_checks"]

    def test_empty_list_returns_empty_list(self):
        self.assertEqual(self.latest_checks([]), [])

    def test_unique_checks_without_links_are_preserved(self):
        checks = [
            make_check("harness-checks", "pass"),
            {"name": "code-evidence", "bucket": "pass", "link": "https://example.com/status"},
        ]
        self.assertEqual(self.latest_checks(checks), checks)

    def test_newer_passing_run_supersedes_older_failing_run_numerically(self):
        older = make_check("merge-gates", "fail", "9")
        newer = make_check("merge-gates", "pass", "10")
        unique = make_check("harness-checks", "pass")
        self.assertEqual(self.latest_checks([unique, older, newer]), [unique, newer])
        self.assertEqual(self.latest_checks([newer, unique, older]), [newer, unique])

    def test_newer_failing_run_supersedes_older_passing_run(self):
        older = make_check("merge-gates", "pass", "52314287301")
        newer = make_check("merge-gates", "fail", "52314287394")
        self.assertEqual(self.latest_checks([older, newer]), [newer])

    def test_same_newest_run_id_keeps_all_entries_from_that_run(self):
        older = make_check("harness-checks", "pass", "10")
        job_a = {"name": "harness-checks", "bucket": "pass", "link": "/actions/runs/20/job/2"}
        job_b = {"name": "harness-checks", "bucket": "fail", "link": "/actions/runs/20/job/3"}
        self.assertEqual(self.latest_checks([older, job_a, job_b]), [job_a, job_b])

    def test_duplicate_checks_without_usable_run_id_return_unchanged(self):
        cases = [
            [make_check("merge-gates", "fail"), make_check("merge-gates", "pass")],
            [
                {"name": "merge-gates", "bucket": "fail", "link": ""},
                {"name": "merge-gates", "bucket": "pass", "link": None},
            ],
            [
                {"name": "merge-gates", "bucket": "fail", "link": "https://example.com/1"},
                make_check("merge-gates", "pass", "20"),
            ],
            [
                {"name": "merge-gates", "bucket": "fail", "link": "/actions/runs/20abc/job/1"},
                make_check("merge-gates", "pass", "30"),
            ],
            [make_check("", "fail", "10"), make_check("harness-checks", "pass")],
        ]
        for checks in cases:
            with self.subTest(checks=checks):
                self.assertEqual(self.latest_checks(checks), checks)

    def test_does_not_mutate_input(self):
        checks = [make_check("merge-gates", "fail", "10"), make_check("merge-gates", "pass", "20")]
        before = copy.deepcopy(checks)
        self.latest_checks(checks)
        self.assertEqual(checks, before)


class MergeGateLatestChecksIntegrationTest(unittest.TestCase):
    def test_cli_requests_link_and_passes_when_newer_merge_gates_passes(self):
        gate = load_module("check_merge_gates_latest", GATE_PATH)
        checks = [
            make_check("harness-checks", "pass", "52314287394"),
            make_check("merge-gates", "fail", "11"),
            make_check("merge-gates", "pass", "12"),
        ]
        replies = {
            "view": (0, fixture("pr-view.json"), ""),
            "checks": (0, json.dumps(checks), ""),
            "repos/kangourouuu/feliroo/pulls/10/reviews": (0, fixture("reviews.json"), ""),
            "repos/{owner}/{repo}/pulls/10/files?per_page=100": (0, "b1 docs/a.md\n", ""),
            "repos/{owner}/{repo}/git/blobs/b1": (0, "IyBTa2lsbCBkaXNjb3ZlcnkK\n", ""),
            "--write-tree": (0, "treehash\n", ""),
        }
        seen_commands = []

        def fake_run(command: list[str], **_: object) -> subprocess.CompletedProcess:
            seen_commands.append(command)
            return subprocess.CompletedProcess(command, *replies[command[2]])

        with tempfile.TemporaryDirectory() as temp_dir:
            run_log = Path(temp_dir) / "run-log.jsonl"
            run_log.write_text(fixture("run-log.jsonl"), encoding="utf-8")
            with (
                mock.patch.object(subprocess, "run", side_effect=fake_run),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                exit_code = gate.main(["10"], run_log=run_log)
        self.assertEqual(exit_code, 0)
        self.assertIn(["gh", "pr", "checks", "10", "--json", "name,bucket,link"], seen_commands)

    def test_ci_requests_link_removes_own_checks_and_uses_newest_harness_checks(self):
        ci = load_module("merge_gates_ci_latest", CI_PATH)
        seen_calls = []

        def fake_read_gh(*args: str) -> str:
            seen_calls.append(args)
            if args[:2] == ("pr", "checks"):
                return json.dumps(
                    [
                        make_check("merge-gates", "fail", "1"),
                        make_check("merge-gates", "pending", "2"),
                        make_check("harness-checks", "fail", "1"),
                        make_check("harness-checks", "pass", "2"),
                    ]
                )
            return json.dumps({"mergeable": "MERGEABLE"})

        pr = json.loads(fixture("pr-view.json"))
        with (
            mock.patch.dict(ci.gate, {"read_pr": lambda _n: pr, "read_gh": fake_read_gh}),
            mock.patch.dict(ci.gate, {"read_reviews": lambda _n: []}),
        ):
            facts = ci.build_facts(7)
        results = ci.ci_results(ci.gate["evaluate_gates"](facts))
        self.assertIn(("pr", "checks", "7", "--json", "name,bucket,link"), seen_calls)
        names = [check["name"] for check in facts["checks"]]
        self.assertEqual(names, ["harness-checks", "harness-checks"])
        self.assertTrue(results["checks"][0])
        self.assertTrue(results["quality gate"][0])
        self.assertEqual(results["worker reports"], (True, ci.NOT_CHECKED))

    def test_ci_fails_when_newer_harness_checks_fails(self):
        ci = load_module("merge_gates_ci_latest_fail", CI_PATH)
        pr = json.loads(fixture("pr-view.json"))
        facts = {
            "pr": pr,
            "checks": [
                make_check("harness-checks", "pass", "1"),
                make_check("harness-checks", "fail", "2"),
            ],
            "reviews": [],
            "run_log": [],
            "template": ci.gate["TEMPLATE"].read_text(encoding="utf-8"),
        }
        results = ci.ci_results(ci.gate["evaluate_gates"](facts))
        self.assertFalse(results["checks"][0])
        self.assertFalse(results["quality gate"][0])


if __name__ == "__main__":
    unittest.main()
