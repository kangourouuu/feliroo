import ast
import json
import runpy
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any

HARNESS_DIR = Path(__file__).resolve().parent
REPO_ROOT = HARNESS_DIR.parents[1]
FIXTURES = HARNESS_DIR / "fixtures" / "hooks"
HookGuardTestCase: Any = runpy.run_path(str(FIXTURES / "hook-guard-test-case.py"))[
    "HookGuardTestCase"
]
PROTECTED = runpy.run_path(str(HARNESS_DIR / "protected-paths.py"))
HOOK_DENY, APPROVAL_ONLY = PROTECTED["HOOK_DENY"], PROTECTED["APPROVAL_ONLY"]
GUARDED_HARNESS = PROTECTED["GUARDED_HARNESS"]
PROTECTED_PATHS = runpy.run_path(str(HARNESS_DIR / "check-merge-gates.py"))["PROTECTED_PATHS"]
DENIED_WRITES = (
    ("Write", ".claude/settings.json"),
    ("Write", ".claude/settings.local.json"),
    ("Write", ".agent-runs/run-log.jsonl"),
    ("Write", ".git/hooks/pre-commit"),
    ("Edit", ".git/config"),
)


def approval_sample(entry: str) -> str:
    return f"{entry}sample.md" if entry.endswith("/") else entry


ALLOWED_WRITES = (
    ("Write", "README.md"),
    ("Edit", "docs/some-file.md"),
    ("Write", "scripts/harness/fixtures/hooks/bypass-cases.json"),
    ("Write", str(Path(tempfile.gettempdir()) / "pyproject.toml")),
    ("Write", "docs/agents.md"),
    ("Write", "data/evals/x.yaml"),
    *(("Edit", approval_sample(entry)) for entry in APPROVAL_ONLY),
)


def loaded_by(script: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(script.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "run_path":
            for inner in ast.walk(node.args[0]):
                if isinstance(inner, ast.Constant) and str(inner.value).endswith(".py"):
                    names.add(PurePosixPath(str(inner.value)).name)
    return names


class HookProtectedPathsTest(HookGuardTestCase):
    def test_guardrail_files_are_denied_for_write_and_edit(self):
        for tool, path in DENIED_WRITES:
            with self.subTest(tool=tool, path=path):
                code, _ = self.send(tool, {"file_path": path})
                self.assertEqual(code, 2)

    def test_ordinary_files_and_approval_only_files_stay_writable(self):
        for tool, path in ALLOWED_WRITES:
            with self.subTest(tool=tool, path=path):
                code, _ = self.send(tool, {"file_path": path})
                self.assertEqual(code, 0)

    def test_repo_paths_are_denied_when_given_as_absolute_paths(self):
        for name in HOOK_DENY:
            with self.subTest(name=name):
                code, _ = self.send("Write", {"file_path": str(self.repo / name)})
                self.assertEqual(code, 2)

    def test_agents_hooks_config_is_hook_denied_in_the_sessions_own_checkout(self):
        self.assertIn(".agents/hooks.json", HOOK_DENY)
        code, _ = self.send("Write", {"file_path": ".agents/hooks.json"})
        self.assertEqual(code, 2)

    def test_user_scope_settings_are_denied(self):
        for path in (
            Path.home() / ".claude-work" / "settings.json",
            Path.home() / ".claude" / "settings.local.json",
        ):
            with self.subTest(path=str(path)):
                code, _ = self.send("Write", {"file_path": str(path)})
                self.assertEqual(code, 2)

    def test_project_settings_do_not_turn_hooks_off(self):
        settings = json.loads((REPO_ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        self.assertIs(settings.get("disableAllHooks"), False)

    def test_hook_deny_paths_match_any_case(self):
        self.assertIn(".claude/settings.json", HOOK_DENY)
        self.assertIn(".git/", HOOK_DENY)
        for tool, path in (("Edit", ".Claude/Settings.json"), ("Write", ".GIT/config")):
            with self.subTest(path=path):
                code, _ = self.send(tool, {"file_path": path})
                self.assertEqual(code, 2)

    def test_every_approval_only_and_hook_deny_path_is_flagged_by_gate_seven(self):
        gate = runpy.run_path(str(HARNESS_DIR / "check-merge-gates.py"))["check_approval"]
        for entry in (*HOOK_DENY, *APPROVAL_ONLY):
            path = approval_sample(entry)
            with self.subTest(path=path):
                pr = {"number": 1, "headRefOid": "head", "changedFiles": 1}
                _, notes = gate(pr | {"files": [{"path": path}]}, [])
                self.assertIn(f"changes protected path: {path}", notes)

    def gate_seven_notes(self, path):
        gate = runpy.run_path(str(HARNESS_DIR / "check-merge-gates.py"))["check_approval"]
        pr = {"number": 1, "headRefOid": "head", "changedFiles": 1, "files": [{"path": path}]}
        return gate(pr, [])[1]

    def test_source_of_truth_scripts_are_flagged_by_gate_seven(self):
        for name in ("pick-review-tier", "run-evals", "eval-sets"):
            path = f"scripts/harness/{name}.py"
            with self.subTest(path=path):
                self.assertIn(f"changes protected path: {path}", self.gate_seven_notes(path))

    def test_root_dependency_files_are_flagged_by_gate_seven(self):
        for path in ("uv.lock", "requirements.txt", "requirements-dev.txt"):
            with self.subTest(path=path):
                self.assertIn(f"changes protected path: {path}", self.gate_seven_notes(path))

    def test_dependency_files_in_subfolders_are_not_flagged_by_gate_seven(self):
        for path in ("scripts/uv.lock", "scripts/requirements-dev.txt", "requirements/dev.txt"):
            with self.subTest(path=path):
                self.assertNotIn(f"changes protected path: {path}", self.gate_seven_notes(path))

    def gate_seven(self, paths, reviews, previous=(), changed=None):
        gate = runpy.run_path(str(HARNESS_DIR / "check-merge-gates.py"))["check_approval"]
        files = [{"path": path} for path in paths]
        pr = {"headRefOid": "head", "changedFiles": changed or len(files), "files": files}
        return gate(pr | {"author": {"login": "pr-author"}, "previousPaths": [*previous]}, reviews)

    def owner_review(self, commit):
        return {"user": {"login": "kangourouuu"}, "state": "APPROVED", "commit_id": commit}

    def test_guardrail_pr_needs_the_owner_approval_on_the_head(self):
        for path in ("scripts/harness/check-merge-gates.py", "AGENTS.md"):
            with self.subTest(path=path):
                self.assertFalse(self.gate_seven(["docs/a.md", path], [])[0])
                self.assertFalse(self.gate_seven([path], [self.owner_review("older")])[0])
                self.assertTrue(self.gate_seven([path], [self.owner_review("head")])[0])

    def test_root_dependency_files_need_the_owner_approval_on_the_head(self):
        for path in ("uv.lock", "requirements-dev.txt", "pyproject.toml"):
            with self.subTest(path=path):
                self.assertFalse(self.gate_seven(["docs/a.md", path], [])[0])
                self.assertTrue(self.gate_seven([path], [self.owner_review("head")])[0])

    def test_product_only_pr_passes_gate_seven_without_an_owner_review(self):
        passed = (True, "no guardrail or dependency path changed, no approval needed")
        for paths in (["docs/a.md", "scripts/uv.lock"], ["lib/answer.py"]):
            with self.subTest(paths=paths):
                self.assertEqual(self.gate_seven(paths, []), passed)

    def test_rename_away_from_a_guardrail_path_needs_the_owner_approval(self):
        self.assertFalse(self.gate_seven(["docs/old.md"], [], previous=["AGENTS.md"])[0])

    def test_partial_file_list_needs_the_owner_approval(self):
        self.assertFalse(self.gate_seven(["docs/a.md"], [], changed=2)[0])
        self.assertTrue(self.gate_seven(["docs/a.md"], [self.owner_review("head")], changed=2)[0])

    def test_every_hook_module_is_in_the_protected_list(self):
        for module in sorted(HARNESS_DIR.glob("hook-*.py")):
            with self.subTest(module=module.name):
                self.assertIn(f"scripts/harness/{module.name}", PROTECTED_PATHS)

    def test_every_script_loaded_by_a_protected_script_is_protected(self):
        for name in GUARDED_HARNESS:
            for loaded in sorted(loaded_by(HARNESS_DIR / name)):
                with self.subTest(script=name, loaded=loaded):
                    self.assertIn(f"scripts/harness/{loaded}", PROTECTED_PATHS)
