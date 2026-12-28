import json
import runpy
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Self
from unittest import mock

SNAPSHOTS, RUN_DATE = Path(__file__).resolve().parent, date(2026, 12, 18)
KEYS = ("origin", "captured_on", "last_checked", "result", "reason")
REAL_TEMP = tempfile.NamedTemporaryFile


def src(sid: str, url: str = "", **extra: Any) -> dict[str, Any]:
    return {"id": sid, "url": url or f"https://example.gov/{sid}", **extra}


def entry(*values: Any) -> dict[str, Any]:
    return dict(zip(KEYS, values, strict=True))


class PartialWriter:
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self._inner: Any = REAL_TEMP(*args, **kwargs)
        self.name = self._inner.name

    def write(self, data: bytes) -> int:
        self._inner.write(data[: max(1, len(data) // 2)])
        self._inner.flush()
        raise OSError("disk full")

    def __enter__(self) -> Self:
        self._inner.__enter__()
        return self

    def __exit__(self, *args: object) -> Any:
        return self._inner.__exit__(*args)


class OutputFolderTests(unittest.TestCase):
    out_mod: Any = SimpleNamespace(**runpy.run_path(str(SNAPSHOTS / "snapshot-output.py")))
    store_mod: Any = out_mod._store

    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.snaps, self.output = self.root / "snapshots", self.root / "output"
        self.snaps.mkdir()

    def write_old(self, sid: str, origin: str, day: str, body: str) -> bytes:
        path, url = self.snaps / f"{sid}.md", f"https://example.gov/{sid}"
        self.store_mod.write_snapshot(path, sid, origin, day, url, url, body)
        return path.read_bytes()

    def out(self, sid: str, res: str, reason: str = "", text: str | None = None, **kw: Any) -> Any:
        d: dict[str, Any] = {"source_id": sid, "result": res, "reason": reason, "text": text}
        return SimpleNamespace(**d, fetched_url=kw.get("fetched"), ecfr_date=kw.get("ecfr"))

    def run_write(self, sources: list[dict[str, Any]], outs: Any) -> dict[str, Any]:
        self.out_mod.write_output(self.output, self.snaps, sources, outs, RUN_DATE)
        return json.loads((self.output / "status.json").read_text(encoding="utf-8"))

    def run_skipped(self, sid: str, status: dict[str, Any]) -> dict[str, Any]:
        (self.snaps / "status.json").write_text(json.dumps(status), encoding="utf-8")
        outs = [self.out(sid, "skipped", "refresh: manual")]
        return self.run_write([src(sid, refresh="manual")], outs)[sid]

    def test_check_output_dir_accepts_absent_or_empty_outside_and_rejects_bad_paths(self) -> None:
        chk, snaps = self.out_mod.check_output_dir, self.snaps
        absent, empty, sibling = self.root / "new", self.root / "empty", self.root / "snapshots-2"
        empty.mkdir()
        ok = ((absent, snaps), (empty, snaps), (absent, None), (sibling, snaps))
        self.assertTrue(all(chk(*p) is None for p in ok) and not absent.exists())
        full, nested, plain = self.root / "full", snaps / "sub", self.root / "plain.txt"
        full.mkdir()
        (full / "x").write_text("x", encoding="utf-8")
        plain.write_text("x", encoding="utf-8")
        bad = ((full, snaps), (full, None), (snaps, snaps), (nested, snaps), (plain, snaps))
        self.assertTrue(all(isinstance(chk(*p), str) for p in bad))
        nested.mkdir()
        self.assertIsInstance(chk(nested, snaps), str)

    def test_run_writes_only_saved_kept_skipped_files_and_status_json(self) -> None:
        url = "https://www.ecfr.gov/current/title-8/section-265.1"
        api = "https://www.ecfr.gov/api/versioner/v1/full/2026-12-17/title-8.xml?section=265.1"
        sources = [src("a-saved", url), src("b-kept"), src("c-skipped"), src("d-missing")]
        sources.append(src("e-ref", official=False))
        self.write_old("b-kept", "live", "2026-12-10", "old b\n")
        self.write_old("c-skipped", "manual", "2026-12-01", "old c\n")
        (self.snaps / "notes.txt").write_text("stray", encoding="utf-8")
        (self.snaps / "e-ref.md").write_text("not copied", encoding="utf-8")
        before = {p.name: p.read_bytes() for p in self.snaps.iterdir()}
        outs = {
            "a-saved": self.out("a-saved", "saved", "", "saved\n", fetched=api, ecfr="2026-12-17"),
            "b-kept": self.out("b-kept", "kept", "HTTP 503"),
            "c-skipped": self.out("c-skipped", "skipped", "refresh: manual"),
            "d-missing": self.out("d-missing", "no-file", "HTTP 403"),
            "e-ref": self.out("e-ref", "skipped", "not official"),
        }
        self.run_write(sources, outs)
        names = sorted(p.name for p in self.output.iterdir())
        self.assertEqual(["a-saved.md", "b-kept.md", "c-skipped.md", "status.json"], names)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.snaps.iterdir()})
        want = {"id": "a-saved", "origin": "live", "captured_on": "2026-12-18", "url": url}
        want |= {"fetched_url": api, "ecfr_date": "2026-12-17"}
        want["content_hash"] = self.store_mod.text_hash("saved\n")
        self.assertEqual(
            (want, "saved\n"), self.store_mod.read_snapshot(self.output / "a-saved.md")
        )

    def test_kept_and_skipped_files_are_byte_for_byte_equal_to_old_files(self) -> None:
        sources = [src("kept-one"), src("skipped-one", refresh="manual")]
        old_k = self.write_old("kept-one", "archive", "2025-08-27", "Kept \u2019 body.\n")
        old_s = self.write_old("skipped-one", "manual", "2026-12-05", "Skipped \u2019 body.\n")
        outs = [self.out("kept-one", "kept", "must_contain"), self.out("skipped-one", "skipped")]
        kept = self.run_write(sources, outs)["kept-one"]
        self.assertEqual(old_k, (self.output / "kept-one.md").read_bytes())
        self.assertEqual(old_s, (self.output / "skipped-one.md").read_bytes())
        self.assertEqual(("archive", "2025-08-27"), (kept["origin"], kept["captured_on"]))

    def test_file_for_removed_source_in_snapshots_is_not_copied(self) -> None:
        self.write_old("active", "live", "2026-12-10", "a\n")
        self.write_old("removed", "live", "2026-12-10", "r\n")
        row = entry("live", "2026-12-10", "2026-12-10", "saved", "")
        (self.snaps / "status.json").write_text(json.dumps({"active": row, "removed": row}))
        got = self.run_write([src("active")], {"active": self.out("active", "kept", "HTTP 500")})
        names = sorted(p.name for p in self.output.iterdir())
        self.assertEqual((["active.md", "status.json"], ["active"]), (names, list(got)))

    def test_status_json_is_sorted_official_only_five_keys_and_ends_with_newline(self) -> None:
        sources = [src("z-src"), src("ref-src", official=False), src("a-src"), src("m-src")]
        outs = [
            self.out("z-src", "no-file", "HTTP 404"),
            self.out("ref-src", "skipped", "not official"),
            self.out("a-src", "saved", "", "hello\n", fetched="https://example.gov/a-src"),
            self.out("m-src", "skipped", "refresh: manual"),
        ]
        parsed = self.run_write(sources, outs)
        raw = (self.output / "status.json").read_text(encoding="utf-8")
        self.assertTrue(raw.endswith("\n"))
        self.assertEqual(["a-src", "m-src", "z-src"], list(parsed))
        self.assertEqual(json.dumps(parsed, indent=2, ensure_ascii=False) + "\n", raw)
        self.assertTrue(all(tuple(item) == KEYS for item in parsed.values()))

    def test_status_entries_keep_old_dates_and_set_run_date_for_saved(self) -> None:
        d, ids = "2026-12-18", ("s-saved", "s-kept", "s-missing", "s-skip-old", "s-skip-new")
        sources = [src(sid) for sid in ids] + [src("s-ref", official=False)]
        old = {
            "s-kept": entry("archive", "2025-08-27", "2026-12-10", "saved", ""),
            "s-skip-old": entry("manual", "2026-12-02", "2026-12-11", "saved", ""),
        }
        outs = {
            "s-saved": self.out("s-saved", "saved", "", "ok\n", fetched="https://example.gov/s"),
            "s-kept": self.out("s-kept", "kept", "shrink"),
            "s-missing": self.out("s-missing", "no-file", "HTTP 403"),
            "s-skip-old": self.out("s-skip-old", "skipped", "refresh: manual"),
            "s-skip-new": self.out("s-skip-new", "skipped", "refresh: manual"),
            "s-ref": self.out("s-ref", "skipped", "not official"),
        }
        got = self.out_mod.build_status(sources, outs, old, RUN_DATE)
        want = {
            "s-kept": entry("archive", "2025-08-27", d, "kept", "shrink"),
            "s-missing": entry(None, None, d, "no-file", "HTTP 403"),
            "s-saved": entry("live", d, d, "saved", ""),
            "s-skip-new": entry(None, None, d, "skipped", "refresh: manual"),
            "s-skip-old": old["s-skip-old"],
        }
        self.assertEqual((sorted(ids), want), (list(got), got))

    def test_write_error_leaves_existing_target_unchanged_and_writes_no_status_json(self) -> None:
        self.output.mkdir()
        target, original = self.output / "a-saved.md", b"existing target \xe2\x80\x99 bytes\n"
        target.write_bytes(original)
        outs = {"a-saved": self.out("a-saved", "saved", "", "new\n", fetched="https://a.gov/")}
        tf = self.store_mod.tempfile
        with mock.patch.object(tf, "NamedTemporaryFile", PartialWriter), self.assertRaises(OSError):
            self.run_write([src("a-saved")], outs)
        self.assertEqual((original, [target]), (target.read_bytes(), list(self.output.iterdir())))

    def test_write_output_writes_status_last_and_replaces_existing_status(self) -> None:
        self.output.mkdir()
        (self.output / "status.json").write_text('{"old": {"result": "kept"}}\n', encoding="utf-8")
        outs = {"new": self.out("new", "saved", "", "ok\n", fetched="https://example.gov/new")}
        atomic = self.store_mod.atomic_write_bytes
        with mock.patch.object(self.store_mod, "atomic_write_bytes", wraps=atomic) as writes:
            got = self.run_write([src("new")], outs)
        self.assertEqual(["new.md", "status.json"], [c.args[0].name for c in writes.call_args_list])
        self.assertEqual({"new": entry("live", "2026-12-18", "2026-12-18", "saved", "")}, got)

    def test_skipped_source_without_old_status_uses_old_file_front_matter(self) -> None:
        self.write_old("manual-one", "manual", "2026-12-05", "body\n")
        want = entry("manual", "2026-12-05", "2026-12-18", "skipped", "refresh: manual")
        self.assertEqual(want, self.run_skipped("manual-one", {}))

    def test_skipped_source_with_old_status_keeps_old_entry_unchanged(self) -> None:
        self.write_old("manual-one", "live", "2026-12-01", "old body\n")
        old = entry("live", "2026-12-01", "2026-12-10", "kept", "HTTP 503")
        self.assertEqual(old, self.run_skipped("manual-one", {"manual-one": old}))
