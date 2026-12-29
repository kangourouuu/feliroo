import json
import re
import runpy
from collections.abc import Callable
from pathlib import Path
from typing import Any

LABELS = ("Corrects a defect from PR", "Reverts PR")
LINE_RE = re.compile(rf" {{0,3}}- \*\*({'|'.join(LABELS)}):\*\*(.*)")
HEADING_RE = re.compile(r" {0,3}(#{1,6})(?:\s|$)")
LABEL_RE = re.compile(r"- \*\*[^*]+:\*\*")
VALUE_RE = re.compile(r"(?i:none)|#\d+(?:\s*,\s*#\d+)*")
NUMBER_RE = re.compile(r"#(\d+)")
NESTED_ITEM_RE = re.compile(r"\s+(?:[-*+]|\d+[.)])\s")
visible_lines = runpy.run_path(str(Path(__file__).with_name("finding-parser.py")))["visible_lines"]


def parse_provenance(pr: dict[str, Any]) -> list[int]:
    raw_num = pr.get("number")
    number = raw_num if isinstance(raw_num, int) else 0
    values: dict[str, list[str]] = {label: [] for label in LABELS}
    label = value = ""
    parted = False
    for line, fenced in visible_lines(str(pr.get("body") or "")):
        if not fenced and (match := LINE_RE.fullmatch(line.rstrip())):
            label, value, parted = match[1], match[2].strip(), False
            if value:
                values[label].append(value)
        elif not fenced and (HEADING_RE.match(line) or LABEL_RE.match(line)):
            label = ""
        elif not line.strip():
            parted = bool(value)
        elif label and re.search(r"\w", line):
            if parted and not (NESTED_ITEM_RE.match(line) and NUMBER_RE.search(line)):
                label = ""
            else:
                raise ValueError(f"stray text below '{label}': {line.strip()!r}")
    cited: list[int] = []
    for name in LABELS:
        if len(values[name]) != 1:
            why = "duplicate" if len(values[name]) > 1 else "missing or empty"
            raise ValueError(f"{why} '{name}' line")
        raw = values[name][0]
        if not VALUE_RE.fullmatch(raw):
            raise ValueError(f"'{name}' must be none or #<number>, comma-separated: {raw!r}")
        nums = [int(item) for item in NUMBER_RE.findall(raw)]
        if any(item <= 0 for item in nums) or len(nums) != len(set(nums)):
            raise ValueError(f"'{name}' must contain unique positive PR numbers: {raw!r}")
        if number and number in nums:
            raise ValueError(f"PR #{number} cannot cite itself in '{name}'")
        cited.extend(nums)
    return list(dict.fromkeys(cited))


def read_cited_prs(
    pr: dict[str, Any], read_gh: Callable[..., str]
) -> dict[int, dict[str, Any] | None]:
    try:
        numbers = parse_provenance(pr)
    except ValueError:
        return {}
    cited: dict[int, dict[str, Any] | None] = {}
    for num in numbers:
        try:
            cited[num] = json.loads(read_gh("pr", "view", str(num), "--json", "number,state"))
        except ValueError as err:
            if "could not resolve" not in str(err).lower() and "not found" not in str(err).lower():
                raise
            cited[num] = None
    return cited


def check_provenance(
    pr: dict[str, Any],
    lookup: Callable[[int], dict[str, Any] | None] | None = None,
    cited_prs: dict[Any, Any] | None = None,
) -> tuple[bool, str]:
    try:
        cited = parse_provenance(pr)
    except ValueError as err:
        return False, str(err)
    if not cited:
        return True, "no cited PRs"
    store = cited_prs or {}
    resolver = lookup or (lambda num: store.get(num, store.get(str(num))))
    for num in cited:
        info = resolver(num)
        if not isinstance(info, dict):
            return False, f"cited PR #{num} was not found"
        if info.get("state") != "MERGED":
            return False, f"cited PR #{num} is not merged (state: {info.get('state') or 'unknown'})"
    return True, f"verified {', '.join(f'#{num}' for num in cited)}"
