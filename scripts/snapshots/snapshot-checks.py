import re

LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
MARKUP_CHARS = str.maketrans("", "", "*_\\")
FOLD_FROM = "\u2018\u2019\u201a\u201b\u2032\u201c\u201d\u201e\u2033\u2010\u2011\u2012\u2013\u2014\u2015\u2212"
FOLD_CHARS = str.maketrans(FOLD_FROM, "'''''\"\"\"\"-------", "\u00ad\u200b")


def remove_markup(text: str) -> str:
    return LINK_RE.sub(r"\1", text).translate(MARKUP_CHARS)


def normalise(text: str) -> str:
    return " ".join(remove_markup(text).translate(FOLD_CHARS).split()).casefold()


def must_contain(text: str, phrase: str) -> bool:
    target = normalise(phrase)
    return bool(target) and target in normalise(text)


def check_text(text: str, old_text: str | None, phrase: str) -> str | None:
    if not text.strip():
        return "empty text"
    if not must_contain(text, phrase):
        return "must_contain"
    return "shrink" if old_text and len(text) * 2 < len(old_text) else None
