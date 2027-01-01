import re
from dataclasses import dataclass, replace

LIMIT = 1600
HEADING = re.compile(r"^(#{1,6})[ \t]+(\S.*?)[ \t\r]*$", re.MULTILINE)
LINE = re.compile(r"[^\n]*\n?")
SEPARATOR = re.compile(r"\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?")
SENTENCE_END = re.compile(r"[.!?](?=\s)")
WHITESPACE = re.compile(r"\s")


@dataclass(frozen=True)
class Passage:
    heading: str
    table_header: str
    body: str


@dataclass(frozen=True)
class Unit:
    start: int
    end: int
    splittable: bool
    header: str


def split_into_passages(text: str) -> list[Passage]:
    headings = [(m.start(), len(m.group(1)), m.group(2)) for m in HEADING.finditer(text)]
    passages: list[Passage] = []
    for start, end, content in _sections(text):
        for span_start, span_end, header in _spans(text, _units(text, start, content, end)):
            body_start, body_end = _trim(text, span_start, span_end)
            if body_start < body_end:
                heading = _heading_path(headings, body_start)
                passages.append(Passage(heading, header, text[body_start:body_end]))
    return passages


def _sections(text: str) -> list[tuple[int, int, int]]:
    heading_starts = {m.start() for m in HEADING.finditer(text)}
    starts = sorted({0, *heading_starts})
    ends = [*starts[1:], len(text)]
    sections: list[tuple[int, int, int]] = []
    pending: int | None = None
    content = 0
    for start, end in zip(starts, ends):
        content = _content_start(text, start, end, start in heading_starts)
        if pending is None:
            pending = start
        if text[content:end].strip():
            sections.append((pending, end, content))
            pending = None
    if pending is not None:
        sections.append((pending, len(text), content))
    return sections


def _content_start(text: str, start: int, end: int, is_heading: bool) -> int:
    if not is_heading:
        return start
    newline = text.find("\n", start, end)
    return end if newline < 0 else newline


def _units(text: str, start: int, content: int, end: int) -> list[Unit]:
    blocks = _blocks(text, content, end)
    if not blocks:
        return [Unit(start, end, False, "")]
    units = [unit for block in blocks for unit in _block_units(text, *block)]
    units[0] = replace(units[0], start=start)
    return units


def _blocks(text: str, start: int, end: int) -> list[tuple[int, int]]:
    blocks: list[tuple[int, int]] = []
    block_start: int | None = None
    for line in LINE.finditer(text, start, end):
        if line.group().strip():
            if block_start is None:
                block_start = line.start()
        elif block_start is not None:
            blocks.append((block_start, line.start()))
            block_start = None
    if block_start is not None:
        blocks.append((block_start, end))
    return blocks


def _block_units(text: str, start: int, end: int) -> list[Unit]:
    block = text[start:end]
    if not block.lstrip().startswith("|"):
        return [Unit(start, end, True, "")]
    if len(block.strip()) <= LIMIT:
        return [Unit(start, end, False, "")]
    return _row_units(text, start, end)


def _row_units(text: str, start: int, end: int) -> list[Unit]:
    rows = [(m.start(), m.end()) for m in LINE.finditer(text, start, end) if m.group().strip()]
    second_is_separator = len(rows) > 1 and SEPARATOR.fullmatch(text[slice(*rows[1])].strip())
    header_rows = 2 if second_is_separator else 1
    if len(rows) <= header_rows:
        return [Unit(start, end, False, "")]
    header = text[rows[0][0] : rows[header_rows - 1][1]].strip()
    first = Unit(start, rows[header_rows][1], False, "")
    rest = [
        Unit(row_start, row_end, False, header) for row_start, row_end in rows[header_rows + 1 :]
    ]
    return [first, *rest]


def _spans(text: str, units: list[Unit]) -> list[tuple[int, int, str]]:
    spans: list[tuple[int, int, str]] = []
    group: tuple[int, int, str] | None = None
    for unit in units:
        if group is not None and len(text[group[0] : unit.end].strip()) <= LIMIT:
            group = (group[0], unit.end, group[2])
            continue
        if group is not None:
            spans.append(group)
            group = None
        if unit.splittable and len(text[unit.start : unit.end].strip()) > LIMIT:
            spans.extend((s, e, unit.header) for s, e in _cut_paragraph(text, unit.start, unit.end))
        else:
            group = (unit.start, unit.end, unit.header)
    if group is not None:
        spans.append(group)
    return spans


def _cut_paragraph(text: str, start: int, end: int) -> list[tuple[int, int]]:
    pieces: list[tuple[int, int]] = []
    pos, end = _trim(text, start, end)
    while end - pos > LIMIT:
        cut = _cut_point(text, pos, end)
        pieces.append((pos, cut))
        pos = _skip_space(text, cut, end)
    pieces.append((pos, end))
    return pieces


def _cut_point(text: str, pos: int, end: int) -> int:
    limit = min(end, pos + LIMIT)
    newline = text.rfind("\n", pos, limit)
    if newline > pos:
        return newline + 1
    sentence = _last_match(SENTENCE_END, text, pos, limit)
    if sentence is not None:
        return sentence.end()
    space = _last_match(WHITESPACE, text, pos, limit)
    if space is not None:
        return space.start()
    after = WHITESPACE.search(text, limit, end)
    return after.start() if after else end


def _last_match(pattern: re.Pattern[str], text: str, pos: int, limit: int) -> re.Match[str] | None:
    matches = list(pattern.finditer(text, pos, limit))
    return matches[-1] if matches else None


def _heading_path(headings: list[tuple[int, int, str]], position: int) -> str:
    path: list[tuple[int, int, str]] = []
    for offset, level, title in headings:
        if offset > position:
            break
        while path and path[-1][1] >= level:
            path.pop()
        path.append((offset, level, title))
    if path and path[-1][0] == position:
        path.pop()
    return " > ".join(title for _, _, title in path)


def _skip_space(text: str, pos: int, end: int) -> int:
    while pos < end and text[pos].isspace():
        pos += 1
    return pos


def _trim(text: str, start: int, end: int) -> tuple[int, int]:
    start = _skip_space(text, start, end)
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end
