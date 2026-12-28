import importlib.util
import json
import unittest
from pathlib import Path
from typing import Any

CHALLENGE_TITLE_MARKERS = (
    "just a moment",
    "attention required",
    "cloudflare",
    "access denied",
    "checking your browser",
    "enable javascript and cookies",
    "verify you are human",
    "ddos protection",
    "please stand by",
)
PHRASE = "United States citizen"
FR_PHRASE = "rescinds the 2022 public charge"
FR_API_URL = "https://www.federalregister.gov/api/v1/documents/2026-14539.json"
ECFR_BASE = "https://www.ecfr.gov/api/versioner/v1/full"


class FetchTitleGateTests(unittest.TestCase):
    h: Any
    req_mod: Any
    run_mod: Any

    @classmethod
    def setUpClass(cls) -> None:
        path = Path(__file__).with_name("test_fetch_official_pages_fetch_url_and_references.py")
        spec: Any = importlib.util.spec_from_file_location("_fetch_run_test_helper", path)
        cls.h = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.h)
        cls.req_mod = cls.h.load_mod("snapshot_requests", "snapshot-requests.py")
        cls.run_mod = cls.h.load_mod("snapshot_run", "snapshot-run.py")

    def page(self, head: str) -> bytes:
        return f"<html><head>{head}</head><body><main><p>{PHRASE}</p></main></body></html>".encode()

    def outcome(self, body: bytes, old: str | None) -> Any:
        url = "https://usa.gov/nat"
        sess, _ = self.h.make_session(self.req_mod, {url: body})
        src = self.h.mk("usa", url, PHRASE)
        return self.run_mod.fetch_source_outcome(sess, src, None, None, old, self.h.RUN_DATE)

    def federal_register_outcome(self, body: bytes, old: str | None) -> Any:
        fixtures = self.h.FIXTURES
        fj = (fixtures / "federal-register-2026-14539.json").read_bytes()
        body_url = json.loads(fj)["body_html_url"]
        sess, _ = self.h.make_session(self.req_mod, {FR_API_URL: fj, body_url: body})
        src = self.h.mk("fr", "https://www.federalregister.gov/d", FR_PHRASE, fetch_url=FR_API_URL)
        return self.run_mod.fetch_source_outcome(sess, src, None, None, old, self.h.RUN_DATE)

    def test_titled_main_page_is_saved(self) -> None:
        o = self.outcome(self.page("<title>Naturalization | USAGov</title>"), None)
        self.assertEqual(("saved", ""), (o.result, o.reason))

    def test_just_a_moment_page_keeps_old_snapshot_or_has_no_file(self) -> None:
        body = self.page("<title>Just a moment...</title>")
        kept = self.outcome(body, "old archive")
        self.assertEqual(
            ("kept", "challenge page: Just a moment...", None),
            (kept.result, kept.reason, kept.text),
        )
        missing = self.outcome(body, None)
        self.assertEqual(
            ("no-file", "challenge page: Just a moment..."), (missing.result, missing.reason)
        )

    def test_missing_and_blank_main_titles_fail_as_missing_title(self) -> None:
        for head in ("", "<title>   </title>"):
            with self.subTest(head=head):
                o = self.outcome(self.page(head), "old archive")
                self.assertEqual(("kept", "missing title"), (o.result, o.reason))

    def test_every_challenge_marker_matches_case_insensitively(self) -> None:
        for marker in CHALLENGE_TITLE_MARKERS:
            title = marker.upper()
            with self.subTest(marker=marker):
                o = self.outcome(self.page(f"<title>{title}</title>"), None)
                self.assertEqual(("no-file", f"challenge page: {title}"), (o.result, o.reason))

    def test_inline_svg_title_is_not_the_document_title(self) -> None:
        body = (
            b"<html><head></head><body><svg><title>Just a moment...</title></svg>"
            b"<main><p>United States citizen</p></main></body></html>"
        )
        o = self.outcome(body, None)
        self.assertEqual(("no-file", "missing title"), (o.result, o.reason))

    def test_untitled_federal_register_body_fragment_is_saved(self) -> None:
        fb = (self.h.FIXTURES / "federal-register-2026-14539-body.html").read_bytes()
        o = self.federal_register_outcome(fb, None)
        self.assertEqual(("saved", ""), (o.result, o.reason))
        self.assertIn(FR_PHRASE, o.text)

    def test_challenge_titled_federal_register_body_fails(self) -> None:
        body = (
            b"<html><head><title>Just a moment...</title></head><body><div>"
            b"<p>This final rule rescinds the 2022 public charge ground.</p></div></body></html>"
        )
        o = self.federal_register_outcome(body, None)
        self.assertEqual(("no-file", "challenge page: Just a moment..."), (o.result, o.reason))

    def test_json_xml_and_pdf_sources_are_not_title_gated(self) -> None:
        xml = (self.h.FIXTURES / "ecfr-title-8-section-265-1.xml").read_bytes()
        xml_src = self.h.mk(
            "ecfr", f"{ECFR_BASE}/{{ecfr_date}}/title-8.xml", "Reporting change of address"
        )
        xml_route = f"{ECFR_BASE}/2026-12-22/title-8.xml"
        xml_sess, _ = self.h.make_session(self.req_mod, {xml_route: xml})
        xo = self.run_mod.fetch_source_outcome(
            xml_sess, xml_src, {8: "2026-12-22"}, None, None, self.h.RUN_DATE
        )
        self.assertEqual(("saved", ""), (xo.result, xo.reason))
        pdf = (self.h.FIXTURES / "price-table-2027-drug-tiers.pdf").read_bytes()
        pdf_url = "https://a.gov/price-table.pdf"
        pdf_sess, _ = self.h.make_session(self.req_mod, {pdf_url: pdf})
        pdf_src = self.h.mk("pdf", pdf_url, "Patient-Centered Benefit Designs")
        po = self.run_mod.fetch_source_outcome(pdf_sess, pdf_src, None, None, None, self.h.RUN_DATE)
        self.assertEqual(("saved", ""), (po.result, po.reason))


if __name__ == "__main__":
    unittest.main()
