import itertools
import random
import runpy
import tempfile
import unittest
from pathlib import Path

DIR = Path(__file__).resolve().parent
HEAD, OLD = "ab12" * 10, "cd34" * 10
OPUS, NEON = "Reviewer: claude-opus-5-6", "Reviewer: gemini-4-neon"
FB = "Fallback: Claude has no allowance"
SEPS = ("\r\n", "\r", "\f", "\u2028", "\u2029")


class ParserCommentPropertyTests(unittest.TestCase):
    def setUp(self):
        self.fmt = runpy.run_path(str(DIR / "review-comment-format.py"))
        self.fp = runpy.run_path(str(DIR / "finding-parser.py"))
        self.rc = runpy.run_path(str(DIR / "review-checks.py"))

    def test_review_comment_crlf_whitespace_and_reviewer_edges(self):
        pass_opus = f"PASS\r\n{OPUS}\r\nReviewed commit: {HEAD}\r\n"
        pass_neon = f"PASS\r\n{NEON}\r\n{FB}\r\nReviewed commit {HEAD}\r\n\r\n"
        cn_ok = (
            f"CHANGES NEEDED\r\n{OPUS}\r\nReviewed commit: {OLD}\r\n## Findings\r\n1. `a.py:1`\r\n"
        )
        self.assertTrue(self.fmt["check_verdict"](pass_opus, HEAD)[0])
        self.assertTrue(self.fmt["check_verdict"](pass_neon, HEAD)[0])
        self.assertFalse(self.fmt["check_verdict"](cn_ok, HEAD)[0])
        self.assertIn("CHANGES NEEDED", self.fmt["check_verdict"](cn_ok, HEAD)[1])
        self.assertTrue(
            self.fmt["check_verdict"](f"PASS\n{OPUS}\nReviewed commit: {HEAD}\n\n  \n", HEAD)[0]
        )
        self.assertTrue(
            self.fmt["check_verdict"](
                f"PASS\n{OPUS}\nReviewed commit: {OLD}\nReviewed commit: {HEAD}", HEAD
            )[0]
        )
        self.assertTrue(
            self.fmt["check_verdict"](f"PASS\n{OPUS}\nReviewed commit: {HEAD}\n{FB}", HEAD)[0]
        )

        bad_cases = [
            (f"\nPASS\n{OPUS}\nReviewed commit: {HEAD}", HEAD, "line 1"),
            (f" PASS\n{OPUS}\nReviewed commit: {HEAD}", HEAD, "line 1"),
            (f"PASS \n{OPUS}\nReviewed commit: {HEAD}", HEAD, "line 1"),
            (f"PASS\n {OPUS}\nReviewed commit: {HEAD}", HEAD, "line 2"),
            (f"PASS\n{NEON}\n {FB}\nReviewed commit: {HEAD}", HEAD, "line 3"),
            (f"PASS\n{NEON}\nReviewed commit: {HEAD}", HEAD, "line 3"),
            (f"PASS\n{OPUS}\n\n{FB}\nReviewed commit: {HEAD}", HEAD, "Fallback"),
            (f"PASS\n{OPUS}\nNo commit line", HEAD, "Reviewed commit"),
            (pass_opus, "short", "head commit"),
        ]
        for bad_id in ("", f"{OPUS} ", "Reviewer: claude-sonnet-5-5", "Reviewer: Claude Opus 5.6"):
            bad_cases.append((f"PASS\n{bad_id}\nReviewed commit: {HEAD}", HEAD, "Reviewer"))
        for body, head, expected in bad_cases:
            with self.subTest(body=body, expected=expected):
                ok, detail = self.fmt["check_verdict"](body, head)
                self.assertFalse(ok)
                self.assertIn(expected, detail)

    def test_review_comment_permutations_comments_fences_and_findings(self):
        rc = f"Reviewed commit: {HEAD}"
        for perm in itertools.permutations(("PASS", OPUS, rc)):
            ok, _ = self.fmt["check_verdict"]("\n".join(perm), HEAD)
            self.assertEqual(ok, perm == ("PASS", OPUS, rc))
        for perm in itertools.permutations(("PASS", NEON, FB, rc)):
            ok, _ = self.fmt["check_verdict"]("\n".join(perm), HEAD)
            self.assertEqual(ok, perm == ("PASS", NEON, FB, rc))

        comment_cases = [
            (f"<!-- note -->\nPASS\n{OPUS}\n{rc}", False),
            (f"PASS<!-- x -->\n{OPUS}\n{rc}", False),
            (f"PASS\n<!-- x -->\n{OPUS}\n{rc}", False),
            (f"PASS\n{NEON}\n<!-- x -->\n{FB}\n{rc}", False),
            (f"PASS\n{OPUS}\n<!-- x -->\n{FB}\n{rc}", False),
            (f"PASS\n{OPUS}\n<!-- {FB}\n-->\n{rc}", True),
            (f"PASS\n{OPUS}\n<!--\n{rc}\n-->", False),
            (f"PASS\n{OPUS}\n<!-- unclosed\n{rc}", True),
        ]
        for body, expected_ok in comment_cases:
            with self.subTest(body=body):
                self.assertEqual(self.fmt["check_verdict"](body, HEAD)[0], expected_ok)

        for marker in ("```", "````", "~~~~", "~~~~~"):
            for info in ("", "md", "py x=1"):
                for indent in ("", "- ", "  * "):
                    fence = f"{indent}{marker}{info}\n{FB}\n{rc}\n## Findings\n`a.py:1`\n{marker}"
                    ok_body = f"PASS\n{OPUS}\n{fence}\n{rc}"
                    no_rc = f"PASS\n{OPUS}\n{fence}"
                    self.assertTrue(self.fmt["check_verdict"](ok_body, HEAD)[0])
                    self.assertFalse(self.fmt["check_verdict"](no_rc, HEAD)[0])
                    cn_no_h2 = f"CHANGES NEEDED\n{OPUS}\n{rc}\n{fence}\n1. `b.py:2`"
                    cn_no_loc = f"CHANGES NEEDED\n{OPUS}\n{rc}\n## Findings\n{fence}"
                    self.assertIn("## Findings", self.fmt["check_verdict"](cn_no_h2, HEAD)[1])
                    self.assertIn("backticked", self.fmt["check_verdict"](cn_no_loc, HEAD)[1])

        cn_head = f"CHANGES NEEDED\n{OPUS}\n{rc}"
        h3 = self.fmt["check_verdict"](f"{cn_head}\n### Findings\n1. `a.py:1`", HEAD)[1]
        self.assertIn("## Findings", h3)
        for bad_finding in ("1. a.py:1", "1. `a.py:0`", "1. `a.py:5-2`", "1. `PLAN:4`"):
            detail = self.fmt["check_verdict"](f"{cn_head}\n## Findings\n{bad_finding}", HEAD)[1]
            self.assertIn("backticked", detail)

    def test_finding_parser_fences_comments_and_separators(self):
        for ch in ("`", "~"):
            for length in range(3, 8):
                fence = ch * length
                for sep in SEPS:
                    body = (
                        f"  * {fence}py info=1{sep}## Findings{sep}1. `fake/a.py:1`{sep}{fence}\n"
                        f"<!-- inline `fake/b.py:2` -->\n"
                        f"<!-- multi{sep}## Findings{sep}1. `fake/c.py:3`{sep}-->\n"
                        f"## Findings\n1. `real/ok.py:4-6`\n"
                    )
                    locs = self.fp["finding_locations"](self.fp["finding_lines"](body))
                    self.assertEqual(locs, [[("real/ok.py", 4, 6)]])

        unclosed = "<!-- unclosed\n## Findings\n1. `visible/item.py:7`\n"
        self.assertEqual(
            self.fp["finding_locations"](self.fp["finding_lines"](unclosed)),
            [[("visible/item.py", 7, 7)]],
        )
        self.assertTrue(
            self.rc["has_reviewed_commit"](f"PASS\n{OPUS}\nReviewed commit: {HEAD}", HEAD)
        )
        for hidden in (f"```\nReviewed commit: {HEAD}\n```", f"<!-- Reviewed commit: {HEAD} -->"):
            self.assertFalse(self.rc["has_reviewed_commit"](hidden, HEAD))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.py").write_text("1\n2\n", encoding="utf-8")
            self.assertEqual(self.rc["check_location"](("a.py", 0, 1), {}, root), (False, False))
            self.assertEqual(self.rc["check_location"](("a.py", 3, 2), {}, root), (False, False))
            self.assertEqual(self.rc["check_location"](("../a.py", 1, 1), {}, root), (False, False))
            self.assertEqual(self.rc["check_location"](("a.py", 2, 2), {}, root), (True, False))
            self.assertEqual(
                self.rc["check_location"](("b.py", 3, 3), {"b.py": {3}}, root), (True, True)
            )

    def test_seeded_markdown_bodies_and_latest_checks_properties(self):
        rng = random.Random(42)  # nosec B311
        for trial in range(25):
            parts, expected = [f"## Commands\n1. `cmd/c_{trial}.py:9`\n"], []
            for idx in range(rng.randint(1, 3)):
                marker = rng.choice(("`", "~")) * rng.randint(3, 7)
                ind, sep = rng.choice(("", "- ", "  * ", "1. ")), rng.choice(SEPS)
                parts.append(
                    f"{ind}{marker}md\n## Findings{sep}1. `fenced/f_{idx}.py:9`\n{marker}\n"
                    f"<!-- comment{sep}1. `commented/m_{idx}.py:8`{sep}-->\n"
                )
            parts.append("## Findings\n")
            use_h3 = trial % 2 == 1
            for idx in range(rng.randint(1, 4)):
                line_no = rng.randint(1, 50)
                prefix = "### Item " if use_h3 else rng.choice(("- ", "* ", "1. "))
                parts.append(f"{prefix}`./pkg/mod_{trial}_{idx}.py:{line_no}`\n")
                expected.append([(f"pkg/mod_{trial}_{idx}.py", line_no, line_no)])
            parts.append(f"## Notes\n- `notes/n_{trial}.py:7`\n")
            locs = self.fp["finding_locations"](self.fp["finding_lines"]("".join(parts)))
            self.assertEqual(locs, expected)

        rng_chk = random.Random(99)  # nosec B311
        suffixes = ("", "/job/1", "?check=1", "#top")
        for trial in range(40):
            checks = [{"name": f"uniq-{trial}", "bucket": "pass", "link": "https://ex.test/x"}]
            expected_names = {f"uniq-{trial}": None}
            for dup_idx in range(rng_chk.randint(1, 3)):
                name = f"dup-{dup_idx}"
                ids = sorted(rng_chk.sample([9, 10, 99, 100, 500, 1234, 99999], 3))
                expected_names[name] = max(ids)
                for run_id in ids + ([max(ids)] if rng_chk.choice((True, False)) else []):
                    url = f"https://github.com/o/r/actions/runs/{run_id}{rng_chk.choice(suffixes)}"
                    checks.append(
                        {"name": name, "bucket": rng_chk.choice(("pass", "fail")), "link": url}
                    )
            rng_chk.shuffle(checks)
            snap = [dict(item) for item in checks]
            got = self.rc["latest_checks"](checks)
            self.assertEqual(checks, snap)
            for name, max_id in expected_names.items():
                matching = [item for item in got if item["name"] == name]
                self.assertTrue(matching)
                if max_id is not None:
                    self.assertTrue(all(self.rc["check_run_id"](m) == max_id for m in matching))
            bad_missing = [*checks, {"name": rng_chk.choice(("", None, 123)), "bucket": "pass"}]
            self.assertEqual(self.rc["latest_checks"](bad_missing), bad_missing)
            bad_dup = [*checks, {"name": "dup-0", "bucket": "fail", "link": "https://ex.test/no"}]
            self.assertEqual(self.rc["latest_checks"](bad_dup), bad_dup)


if __name__ == "__main__":
    unittest.main()
