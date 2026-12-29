import json
import subprocess  # nosec B404
import sys
import tempfile
import unittest
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent
SCRIPT = HARNESS_DIR / "rule-spec.py"
SPEC_CHECK = HARNESS_DIR / "spec-check.py"
TIMEOUT = 30
BASE = "ab12" * 10


def run_spec(
    comments_file: Path, *extra: str, pr: int = 17, base: str = BASE
) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, str(SCRIPT), str(comments_file), "--pr", str(pr), "--base-commit", base]
    return subprocess.run(  # nosec B603
        [*cmd, *extra], check=False, capture_output=True, text=True, timeout=TIMEOUT
    )


def comment(body: object, assoc: str | None = "OWNER", created: object = "1") -> dict[str, object]:
    entry: dict[str, object] = {"body": body}
    if assoc is not None:
        entry["authorAssociation"] = assoc
    return entry if created is None else entry | {"createdAt": created}


class RuleSpecTests(unittest.TestCase):
    def write(self, d: str, payload: object) -> Path:
        p = Path(d) / "comments.json"
        p.write_text(json.dumps(payload), encoding="utf-8")
        return p

    def test_copies_trusted_comments_oldest_first_verbatim_and_skips_untrusted(self) -> None:
        newer = "CHANGES NEEDED\t\nSecond finding with <placeholder>."
        older = "CHANGES NEEDED\nFirst finding word for word."
        payload = {
            "comments": [
                comment(newer, "COLLABORATOR", "2026-12-27T12:00:00Z"),
                comment("CHANGES NEEDED\nUntrusted.", "NONE", "2026-12-27T09:00:00Z"),
                comment("PASS\nLooks good.", "OWNER", "2026-12-27T09:30:00Z"),
                comment("CHANGES NEEDED later\nNot verdict.", "MEMBER", "2026-12-27T09:45:00Z"),
                comment(older, "MEMBER", "2026-12-27T11:00:00Z"),
            ]
        }
        with tempfile.TemporaryDirectory() as d:
            out_path = Path(d) / "spec.md"
            path = self.write(d, payload)
            res = run_spec(path, "--output", str(out_path))
            self.assertEqual((res.returncode, res.stdout), (0, ""), res.stderr)
            spec = out_path.read_text(encoding="utf-8")
            self.assertIn(f"Base commit: `{BASE}`", spec)
            self.assertIn("`chore/rules-from-pr-17`", spec)
            self.assertIn(f"````\n{older}\n\n{newer}\n````", spec)
            self.assertFalse(any(x in spec for x in ("Untrusted.", "Looks good.", "Not verdict.")))
            self.assertEqual(spec, run_spec(path).stdout)

    def test_fence_length_exceeds_backticks_and_passes_spec_check(self) -> None:
        body_a = "CHANGES NEEDED\n```sh\necho hi\n```"
        body_b = "CHANGES NEEDED\n````md\nnested\n````\nReviewed commit: abc1234"
        with tempfile.TemporaryDirectory() as d:
            spec_path = Path(d) / "rule-spec.md"
            p = self.write(d, {"comments": [comment(body_a), comment(body_b, "MEMBER", "2")]})
            res = run_spec(p, "--output", str(spec_path), pr=42)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn(f"`````\n{body_a}\n\n{body_b}\n`````", spec_path.read_text("utf-8"))
            checked = subprocess.run(  # nosec B603
                [sys.executable, str(SPEC_CHECK), str(spec_path), "--kind", "spec"],
                check=False,
                capture_output=True,
                text=True,
                timeout=TIMEOUT,
            )
            self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)

    def test_no_trusted_changes_needed_exits_1_and_bad_input_exits_2(self) -> None:
        skip = (("PASS\nok", "OWNER"), ("CHANGES NEEDED", "CONTRIBUTOR"), ("CHANGES NEEDED", None))
        bad_shapes = ([], {}, {"comments": "no"}, {"comments": [None]}, {"comments": [{"body": 5}]})
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(run_spec(self.write(d, {"comments": []})).returncode, 1)
            for body, assoc in skip:
                res = run_spec(self.write(d, {"comments": [comment(body, assoc)]}))
                self.assertEqual((res.returncode, res.stdout), (1, ""))
                self.assertIn("no trusted CHANGES NEEDED", res.stderr)
            for item in (*bad_shapes, {"comments": [comment("CHANGES NEEDED\nx", created=123)]}):
                self.assertEqual(run_spec(self.write(d, item)).returncode, 2)
            for raw in (b"", b" \n", b"{bad", b"\xff\xfe", b"[" * 1_000_000):
                p = Path(d) / "raw.json"
                p.write_bytes(raw)
                self.assertEqual((run_spec(p).returncode, run_spec(p).stdout), (2, ""))
            self.assertEqual(run_spec(Path(d) / "missing.json").returncode, 2)
            path = self.write(d, {"comments": [comment("CHANGES NEEDED\nok")]})
            self.assertEqual(run_spec(path, pr=0).returncode, 2)
            for b in ("", "<sha>", "ab 12", "ab<12", "ab>12", "TBD", "tbd-123"):
                self.assertEqual(run_spec(path, base=b).returncode, 2, b)
            link = Path(d) / "out.md"
            link.symlink_to(Path(d) / "target.md")
            self.assertEqual(run_spec(path, "--output", str(link)).returncode, 2)
            err = run_spec(path, "--output", d)
            self.assertEqual(err.returncode, 2)
            self.assertIn("cannot write spec file:", err.stderr)


if __name__ == "__main__":
    unittest.main()
