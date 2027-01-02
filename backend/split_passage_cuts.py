import re

LIMIT = 1600
HEADING = re.compile(r"^(?:(#{1,6})[ \t]+(\S.*?)|(\S[^\n]*)\n(=+|-+))[ \t\r]*$", re.MULTILINE)
SENTENCE_END = re.compile(r"(?:(?<!\bU\.S)(?<!\bINA)(?<!\b[A-Z0-9])\.|[!?])(?=\s)")
WHITESPACE = re.compile(r"\s")
LABEL = re.compile(r"\*[^*\n]+:\*")
LABEL_TAIL = re.compile(r"\*[^*\n]+:\*\s*$")


def cut_paragraph(text: str, start: int, end: int) -> list[tuple[int, int]]:
    pieces: list[tuple[int, int]] = []
    pos, end = trim(text, start, end)
    while end - pos > LIMIT:
        cut = _cut_point(text, pos, end)
        pieces.append((pos, cut))
        pos = _skip_space(text, cut, end)
    pieces.append((pos, end))
    return pieces


def _cut_point(text: str, pos: int, end: int) -> int:
    limit = min(end, pos + LIMIT)
    floor = _lead_run_end(text, pos, end)
    window = limit
    while (cut := _cut_before(text, floor, window)) is not None and (
        label := LABEL_TAIL.search(text, floor, cut)
    ):
        window = label.start()
    if cut is not None:
        return cut
    after = WHITESPACE.search(text, limit, end)
    return after.start() if after else end


def _cut_before(text: str, floor: int, limit: int) -> int | None:
    newline = text.rfind("\n", floor, limit)
    if newline > floor:
        return newline + 1
    sentence = _last_match(SENTENCE_END, text, floor, limit)
    if sentence is not None:
        return sentence.end()
    space = _last_match(WHITESPACE, text, floor, limit)
    return space.start() if space is not None else None


def _lead_run_end(text: str, pos: int, end: int) -> int:
    cursor = pos
    while (match := HEADING.match(text, cursor, end) or LABEL.match(text, cursor, end)) is not None:
        cursor = _skip_space(text, match.end(), end)
    return cursor


def _last_match(pattern: re.Pattern[str], text: str, pos: int, limit: int) -> re.Match[str] | None:
    matches = list(pattern.finditer(text, pos, limit))
    return matches[-1] if matches else None


def _skip_space(text: str, pos: int, end: int) -> int:
    while pos < end and text[pos].isspace():
        pos += 1
    return pos


def trim(text: str, start: int, end: int) -> tuple[int, int]:
    start = _skip_space(text, start, end)
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end
