import json
import subprocess  # nosec B404
import sys
import tempfile
import unittest
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent
SCRIPT, SPEC_CHECK = HARNESS_DIR / "rule-spec.py", HARNESS_DIR / "spec-check.py"
BASE = "ab12" * 10


def run(c):
    return subprocess.run(c, check=False, capture_output=True, text=True, timeout=30)  # nosec B603


def run_spec(p, *extra, pr=17, base=BASE):
    c = [sys.executable, str(SCRIPT), str(p), "--pr", str(pr), "--base-commit", base, *extra]
    return run(c)


def comment(body, a="OWNER", c="1"):
    row = {"body": body} | ({} if a is None else {"authorAssociation": a})
    return row if c is None else row | {"createdAt": c}


class RuleSpecTests(unittest.TestCase):
    def write(self, d, payload):
        (p := Path(d) / "comments.json").write_text(json.dumps(payload), encoding="utf-8")
        return p

    def test_copies_trusted_comments_oldest_first_verbatim_and_skips_untrusted(self):
        newer = "CHANGES NEEDED\t\nSecond finding with <placeholder>."
        older = "CHANGES NEEDED\nFirst finding word for word."
        rows = [
            (newer, "COLLABORATOR", "2026-12-27T12:00:00Z"),
            ("CHANGES NEEDED\nUntrusted.", "NONE", "2026-12-27T09:00:00Z"),
            ("PASS\nLooks good.", "OWNER", "2026-12-27T09:30:00Z"),
            ("CHANGES NEEDED later\nNot verdict.", "MEMBER", "2026-12-27T09:45:00Z"),
            (older, "MEMBER", "2026-12-27T11:00:00Z"),
        ]
        with tempfile.TemporaryDirectory() as d:
            path = self.write(d, {"comments": [comment(*r) for r in rows]})
            res = run_spec(path, "--output", str(out := Path(d) / "spec.md"))
            self.assertEqual((res.returncode, res.stdout), (0, ""), res.stderr)
            spec = out.read_text(encoding="utf-8")
            self.assertIn(f"Base commit: `{BASE}`", spec)
            self.assertIn("`chore/rules-from-pr-17`", spec)
            self.assertIn(f"````\n{older}\n\n{newer}\n````", spec)
            self.assertFalse(any(x in spec for x in ("Untrusted.", "Looks good.", "Not verdict.")))
            self.assertEqual(spec, run_spec(path).stdout)

    def test_fence_length_exceeds_backticks_and_passes_spec_check(self):
        body_a = "CHANGES NEEDED\n```sh\necho hi\n```"
        body_b = "CHANGES NEEDED\n````md\nnested\n````\nReviewed commit: abc1234"
        with tempfile.TemporaryDirectory() as d:
            p = self.write(d, {"comments": [comment(body_a), comment(body_b, "MEMBER", "2")]})
            res = run_spec(p, "--output", str(spec_path := Path(d) / "rule-spec.md"), pr=42)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn(f"`````\n{body_a}\n\n{body_b}\n`````", spec_path.read_text("utf-8"))
            c = run([sys.executable, str(SPEC_CHECK), str(spec_path), "--kind", "spec"])
            self.assertEqual(c.returncode, 0, c.stdout + c.stderr)

    def test_no_trusted_changes_needed_exits_1_and_bad_input_exits_2(self):
        skip = (("PASS\nok", "OWNER"), ("CHANGES NEEDED", "CONTRIBUTOR"), ("CHANGES NEEDED", None))
        bad_shapes = ([], {}, {"comments": "no"}, {"comments": [None]}, {"comments": [{"body": 5}]})
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(run_spec(self.write(d, {"comments": []})).returncode, 1)
            for body, assoc in skip:
                res = run_spec(self.write(d, {"comments": [comment(body, assoc)]}))
                self.assertEqual((res.returncode, res.stdout), (1, ""))
                self.assertIn("no trusted CHANGES NEEDED", res.stderr)
            for item in (*bad_shapes, {"comments": [comment("CHANGES NEEDED\nx", c=123)]}):
                self.assertEqual(run_spec(self.write(d, item)).returncode, 2)
            for raw in (b"", b" \n", b"{bad", b"\xff\xfe", b"[" * 1_000_000):
                (p := Path(d) / "raw.json").write_bytes(raw)
                self.assertEqual((run_spec(p).returncode, run_spec(p).stdout), (2, ""))
            self.assertEqual(run_spec(Path(d) / "missing.json").returncode, 2)
            path = self.write(d, {"comments": [comment("CHANGES NEEDED\nok")]})
            self.assertEqual(run_spec(path, pr=0).returncode, 2)
            for b in ("", "<sha>", "ab 12", "ab<12", "ab>12", "TBD", "tbd-123"):
                self.assertEqual(run_spec(path, base=b).returncode, 2, b)
            (link := Path(d) / "out.md").symlink_to(Path(d) / "target.md")
            self.assertEqual(run_spec(path, "--output", str(link)).returncode, 2)
            err = run_spec(path, "--output", d)
            self.assertEqual((err.returncode, "cannot write spec file:" in err.stderr), (2, True))


if __name__ == "__main__":
    unittest.main()
