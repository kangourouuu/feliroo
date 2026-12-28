import importlib
from collections import Counter
from typing import Any

source_rules = importlib.import_module("check-source-rules")
question_rules = importlib.import_module("check-question-rules")
FIELDS = {"id", "split", "turns"}
TURN_COUNTS = range(2, 5)


def turns_of(conversations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [turn for conversation in conversations for turn in conversation.get("turns", [])]


def find_turn_errors(turn: dict[str, Any]) -> list[str]:
    errors = []
    if "split" in turn:
        errors.append("split belongs to the conversation")
    if "language" not in turn:
        errors.append("turn has no language")
    if "question_vi" in turn:
        errors.append("a turn has one text, not question_vi")
    return [f"{turn['id']}: {error}" for error in errors]


def find_conversation_errors(
    catalog: dict[str, Any], evaluation: dict[str, Any], conversations: list[dict[str, Any]]
) -> list[str]:
    rows = [*evaluation["questions"], *conversations, *turns_of(conversations)]
    errors = [
        f"duplicate id across conversations and questions: {name}"
        for name, count in Counter(row["id"] for row in rows).items()
        if count > 1
    ]
    for conversation in conversations:
        name, turns = conversation["id"], conversation.get("turns", [])
        errors += [
            f"{name}: unknown field {field}" for field in conversation if field not in FIELDS
        ]
        split = conversation.get("split")
        if split not in question_rules.SPLITS:
            errors.append(f"{name}: split must be tune or held-out")
            split = "held-out"
        if len(turns) not in TURN_COUNTS:
            errors.append(f"{name}: a conversation has 2 to 4 turns")
        profiles = [question_rules.profile_of(t, evaluation["default_profile"]) for t in turns]
        if len({profile["jurisdiction"] for profile in profiles}) > 1:
            errors.append(f"{name}: turns change the user's city")
        for turn in turns:
            errors += find_turn_errors(turn)
        as_questions = {**evaluation, "questions": [{**t, "split": split} for t in turns]}
        errors += question_rules.find_question_errors(catalog, as_questions, needs_vietnamese=False)
        errors += source_rules.find_reference_errors(catalog["sources"], turns)
    return errors
