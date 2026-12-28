import json
import runpy
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

SNAPSHOTS = Path(__file__).resolve().parent
RUN_DATE, PRIOR_DAY = date(2026, 12, 18), "2025-12-10"
RUN_DAY = RUN_DATE.isoformat()
KEYS = ("origin", "captured_on", "last_checked", "result", "reason")
ECFR_URL = "https://www.ecfr.gov/current/title-8/section-265.1"
ECFR_API = "https://www.ecfr.gov/api/versioner/v1/full/2026-12-17/title-8.xml?section=265.1"
OUT = SimpleNamespace(**runpy.run_path(str(SNAPSHOTS / "snapshot-output.py")))
text_hash = OUT._store.text_hash


def url_of(sid: str) -> str:
    return f"https://example.gov/{sid}"


def entry(*values: Any) -> dict[str, Any]:
    return dict(zip(KEYS, values, strict=True))


def outcome(
    sid: str,
    result: str,
    reason: str = "",
    text: str | None = None,
    fetched: str | None = None,
    ecfr: str | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        source_id=sid, result=result, reason=reason, text=text, fetched_url=fetched, ecfr_date=ecfr
    )


def saved(sid: str, text: str, fetched: str | None = None, ecfr: str | None = None) -> Any:
    return outcome(sid, "saved", "", text, fetched or url_of(sid), ecfr)


class HashGateCase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.snaps, self.output = self.root / "snapshots", self.root / "output"
        self.snaps.mkdir()

    def write_old(
        self,
        sid: str,
        body: str = "old\n",
        *,
        origin: str = "live",
        day: str = PRIOR_DAY,
        url: str | None = None,
        fetched: str | None = None,
        ecfr: str | None = None,
    ) -> bytes:
        path = self.snaps / f"{sid}.md"
        OUT._store.write_snapshot(
            path, sid, origin, day, url or url_of(sid), fetched or url_of(sid), body, ecfr
        )
        return path.read_bytes()

    def src(self, sid: str, url: str | None = None) -> dict[str, str]:
        return {"id": sid, "url": url or url_of(sid)}

    def run_write(self, sources: list[dict[str, str]], outs: dict[str, Any]) -> dict[str, Any]:
        OUT.write_output(self.output, self.snaps, sources, outs, RUN_DATE)
        return json.loads((self.output / "status.json").read_text(encoding="utf-8"))

    def read_out(self, sid: str) -> tuple[dict[str, Any], str]:
        return OUT._store.read_snapshot(self.output / f"{sid}.md")

    def out_bytes(self, sid: str) -> bytes:
        return (self.output / f"{sid}.md").read_bytes()
