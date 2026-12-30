import importlib.util
import os
import stat
import sys
import tempfile
import unittest
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

DIR = Path(__file__).resolve().parent
FIXTURES = DIR / "fixtures"
SOURCES_YAML = DIR.parents[1] / "data" / "sources.yaml"
RUN_DATE, SAVED_ON = date(2026, 12, 18), date(2026, 12, 10)
NAT, REF = "usagov-naturalization", "sac-library-english-learning"
FDA, D = "fda-personal-importation", "2026-12-10"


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

    def _val(self, entries: Sequence[Sequence[str]], rd: date = RUN_DATE) -> list[Any]:
        return self.mod.validate_from_file_entries(entries, self.sources, rd)

    def _one(self, sid: str, path: Path, old: str | None = "old", **kw: Any) -> Any:
        entry = self._val([(sid, str(path), D)])[0]
        return self.mod.build_manual_outcome(entry, self.by_id[sid], old, RUN_DATE, **kw)

    def _ok(self, o: Any, fn: str, day: date = RUN_DATE) -> None:
        got = (o.result, o.reason, o.origin, o.captured_on, o.last_checked, o.fetched_url)
        self.assertEqual(("saved", "", "manual", SAVED_ON, day, fn), got)
        self.assertIsNone(o.ecfr_date)

    def _fail(self, o: Any, res: str, why: str, day: date = RUN_DATE) -> None:
        got = (o.result, o.reason, o.origin, o.captured_on, o.last_checked, o.text)
        self.assertEqual((res, why, None, None, day, None), got)

    def test_validation_rejects_bad_entries_before_reading_files(self) -> None:
        g = str(self._page("good.html", self._html("OK", "<p>hello</p>")))
        mse = self.mod.ManualSaveError
        fifo = os.stat_result((stat.S_IFIFO | 0o600, 0, 0, 1, 1000, 1000, 0, 0, 0, 0))
        cases: list[tuple[list[tuple[str, ...]], str]] = [
            ([(NAT, g)], "expected ID PATH SAVED_ON"),
            ([("", g, D)], "missing source id"),
            ([("no-such-source", g, D)], "no-such-source: unknown source id"),
            ([(REF, g, D)], "source is not official"),
            ([(NAT, g, D), (NAT, g, D)], "duplicate"),
            ([(NAT, "   ", D)], "missing file path"),
            ([(NAT, str(self.tmp / "missing.html"), D)], "file does not exist"),
            ([(NAT, str(self.tmp), D)], "path is a directory"),
            ([(NAT, g, "")], "missing SAVED_ON date"),
            ([(NAT, g, "20261210")], "expected YYYY-MM-DD"),
            ([(NAT, g, "2026-02-30")], "invalid SAVED_ON date"),
            ([(NAT, g, "2026-12-19")], "after run date 2026-12-18"),
        ]
        with patch.object(Path, "read_bytes", side_effect=AssertionError("read")) as rm:
            for entries, msg in cases:
                with self.subTest(msg=msg), self.assertRaisesRegex(mse, msg):
                    self._val(entries)
            for tgt, attr, kw, msg in (
                (os, "access", {"return_value": False}, "file is not readable"),
                (Path, "stat", {"return_value": fifo}, "not a regular file"),
                (Path, "stat", {"side_effect": PermissionError("denied")}, "cannot access file"),
            ):
                with patch.object(tgt, attr, **kw), self.assertRaisesRegex(mse, msg):
                    self._val([(NAT, g, D)])
        self.assertFalse(rm.called)
        self.assertEqual([NAT], self.mod.validate_official_ids([NAT], self.sources))
        bad = (([REF], "official"), ([NAT, NAT], "duplicate"), (["x"], "unknown"))
        for bad_ids, msg in bad:
            with self.assertRaisesRegex(mse, msg):
                self.mod.validate_official_ids(bad_ids, self.sources)

    def test_los_angeles_run_date_boundary(self) -> None:
        p = self._page("nat.html", self._html("Nat", "<p>naturalization</p>"))
        mse = self.mod.ManualSaveError
        la_day = self.mod.los_angeles_today(lambda: datetime(2026, 12, 19, 1, 0, tzinfo=UTC))
        self.assertEqual(date(2026, 12, 18), la_day)
        now_la = datetime.now(UTC).astimezone(ZoneInfo("America/Los_Angeles")).date()
        self.assertEqual(now_la, self.mod.los_angeles_today())
        row = [(NAT, str(p), la_day.isoformat())]
        self.assertEqual(la_day, self._val(row, la_day)[0].saved_on)
        nxt = (la_day + timedelta(days=1)).isoformat()
        with self.assertRaisesRegex(mse, f"after run date {la_day}"):
            self._val([(NAT, str(p), nxt)], la_day)
        with patch.object(self.mod, "los_angeles_today", return_value=la_day):
            got = self.mod.validate_from_file_entries(row, self.sources)
            self.assertEqual(la_day, got[0].saved_on)
            with self.assertRaisesRegex(mse, f"after run date {la_day}"):
                self.mod.validate_from_file_entries([(NAT, str(p), nxt)], self.sources)

    def test_byte_rule_extractor_and_source_shapes(self) -> None:
        pdf_b = self.ext_tests.make_pdf("BT /F1 12 Tf 72 720 Td (Preventive care) Tj ET")
        self.assertIn("Preventive care", self.ext.extract_by_bytes(pdf_b))
        ecfr_p = self._page("ecfr.html", self._html("eCFR", "<p>within 10 days of such change</p>"))
        fr_h = self._html("FR", "<p>Public Charge Ground of Inadmissibility</p>")
        ps = (self._page("guide.pdf", pdf_b), ecfr_p, self._page("fr.html", fr_h))
        ids = ("coveredca-benefits-table-2027", "ecfr-8-265-1", "fr-public-charge-2026")
        entries = self._val([(sid, str(p), D) for sid, p in zip(ids, ps, strict=True)])
        with (
            patch("urllib.request.urlopen", side_effect=AssertionError("urlopen")) as um,
            patch("socket.socket", side_effect=AssertionError("socket")) as sm,
        ):
            outs = self.mod.build_manual_outcomes(entries, self.sources, {}, RUN_DATE)
        self.assertFalse(um.called or sm.called)
        exps = ("Preventive care", "10 days", "Public Charge")
        for out, fn, exp in zip(outs, ("guide.pdf", "ecfr.html", "fr.html"), exps, strict=True):
            self._ok(out, fn)
            self.assertIn(exp, out.text)
        json_p = self._page("fr.json", (FIXTURES / "federal-register-2026-14539.json").read_bytes())
        xml_p = self._page("ecfr.xml", (FIXTURES / "ecfr-title-8-section-265-1.xml").read_bytes())
        for sid, bad_p in (("fr-public-charge-2026", json_p), ("ecfr-8-265-1", xml_p)):
            self._fail(self._one(sid, bad_p), "kept", "missing title")

    def test_title_gate_checks_and_accept_shrink(self) -> None:
        chal = self._page("c.html", self._html("Just a moment...", "<p>naturalization</p>"))
        no_t = self._page("n.html", b"<body><main><p>naturalization</p></main></body>")
        emp = self._page("e.html", self._html("Nat", "<script>x</script>  "))
        bad_p = self._page("m.html", self._html("Nat", "<p>Denied</p>"))
        ok_p = self._page("ok.html", self._html("Nat", "<p>naturalization</p>"))
        for path, old, res, why in (
            (chal, "old", "kept", "challenge page: Just a moment..."),
            (no_t, None, "no-file", "missing title"),
            (emp, "old", "kept", "empty text"),
            (bad_p, "old", "kept", "must_contain"),
            (ok_p, "x" * 200, "kept", "shrink"),
        ):
            self._fail(self._one(NAT, path, old), res, why)
        co = self._one(NAT, self._page("bad.pdf", b"%PDF-1.4\nnot-a-valid-pdf"), "old")
        self.assertTrue(co.result == "kept" and co.reason.startswith("error: "))
        self._ok(self._one(NAT, ok_p, "x" * 200, accept_shrink=True), "ok.html")
        fda_ok = self._page("fda.html", self._html("FDA", "<p>personal importation</p>"))
        self._fail(self._one(FDA, bad_p, "x" * 200, accept_shrink=True), "kept", "must_contain")
        entries = self._val([(NAT, str(ok_p), D), (FDA, str(fda_ok), D)])
        olds, la_day = {NAT: "x" * 200, FDA: "x" * 200}, date(2026, 12, 22)
        with patch.object(self.mod, "los_angeles_today", return_value=la_day):
            b = self.mod.build_manual_outcomes(entries, self.sources, olds, accept_shrink_ids={NAT})
        self._ok(b[0], "ok.html", la_day)
        self._fail(b[1], "kept", "shrink", la_day)

    def test_lazy_zoneinfo_allows_import_and_explicit_run_date(self) -> None:
        p = self._page("ok.html", self._html("Nat", "<p>naturalization</p>"))
        with patch("zoneinfo.ZoneInfo", side_effect=ZoneInfoNotFoundError("no tz")):
            self.addCleanup(sys.modules.pop, "_ms_no_tz", None)
            m = load_mod("_ms_no_tz", "snapshot-manual-save.py")
            self.assertEqual([NAT], m.validate_official_ids([NAT], self.sources))
            es = m.validate_from_file_entries([(NAT, str(p), D)], self.sources, RUN_DATE)
            o1 = m.build_manual_outcome(es[0], self.by_id[NAT], None, RUN_DATE)
            o2 = m.build_manual_outcomes(es, self.sources, {}, RUN_DATE)[0]
            self.assertEqual(("saved", "saved"), (o1.result, o2.result))
            with self.assertRaises(ZoneInfoNotFoundError):
                m.los_angeles_today()

    def test_missing_module_sentinel_raises_module_not_found(self) -> None:
        for name in ("snapshot_checks", "snapshot_extractors", "snapshot_run"):
            self.addCleanup(sys.modules.pop, f"_ms_miss_{name}", None)
            ctx = patch.dict(sys.modules, {name: None})
            with ctx, self.assertRaisesRegex(ModuleNotFoundError, name):
                load_mod(f"_ms_miss_{name}", "snapshot-manual-save.py")


if __name__ == "__main__":
    unittest.main()
