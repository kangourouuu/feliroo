import json
import re
import stat
from pathlib import Path

LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
MARKUP_CHARS = str.maketrans("", "", "*_\\")
SKIP_MUST_CONTAIN_RESULTS = frozenset({"no-file", "skipped"})


def is_official(source):
    return source.get("official", True) is not False


def remove_markup(text):
    return LINK_RE.sub(r"\1", text).translate(MARKUP_CHARS)


def find_source_errors(sources):
    errors = []
    for source in sources:
        name = source["id"]
        if "official" in source and not isinstance(source["official"], bool):
            errors.append(f"{name}: official must be true or false")
        phrase = source.get("must_contain")
        if is_official(source) and not (isinstance(phrase, str) and phrase.strip()):
            errors.append(f"{name}: official source has no must_contain")
        if "refresh" in source and source["refresh"] != "manual":
            errors.append(f"{name}: refresh must be manual")
    return errors


def find_reference_errors(sources, questions):
    references = {s["id"] for s in sources if not is_official(s)}
    return [
        f"{q['id']}: {source_id} is a reference, not an official source"
        for q in questions
        for source_id in q["sources"]
        if source_id in references
    ]


def find_unused_sources(sources, questions):
    used = {source_id for q in questions for source_id in q["sources"]}
    return sorted(s["id"] for s in sources if is_official(s) and s["id"] not in used)


def snapshot_body(text):
    if not text.startswith("---\n"):
        return text
    _, sep, body = text[4:].partition("\n---\n")
    return body.removeprefix("\n") if sep else ""


def find_snapshot_errors(entries, sources):
    allowed = {"status.json"} | {f"{s['id']}.md" for s in sources if is_official(s)}
    errors = []
    for entry in sorted(entries, key=lambda item: item.name if isinstance(item, Path) else item):
        name = entry.name if isinstance(entry, Path) else entry
        if name not in allowed:
            errors.append(f"snapshots/{name}: does not belong to an official source")
        elif isinstance(entry, Path) and not stat.S_ISREG(entry.lstat().st_mode):
            errors.append(f"snapshots/{name}: not a regular file")
    return errors


def _load_snapshot_status(snapshot_dir):
    status_path = snapshot_dir / "status.json"
    try:
        if not stat.S_ISREG(status_path.lstat().st_mode):
            return {}
        data = json.loads(status_path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _skips_must_contain(status, source_id):
    row = status.get(source_id)
    if not isinstance(row, dict):
        return False
    result, reason = row.get("result"), row.get("reason")
    return (
        type(result) is str
        and result in SKIP_MUST_CONTAIN_RESULTS
        and type(reason) is str
        and bool(reason.strip())
    )


def find_snapshot_text_errors(snapshot_dir, sources):
    status = _load_snapshot_status(snapshot_dir)
    errors = []
    for source in sources:
        if not is_official(source):
            continue
        name = f"{source['id']}.md"
        path = snapshot_dir / name
        try:
            mode = path.lstat().st_mode
        except FileNotFoundError:
            errors.append(f"snapshots/{name}: missing snapshot file")
            continue
        if not stat.S_ISREG(mode):
            errors.append(f"snapshots/{name}: not a regular file")
            continue
        if _skips_must_contain(status, source["id"]):
            continue
        phrase = source.get("must_contain")
        if not isinstance(phrase, str) or not phrase.strip():
            continue
        body = snapshot_body(path.read_text(encoding="utf-8"))
        if remove_markup(phrase) not in remove_markup(body):
            errors.append(f"snapshots/{name}: missing must_contain {phrase!r}")
    return errors
