import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def read_repo_text(relative_path):
    return (REPO_ROOT / relative_path).read_text(encoding="utf-8")


class DispatchRecordOrderTest(unittest.TestCase):
    def test_workflow_starts_the_worker_before_recording_it(self):
        text = read_repo_text("AGENTS.md")
        self.assertIn(
            "It starts the worker first, because the dispatch id and the worktree exist only after the start.",
            text,
        )
        self.assertNotIn("before a worker starts", text)

    def test_workflow_finishes_a_dispatch_before_a_follow_up(self):
        self.assertIn(
            "before any follow-up in the same worktree starts", read_repo_text("AGENTS.md")
        )

    def test_workflow_stops_a_dispatch_without_its_own_fresh_report(self):
        self.assertIn(
            "If `finish` records `missing`, or refuses the report and the worker is no longer running, "
            "the orchestrator runs `python3 scripts/harness/record-run.py stop` with the reason.",
            read_repo_text("AGENTS.md"),
        )

    def test_workflow_tells_the_worker_to_name_its_dispatch(self):
        text = read_repo_text("AGENTS.md")
        self.assertIn("on a line of its own: `**Dispatch:** <dispatch id>`.", text)
        self.assertIn("the `--dispatch-id` value in the `worker_done` command", text)

    def test_overview_records_the_dispatch_after_the_start(self):
        text = read_repo_text("docs/outer-harness-overview.md")
        self.assertIn("Once the worker has started, `record-run.py dispatch`", text)
        self.assertNotIn("before the worker starts", text)

    def test_overview_says_when_finish_records_nothing(self):
        text = read_repo_text("docs/outer-harness-overview.md")
        self.assertIn("it exits 2 and records nothing if the report names another dispatch.", text)
        self.assertNotIn("`finish` records the problem and still exits 0", text)


if __name__ == "__main__":
    unittest.main()
