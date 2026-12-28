import re

PLACEHOLDER_RE = re.compile(r"<[^<>\s][^<>]*>")
TBD_RE = re.compile(r"\btbd\b", re.IGNORECASE)
TBD_LABEL_RE = re.compile(r"^\s*(?:[-*+]\s+)?\*{0,2}(?:Base commit|Branch)\*{0,2}:\*{0,2} TBD: \S")


def find_placeholder_errors(tagged_lines):
    for line, in_fence in tagged_lines:
        if in_fence:
            continue
        yield from [f"unfilled placeholder: {m}" for m in PLACEHOLDER_RE.findall(line)]
        plain = line.replace("`", "")
        tbd_count = len(TBD_RE.findall(plain))
        if tbd_count and not (tbd_count == 1 and TBD_LABEL_RE.match(plain)):
            yield f"invalid TBD: {line.strip()}"
