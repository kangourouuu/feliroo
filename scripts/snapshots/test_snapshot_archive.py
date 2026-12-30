import importlib.util
import unittest
from datetime import date, datetime
from pathlib import Path
from typing import Any

SNAPSHOTS = Path(__file__).resolve().parent


def load_archive() -> Any:
    path = SNAPSHOTS / "snapshot-archive.py"
    spec = importlib.util.spec_from_file_location("snapshot_archive", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SnapshotArchiveTests(unittest.TestCase):
    archive: Any

    @classmethod
    def setUpClass(cls):
        cls.archive = load_archive()

    def test_archive_url_accepts_date_and_iso_string(self):
        cited = "https://example.gov/page"
        expected = "https://web.archive.org/web/20250827id_/https://example.gov/page"
        self.assertEqual(expected, self.archive.archive_url(cited, date(2025, 8, 27)))
        self.assertEqual(expected, self.archive.archive_url(cited, "2025-08-27"))

    def test_archive_url_preserves_paths_and_query_strings(self):
        cited = "https://example.gov/a/b/c.html?foo=1&bar=two%20three#sec"
        expected = f"https://web.archive.org/web/20250827id_/{cited}"
        self.assertEqual(expected, self.archive.archive_url(cited, date(2025, 8, 27)))

    def test_archive_url_rejects_bad_url_and_bad_archive_copy(self):
        for bad_url in ("", "   ", None):
            with self.assertRaisesRegex(ValueError, "invalid url"):
                self.archive.archive_url(bad_url, "2025-08-27")

        bad_dates: tuple[Any, ...] = (
            "2025-8-27",
            "20250827",
            " 2025-08-27",
            "not-a-date",
            20250827,
            None,
            True,
            datetime(2025, 8, 27, 12, 0),
        )
        for bad_copy in bad_dates:
            with self.assertRaisesRegex(ValueError, "invalid archive_copy:"):
                self.archive.archive_url("https://example.gov/page", bad_copy)

        with self.assertRaisesRegex(ValueError, "invalid archive_copy date"):
            self.archive.archive_url("https://example.gov/page", "2025-02-30")

    def test_capture_date_accepts_matching_timestamp_for_date_and_string(self):
        final = "https://web.archive.org/web/20250827123456id_/https://example.gov/page"
        got_from_date = self.archive.capture_date(final, date(2025, 8, 27))
        self.assertIs(type(got_from_date), date)
        self.assertEqual(date(2025, 8, 27), got_from_date)
        self.assertEqual(date(2025, 8, 27), self.archive.capture_date(final, "2025-08-27"))

        upper = "HTTPS://WEB.ARCHIVE.ORG/web/20250827235959id_/https://example.gov/p?q=1"
        self.assertEqual(date(2025, 8, 27), self.archive.capture_date(upper, "2025-08-27"))

    def test_capture_date_rejects_mismatched_date(self):
        final = "https://web.archive.org/web/20250901000000id_/https://example.gov/page"
        for archive_copy in (date(2025, 8, 27), "2025-08-27"):
            with self.assertRaisesRegex(ValueError, "differs from 2025-08-27"):
                self.archive.capture_date(final, archive_copy)

    def test_capture_date_rejects_non_archive_and_bad_scheme_or_host_urls(self):
        for bad_final in (None, "", "   "):
            with self.assertRaisesRegex(ValueError, "invalid archive final URL"):
                self.archive.capture_date(bad_final, "2025-08-27")

        non_archive = (
            "http://web.archive.org/web/20250827123456id_/https://example.gov/page",
            "https://example.gov/web/20250827123456id_/https://example.gov/page",
            "https://web.archive.org.evil.com/web/20250827123456id_/https://example.gov/page",
            "https://web.archive.org:8443/web/20250827123456id_/https://example.gov/page",
            "https://example.gov/page",
        )
        for bad_url in non_archive:
            with self.assertRaisesRegex(ValueError, "not a web.archive.org capture URL"):
                self.archive.capture_date(bad_url, date(2025, 8, 27))

    def test_capture_date_rejects_missing_or_invalid_timestamp_and_bad_copy(self):
        missing_stamp = (
            "https://web.archive.org/web/20250827id_/https://example.gov/page",
            "https://web.archive.org/web/*/https://example.gov/page",
            "https://web.archive.org/web/20250827123456/https://example.gov/page",
            "https://web.archive.org/save/20250827123456id_/https://example.gov/page",
            "https://web.archive.org/extra/web/20250827123456id_/https://example.gov/page",
            "https://web.archive.org/web/20250827123456id_/",
        )
        for bad_url in missing_stamp:
            with self.assertRaisesRegex(ValueError, "missing 14-digit id_ capture timestamp"):
                self.archive.capture_date(bad_url, date(2025, 8, 27))

        bad_stamps = (
            "https://web.archive.org/web/20250827250000id_/https://example.gov/page",
            "https://web.archive.org/web/20250230120000id_/https://example.gov/page",
        )
        for bad_url in bad_stamps:
            with self.assertRaisesRegex(ValueError, "invalid capture timestamp"):
                self.archive.capture_date(bad_url, date(2025, 8, 27))

        valid = "https://web.archive.org/web/20250827123456id_/https://example.gov/page"
        for bad_copy in ("2025-8-27", None, 20250827):
            with self.assertRaisesRegex(ValueError, "invalid archive_copy:"):
                self.archive.capture_date(valid, bad_copy)


if __name__ == "__main__":
    unittest.main()
