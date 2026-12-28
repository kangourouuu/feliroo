import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess  # nosec B404
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT_PATH = Path(__file__).resolve().parent / "check-reviewer-cases.py"
GIT = shutil.which("git") or "git"
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull} | {
    f"GIT_{role}_{key}": value
    for role in ("AUTHOR", "COMMITTER")
    for key, value in (("NAME", "Test"), ("EMAIL", "test@example.invalid"))
}


def git(cwd: Path, *args: str) -> str:
    command = [GIT, *args]
    done = subprocess.run(command, cwd=cwd, check=True, capture_output=True, text=True)  # nosec B603
    return done.stdout.strip()


def commit(root: Path, name: str, text: str) -> str:
    (root / name).write_text(text, encoding="utf-8")
    git(root, "add", "--", name)
    git(root, "commit", "-m", f"[chore] Change {name}")
    return git(root, "rev-parse", "HEAD")


class ReviewerCaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("check_reviewer_cases", SCRIPT_PATH)
        cls.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.mod)
        cls.enterClassContext(mock.patch.dict(os.environ, GIT_ENV))
        cls.template = Path(cls.enterClassContext(tempfile.TemporaryDirectory())).resolve()
        author = cls.template / "author"
        git(cls.template, "init", "--bare", "-b", "develop", "origin.git")
        git(cls.template, "init", "-b", "develop", "author")
        git(author, "remote", "add", "origin", "../origin.git")
        cls.base = commit(author, "kept.txt", "kept\n")
        git(author, "switch", "-c", "chore/sample")
        cls.reviewed = commit(author, "rule.txt", "one\ntwo\nthree\n")
        cls.fixed = commit(author, "rule.txt", "one\n2\nthree\n")
        git(author, "push", "origin", "develop", "HEAD:refs/pull/7/head")
        git(cls.template, "clone", "--no-local", "origin.git", "repo")
        git(cls.template / "repo", "remote", "set-url", "origin", "../origin.git")

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        shutil.copytree(self.template, self.root, dirs_exist_ok=True)
        self.author, self.repo = self.root / "author", self.root / "repo"
        self.cases = self.root / "cases"
        self.finding = {"file": "rule.txt", "line": 2, "kind": "wrong logic"}
        self.finding |= {"summary": "The second line is wrong.", "corrected_by": self.fixed}

    def write_case(self, findings=None, name="pr-7", **changes):
        folder = self.cases / name
        folder.mkdir(parents=True, exist_ok=True)
        case = {"pr": 7, "base": self.base, "reviewed": self.reviewed} | changes
        defect = {"verdict": "CHANGES NEEDED", "findings": findings}
        (folder / "case.json").write_text(json.dumps(case), encoding="utf-8")
        self.write_expected({"verdict": "PASS"} if findings is None else defect, name)

    def write_expected(self, expected, name="pr-7"):
        (self.cases / name / "expected.json").write_text(json.dumps(expected), encoding="utf-8")

    def run_check(self, *flags):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = self.mod.main(list(flags), cases_dir=self.cases, root=self.repo)
        return code, output.getvalue()

    def assert_fails(self, expected, *flags):
        code, output = self.run_check(*flags)
        self.assertEqual(code, 1, output)
        self.assertIn("pr-7", output)
        self.assertIn(expected, output)

    def test_a_missing_commit_names_the_pull_request_and_the_option(self):
        self.write_case([self.finding])
        self.assert_fails(f"{self.reviewed} of PR #7 cannot be read; run with --fetch")

    def test_fetch_makes_the_commits_readable_and_changes_no_branch(self):
        self.write_case([self.finding])
        branches = git(self.repo, "for-each-ref", "refs/heads", "refs/remotes")
        code, output = self.run_check("--fetch")
        self.assertEqual(code, 0, output)
        self.assertIn("1 defect, 0 clean", output)
        self.assertEqual(git(self.repo, "rev-parse", "refs/reviewer-cases/7"), self.fixed)
        self.assertEqual(git(self.repo, "for-each-ref", "refs/heads", "refs/remotes"), branches)
        self.assertEqual(self.run_check()[0], 0)

    def test_fetch_follows_a_head_that_was_rewritten(self):
        self.write_case()
        self.run_check("--fetch")
        git(self.author, "switch", "--detach", self.reviewed)
        newer = commit(self.author, "rule.txt", "other\n")
        git(self.author, "push", "--force", "origin", "HEAD:refs/pull/7/head")
        self.assertEqual(self.run_check("--fetch")[0], 0)
        self.assertEqual(git(self.repo, "rev-parse", "refs/reviewer-cases/7"), newer)

    def test_fetch_of_an_unknown_pull_request_fails_only_that_case(self):
        self.write_case()
        self.write_case(name="pr-8", pr=8)
        code, output = self.run_check("--fetch")
        self.assertEqual(code, 1, output)
        self.assertIn("ok pr-7", output)
        self.assertIn("FAIL pr-8", output)

    def test_a_place_outside_the_changed_files_or_past_the_end_fails(self):
        for changes, message in (
            ({"file": "kept.txt", "line": 1}, "kept.txt is not changed"),
            ({"file": "missing.txt"}, "missing.txt is not changed"),
            ({"line": 4}, "rule.txt has 3 lines"),
        ):
            with self.subTest(changes=changes):
                self.write_case([self.finding | changes])
                self.assert_fails(message, "--fetch")

    def test_a_file_deleted_by_the_diff_has_no_line_to_name(self):
        git(self.author, "switch", "-c", "chore/removal", self.base)
        git(self.author, "rm", "kept.txt")
        git(self.author, "commit", "-m", "[chore] Remove a file")
        removed = git(self.author, "rev-parse", "HEAD")
        git(self.author, "push", "origin", "HEAD:refs/pull/8/head")
        self.write_case([self.finding | {"file": "kept.txt"}], name="pr-8", pr=8, reviewed=removed)
        self.write_case()
        code, output = self.run_check("--fetch")
        self.assertEqual(code, 1, output)
        self.assertIn("FAIL pr-8: kept.txt is not in the reviewed commit", output)

    def test_a_clean_case_with_a_defect_or_a_defect_case_without_one_fails(self):
        self.write_case()
        self.write_expected({"verdict": "PASS", "findings": [self.finding]})
        self.assert_fails("clean case")
        for findings in ([], "none"):
            self.write_case(findings)
            self.assert_fails("findings must be a non-empty list")
        self.write_expected({"verdict": "MAYBE"})
        self.assert_fails("MAYBE")

    def test_malformed_findings_fail(self):
        for key, value in (
            ("line", 0),
            ("line", "2"),
            ("kind", "style"),
            ("summary", " "),
            ("file", ""),
            ("corrected_by", "abc"),
        ):
            with self.subTest(key=key, value=value):
                self.write_case([self.finding | {key: value}])
                self.assert_fails(key)
        self.write_case([self.finding | {"note": "extra"}])
        self.assert_fails("note")

    def test_a_correction_must_come_after_the_reviewed_commit(self):
        for value in (self.reviewed, self.base, "0" * 40):
            self.write_case([self.finding | {"corrected_by": value}])
            self.assert_fails(f"corrected_by {value}", "--fetch")

    def test_a_commit_still_missing_after_a_fetch_names_where_it_must_be(self):
        self.write_case([self.finding | {"corrected_by": "0" * 40}])
        place = "is not on develop or in the head of a pull request in the set"
        self.assert_fails(f"corrected_by {'0' * 40} of PR #7 {place}\n", "--fetch")

    def test_malformed_case_files_fail(self):
        for changes, message in (
            ({"pr": 8}, "folder name"),
            ({"pr": "7"}, "folder name"),
            ({"base": self.base[:8]}, "base must be a full commit hash"),
            ({"note": "extra"}, "note"),
        ):
            with self.subTest(changes=changes):
                self.write_case(**changes)
                self.assert_fails(message)
        (self.cases / "pr-7" / "case.json").write_text("{", encoding="utf-8")
        self.assert_fails("FAIL")

    def test_the_base_must_come_before_the_reviewed_commit(self):
        for base in (self.fixed, self.reviewed):
            self.write_case(base=base)
            self.assert_fails("base must come before", "--fetch")

    def test_an_empty_or_missing_set_fails(self):
        self.assertEqual(self.run_check()[0], 1)
        self.cases.mkdir()
        self.assertEqual(self.run_check()[0], 1)


if __name__ == "__main__":
    unittest.main()
