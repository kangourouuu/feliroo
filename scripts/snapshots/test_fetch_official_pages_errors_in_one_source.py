import importlib.util
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch


class ErrorsInOneSourceTests(unittest.TestCase):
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

    def run_one(self, sess: Any, src: dict[str, Any], titles: Any, old: str | None) -> Any:
        return self.run_mod.fetch_source_outcome(sess, src, titles, None, old, self.h.RUN_DATE)

    def test_extractor_exception_in_middle_source_does_not_stop_others(self) -> None:
        h = self.h
        srcs = [h.mk(f"s{i}", f"https://a.gov/{i}", f"ok {i}") for i in (1, 2, 3)]
        routes = {
            f"https://a.gov/{i}": (
                f"<html><head><title>Page {i}</title></head><p>ok {i}</p></html>".encode()
            )
            for i in (1, 2, 3)
        }
        sess, _ = h.make_session(self.req_mod, routes)
        real_extract = self.run_mod._extractors.extract_content

        def fail_second(raw: bytes, fetch_url: str = "", fetch_body: Any = None) -> tuple[str, str]:
            if fetch_url.endswith("/2"):
                raise RuntimeError("boom")
            return real_extract(raw, fetch_url, fetch_body)

        with patch.object(self.run_mod._extractors, "extract_content", side_effect=fail_second):
            outs = [self.run_one(sess, s, None, "old") for s in srcs]
            nf = self.run_one(sess, srcs[1], None, None)
        self.assertEqual(["saved", "kept", "saved"], [o.result for o in outs])
        self.assertEqual(("error: RuntimeError: boom", None), (outs[1].reason, outs[1].text))
        self.assertEqual(("no-file", "error: RuntimeError: boom"), (nf.result, nf.reason))

    def test_bad_fr_html_bad_ecfr_xml_truncated_pdf_and_request_check_errors(self) -> None:
        h, base = self.h, "https://www.ecfr.gov/api/versioner/v1/full"
        fr_u = "https://www.federalregister.gov/api/v1/documents/1.json"
        fr = h.mk("fr", "https://www.federalregister.gov/d", "r", fetch_url=fr_u)
        e_u, b_u = f"{base}/{{ecfr_date}}/title-8.xml", f"{base}/{{ecfr_date}}/bad.xml"
        ecfr = h.mk("ecfr-8-265-1", "https://www.ecfr.gov/t8", "10", fetch_url=e_u)
        bad_e = h.mk("eb", "https://www.ecfr.gov/b", "x", fetch_url=b_u)
        pdf = h.mk("pdf", "https://a.gov/d.pdf", "t")
        routes = {
            fr_u: b"<html><body>Maintenance</body></html>",
            f"{base}/2026-12-22/title-8.xml": b"<html><unclosed></html>",
            pdf["url"]: b"%PDF-1.4\ntruncated",
            "https://a.gov/ok": b"<html><head><title>Ok</title></head><p>ok</p></html>",
        }
        sess, _ = h.make_session(self.req_mod, routes)
        cases = (
            (self.run_one(sess, fr, None, "old"), "kept", "error: JSONDecodeError: "),
            (self.run_one(sess, ecfr, {8: "2026-12-22"}, "old"), "kept", "error: ParseError: "),
            (self.run_one(sess, pdf, None, "old"), "kept", "error: "),
            (self.run_one(sess, bad_e, {8: "2026-12-22"}, None), "no-file", "error: ValueError: "),
        )
        for out, want_res, prefix in cases:
            self.assertTrue(out.result == want_res and out.reason.startswith(prefix))
        ok_src = h.mk("ok", "https://a.gov/ok", "ok")
        bad_s = type("S", (), {"fetch": lambda *_a, **_k: 1 / 0})()
        rq = self.run_one(bad_s, ok_src, None, "old")
        self.assertTrue(rq.result == "kept" and rq.reason.startswith("error: ZeroDivisionError: "))
        with patch.object(self.run_mod._checks, "check_text", side_effect=ValueError("bad check")):
            ck = self.run_one(sess, ok_src, None, "old")
        self.assertEqual(("kept", "error: ValueError: bad check"), (ck.result, ck.reason))
