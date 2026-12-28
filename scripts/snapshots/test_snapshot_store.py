import hashlib
import importlib.util
import json
import subprocess  # nosec B404
import tempfile
import unittest
from pathlib import Path
from typing import Any, Self
from unittest import mock

import yaml

SNAPSHOTS = Path(__file__).resolve().parent


def load_store() -> Any:
    path = SNAPSHOTS / "snapshot-store.py"
    spec = importlib.util.spec_from_file_location("snapshot_store", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PartialWriteHandle:
    def __init__(self, inner: Any) -> None:
        self._inner, self.name = inner, inner.name

    def write(self, data: bytes) -> int:
        self._inner.write(data[: max(1, len(data) // 2)])
        self._inner.flush()
        raise OSError("disk full")

    def __enter__(self) -> Self:
        self._inner.__enter__()
        return self

    def __exit__(self, *args: object) -> Any:
        return self._inner.__exit__(*args)


class SnapshotStoreTests(unittest.TestCase):
    store: Any

    @classmethod
    def setUpClass(cls):
        cls.store = load_store()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_front_matter_has_exact_fields_and_optional_ecfr_date(self):
        url, body = "https://www.usa.gov/nat", "Alien\u2019s address.\n\n---\n\nMore.\n"
        target = self.root / "usagov.md"
        self.store.write_snapshot(target, "usagov", "live", "2026-12-18", url, url, body)
        raw = target.read_text(encoding="utf-8")
        header, sep, after = raw[4:].partition("\n---\n")
        self.assertTrue(raw.startswith("---\n") and sep == "\n---\n" and after == f"\n{body}")
        keys = ("id", "origin", "captured_on", "url", "fetched_url")
        expected = dict(zip(keys, ("usagov", "live", "2026-12-18", url, url), strict=True))
        expected["content_hash"] = hashlib.sha256(body.encode("utf-8")).hexdigest()
        self.assertEqual(expected, yaml.safe_load(header))
        self.assertEqual((expected, body), self.store.read_snapshot(target))

        ecfr = self.root / "ecfr.md"
        api = "https://www.ecfr.gov/api/versioner/v1/full/2026-12-17/title-8.xml?section=265.1"
        self.store.write_snapshot(ecfr, "ecfr", "live", "2026-12-18", url, api, "10d", "2026-12-17")
        meta, text = self.store.read_snapshot(ecfr)
        self.assertEqual(
            ("10d", {*keys, "content_hash", "ecfr_date"}, "2026-12-17"),
            (text, set(meta), meta["ecfr_date"]),
        )

    def test_status_json_is_sorted_official_only_and_validates_entries(self):
        sources = [{"id": "z-src", "official": True}, {"id": "ref", "official": False}, {"id": "a"}]
        keys = ("origin", "captured_on", "last_checked", "result", "reason")
        saved = dict(zip(keys, ("live", "2026-12-18", "2026-12-18", "saved", ""), strict=True))
        missing = dict(zip(keys, (None, None, "2026-12-18", "no-file", "HTTP 403"), strict=True))
        target = self.root / "status.json"
        self.store.write_status(target, sources, {"z-src": missing, "a": saved, "ref": saved})
        raw = target.read_text(encoding="utf-8")
        parsed = json.loads(raw)
        self.assertEqual(["a", "z-src"], list(parsed))
        self.assertEqual(json.dumps(parsed, indent=2, ensure_ascii=False) + "\n", raw)
        for entry in parsed.values():
            self.assertEqual(set(keys), set(entry))

        bad = self.root / "bad-status.json"
        with self.assertRaises(KeyError):
            self.store.write_status(bad, [{"id": "a"}], {})
        with self.assertRaises(ValueError):
            self.store.write_status(bad, [{"id": "a"}], {"a": {"result": "saved"}})
        self.assertFalse(bad.exists())

    def test_partial_write_failure_leaves_target_unchanged_and_cleans_temp_file(self):
        target, original = self.root / "kept.md", "original \u2019 bytes\n".encode()
        target.write_bytes(original)
        seen_dirs, real_temp = [], tempfile.NamedTemporaryFile

        def failing_temp(*args: Any, **kwargs: Any) -> PartialWriteHandle:
            seen_dirs.append(Path(kwargs["dir"]))
            return PartialWriteHandle(real_temp(*args, **kwargs))

        with (
            mock.patch.object(self.store.tempfile, "NamedTemporaryFile", side_effect=failing_temp),
            self.assertRaises(OSError),
        ):
            self.store.atomic_write_text(target, "replacement text failing halfway")
        got = (seen_dirs, target.read_bytes(), list(self.root.iterdir()))
        self.assertEqual(([self.root], original, [target]), got)

    def test_copy_snapshot_and_bad_front_matter_errors(self):
        src, dst = self.root / "src.md", self.root / "dst.md"
        src.write_bytes("raw \u2019 bytes\n".encode())
        self.store.copy_snapshot(src, dst)
        self.assertEqual(src.read_bytes(), dst.read_bytes())
        for content in ("no header", "---\nid: x\n", "---\n- list\n---\n\nbody"):
            bad = self.root / "bad.md"
            bad.write_text(content, encoding="utf-8")
            with self.assertRaises(ValueError):
                self.store.read_snapshot(bad)

    def test_snapshot_folder_is_stored_without_newline_conversion(self):
        attr = subprocess.check_output(  # nosec B603, B607
            ["git", "check-attr", "text", "--", "data/snapshots/example.md"],
            cwd=SNAPSHOTS.parents[1],
            text=True,
        )
        self.assertEqual("data/snapshots/example.md: text: unset\n", attr)


if __name__ == "__main__":
    unittest.main()
