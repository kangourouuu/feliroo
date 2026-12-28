import base64
import contextlib
import io
import json
import runpy
import subprocess  # nosec B404
import unittest
from pathlib import Path
from unittest import mock

HARNESS_DIR = Path(__file__).resolve().parent
FIXTURES = HARNESS_DIR / "fixtures" / "merge-gates"
HEAD = "ab12ab12ab12ab12ab12ab12ab12ab12ab12ab12"
REVIEWS = "repos/kangourouuu/feliroo/pulls/10/reviews"
FILES = "repos/{owner}/{repo}/pulls/10/files"
BLOBS = "repos/{owner}/{repo}/git/blobs/"
INLINE_SCRIPT = '# /// script\n# dependencies = ["requests"]\n# ///\nimport requests\n'
PLAIN_SCRIPT = "import json\n"
OWNER_APPROVAL = [{"user": {"login": "kangourouuu"}, "state": "APPROVED", "commit_id": HEAD}]


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class GuardrailFolderTest(unittest.TestCase):
    def test_gate_seven_list_is_separate_from_the_hook_lists(self):
        lists = runpy.run_path(str(HARNESS_DIR / "protected-paths.py"))
        expected = {".github/", ".claude/", ".agents/", "agent-config/", "scripts/harness/"}
        expected |= {"evals/", "AGENTS.md", "CLAUDE.md", "pyproject.toml", ".secrets.baseline"}
        self.assertEqual(set(lists["GUARDRAIL_PATHS"]), expected)
        for folder in ("scripts/harness/", ".claude/", ".github/"):
            self.assertNotIn(folder, (*lists["HOOK_DENY"], *lists["APPROVAL_ONLY"]))

    def test_every_path_under_a_guardrail_folder_needs_the_owner_approval(self):
        gate = runpy.run_path(str(HARNESS_DIR / "check-merge-gates.py"))["check_approval"]
        for path in (
            "scripts/harness/test_check_merge_gates.py",
            "scripts/harness/fixtures/merge-gates/cases.json",
            "scripts/harness/sync-agent-copies.py",
            ".claude/rules/skip-review.md",
            ".claude/commands/merge.md",
            ".github/dependabot.yml",
            "evals/gates/all-pass/facts.json",
        ):
            with self.subTest(path=path):
                pr = {"headRefOid": HEAD, "changedFiles": 1, "files": [{"path": path}]}
                passed, notes = gate(pr | {"author": {"login": "pr-author"}}, [])
                self.assertFalse(passed)
                self.assertIn(f"changes protected path: {path}", notes)

    def gate_seven_for(self, path):
        gate = runpy.run_path(str(HARNESS_DIR / "check-merge-gates.py"))["check_approval"]
        pr = {"headRefOid": HEAD, "changedFiles": 1, "files": [{"path": path}]}
        return gate(pr | {"author": {"login": "pr-author"}}, [])

    def test_agent_instruction_names_at_any_depth_need_the_owner_approval(self):
        for path in (
            "lib/CLAUDE.md",
            "scripts/AGENTS.md",
            "docs/sub/claude.md",
            "lib/.claude/skills/x.md",
            "lib/.claude/settings.json",
            "lib/.agents/hooks.json",
        ):
            with self.subTest(path=path):
                passed, notes = self.gate_seven_for(path)
                self.assertFalse(passed)
                self.assertIn(f"changes protected path: {path}", notes)

    def test_similar_names_that_are_not_agent_instructions_stay_product_only(self):
        for path in ("docs/claude-notes.md", "lib/my.claude/x.md", "lib/agents.md.txt"):
            with self.subTest(path=path):
                self.assertTrue(self.gate_seven_for(path)[0])


class InlineScriptMetadataTest(unittest.TestCase):
    def setUp(self):
        self.gates = runpy.run_path(str(HARNESS_DIR / "check-merge-gates.py"))
        self.pr = json.loads(fixture("pr-view.json"))
        self.reviews: list[dict] = []
        self.contents: dict[str, str] = {}
        self.blob_reply = 0

    def fake_run(self, command: list[str], **_: object) -> subprocess.CompletedProcess:
        if command[:2] == ["git", "merge-tree"]:
            return subprocess.CompletedProcess(command, 0, "treehash\n", "")
        target = command[2]
        if target == "view":
            reply = json.dumps(self.pr)
        elif target == "checks":
            reply = fixture("pr-checks.json")
        elif target == REVIEWS:
            reply = json.dumps(self.reviews)
        elif target.startswith(FILES):
            reply = "".join(f"sha-{path} {path}\n" for path in self.contents)
        else:
            path = target.removeprefix(f"{BLOBS}sha-")
            content = base64.encodebytes(self.contents[path].encode()).decode()
            return subprocess.CompletedProcess(command, self.blob_reply, content, "")
        return subprocess.CompletedProcess(command, 0, reply, "")

    def gate_seven(self, files: dict[str, tuple[str, str]]) -> tuple[int, str]:
        self.pr["files"] = [{"path": path, "changeType": kind} for path, (kind, _) in files.items()]
        self.pr["changedFiles"] = len(files)
        self.contents = {path: text for path, (kind, text) in files.items() if kind != "DELETED"}
        output = io.StringIO()
        with (
            mock.patch.object(subprocess, "run", side_effect=self.fake_run),
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(output),
        ):
            code = self.gates["main"](["10"], run_log=FIXTURES / "run-log.jsonl")
        lines = output.getvalue().splitlines()
        return code, next((line for line in lines if " 7. " in line), output.getvalue())

    def test_python_file_without_inline_metadata_needs_no_approval(self):
        code, line = self.gate_seven({"lib/tool.py": ("MODIFIED", PLAIN_SCRIPT)})
        self.assertEqual(code, 0)
        self.assertTrue(line.startswith("PASS 7."), line)

    def test_python_file_with_inline_metadata_on_the_head_needs_the_owner_approval(self):
        for kind in ("ADDED", "MODIFIED", "RENAMED"):
            with self.subTest(kind=kind):
                code, line = self.gate_seven({"lib/new-tool.py": (kind, INLINE_SCRIPT)})
                self.assertEqual(code, 1)
                self.assertTrue(line.startswith("FAIL 7."), line)
                self.assertIn("changes inline script metadata: lib/new-tool.py", line)

    def test_inline_metadata_with_windows_line_endings_needs_the_owner_approval(self):
        text = INLINE_SCRIPT.replace("\n", "\r\n")
        code, line = self.gate_seven({"docs/a.md": ("MODIFIED", ""), "lib/x.py": ("ADDED", text)})
        self.assertEqual(code, 1)
        self.assertTrue(line.startswith("FAIL 7."), line)

    def test_inline_metadata_in_a_file_of_any_name_needs_the_owner_approval(self):
        text = "#!/usr/bin/env -S uv run --script\n" + INLINE_SCRIPT
        for path in ("scripts/fetch-tool", "tools/run.txt"):
            with self.subTest(path=path):
                code, line = self.gate_seven({"docs/a.md": ("MODIFIED", ""), path: ("ADDED", text)})
                self.assertEqual(code, 1)
                self.assertIn(f"changes inline script metadata: {path}", line)

    def test_owner_approval_on_the_head_passes_inline_metadata(self):
        self.reviews = OWNER_APPROVAL
        code, line = self.gate_seven({"lib/new-tool.py": ("ADDED", INLINE_SCRIPT)})
        self.assertEqual(code, 0)
        self.assertTrue(line.startswith("PASS 7."), line)

    def test_deleted_python_file_is_not_read(self):
        code, line = self.gate_seven({"lib/old-tool.py": ("DELETED", INLINE_SCRIPT)})
        self.assertEqual(code, 0)
        self.assertTrue(line.startswith("PASS 7."), line)

    def test_failed_content_lookup_exits_1(self):
        self.blob_reply = 1
        code, output = self.gate_seven({"lib/tool.py": ("MODIFIED", PLAIN_SCRIPT)})
        self.assertEqual(code, 1)
        self.assertIn("cannot check the merge gates", output)


if __name__ == "__main__":
    unittest.main()
