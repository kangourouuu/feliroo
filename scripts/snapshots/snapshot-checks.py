import re

LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
MARKUP_CHARS = str.maketrans("", "", "*_\\")


def remove_markup(text: str) -> str:
    return LINK_RE.sub(r"\1", text).translate(MARKUP_CHARS)


def normalise(text: str) -> str:
    return remove_markup(text)


def must_contain(text: str, phrase: str) -> bool:
    target = normalise(phrase)
    return bool(target.strip()) and target in normalise(text)


def check_text(text: str, old_text: str | None, phrase: str) -> str | None:
    if not text.strip():
        return "empty text"
    if not must_contain(text, phrase):
        return "must_contain"
    return "shrink" if old_text and len(text) * 2 < len(old_text) else None
