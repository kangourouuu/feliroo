import importlib.util
import os
import stat
import sys
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch
from zoneinfo import ZoneInfo

import yaml

DIR = Path(__file__).resolve().parent
FIXTURES = DIR / "fixtures"
SOURCES_YAML = DIR.parents[1] / "data" / "sources.yaml"
RUN_DATE, SAVED_ON = date(2026, 12, 18), date(2026, 12, 10)
NAT, REF = "usagov-naturalization", "sac-library-english-learning"


def load_mod(name: str, filename: str) -> Any:
    spec: Any = importlib.util.spec_from_file_location(name, DIR / filename)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class SnapshotManualSaveTests(unittest.TestCase):
    ext: Any
    ext_tests: Any
    mod: Any
    sources: list[dict[str, Any]]
    by_id: dict[str, dict[str, Any]]
    tmp: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls.ext_tests = load_mod("_ext_helper", "test_snapshot_extractors.py")
        cls.ext = load_mod("snapshot_extractors", "snapshot-extractors.py")
        cls.mod = load_mod("snapshot_manual_save", "snapshot-manual-save.py")
        cls.sources = yaml.safe_load(SOURCES_YAML.read_text("utf-8"))["sources"]
        cls.by_id = {s["id"]: s for s in cls.sources}

    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def _page(self, name: str, data: bytes) -> Path:
        (path := self.tmp / name).write_bytes(data)
        return path

    def _html(self, title: str, body: str) -> bytes:
        return f"<html><head><title>{title}</title></head><main>{body}</main></html>".encode()

    def _val(self, entries: list[tuple[str, ...]], rd: date = RUN_DATE) -> list[Any]:
        return self.mod.validate_from_file_entries(entries, self.sources, rd)

    def _one(self, sid: str, path: Path, old: str | None = "old", **kw: Any) -> Any:
        entry = self._val([(sid, str(path), "2026-12-10")])[0]
        return self.mod.build_manual_outcome(entry, self.by_id[sid], old, RUN_DATE, **kw)

    def test_validation_rejects_bad_entries_before_reading_files(self) -> None:
        good = self._page("good.html", self._html("OK", "<p>hello</p>"))
        fifo = os.stat_result((stat.S_IFIFO | 0o600, 0, 0, 1, 1000, 1000, 0, 0, 0, 0))
        cases: list[tuple[list[tuple[str, ...]], str]] = [
            ([(NAT, str(good))], "expected ID PATH SAVED_ON"),
            ([("", str(good), "2026-12-10")], "missing source id"),
            ([("no-such-source", str(good), "2026-12-10")], "no-such-source: unknown source id"),
            ([(REF, str(good), "2026-12-10")], "source is not official"),
            ([(NAT, str(good), "2026-12-10"), (NAT, str(good), "2026-12-10")], "duplicate"),
            ([(NAT, "   ", "2026-12-10")], "missing file path"),
            ([(NAT, str(self.tmp / "missing.html"), "2026-12-10")], "file does not exist"),
            ([(NAT, str(self.tmp), "2026-12-10")], "path is a directory"),
            ([(NAT, str(good), "")], "missing SAVED_ON date"),
            ([(NAT, str(good), "20261210")], "expected YYYY-MM-DD"),
            ([(NAT, str(good), "2026-02-30")], "invalid SAVED_ON date"),
            ([(NAT, str(good), "2026-12-19")], "after run date 2026-12-18"),
        ]
        with patch.object(Path, "read_bytes", side_effect=AssertionError("read")) as rm:
            for entries, msg in cases:
                with self.subTest(msg=msg), self.assertRaisesRegex(self.mod.ManualSaveError, msg):
                    self._val(entries)
            one = [(NAT, str(good), "2026-12-10")]
            for target, attr, kw, msg in (
                (os, "access", {"return_value": False}, "file is not readable"),
                (Path, "stat", {"return_value": fifo}, "not a regular file"),
                (Path, "stat", {"side_effect": PermissionError("denied")}, "cannot access file"),
            ):
                with (
                    patch.object(target, attr, **kw),
                    self.assertRaisesRegex(self.mod.ManualSaveError, msg),
                ):
                    self._val(one)
        self.assertFalse(rm.called)
        self.assertEqual([NAT], self.mod.validate_official_ids([NAT], self.sources))
        bad = (([REF], "not official"), ([NAT, NAT], "duplicate"), (["x"], "unknown"))
        for bad_ids, msg in bad:
            with self.assertRaisesRegex(self.mod.ManualSaveError, msg):
                self.mod.validate_official_ids(bad_ids, self.sources)

    def test_los_angeles_run_date_boundary(self) -> None:
        p = self._page("nat.html", self._html("Nat", "<p>United States citizen</p>"))
        la_day = self.mod.los_angeles_today(lambda: datetime(2026, 12, 19, 1, 0, tzinfo=UTC))
        self.assertEqual(date(2026, 12, 18), la_day)
        now_la = datetime.now(UTC).astimezone(ZoneInfo("America/Los_Angeles")).date()
        self.assertEqual(now_la, self.mod.los_angeles_today())
        self.assertEqual(la_day, self._val([(NAT, str(p), la_day.isoformat())], la_day)[0].saved_on)
        nxt = (la_day + timedelta(days=1)).isoformat()
        with self.assertRaisesRegex(self.mod.ManualSaveError, f"after run date {la_day}"):
            self._val([(NAT, str(p), nxt)], la_day)
        with patch.object(self.mod, "los_angeles_today", return_value=la_day):
            got = self.mod.validate_from_file_entries(
                [(NAT, str(p), la_day.isoformat())], self.sources
            )
            self.assertEqual(la_day, got[0].saved_on)

    def test_byte_rule_extractor_and_source_shapes(self) -> None:
        pdf_bytes = self.ext_tests.make_pdf(
            "BT /F1 12 Tf 72 720 Td (Patient-Centered Benefit Designs) Tj ET"
        )
        pdf_p = self._page("guide.pdf", pdf_bytes)
        self.assertIn("Patient-Centered Benefit Designs", self.ext.extract_by_bytes(pdf_bytes))
        ecfr_p = self._page(
            "ecfr.html", self._html("eCFR 265.1", "<p>within 10 days of such change</p>")
        )
        fr_p = self._page(
            "fr.html", self._html("FR Public Charge", "<p>rescinds the 2022 public charge</p>")
        )
        specs = [
            ("coveredca-benefits-table-2027", pdf_p),
            ("ecfr-8-265-1", ecfr_p),
            ("fr-public-charge-2026", fr_p),
        ]
        entries = self._val([(sid, str(p), "2026-12-10") for sid, p in specs])
        with (
            patch("urllib.request.urlopen", side_effect=AssertionError("urlopen")) as um,
            patch("socket.socket", side_effect=AssertionError("socket")) as sm,
        ):
            outs = self.mod.build_manual_outcomes(entries, self.sources, {}, RUN_DATE)
        self.assertFalse(um.called or sm.called)
        for out, fname in zip(outs, ("guide.pdf", "ecfr.html", "fr.html"), strict=True):
            self.assertEqual(
                ("saved", "", "manual", SAVED_ON),
                (out.result, out.reason, out.origin, out.captured_on),
            )
            self.assertEqual(
                (RUN_DATE, fname, None), (out.last_checked, out.fetched_url, out.ecfr_date)
            )
        json_p = self._page("fr.json", (FIXTURES / "federal-register-2026-14539.json").read_bytes())
        xml_p = self._page("ecfr.xml", (FIXTURES / "ecfr-title-8-section-265-1.xml").read_bytes())
        for sid, bad_p in (("fr-public-charge-2026", json_p), ("ecfr-8-265-1", xml_p)):
            o = self._one(sid, bad_p)
            self.assertEqual(
                ("kept", "missing title", None, None), (o.result, o.reason, o.origin, o.text)
            )

    def test_title_gate_checks_and_accept_shrink(self) -> None:
        chal = self._page("c.html", self._html("Just a moment...", "<p>United States citizen</p>"))
        no_t = self._page("n.html", b"<body><main><p>United States citizen</p></main></body>")
        emp = self._page("e.html", self._html("Nat", "<script>x</script>  "))
        bad_p = self._page("m.html", self._html("Nat", "<p>Denied</p>"))
        ok_p = self._page("ok.html", self._html("Nat", "<p>United States citizen</p>"))
        corrupt = self._page("bad.pdf", b"%PDF-1.4\nnot-a-valid-pdf")
        for path, old, res, why in (
            (chal, "old", "kept", "challenge page: Just a moment..."),
            (no_t, None, "no-file", "missing title"),
            (emp, "old", "kept", "empty text"),
            (bad_p, "old", "kept", "must_contain"),
            (ok_p, "x" * 200, "kept", "shrink"),
        ):
            o = self._one(NAT, path, old)
            self.assertEqual(
                (res, why, None, None, None),
                (o.result, o.reason, o.origin, o.captured_on, o.text),
            )
        co = self._one(NAT, corrupt, "old")
        self.assertTrue(co.result == "kept" and co.reason.startswith("error: "))
        lifted = self._one(NAT, ok_p, "x" * 200, accept_shrink=True)
        self.assertEqual(
            ("saved", "manual", SAVED_ON, "ok.html"),
            (lifted.result, lifted.origin, lifted.captured_on, lifted.fetched_url),
        )
        kept = self._one("fda-personal-importation", bad_p, "x" * 200, accept_shrink=True)
        self.assertEqual(("kept", "must_contain", None), (kept.result, kept.reason, kept.text))
        entries = self._val(
            [(NAT, str(ok_p), "2026-12-10"), ("fda-personal-importation", str(bad_p), "2026-12-10")]
        )
        olds = {NAT: "x" * 200, "fda-personal-importation": "x" * 200}
        batch = self.mod.build_manual_outcomes(entries, self.sources, olds, accept_shrink_ids={NAT})
        self.assertEqual(
            ("saved", "kept", "must_contain"), (batch[0].result, batch[1].result, batch[1].reason)
        )


if __name__ == "__main__":
    unittest.main()
