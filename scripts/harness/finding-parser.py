import re
import runpy
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
INDENTED_PREFIX_RE = re.compile(r"^(?: {4}|\t)")
HEADING_RE = re.compile(r"^ {0,3}(?P<level>#{1,6})\s+(?P<title>.+)$")
COMMAND_RE = re.compile(r"^(?:\$|gh |python\d?(?: |$)|git |uv |curl |npm |pytest\b)")
SKIP_HEADING_RE = re.compile(r"\b(?:commands?|code[- ]?blocks?)\b", re.IGNORECASE)
FINDINGS_LABEL_RE = re.compile(
    r"^ {0,3}(?:\*\*|__)?findings?(?:\*\*|__)?[ \t]*:(?:\*\*|__)?", re.IGNORECASE
)
FINDINGS_HEADING_RE = re.compile(r"findings?", re.IGNORECASE)
FINDING_ITEM_RE = re.compile(
    r"^(?P<indent> {0,3})(?:(?P<list>[-*+]|\d+[.)])(?:[ \t]+|$)|(?P<heading>#{3,6})[ \t]+)"
)
PATH_RE = (
    r"(?:\./)?(?:(?:[\w.-]+/)+[\w.-]+|(?:[\w.-]+/)*[\w-]+(?:\.[A-Za-z][\w-]*)+|\.[\w-][\w.-]*)"
)
LOCATION_RE = re.compile(rf"(?<![\w./:-])(?P<path>{PATH_RE}):(?P<start>\d+)(?:-(?P<end>\d+))?")
tag_fences = runpy.run_path(f"{REPO_ROOT}/scripts/harness/spec-check.py")["iter_tagged_lines"]


def visible_lines(text: str) -> list[tuple[str, bool]]:
    return list(tag_fences(HTML_COMMENT_RE.sub("", text)))


def finding_lines(body: str) -> list[str]:
    tagged = visible_lines(body)
    levels = [
        len(heading["level"])
        for line, fenced in tagged
        if not fenced
        and (heading := HEADING_RE.match(line))
        and FINDINGS_HEADING_RE.fullmatch(heading["title"].strip())
    ]
    findings_level = min(levels, default=None)
    active, skip_level, saw_label, lines = findings_level is None, None, False, []
    block_start, in_indented = True, False
    for line, fenced in tagged:
        if fenced or not line.strip():
            block_start, in_indented = True, False
            continue
        if (block_start or in_indented) and INDENTED_PREFIX_RE.match(line):
            block_start, in_indented = False, True
            continue
        block_start, in_indented = False, False
        heading = HEADING_RE.match(line)
        label = FINDINGS_LABEL_RE.match(line)
        if heading:
            level, title = len(heading["level"]), heading["title"].strip().lower()
            block_start, in_indented = True, False
            is_findings = (
                level == findings_level and FINDINGS_HEADING_RE.fullmatch(title) is not None
            )
            if skip_level is not None and not (is_findings or level <= skip_level):
                continue
            skip_level = None
            if is_findings:
                active = True
                continue
            if findings_level is not None and active and level <= findings_level:
                break
            in_findings = findings_level is not None and active and level > findings_level
            if SKIP_HEADING_RE.search(title) and not in_findings:
                skip_level = level
                continue
            if findings_level is not None and not active:
                continue
            if in_findings or (findings_level is None and level >= 3):
                lines.append(line.rstrip())
            continue
        if label:
            if findings_level is not None and not active:
                continue
            if findings_level is None and not saw_label:
                lines.clear()
                saw_label = True
            skip_level = None
            lines.append(line.rstrip())
            continue
        if skip_level is not None or not active or COMMAND_RE.match(line.strip()):
            continue
        lines.append(line.rstrip())
    return lines


def finding_locations(lines: list[str]) -> list[list[tuple[str, int, int]]]:
    groups: list[list[str]] = []
    current: list[str] = []
    item_indent: int | None = None
    heading_group = False
    for line in lines:
        marker = FINDING_ITEM_RE.match(line)
        heading = bool(marker and marker["heading"])
        indent = len(marker["indent"]) if marker else None
        if heading:
            if current:
                groups.append(current)
            current, item_indent, heading_group = [line], None, True
            continue
        if (
            marker
            and current
            and not heading_group
            and (item_indent is None or (indent is not None and indent <= item_indent))
        ):
            groups.append(current)
            current, item_indent = [], indent
        elif marker and not current:
            item_indent = indent
        current.append(line)
    if current:
        groups.append(current)
    return [
        [
            (
                match["path"].removeprefix("./"),
                int(match["start"]),
                int(match["end"] or match["start"]),
            )
            for line in group
            for match in LOCATION_RE.finditer(line)
        ]
        for group in groups
    ]
