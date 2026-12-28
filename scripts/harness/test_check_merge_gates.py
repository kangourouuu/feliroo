import contextlib
import copy
import importlib.util
import io
import json
import subprocess  # nosec B404
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HARNESS_DIR = Path(__file__).resolve().parent
SCRIPT_PATH = HARNESS_DIR / "check-merge-gates.py"
FIXTURES = HARNESS_DIR / "fixtures" / "merge-gates"
TEMPLATE = HARNESS_DIR.parents[1] / ".github" / "pull_request_template.md"


def load_module():
    spec = importlib.util.spec_from_file_location("check_merge_gates", SCRIPT_PATH)
    if spec is None or spec.loader is None:
        raise FileNotFoundError(SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def load_facts() -> dict:
    return {
        "pr": json.loads(fixture("pr-view.json")),
        "checks": json.loads(fixture("pr-checks.json")),
        "run_log": [json.loads(line) for line in fixture("run-log.jsonl").splitlines()],
        "reviews": json.loads(fixture("reviews.json")),
        "template": TEMPLATE.read_text(encoding="utf-8"),
    }


def facts_for(case: dict) -> dict:
    facts = load_facts()
    pr, log = facts["pr"], case.get("log", facts["run_log"])
    facts["run_log"] = log
    facts["checks"] = case.get("checks", facts["checks"])
    facts["reviews"] = case.get("reviews", facts["reviews"])
    pr.update(case.get("pr", {}))
    if "replace_section" in case:
        start, end, text = case["replace_section"]
        body = pr["body"]
        pr["body"] = body[: body.index(start)] + text + body[body.index(end) :]
    if "first_subject" in case:
        pr["commits"][0]["messageHeadline"] = case["first_subject"]
    if "comment" in case:
        pr["comments"].insert(
            0,
            {
                "authorAssociation": case.get("association", "OWNER"),
                "body": case["comment"],
                "createdAt": "2026-12-15T11:00:00Z",
            },
        )
    if "log_add" in case:
        log.append({**log[-1], **case["log_add"]})
        log[-2].update(case.get("log_last", {}))
    elif "log_last" in case:
        log[-1].update(case["log_last"])
    return facts


class GateTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()

    def assert_gates(self, facts: dict, failed: list[int], detail: list | None = None) -> None:
        results = list(self.mod.evaluate_gates(facts).values())
        self.assertEqual(len(results), 8)
        self.assertEqual(
            [gate for gate, (ok, _) in enumerate(results, start=1) if not ok], failed, results
        )
        if detail:
            self.assertIn(detail[1], results[detail[0] - 1][1])

    def test_saved_cases_fail_exactly_the_expected_gates(self):
        cases = json.loads(fixture("cases.json"))
        self.assertEqual({gate for case in cases for gate in case["failed"]}, set(range(1, 9)))
        for case in cases:
            with self.subTest(case=case["name"]):
                self.assert_gates(facts_for(case), case["failed"], case.get("detail"))

    def test_evaluation_does_not_change_the_facts(self):
        facts = load_facts()
        before = copy.deepcopy(facts)
        self.mod.evaluate_gates(facts)
        self.assertEqual(facts, before)

    def test_ordinary_paths_are_not_called_protected(self):
        self.assertNotIn("protected", self.mod.evaluate_gates(load_facts())["user approval"][1])

    def test_product_only_pr_passes_without_a_review_whatever_the_run_log_says(self):
        facts = load_facts() | {"reviews": []}
        for approved in (True, None):
            facts["run_log"][-1]["approved"] = approved
            with self.subTest(approved=approved):
                self.assert_gates(facts, [], [7, "no guardrail or dependency path changed"])

    def test_template_accepts_windows_line_endings(self):
        facts = load_facts()
        facts["pr"]["body"] = facts["pr"]["body"].replace("\n", "\r\n")
        self.assert_gates(facts, [])


class CommandLineTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.run_log = Path(temp_dir.name) / "run-log.jsonl"
        self.run_log.write_text(fixture("run-log.jsonl"), encoding="utf-8")
        self.replies = {
            "view": (0, fixture("pr-view.json"), ""),
            "checks": (0, fixture("pr-checks.json"), ""),
            "repos/kangourouuu/feliroo/pulls/10/reviews": (0, fixture("reviews.json"), ""),
            "repos/{owner}/{repo}/pulls/10/files?per_page=100": (0, "b1 docs/a.md\n", ""),
            "repos/{owner}/{repo}/git/blobs/b1": (0, "IyBTa2lsbCBkaXNjb3ZlcnkK\n", ""),
            "--write-tree": (0, "treehash\n", ""),
        }
        self.calls: list[list[str]] = []

    def fake_run(self, command: list[str], **_: object) -> subprocess.CompletedProcess:
        self.calls.append(command[:4])
        return subprocess.CompletedProcess(command, *self.replies[command[2]])

    def run_main(self, fake_run=None) -> int:
        output = io.StringIO()
        with (
            mock.patch.object(subprocess, "run", side_effect=fake_run or self.fake_run),
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(output),
        ):
            return self.mod.main(["10"], run_log=self.run_log)

    def test_passing_pr_exits_0_and_only_reads(self):
        before = self.run_log.read_bytes()
        self.assertEqual(self.run_main(), 0)
        reviews = ["gh", "api", "repos/kangourouuu/feliroo/pulls/10/reviews", "--paginate"]
        files = ["gh", "api", "repos/{owner}/{repo}/pulls/10/files?per_page=100", "--paginate"]
        blob = ["gh", "api", "repos/{owner}/{repo}/git/blobs/b1", "--jq"]
        view, checks = ["gh", "pr", "view", "10"], ["gh", "pr", "checks", "10"]
        merge = ["git", "merge-tree", "--write-tree", "origin/develop"]
        self.assertEqual(self.calls, [view, files, blob, checks, reviews, merge])
        self.assertEqual(self.run_log.read_bytes(), before)

    def test_renamed_file_is_looked_up_by_its_old_path(self):
        pr = json.loads(fixture("pr-view.json"))
        pr["files"] = [{"path": "docs/old-hooks.json", "changeType": "RENAMED"}]
        endpoint = "repos/{owner}/{repo}/pulls/10/files"
        self.replies["view"] = (0, json.dumps(pr), "")
        self.replies[endpoint] = (0, ".agents/hooks.json\n", "")
        with mock.patch("builtins.print") as printed:
            self.assertEqual(self.run_main(), 0)
        self.assertIn("changes protected path: .agents/hooks.json", str(printed.call_args_list))
        self.replies[endpoint] = (1, "", "HTTP 502\n")
        self.assertEqual(self.run_main(), 1)

    def test_no_checks_reported_exits_0(self):
        self.replies["checks"] = (1, "", "no checks reported on the 'chore/sample' branch\n")
        self.assertEqual(self.run_main(), 0)

    def test_failed_or_pending_checks_exit_1(self):
        for code, bucket in ((1, "fail"), (8, "pending")):
            self.replies["checks"] = (code, json.dumps([{"name": "tests", "bucket": bucket}]), "")
            self.assertEqual(self.run_main(), 1)

    def test_failed_gh_commands_exit_1(self):
        self.replies["checks"] = (1, "", "HTTP 502\n")
        self.assertEqual(self.run_main(), 1)
        self.replies["view"] = (1, "", "Could not resolve to a PullRequest\n")
        self.assertEqual(self.run_main(), 1)
        self.assertEqual(self.run_main(fake_run=FileNotFoundError("gh")), 1)

    def test_broken_or_missing_run_log_exits_1(self):
        for text in ("{broken\n", "[]\n"):
            self.run_log.write_text(text, encoding="utf-8")
            self.assertEqual(self.run_main(), 1)
        self.run_log.unlink()
        self.assertEqual(self.run_main(), 1)
        self.assertFalse(self.run_log.exists())

    def test_bad_pr_number_is_a_usage_error(self):
        for argv in ([], ["0"], ["-1"], ["abc"]):
            command = [sys.executable, str(SCRIPT_PATH), *argv]
            result = subprocess.run(command, capture_output=True, check=False)  # nosec B603
            self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
