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


class MergeConflictGateTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.run_log = Path(temp_dir.name) / "run-log.jsonl"
        self.run_log.write_text(fixture("run-log.jsonl"), encoding="utf-8")
        self.pr = json.loads(fixture("pr-view.json"))
        self.replies = {
            "view": (0, json.dumps(self.pr), ""),
            "checks": (0, fixture("pr-checks.json"), ""),
            "repos/kangourouuu/feliroo/pulls/10/reviews": (0, fixture("reviews.json"), ""),
            "repos/{owner}/{repo}/pulls/10/files?per_page=100": (0, "b1 docs/a.md\n", ""),
            "repos/{owner}/{repo}/git/blobs/b1": (0, "IyBTa2lsbCBkaXNjb3ZlcnkK\n", ""),
            "--write-tree": (0, "treehash\n", ""),
        }
        self.recorded: list[tuple[list[str], object]] = []

    def fake_run(self, command: list[str], **kwargs: object) -> subprocess.CompletedProcess:
        self.recorded.append((command, kwargs.get("cwd")))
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

    def test_clean_merge_passes_gate_two_from_repo_root(self):
        code, output = self.run_main()
        self.assertEqual(code, 0, output)
        self.assertIn("PASS 2. base branch: merges cleanly into origin/develop", output)
        merge_calls = [item for item in self.recorded if item[0][:2] == ["git", "merge-tree"]]
        expected_cmd = [
            "git",
            "merge-tree",
            "--write-tree",
            "origin/develop",
            self.pr["headRefOid"],
        ]
        self.assertEqual(merge_calls, [(expected_cmd, self.mod.REPO_ROOT)])

    def test_conflicting_merge_fails_gate_two(self):
        self.replies["--write-tree"] = (1, "CONFLICT (content): Merge conflict in AGENTS.md\n", "")
        code, output = self.run_main()
        self.assertEqual(code, 1, output)
        self.assertIn("FAIL 2. base branch: conflicts with origin/develop", output)

    def test_non_develop_base_fails_without_running_merge_tree(self):
        pr = dict(self.pr, baseRefName="main")
        self.replies["view"] = (0, json.dumps(pr), "")
        code, output = self.run_main()
        self.assertEqual(code, 1, output)
        self.assertIn("FAIL 2. base branch: base is main", output)
        merge_calls = [item for item in self.recorded if item[0][:2] == ["git", "merge-tree"]]
        self.assertEqual(merge_calls, [])

    def test_evaluate_gates_reports_merge_status_for_develop_base(self):
        clean = self.mod.evaluate_gates(load_facts() | {"merges_cleanly": True})["base branch"]
        self.assertEqual(clean, (True, "merges cleanly into origin/develop"))
        conflict = self.mod.evaluate_gates(load_facts() | {"merges_cleanly": False})["base branch"]
        self.assertEqual(conflict, (False, "conflicts with origin/develop"))


if __name__ == "__main__":
    unittest.main()
