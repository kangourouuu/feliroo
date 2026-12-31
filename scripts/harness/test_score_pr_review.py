import json
import runpy
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HARNESS = Path(__file__).resolve().parent
FIXTURES = json.loads((HARNESS / "fixtures/score-pr-review/cases.json").read_text())
SHARED = json.loads((HARNESS / "fixtures/score-pr-review/shared.json").read_text())


def load(name):
    return SimpleNamespace(**runpy.run_path(str(HARNESS / f"{name}.py")))


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.mod, self.checks, self.oid = load("score-pr-review"), load("review-checks"), "a" * 40

    def body(self, verdict="CHANGES NEEDED", findings=""):
        return f"{verdict}\nReviewed commit {self.oid}\n{findings}"

    def score(self, body, diff=None, root=None):
        comment = {"authorAssociation": "OWNER", "createdAt": "1", "body": body}
        return self.mod.score_review(
            diff or FIXTURES["diff"], {"comments": [comment]}, self.oid, root or HARNESS.parents[1]
        )

    def assert_review(self, body, diff=None, root=None, passed=True):
        self.assertEqual(self.score(body, diff, root)["passed"], passed)

    def test_shared_verdict_and_head_helpers(self):
        newest, head = self.checks.newest_verdict, self.checks.has_reviewed_commit
        comments = [
            {"authorAssociation": a, "createdAt": "1", "body": "PASS"}
            for a in SHARED["associations"]
        ]
        self.assertEqual([bool(newest({"comments": [c]})) for c in comments], [True] * 3 + [False])
        self.assertEqual(newest({"comments": SHARED["newest"]}), "CHANGES NEEDED")
        for line in (item.format(oid=self.oid) for item in SHARED["reviewed"]):
            self.assertFalse(head(line, self.oid))
        self.assertTrue(head(f"Reviewed commit {self.oid}", self.oid))
        self.assertFalse(head(f"Reviewed commit {self.oid}", self.oid[:-1]))
        for name in ("QUALITY_GATE_RE", "INDENTED_CODE_RE", "quality_gate_codes"):
            self.assertFalse(hasattr(self.checks, name))

    def test_findings_and_location_extraction(self):
        for case in FIXTURES["cases"]:
            self.assert_review(self.body(case["verdict"], case["findings"]), passed=case["passed"])
        self.assert_review(
            self.body(findings="## Code blocks\nexample\n### Findings\n- `src/app.py:2`\n"),
            passed=True,
        )
        self.assert_review("\n" + self.body("PASS"), passed=False)
        self.assert_review("PASS extra\n" + self.body("PASS").split("\n", 1)[1], passed=False)
        self.assertEqual(
            self.checks.finding_locations(FIXTURES["locations"]),
            [[("src/app.py", 2, 2)], [], [], [("src/app.py", 3, 3)], [(".gitignore", 2, 2)]],
        )
        self.assert_review(
            self.body(findings="## Findings\n- `./src/app.py:2`\n- `.gitignore:2`\n"),
            FIXTURES["diff"] + FIXTURES["dotfiles"],
        )

    def test_diff_hunks_handle_prefixes_and_ranges(self):
        locations = self.checks.diff_locations(FIXTURES["deletions"])
        self.assertEqual(locations, {"src/app.py": {1, 2, 3}, "src/new.py": {1, 2}})
        self.assertEqual(self.checks.diff_locations(FIXTURES["default_count"])["src/app.py"], {3})
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.assert_review(
                self.body(findings="## Findings\n- `src/app.py:1`\n"), FIXTURES["deletions"], root
            )
            self.assert_review(
                self.body(findings="## Findings\n- `src/app.py:2-4`\n"), FIXTURES["context"], root
            )

    def test_changed_companion_and_fabricated_line_bounds(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "AGENTS.md").write_text("one\n")
            app = root / "src/app.py"
            app.parent.mkdir()
            app.write_text("one\ntwo\nthree\nfour\nfive\n")
            findings = "## Findings\n- `src/app.py:5` and `AGENTS.md:1`\n"
            self.assert_review(self.body(findings=findings), root=root)
            self.assert_review(
                self.body(findings=findings.replace("AGENTS.md:1", "missing.py:1")),
                root=root,
                passed=False,
            )
            self.assert_review(
                self.body(findings=findings.replace("app.py:5", "app.py:6")),
                root=root,
                passed=False,
            )

    def test_mocked_live_read_save_and_malformed_gh(self):
        output = self.body(findings="## Findings\n- `src/app.py:2`\n  - Context: `AGENTS.md:1`\n")
        comment = {"authorAssociation": "OWNER", "createdAt": "1", "body": output}
        data = json.dumps({"baseRefOid": "b" * 40, "headRefOid": self.oid, "comments": [comment]})
        results = [
            mock.Mock(returncode=0, stdout=text, stderr="") for text in (data, FIXTURES["diff"])
        ]
        with mock.patch.object(self.mod.subprocess, "run", side_effect=results) as run:
            live = self.mod.read_live_pr(22)
        self.assertEqual((live[0], live[2:]), (FIXTURES["diff"], (self.oid, "b" * 40)))
        self.assertEqual(live[1], json.loads(data))
        self.assertEqual([call.args[0][2] for call in run.call_args_list], ["view", "diff"])
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            diff, comments, target = root / "diff", root / "comments", root / "case"
            diff.write_text(FIXTURES["diff"])
            comments.write_text(json.dumps([comment]))
            argv = [
                f"--diff-file={diff}",
                f"--comments-file={comments}",
                f"--head-oid={self.oid}",
                f"--save={target}",
            ]
            self.assertEqual(self.mod.main(argv), 0)
            self.assertEqual(
                {p.name for p in target.iterdir()}, {"diff.patch", "expected.json", "output.md"}
            )
            expected = json.loads((target / "expected.json").read_text())
            self.assertEqual(expected["findings"], ["src/app.py:2"])
            self.assertIn("confirm ground truth", expected["reminder"])
            partial = root / "partial"
            with mock.patch.object(
                self.mod.subprocess,
                "run",
                return_value=mock.Mock(returncode=0, stdout="diff --git malformed", stderr=""),
            ):
                self.assertEqual(self.mod.main(["--pr=22", f"--save={partial}"]), 1)
            self.assertFalse(partial.exists())

    def test_reviewed_commit_and_ignored_quality_gate_lines(self):
        pass_body = self.body("PASS")
        changes_body = self.body(findings="## Findings\n- `src/app.py:2`\n")
        cases = (
            (pass_body, True),
            (changes_body, True),
            (pass_body.replace(f"Reviewed commit {self.oid}", ""), False),
            (pass_body.replace(self.oid, "b" * 40), False),
            (f"{pass_body}`quality-gate.py`: exit 0\n", True),
            (f"{pass_body}`quality-gate.py`: exit 1\n", True),
            (
                changes_body.replace("## Findings", "`quality-gate.py`: exit 1\n## Findings"),
                True,
            ),
        )
        for body, passed in cases:
            with self.subTest(body=body):
                self.assert_review(body, passed=passed)

    def test_live_pr_rejects_bad_gh_responses_and_oids(self):
        valid = {"baseRefOid": "b" * 40, "headRefOid": self.oid, "comments": []}

        def read(view, diff="diff --git a/src/app.py b/src/app.py\n", view_code=0):
            responses = [
                mock.Mock(returncode=view_code, stdout=view, stderr="gh error"),
                mock.Mock(returncode=0, stdout=diff, stderr=""),
            ]
            with mock.patch.object(self.mod.subprocess, "run", side_effect=responses):
                return self.mod.read_live_pr(22)

        for view, diff, code, error in (
            ("", "diff", 1, r"gh pr view .* failed"),
            ("not json", "diff", 0, "Expecting value"),
            (json.dumps({**valid, "headRefOid": None}), "diff", 0, "malformed base or head"),
            (json.dumps({**valid, "baseRefOid": "bad"}), "diff", 0, "malformed base or head"),
            (json.dumps(valid), "not a git diff", 0, "malformed diff data"),
        ):
            with (
                self.subTest(view=view, diff=diff, code=code),
                self.assertRaisesRegex(ValueError, error),
            ):
                read(view, diff, code)

    def test_primary_finding_grouping_controls_touched_path_and_save(self):
        result = self.score(
            self.body(findings="## Findings\n- `AGENTS.md:1`\n  - Evidence: `src/app.py:2`\n")
        )
        self.assertFalse(result["passed"])
        with tempfile.TemporaryDirectory() as temp:
            result = self.mod.save_case(
                Path(temp) / "case",
                FIXTURES["diff"],
                self.body(findings="## Findings\n- `src/app.py:2`\n  - Context: `AGENTS.md:1`\n"),
                self.oid,
                None,
            )
        self.assertEqual(result["findings"], ["src/app.py:2"])


if __name__ == "__main__":
    unittest.main()
