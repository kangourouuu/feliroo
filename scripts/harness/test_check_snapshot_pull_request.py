import subprocess  # nosec B404
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().with_name("check-snapshot-pull-request.py")


def make_diff(paths: list[tuple[str, str]], extra_hunk_line: str = "") -> str:
    sections = []
    for old_path, new_path in paths:
        old_tok = f'"a/{old_path}"' if " " in old_path and '"' not in old_path else f"a/{old_path}"
        new_tok = f'"b/{new_path}"' if " " in new_path and '"' not in new_path else f"b/{new_path}"
        hunk = f"@@ -1 +1 @@\n-old\n+new\n{extra_hunk_line}"
        sections.append(
            f"diff --git {old_tok} {new_tok}\n--- a/{old_path}\n+++ b/{new_path}\n{hunk}"
        )
    return "".join(sections)


class CheckSnapshotPullRequestTests(unittest.TestCase):
    def run_cli_bytes(
        self, args: list[str], stdin_bytes: bytes | None = None
    ) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(  # nosec B603
            [sys.executable, str(SCRIPT_PATH), *args],
            input=stdin_bytes,
            check=False,
            capture_output=True,
        )

    def run_cli(
        self, args: list[str], stdin_text: str | None = None
    ) -> subprocess.CompletedProcess[str]:
        raw = None if stdin_text is None else stdin_text.encode("utf-8")
        res = self.run_cli_bytes(args, stdin_bytes=raw)
        out = res.stdout.decode("utf-8", errors="replace")
        err = res.stderr.decode("utf-8", errors="replace")
        return subprocess.CompletedProcess(res.args, res.returncode, out, err)

    def write_temp_bytes(self, data: bytes) -> Path:
        with tempfile.NamedTemporaryFile(delete=False) as handle:
            self.addCleanup(Path(handle.name).unlink, missing_ok=True)
            handle.write(data)
            return Path(handle.name)

    def check_diff_text(self, diff_text: str) -> subprocess.CompletedProcess[str]:
        return self.run_cli([str(self.write_temp_bytes(diff_text.encode("utf-8")))])

    def test_three_day_pull_request_changes_only_snapshot_files(self):
        snap = [
            ("data/snapshots/ca-dmv.md", "data/snapshots/ca-dmv.md"),
            ("data/snapshots/status.json", "data/snapshots/status.json"),
        ]
        passed = self.check_diff_text(make_diff(snap))
        self.assertEqual(passed.returncode, 0, passed.stdout + passed.stderr)

        outside = self.check_diff_text(make_diff([("data/sources.yaml", "data/sources.yaml")]))
        self.assertEqual(outside.returncode, 1)
        self.assertIn("data/sources.yaml", outside.stdout)

        mixed = make_diff(
            [
                ("data/snapshots/status.json", "data/snapshots/status.json"),
                ("AGENTS.md", "AGENTS.md"),
            ]
        )
        mixed_res = self.check_diff_text(mixed)
        self.assertEqual(mixed_res.returncode, 1)
        self.assertIn("AGENTS.md", mixed_res.stdout)

        empty_res = self.check_diff_text("")
        self.assertEqual(empty_res.returncode, 1)
        self.assertTrue(empty_res.stdout.strip())

    def test_rejects_prefix_lookalikes_traversal_and_cross_boundary_renames(self):
        same_bad = [
            "data/snapshots-old/page.md",
            "other/data/snapshots/page.md",
            "data/snapshots/../AGENTS.md",
            "data/snapshots/sub/../page.md",
            "data/snapshots/",
            "data/snapshots",
            "data/snapshots/.",
            "data/snapshots//",
            "data/snapshots//page.md",
            "data/snapshots/./page.md",
            "data/snapshots/page.md/",
        ]
        cross_bad = [
            ("other/old.md", "data/snapshots/new.md", "other/old.md"),
            ("data/snapshots/old.md", "other/new.md", "other/new.md"),
            ("other dir/file.md", "data/snapshots/file.md", "other dir/file.md"),
        ]
        for old_path, new_path, expected in [(p, p, p) for p in same_bad] + cross_bad:
            with self.subTest(expected=expected):
                result = self.check_diff_text(make_diff([(old_path, new_path)]))
                self.assertEqual(result.returncode, 1)
                self.assertIn(expected, result.stdout)

    def test_allows_quoted_and_spaced_snapshot_paths_and_ignores_hunk_diff_lines(self):
        unquoted_space = (
            "diff --git a/data/snapshots/my page.md b/data/snapshots/my page.md\n"
            "--- a/data/snapshots/my page.md\n+++ b/data/snapshots/my page.md\n"
            "@@ -1 +1 @@\n-old\n+new\n"
        )
        snap = [("data/snapshots/ca-dmv.md", "data/snapshots/ca-dmv.md")]
        valid_diffs = [
            make_diff([("data/snapshots/my page.md", "data/snapshots/my page.md")]),
            unquoted_space,
            make_diff(snap, extra_hunk_line="+diff --git a/AGENTS.md b/AGENTS.md\n"),
            make_diff(snap, extra_hunk_line="--- a/AGENTS.md\n+++ b/AGENTS.md\n"),
        ]
        for diff_text in valid_diffs:
            self.assertEqual(self.check_diff_text(diff_text).returncode, 0)

        for sep in ("\r", "\f", "\u2028", "\u2029"):
            extra = f"+text{sep}diff --git a/AGENTS.md b/AGENTS.md\n+text{sep}diff --git invalid\n"
            payload = make_diff(snap, extra_hunk_line=extra)
            self.assertEqual(self.check_diff_text(payload).returncode, 0)
            self.assertEqual(self.run_cli_bytes(["-"], payload.encode("utf-8")).returncode, 0)

    def test_handles_paths_with_b_prefix_and_rename_headers(self):
        rename_out = (
            "diff --git a/data/snapshots/x b/data/snapshots/y b/AGENTS.md\n"
            "similarity index 100%\n"
            "rename from data/snapshots/x b/data/snapshots/y\n"
            "rename to AGENTS.md\n"
        )
        out_res = self.check_diff_text(rename_out)
        self.assertEqual(out_res.returncode, 1)
        self.assertIn("AGENTS.md", out_res.stdout)
        rename_in = (
            "diff --git a/data/snapshots/x b/data/snapshots/y b/data/snapshots/z.md\n"
            "rename from data/snapshots/x b/data/snapshots/y\n"
            "rename to data/snapshots/z.md\n"
        )
        minus_plus = (
            "diff --git a/data/snapshots/x b/data/snapshots/y b/AGENTS.md\n"
            "--- a/data/snapshots/x b/data/snapshots/y\n+++ b/AGENTS.md\n"
            "@@ -1 +1 @@\n-old\n+new\n"
        )
        new_and_quoted = (
            "diff --git a/data/snapshots/new.md b/data/snapshots/new.md\n"
            "--- /dev/null\n+++ b/data/snapshots/new.md\n@@ -0,0 +1 @@\n+hi\n"
            'diff --git a/data/snapshots/a.md "b/data/snapshots/q\\"file.md"\n'
            'rename from data/snapshots/a.md\nrename to "data/snapshots/q\\"file.md"\n'
        )
        same_b = make_diff([("data/snapshots/x b/y.md", "data/snapshots/x b/y.md")])
        for text, code in [(rename_in, 0), (same_b, 0), (minus_plus, 1), (new_and_quoted, 0)]:
            self.assertEqual(self.check_diff_text(text).returncode, code)

    def test_accepts_stdin_input(self):
        valid = make_diff([("data/snapshots/status.json", "data/snapshots/status.json")])
        ok = self.run_cli(["-"], stdin_text=valid)
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        bad = self.run_cli([], stdin_text=make_diff([("README.md", "README.md")]))
        self.assertEqual(bad.returncode, 1)
        self.assertIn("README.md", bad.stdout)

    def test_missing_unreadable_malformed_and_usage_errors_exit_two(self):
        missing = self.run_cli(["/nonexistent/path/diff.patch"])
        self.assertEqual(missing.returncode, 2)
        self.assertIn("missing", missing.stderr.lower())
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        binary_path = self.write_temp_bytes(b"\xff\xfe\x00\x01")
        for arg in (temp_dir.name, str(binary_path)):
            res = self.run_cli([arg])
            self.assertEqual(res.returncode, 2)
            self.assertIn("unreadable", res.stderr.lower())
        for stdin_args in ([], ["-"]):
            bad_stdin = self.run_cli_bytes(stdin_args, stdin_bytes=b"\xff\xfe\x00\x01")
            self.assertEqual(bad_stdin.returncode, 2)
            self.assertIn(b"unreadable", bad_stdin.stderr.lower())
        malformed_cases = (
            "diff --git\n",
            "diff --git malformed\n",
            "diff --git a/only-one\n",
            "diff --git foo bar\n",
            "not a unified git diff\n",
            "diff --git a/data/snapshots/x b/data/snapshots/y b/AGENTS.md\n",
            'diff --git "a/data/snapshots/unclosed b/data/snapshots/a.md\n',
        )
        for malformed in malformed_cases:
            with self.subTest(malformed=malformed):
                result = self.check_diff_text(malformed)
                self.assertEqual(result.returncode, 2)
                self.assertTrue(result.stderr.strip())
        self.assertEqual(self.run_cli(["--unknown-flag"]).returncode, 2)


if __name__ == "__main__":
    unittest.main()
