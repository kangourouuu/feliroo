import importlib.util
import sys
import unittest
from pathlib import Path
from typing import Any

import yaml

DIR = Path(__file__).resolve().parent
FIXTURES = DIR / "fixtures"
SOURCES_YAML = DIR.parents[1] / "data" / "sources.yaml"


def load_extractors() -> Any:
    spec: Any = importlib.util.spec_from_file_location(
        "snapshot_extractors", DIR / "snapshot-extractors.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def source_by_id(source_id: str) -> dict[str, Any]:
    return next(
        s
        for s in yaml.safe_load(SOURCES_YAML.read_text("utf-8"))["sources"]
        if s["id"] == source_id
    )


def make_pdf(ops: str) -> bytes:
    stream = ops.encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        + b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1")
        + stream
        + b"\nendstream endobj\n",
    ]
    out, offs = bytearray(b"%PDF-1.4\n"), [0]
    for obj in objs:
        offs.append(len(out))
        out.extend(obj)
    xref = len(out)
    out.extend(f"xref\n0 {len(offs)}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offs[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(f"trailer << /Size {len(offs)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(out)


class SnapshotExtractorsTests(unittest.TestCase):
    mod: Any

    def setUp(self) -> None:
        self.mod = load_extractors()

    def test_html_main_body_fragment_table_script_style_and_charset(self) -> None:
        usa = (FIXTURES / "main-and-navigation-usagov-naturalization.html").read_bytes()
        text = self.mod.extract_html(usa)
        self.assertIn("Become a U.S. citizen through naturalization", text)
        self.assertIn("voluntarily becoming a United States citizen", text)
        self.assertNotIn("1-844-USAGOV1", text)
        self.assertNotIn("Branches of government", text)

        oag = (FIXTURES / "table-oag-rent-caps.html").read_bytes()
        self.assertNotIn(b"<main", oag)
        oag_text = self.mod.extract_html(oag)
        for item in (
            "Area",
            "8/1/25 and 7/31/26",
            "8/1/26 and 7/31/27",
            "Los Angeles Area",
            "8.7%",
            "Riverside County",
        ):
            self.assertIn(item, oag_text)

        full = usa.decode("utf-8")
        frag = full[full.index("<h1") : full.index("</main>")].encode("utf-8")
        self.assertTrue(b"<main" not in frag and b"<body" not in frag)
        frag_text = self.mod.extract_html(frag)
        self.assertIn("Become a U.S. citizen through naturalization", frag_text)
        self.assertIn("naturalization test", frag_text)

        for tag in (b"script", b"style"):
            dirty = b"<main><p>Before <%s>x{}</%s> after</p></main>" % (tag, tag)
            self.assertEqual("Before after", self.mod.extract_html(dirty))

        win = b'<html><head><meta charset="windows-1252"></head><body><main><p>Applicant\x92s notice</p></main></body></html>'
        win_text = self.mod.extract_html(win)
        self.assertIn("Applicant\u2019s notice", win_text)
        self.assertNotIn("\ufffd", win_text)

    def test_html_without_main_returns_body_text_and_not_the_title(self) -> None:
        page = b"<html><head><title>Page title</title></head><body><p>Body text.</p></body></html>"
        self.assertEqual("Body text.", self.mod.extract_html(page))

    def test_extractor_choice_and_federal_register_json(self) -> None:
        fr_raw = (FIXTURES / "federal-register-2026-14539.json").read_bytes()
        fr_url = "https://www.federalregister.gov/api/v1/documents/2026-14539.json"
        body_url = (
            "https://www.federalregister.gov/documents/full_text/html/2026/07/20/2026-14539.html"
        )
        self.assertEqual("json", self.mod.choose_extractor(fr_raw, fr_url))
        self.assertEqual(body_url, self.mod.parse_federal_register_body_url(fr_raw))
        for bad in (b'{"title": "Only"}', b'{"body_html_url": ""}'):
            with self.assertRaises(ValueError):
                self.mod.parse_federal_register_body_url(bad)
        ecfr_raw = (FIXTURES / "ecfr-title-8-section-265-1.xml").read_bytes()
        ecfr_url = "https://www.ecfr.gov/api/versioner/v1/full/2026-12-22/title-8.xml?part=265&section=265.1"
        self.assertEqual("xml", self.mod.choose_extractor(ecfr_raw, ecfr_url))
        pdf_raw = (FIXTURES / "price-table-2027-drug-tiers.pdf").read_bytes()
        self.assertEqual("pdf", self.mod.choose_extractor(pdf_raw, "https://example.gov/doc?id=42"))
        html_raw = (FIXTURES / "main-and-navigation-usagov-naturalization.html").read_bytes()
        self.assertEqual(
            "html", self.mod.choose_extractor(html_raw, "https://www.usa.gov/naturalization")
        )

        body_raw = (FIXTURES / "federal-register-2026-14539-body.html").read_bytes()
        self.assertTrue(b"<main" not in body_raw and b"<body" not in body_raw)
        requested: list[str] = []

        def fetch_body(url: str) -> tuple[bytes, str]:
            requested.append(url)
            return body_raw, url

        text, final_url = self.mod.extract_content(fr_raw, fr_url, fetch_body=fetch_body)
        self.assertEqual(([body_url], body_url), (requested, final_url))
        self.assertIn(source_by_id("fr-public-charge-2026")["must_contain"], text)
        self.assertIn("rescinds the 2022 public charge", text)

    def test_ecfr_xml_extracts_blocks_without_repeats_and_falls_back(self) -> None:
        raw = (FIXTURES / "ecfr-title-8-section-265-1.xml").read_bytes()
        url = "https://www.ecfr.gov/api/versioner/v1/full/2026-12-22/title-8.xml?part=265&section=265.1"
        text, final_url = self.mod.extract_content(raw, url)
        self.assertEqual(url, final_url)
        self.assertIn("265.1 Reporting change of address", text)
        self.assertIn(source_by_id("ecfr-8-265-1")["must_contain"], text)
        nested = b"<DIV8><HEAD>Heading</HEAD><P>Outer <I>inner</I> text.</P></DIV8>"
        self.assertEqual("Heading\n\nOuter inner text.", self.mod.extract_ecfr_xml(nested))
        plain = b"<SECTION>Plain <em>fallback</em> text</SECTION>"
        self.assertEqual("Plain fallback text", self.mod.extract_ecfr_xml(plain))

    def test_ecfr_note_keeps_each_text_once_and_apart_from_its_heading(self) -> None:
        note = b"<NOTE><HED>Note to (a):</HED><P>Report in <I>10</I> days.</P></NOTE>"
        self.assertEqual("Note to (a):\n\nReport in 10 days.", self.mod.extract_ecfr_xml(note))
        spaced = b"<NOTE><HED>Note:</HED><PSPACE>Keep proof.</PSPACE></NOTE>"
        self.assertEqual("Note:\n\nKeep proof.", self.mod.extract_ecfr_xml(spaced))
        mixed = b"<DIV8><NOTE>Lead <P>Body.</P> Tail</NOTE></DIV8>"
        self.assertEqual("Lead\n\nBody.\n\nTail", self.mod.extract_ecfr_xml(mixed))

    def test_ecfr_xml_keeps_fp_text(self) -> None:
        flush = b"<DIV8><HEAD>H</HEAD><FP>Flush text.</FP></DIV8>"
        self.assertEqual("H\n\nFlush text.", self.mod.extract_ecfr_xml(flush))

    def test_ecfr_xml_keeps_note_text(self) -> None:
        note = b"<DIV8><HEAD>H</HEAD><NOTE>Note text.</NOTE></DIV8>"
        self.assertEqual("H\n\nNote text.", self.mod.extract_ecfr_xml(note))

    def test_ecfr_xml_drops_text_outside_the_block_tags(self) -> None:
        cited = b"<DIV8><HEAD>H</HEAD><P>Body.</P><CITA>[62 FR 10360]</CITA></DIV8>"
        self.assertEqual("H\n\nBody.", self.mod.extract_ecfr_xml(cited))

    def test_pdf_drops_attached_footnotes_and_keeps_numbers_after_breaks_or_gaps(self) -> None:
        raw = (FIXTURES / "price-table-2027-drug-tiers.pdf").read_bytes()
        text, _ = self.mod.extract_content(raw, "https://example.gov/download/table")
        must = source_by_id("coveredca-benefits-table-2027")["must_contain"]
        for present in ("Tier 2", "$65", "$55", must):
            self.assertIn(present, text)
        for absent in ("$652", "$552", "$1001"):
            self.assertNotIn(absent, text)
        heading_pdf = make_pdf(
            "BT /F1 16 Tf 72 720 Td (Notice for 2026) Tj ET\n"
            "BT /F1 11 Tf 72 695 Td (10 days is the deadline) Tj ET"
        )
        self.assertIn("10 days is the deadline", self.mod.extract_pdf(heading_pdf))
        aligned_pdf = make_pdf(
            "BT /F1 16 Tf 72 720 Td (2026) Tj ET\nBT /F1 11 Tf 107.584 695 Td (10 days) Tj ET"
        )
        self.assertIn("10 days", self.mod.extract_pdf(aligned_pdf))
        cell_pdf = make_pdf(
            "BT /F1 14 Tf 72 720 Td ($100) Tj ET\nBT /F1 10 Tf 200 720 Td (30 days) Tj ET"
        )
        cell_text = self.mod.extract_pdf(cell_pdf)
        self.assertIn("$100", cell_text)
        self.assertIn("30 days", cell_text)
        marks_pdf = make_pdf("BT /F1 14 Tf 72 720 Td ($65) Tj /F1 7 Tf (12) Tj ET")
        self.assertEqual("$65", self.mod.extract_pdf(marks_pdf))


if __name__ == "__main__":
    unittest.main()
