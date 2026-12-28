import argparse
import json
import re
import subprocess  # nosec B404
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

Gh = Callable[[list[str]], str]
Issues = list[Mapping[str, Any]]
DEFAULT_SOURCES = Path(__file__).resolve().parents[2] / "data" / "sources.yaml"
LIMIT = 1000
LIST_FIELDS = "number,title,body,state"
LIST_COMMAND = ["issue", "list", "--state", "all", "--limit", str(LIMIT), "--json", LIST_FIELDS]
ROW_FIELDS = {"last_checked", "result", "reason"}
RESULTS = {"kept", "no-file", "saved", "unchanged", "skipped"}
FAILURES = {"kept", "no-file"}
TITLE_PATTERN = re.compile(r"\[snapshot\] (.+) fetch failed")
PASSING = {"saved", "unchanged"}
NOT_OFFICIAL_NOTE = "This source is no longer an official fetched source."


class GhError(Exception):
    pass


def run_gh(args: list[str]) -> str:
    done = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)  # nosec B603, B607
    if done.returncode != 0:
        raise GhError(done.stderr.strip() or f"gh {' '.join(args[:2])} failed")
    return done.stdout


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Upsert one issue per failing snapshot source.")
    parser.add_argument("status_file", type=Path)
    parser.add_argument("--sources-file", type=Path, default=DEFAULT_SOURCES)
    return parser.parse_args(argv)


def load_status(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"cannot read status file {path}: {error}") from error
    if type(data) is not dict:
        raise ValueError(f"status file {path} is not a JSON object")
    for sid, row in data.items():
        valid = type(row) is dict and ROW_FIELDS <= row.keys() and type(row.get("result")) is str
        if not valid or row["result"] not in RESULTS:
            raise ValueError(f"malformed status row for {sid}")
    return data


def load_sources(path: Path) -> dict[str, Mapping[str, Any]]:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, yaml.YAMLError) as error:
        raise ValueError(f"cannot read sources file {path}: {error}") from error
    entries = data.get("sources") if type(data) is dict else None
    if type(entries) is not list or not all(
        type(e) is dict and type(e.get("id")) is str for e in entries
    ):
        raise ValueError(f"sources file {path} needs a sources list with string ids")
    return {entry["id"]: entry for entry in entries}


def list_issues(gh: Gh) -> Issues:
    try:
        items = json.loads(gh(LIST_COMMAND))
    except ValueError as error:
        raise GhError(f"issue list is not JSON: {error}") from error
    valid = type(items) is list and all(
        type(item) is dict and type(item.get("number")) is int and {"title", "state"} <= item.keys()
        for item in items
    )
    if not valid:
        raise GhError("issue list is not a JSON array of issues")
    if len(items) >= LIMIT:
        raise GhError(f"issue list reached {LIMIT} items and may be truncated")
    return sorted(items, key=lambda item: item["number"])


def group_by_source(issues: Issues) -> dict[str, Issues]:
    grouped: dict[str, Issues] = {}
    for item in issues:
        match = TITLE_PATTERN.fullmatch(str(item.get("title", "")))
        if match:
            grouped.setdefault(match.group(1), []).append(item)
    return grouped


def failure_commands(sid: str, row: Mapping[str, Any], existing: Issues) -> list[list[str]]:
    body = (
        f"<!-- snapshot-source: {sid} -->\nSource: {sid}\nLast checked: {row['last_checked']}\n"
        f"Result: {row['result']}\nReason: {row['reason']}\n"
    )
    opens = [item for item in existing if item["state"] == "OPEN"]
    if opens:
        newest = str(opens[-1]["number"])
        duplicates = [
            ["issue", "close", str(i["number"]), "--comment", f"Duplicate of #{newest}."]
            for i in opens[:-1]
        ]
        return [["issue", "edit", newest, "--body", body], *duplicates]
    if existing:
        number = str(existing[-1]["number"])
        return [["issue", "reopen", number], ["issue", "edit", number, "--body", body]]
    return [["issue", "create", "--title", f"[snapshot] {sid} fetch failed", "--body", body]]


def close_commands(existing: Issues, comment: str) -> list[list[str]]:
    return [
        ["issue", "close", str(item["number"]), "--comment", comment]
        for item in existing
        if item["state"] == "OPEN"
    ]


def passed_comment(row: Mapping[str, Any]) -> str:
    return f"Snapshot fetch passed on {row['last_checked']}; closing this issue."


def source_commands(
    sid: str, row: Mapping[str, Any] | None, entry: Mapping[str, Any] | None, existing: Issues
) -> list[list[str]]:
    if entry is None or entry.get("official") is False:
        return close_commands(existing, NOT_OFFICIAL_NOTE)
    if row is None or entry.get("refresh") == "manual":
        return []
    if row["result"] in FAILURES:
        return failure_commands(sid, row, existing)
    if row["result"] in PASSING:
        return close_commands(existing, passed_comment(row))
    return []


def build_commands(
    status: Mapping[str, Any], sources: Mapping[str, Any], groups: Mapping[str, Issues]
) -> list[list[str]]:
    commands: list[list[str]] = []
    for sid in sorted({*status, *groups}):
        commands.extend(
            source_commands(sid, status.get(sid), sources.get(sid), groups.get(sid, []))
        )
    return commands


def main(argv: Sequence[str] | None = None, gh: Gh = run_gh) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    done = 0
    try:
        status = load_status(args.status_file)
        sources = load_sources(args.sources_file)
        for sid, entry in sources.items():
            if entry.get("official") is not False and sid not in status:
                raise ValueError(f"official source {sid} has no row in the status file")
        groups = group_by_source(list_issues(gh))
        for command in build_commands(status, sources, groups):
            gh(command)
            done += 1
    except ValueError as error:
        print(f"snapshot-issues: {error}", file=sys.stderr)
        return 2
    except GhError as error:
        print(f"snapshot-issues: {error}; {done} write(s) already landed", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
