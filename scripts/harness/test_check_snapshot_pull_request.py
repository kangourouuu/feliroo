import subprocess  # nosec B404
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().with_name("check-snapshot-pull-request.py")


def make_diff(paths: list[tuple[str, str]], extra_hunk_line: str = "") -> str:
    sections = []
    for old_path, new_path in paths:
        old_token = (
            f'"a/{old_path}"' if " " in old_path and '"' not in old_path else f"a/{old_path}"
        )
        new_token = (
            f'"b/{new_path}"' if " " in new_path and '"' not in new_path else f"b/{new_path}"
        )
        hunk = f"@@ -1 +1 @@\n-old\n+new\n{extra_hunk_line}"
        sections.append(
            f"diff --git {old_token} {new_token}\n--- a/{old_path}\n+++ b/{new_path}\n{hunk}"
        )
    return "".join(sections)


class CheckSnapshotPullRequestTests(unittest.TestCase):
    def run_cli(
        self, args: list[str], stdin_text: str | None = None
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(  # nosec B603
            [sys.executable, str(SCRIPT_PATH), *args],
            input=stdin_text,
            check=False,
            capture_output=True,
            text=True,
        )

    def write_temp_bytes(self, data: bytes) -> Path:
        with tempfile.NamedTemporaryFile(delete=False) as handle:
            self.addCleanup(Path(handle.name).unlink, missing_ok=True)
            handle.write(data)
            return Path(handle.name)

    def check_diff_text(self, diff_text: str) -> subprocess.CompletedProcess[str]:
        path = self.write_temp_bytes(diff_text.encode("utf-8"))
        return self.run_cli([str(path)])

    def test_three_day_pull_request_changes_only_snapshot_files(self):
        snapshot_only = make_diff(
            [
                ("data/snapshots/ca-dmv.md", "data/snapshots/ca-dmv.md"),
                ("data/snapshots/status.json", "data/snapshots/status.json"),
            ]
        )
        passed = self.check_diff_text(snapshot_only)
        self.assertEqual(passed.returncode, 0, passed.stdout + passed.stderr)

        outside_only = make_diff([("data/sources.yaml", "data/sources.yaml")])
        outside_result = self.check_diff_text(outside_only)
        self.assertEqual(outside_result.returncode, 1)
        self.assertIn("data/sources.yaml", outside_result.stdout)

        mixed = make_diff(
            [
                ("data/snapshots/status.json", "data/snapshots/status.json"),
                ("AGENTS.md", "AGENTS.md"),
            ]
        )
        mixed_result = self.check_diff_text(mixed)
        self.assertEqual(mixed_result.returncode, 1)
        self.assertIn("AGENTS.md", mixed_result.stdout)

        empty_result = self.check_diff_text("")
        self.assertEqual(empty_result.returncode, 1)
        self.assertTrue(empty_result.stdout.strip())

    def test_rejects_prefix_lookalikes_traversal_and_cross_boundary_renames(self):
        bad_paths = [
            (
                "data/snapshots-old/page.md",
                "data/snapshots-old/page.md",
                "data/snapshots-old/page.md",
            ),
            (
                "other/data/snapshots/page.md",
                "other/data/snapshots/page.md",
                "other/data/snapshots/page.md",
            ),
            (
                "data/snapshots/../AGENTS.md",
                "data/snapshots/../AGENTS.md",
                "data/snapshots/../AGENTS.md",
            ),
            ("data/snapshots/", "data/snapshots/", "data/snapshots/"),
            ("other/old.md", "data/snapshots/new.md", "other/old.md"),
            ("data/snapshots/old.md", "other/new.md", "other/new.md"),
            ("other dir/file.md", "data/snapshots/file.md", "other dir/file.md"),
        ]
        for old_path, new_path, expected in bad_paths:
            with self.subTest(expected=expected):
                result = self.check_diff_text(make_diff([(old_path, new_path)]))
                self.assertEqual(result.returncode, 1)
                self.assertIn(expected, result.stdout)

    def test_allows_quoted_and_spaced_snapshot_paths_and_ignores_hunk_diff_lines(self):
        quoted = make_diff([("data/snapshots/my page.md", "data/snapshots/my page.md")])
        self.assertEqual(self.check_diff_text(quoted).returncode, 0)

        unquoted_space = (
            "diff --git a/data/snapshots/my page.md b/data/snapshots/my page.md\n"
            "--- a/data/snapshots/my page.md\n"
            "+++ b/data/snapshots/my page.md\n"
            "@@ -1 +1 @@\n-old\n+new\n"
        )
        self.assertEqual(self.check_diff_text(unquoted_space).returncode, 0)

        hunk_trick = make_diff(
            [("data/snapshots/ca-dmv.md", "data/snapshots/ca-dmv.md")],
            extra_hunk_line="+diff --git a/AGENTS.md b/AGENTS.md\n",
        )
        self.assertEqual(self.check_diff_text(hunk_trick).returncode, 0)

    def test_accepts_stdin_input(self):
        valid = make_diff([("data/snapshots/status.json", "data/snapshots/status.json")])
        ok = self.run_cli(["-"], stdin_text=valid)
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

        invalid = make_diff([("README.md", "README.md")])
        bad = self.run_cli([], stdin_text=invalid)
        self.assertEqual(bad.returncode, 1)
        self.assertIn("README.md", bad.stdout)

    def test_missing_unreadable_malformed_and_usage_errors_exit_two(self):
        missing = self.run_cli(["/nonexistent/path/diff.patch"])
        self.assertEqual(missing.returncode, 2)
        self.assertIn("missing", missing.stderr.lower())

        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        directory = self.run_cli([temp_dir.name])
        self.assertEqual(directory.returncode, 2)
        self.assertIn("unreadable", directory.stderr.lower())

        binary_path = self.write_temp_bytes(b"\xff\xfe\x00\x01")
        binary = self.run_cli([str(binary_path)])
        self.assertEqual(binary.returncode, 2)
        self.assertIn("unreadable", binary.stderr.lower())

        for malformed in (
            "diff --git\n",
            "diff --git malformed\n",
            "diff --git a/only-one\n",
            "diff --git foo bar\n",
            "not a unified git diff\n",
        ):
            with self.subTest(malformed=malformed):
                result = self.check_diff_text(malformed)
                self.assertEqual(result.returncode, 2)
                self.assertTrue(result.stderr.strip())

        usage = self.run_cli(["--unknown-flag"])
        self.assertEqual(usage.returncode, 2)


if __name__ == "__main__":
    unittest.main()
