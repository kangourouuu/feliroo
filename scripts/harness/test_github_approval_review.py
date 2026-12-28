import contextlib
import importlib.util
import io
import json
import subprocess  # nosec B404
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HARNESS_DIR = Path(__file__).resolve().parent
FIXTURES = HARNESS_DIR / "fixtures" / "merge-gates"
HEAD = "ab12ab12ab12ab12ab12ab12ab12ab12ab12ab12"
OLD = "cd34cd34cd34cd34cd34cd34cd34cd34cd34cd34"
OWNER = "kangourouuu"
REVIEWS_ENDPOINT = "repos/kangourouuu/feliroo/pulls/10/reviews"


def load_module(name: str, file_name: str):
    spec = importlib.util.spec_from_file_location(name, HARNESS_DIR / file_name)
    if spec is None or spec.loader is None:
        raise FileNotFoundError(file_name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def review(login: str, state: str, commit: str = HEAD) -> dict:
    return {"user": {"login": login}, "state": state, "commit_id": commit}


class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.review = load_module("github_approval_review", "github-approval-review.py")

    def test_decision_passes_only_for_newest_owner_approval_of_head(self):
        other = "someone-else"
        cases = [
            ([review(OWNER, "APPROVED")], other, True),
            ([review(OWNER, "APPROVED", OLD)], other, False),
            ([review(OWNER, "COMMENTED")], other, False),
            ([review(OWNER, "CHANGES_REQUESTED")], other, False),
            ([review(other, "APPROVED")], other, False),
            ([review(OWNER, "APPROVED")], OWNER, False),
            ([review(OWNER, "APPROVED"), review(OWNER, "CHANGES_REQUESTED")], other, False),
            ([], other, False),
        ]
        for reviews, author, passed in cases:
            pr = {"headRefOid": HEAD, "author": {"login": author}}
            with self.subTest(author=author, reviews=reviews):
                self.assertEqual(self.review.decide_approval(pr, reviews)[0], passed)


class NullUserReviewTests(unittest.TestCase):
    def setUp(self):
        self.review = load_module("github_approval_review", "github-approval-review.py")
        self.pr = {"headRefOid": HEAD, "author": {"login": "someone-else"}}

    def test_null_user_approval_on_head_fails_without_raising(self):
        reviews = [{"user": None, "state": "APPROVED", "commit_id": HEAD}]
        passed, reason = self.review.decide_approval(self.pr, reviews)
        self.assertFalse(passed)
        self.assertIn(OWNER, reason)

    def test_owner_approval_still_decides_when_null_user_review_follows(self):
        reviews = [
            review(OWNER, "APPROVED"),
            {"user": None, "state": "COMMENTED", "commit_id": OLD},
        ]
        passed, _ = self.review.decide_approval(self.pr, reviews)
        self.assertTrue(passed)

    def test_review_without_user_key_does_not_raise(self):
        reviews = [{"state": "APPROVED", "commit_id": HEAD}]
        passed, _ = self.review.decide_approval(self.pr, reviews)
        self.assertFalse(passed)


class ParseTests(unittest.TestCase):
    def setUp(self):
        self.review = load_module("github_approval_review", "github-approval-review.py")

    def test_concatenated_pages_are_read_in_order(self):
        first, second = [review(OWNER, "COMMENTED")], [review(OWNER, "APPROVED")]
        parsed = self.review.parse_reviews(json.dumps(first) + "\n" + json.dumps(second))
        self.assertEqual(parsed, first + second)

    def test_empty_list_and_non_list_responses(self):
        self.assertEqual(self.review.parse_reviews("[]\n"), [])
        with self.assertRaises(ValueError):
            self.review.parse_reviews('{"message": "Not Found"}')


class ReviewCommandLineTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module("check_merge_gates", "check-merge-gates.py")
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.run_log = Path(temp_dir.name) / "run-log.jsonl"
        self.run_log.write_text(fixture("run-log.jsonl"), encoding="utf-8")
        self.replies = {
            "view": (0, fixture("pr-view.json"), ""),
            "checks": (0, fixture("pr-checks.json"), ""),
            REVIEWS_ENDPOINT: (0, "[]\n", ""),
            "repos/{owner}/{repo}/pulls/10/files?per_page=100": (0, "b1 docs/a.md\n", ""),
            "repos/{owner}/{repo}/git/blobs/b1": (0, "IyBTa2lsbCBkaXNjb3ZlcnkK\n", ""),
            "--write-tree": (0, "treehash\n", ""),
        }

    def fake_run(self, command: list[str], **_: object) -> subprocess.CompletedProcess:
        return subprocess.CompletedProcess(command, *self.replies[command[2]])

    def run_main(self) -> tuple[int, str]:
        output = io.StringIO()
        with (
            mock.patch.object(subprocess, "run", side_effect=self.fake_run),
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(output),
        ):
            code = self.mod.main(["10"], run_log=self.run_log)
        return code, output.getvalue()

    def test_run_log_approval_without_a_github_review_fails_gate_seven(self):
        pr = json.loads(fixture("pr-view.json")) | {"files": [{"path": "AGENTS.md"}]}
        self.replies["view"] = (0, json.dumps(pr), "")
        code, output = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("FAIL 7. user approval: no review by kangourouuu on GitHub", output)

    def test_owner_approval_on_the_head_passes_gate_seven(self):
        pr = json.loads(fixture("pr-view.json")) | {"files": [{"path": "AGENTS.md"}]}
        self.replies["view"] = (0, json.dumps(pr), "")
        self.replies[REVIEWS_ENDPOINT] = (0, json.dumps([review(OWNER, "APPROVED")]), "")
        code, output = self.run_main()
        self.assertEqual(code, 0)
        self.assertIn("PASS 7. user approval: kangourouuu approved the head on GitHub", output)

    def test_failed_reviews_lookup_exits_1(self):
        self.replies[REVIEWS_ENDPOINT] = (1, "", "HTTP 404\n")
        self.assertEqual(self.run_main()[0], 1)


if __name__ == "__main__":
    unittest.main()
