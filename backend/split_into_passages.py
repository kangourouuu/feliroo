import re
from dataclasses import dataclass, replace

from backend.split_passage_cuts import HEADING, LIMIT, cut_paragraph, trim

LINE = re.compile(r"[^\n]*\n?")
BLOCK = re.compile(
    r"^[ \t]*\|[^\n]*(?:\n[^\n]*\|[^\n]*)*"
    r"|^(?![ \t]*\|)[^\n]*\S[^\n]*(?:\n(?![ \t]*\|)[^\n]*\S[^\n]*)*",
    re.MULTILINE,
)
SEPARATOR = re.compile(r"\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?")
QUESTION_ROW = re.compile(r"\*\*[^*\n]*\?\*\*")


@dataclass(frozen=True)
class Passage:
    heading: str
    table_header: str
    body: str


@dataclass(frozen=True)
class Heading:
    start: int
    end: int
    level: int
    title: str


@dataclass(frozen=True)
class Unit:
    start: int
    end: int
    splittable: bool
    header: str


def split_into_passages(text: str) -> list[Passage]:
    headings = [_heading(match) for match in HEADING.finditer(text)]
    passages: list[Passage] = []
    for start, end, content in _sections(text, headings):
        for span_start, span_end, header in _spans(text, _units(text, start, content, end)):
            body_start, body_end = trim(text, span_start, span_end)
            if body_start < body_end:
                heading = _heading_path(headings, body_start, text)
                passages.append(Passage(heading, header, text[body_start:body_end]))
    return passages


def _heading(match: re.Match[str]) -> Heading:
    if match.group(1):
        level = len(match.group(1))
    else:
        level = 1 if match.group(4).startswith("=") else 2
    title = (match.group(2) or match.group(3)).strip()
    return Heading(match.start(), match.end(), level, title)


def _sections(text: str, headings: list[Heading]) -> list[tuple[int, int, int]]:
    by_start = {heading.start: heading for heading in headings}
    starts = sorted({0, *by_start})
    ends = [*starts[1:], len(text)]
    sections: list[tuple[int, int, int]] = []
    pending: int | None = None
    content = 0
    for start, end in zip(starts, ends):
        content = by_start[start].end if start in by_start else start
        if pending is None:
            pending = start
        if text[content:end].strip():
            sections.append((pending, end, content))
            pending = None
    if pending is not None:
        sections.append((pending, len(text), content))
    return sections


def _units(text: str, start: int, content: int, end: int) -> list[Unit]:
    blocks = _blocks(text, content, end)
    if not blocks:
        return [Unit(start, end, False, "")]
    units = _block_units(text, *blocks[0], start)
    units += [unit for block in blocks[1:] for unit in _block_units(text, *block, block[0])]
    units[0] = replace(units[0], start=start)
    return units


def _blocks(text: str, start: int, end: int) -> list[tuple[int, int]]:
    return [(match.start(), match.end()) for match in BLOCK.finditer(text, start, end)]


def _block_units(text: str, start: int, end: int, origin: int) -> list[Unit]:
    block = text[start:end]
    if not block.lstrip().startswith("|"):
        return [Unit(start, end, True, "")]
    if len(text[origin:end].strip()) <= LIMIT:
        return [Unit(start, end, False, "")]
    return _row_units(text, start, end)


def _row_units(text: str, start: int, end: int) -> list[Unit]:
    rows = [(m.start(), m.end()) for m in LINE.finditer(text, start, end) if m.group().strip()]
    second_is_separator = len(rows) > 1 and SEPARATOR.fullmatch(text[slice(*rows[1])].strip())
    header_rows = 2 if second_is_separator else 1
    if len(rows) <= header_rows:
        return [Unit(start, end, False, "")]
    header = text[rows[0][0] : rows[header_rows - 1][1]].strip()
    groups = _joined_rows(text, rows[header_rows:])
    first = Unit(start, groups[0][1], False, "")
    return [first, *(Unit(s, e, False, header) for s, e in groups[1:])]


def _joined_rows(text: str, rows: list[tuple[int, int]]) -> list[tuple[int, int]]:
    groups: list[tuple[int, int]] = []
    previous_is_question = False
    for row_start, row_end in rows:
        if previous_is_question and len(text[groups[-1][0] : row_end].strip()) <= LIMIT:
            groups[-1] = (groups[-1][0], row_end)
        else:
            groups.append((row_start, row_end))
        previous_is_question = QUESTION_ROW.search(text, row_start, row_end) is not None
    return groups


def _spans(text: str, units: list[Unit]) -> list[tuple[int, int, str]]:
    spans: list[tuple[int, int, str]] = []
    group: Unit | None = None
    for unit in units:
        if (
            group is not None
            and not (unit.header and group.splittable)
            and len(text[group.start : unit.end].strip()) <= LIMIT
        ):
            group = replace(group, end=unit.end)
            continue
        if group is not None:
            spans.append((group.start, group.end, group.header))
            group = None
        if unit.splittable and len(text[unit.start : unit.end].strip()) > LIMIT:
            spans.extend((s, e, unit.header) for s, e in cut_paragraph(text, unit.start, unit.end))
        else:
            group = unit
    if group is not None:
        spans.append((group.start, group.end, group.header))
    return spans


def _has_text(text: str, headings: list[Heading], index: int) -> bool:
    heading = headings[index]
    cursor = heading.end
    for following in headings[index + 1 :]:
        if text[cursor : following.start].strip():
            return True
        if following.level <= heading.level:
            return False
        cursor = following.end
    return bool(text[cursor:].strip())


def _reach(headings: list[Heading], position: int, text: str) -> int:
    index = next((i for i, heading in enumerate(headings) if heading.start == position), None)
    if index is None:
        return position
    while (
        index + 1 < len(headings)
        and not _has_text(text, headings, index)
        and headings[index + 1].level <= headings[index].level
    ):
        index += 1
    return headings[index].start


def _heading_path(headings: list[Heading], position: int, text: str) -> str:
    reach = _reach(headings, position, text)
    path: list[Heading] = []
    for index, heading in enumerate(headings):
        if heading.start > reach:
            break
        if not _has_text(text, headings, index):
            continue
        while path and path[-1].level >= heading.level:
            path.pop()
        path.append(heading)
    return " > ".join(heading.title for heading in path)
