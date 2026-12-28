import hashlib
import json
import os
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

FRONT_KEYS = ("id", "origin", "captured_on", "url", "fetched_url")
STATUS_KEYS = ("origin", "captured_on", "last_checked", "result", "reason")
SNAPSHOT_READ_ERRORS = (OSError, ValueError, yaml.YAMLError)


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def atomic_write_bytes(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", dir=target.parent, delete=False) as handle:
            temp_path = Path(handle.name)
            handle.write(data)
            handle.flush()
        os.replace(temp_path, target)
    except BaseException:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
        raise


def atomic_write_text(target: Path, content: str) -> None:
    atomic_write_bytes(target, content.encode("utf-8"))


def copy_snapshot(source_path: Path, target_path: Path) -> None:
    atomic_write_bytes(target_path, source_path.read_bytes())


def write_snapshot(
    target: Path,
    source_id: str,
    origin: str,
    captured_on: str,
    url: str,
    fetched_url: str,
    text: str,
    ecfr_date: str | None = None,
) -> None:
    meta = dict(zip(FRONT_KEYS, (source_id, origin, captured_on, url, fetched_url), strict=True))
    meta["content_hash"] = text_hash(text)
    if ecfr_date is not None:
        meta["ecfr_date"] = ecfr_date
    header = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True)
    atomic_write_text(target, f"---\n{header}---\n\n{text}")


def read_snapshot(path: Path) -> tuple[dict[str, str], str]:
    raw = path.read_bytes().decode("utf-8")
    header, sep, body = raw[4:].partition("\n---\n") if raw.startswith("---\n") else ("", "", "")
    metadata = yaml.safe_load(header) if sep else None
    if type(metadata) is not dict:
        raise ValueError(f"invalid front matter in {path}")
    return metadata, body.removeprefix("\n")


def _text_or_none(value: Any) -> str | None:
    return None if value is None else str(value)


def unchanged_meta(
    old_path: Path, url: str, fetched_url: str, ecfr_date: str | None, text: str
) -> dict[str, Any] | None:
    try:
        meta, old_text = read_snapshot(old_path)
    except SNAPSHOT_READ_ERRORS:
        return None
    same = (
        meta.get("origin") == "live"
        and text_hash(old_text) == text_hash(text)
        and meta.get("url") == url
        and meta.get("fetched_url") == fetched_url
        and _text_or_none(meta.get("ecfr_date")) == ecfr_date
    )
    return meta if same else None


def write_status(
    target: Path, sources: Sequence[Mapping[str, Any]], entries: Mapping[str, Mapping[str, Any]]
) -> None:
    official = sorted(s["id"] for s in sources if s.get("official", True) is not False)
    ordered = {}
    for sid in official:
        if set(entries[sid]) != set(STATUS_KEYS):
            raise ValueError(f"{sid}: status entry keys must be {STATUS_KEYS}")
        ordered[sid] = {key: entries[sid][key] for key in STATUS_KEYS}
    atomic_write_text(target, json.dumps(ordered, indent=2, ensure_ascii=False) + "\n")
