import runpy
import unittest
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent


class SecretScanScopeTest(unittest.TestCase):
    def setUp(self):
        module = runpy.run_path(str(HARNESS_DIR / "secret-scan-scope.py"))
        self.files_to_scan_for_secrets = module["files_to_scan_for_secrets"]

    def test_file_under_data_snapshots_is_dropped(self):
        names = [
            "data/snapshots/usagov-naturalization.md",
            "data/snapshots/status.json",
            "data/snapshots/nested/page.md",
        ]
        self.assertEqual(self.files_to_scan_for_secrets(names), [])

    def test_data_sources_yaml_is_kept(self):
        self.assertEqual(
            self.files_to_scan_for_secrets(["data/sources.yaml"]),
            ["data/sources.yaml"],
        )

    def test_snapshot_prefix_lookalikes_are_kept(self):
        names = [
            "data/snapshots-old/x.md",
            "data/snapshot/x.md",
            "other/data/snapshots/x.md",
        ]
        self.assertEqual(self.files_to_scan_for_secrets(names), names)

    def test_secrets_baseline_is_dropped(self):
        self.assertEqual(self.files_to_scan_for_secrets([".secrets.baseline"]), [])
        self.assertEqual(
            self.files_to_scan_for_secrets(["sub/.secrets.baseline"]),
            ["sub/.secrets.baseline"],
        )

    def test_empty_list_returns_empty_list(self):
        self.assertEqual(self.files_to_scan_for_secrets([]), [])

    def test_mixed_files_keep_only_non_excluded_paths_in_order(self):
        names = [
            "data/snapshots/page.md",
            "data/sources.yaml",
            ".secrets.baseline",
            "data/snapshots-old/x.md",
            "scripts/harness/quality-gate.py",
        ]
        expected = [
            "data/sources.yaml",
            "data/snapshots-old/x.md",
            "scripts/harness/quality-gate.py",
        ]
        self.assertEqual(self.files_to_scan_for_secrets(names), expected)
