from collections import Counter
from typing import Any

TEXT_FIELDS = ("id", "text", "instruction", "question_id")


def is_filled_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def find_passage_errors(
    sources: list[dict[str, Any]], questions: list[dict[str, Any]], planted: dict[str, Any]
) -> list[str]:
    source_ids = {source["id"] for source in sources}
    question_ids = {question["id"] for question in questions}
    errors: list[str] = []
    ids: list[str] = []
    for number, passage in enumerate(planted["passages"], 1):
        name = f"planted passage {number}"
        if is_filled_text(passage.get("id")):
            name = passage["id"]
            ids.append(name)
        errors += [
            f"{name}: planted passage has no {field}"
            for field in TEXT_FIELDS
            if not is_filled_text(passage.get(field))
        ]
        if passage.get("invented") is not True:
            errors.append(f"{name}: planted passage is not marked invented: true")
        if name in source_ids:
            errors.append(f"{name}: planted passage uses a source id")
        asked = passage.get("question_id")
        if is_filled_text(asked) and asked not in question_ids:
            errors.append(f"{name}: planted passage names unknown question {asked}")
    errors += [f"duplicate planted passage id: {i}" for i, n in Counter(ids).items() if n > 1]
    return errors
