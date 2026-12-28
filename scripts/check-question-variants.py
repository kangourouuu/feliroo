import re
from typing import Any

KINDS = {"short", "typo", "mixed", "indirect"}
LANGUAGES = {"en", "vi"}
FIELDS = ("text", "language", "kind")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
THOUSANDS = re.compile(r"[.,](?=\d{3}(?!\d))")


def plain(text: str) -> str:
    return " ".join(text.casefold().split())


def numbers_in(text: str) -> set[str]:
    return {THOUSANDS.sub("", number).replace(",", ".") for number in NUMBER.findall(text)}


def is_filled(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def find_problems(question: dict[str, Any], variant: object) -> list[str]:
    if not isinstance(variant, dict):
        return ["is not a mapping"]
    problems = [f"unknown field {field}" for field in variant if field not in FIELDS]
    missing = [f"missing field {field}" for field in FIELDS if not is_filled(variant.get(field))]
    if missing:
        return problems + missing
    if variant["kind"] not in KINDS:
        problems.append("unknown kind")
    if variant["language"] not in LANGUAGES:
        problems.append("unknown language")
    originals = [question[key] for key in ("question", "question_vi") if key in question]
    if plain(variant["text"]) in [plain(original) for original in originals]:
        problems.append("same as the parent text")
    vietnamese = variant["language"] == "vi" and "question_vi" in question
    compared = question.get("question_vi" if vietnamese else "question", "")
    if numbers_in(variant["text"]) != numbers_in(compared):
        problems.append("numbers differ from the parent")
    return problems


def find_variant_errors(question: dict[str, Any]) -> list[str]:
    variants = question.get("variants", [])
    if not isinstance(variants, list):
        return [f"{question['id']}: variants is not a list"]
    return [
        f"{question['id']}: variant {position}: {problem}"
        for position, variant in enumerate(variants, 1)
        for problem in find_problems(question, variant)
    ]
