import importlib
from typing import Any

variant_rules = importlib.import_module("check-question-variants")
place_rules = importlib.import_module("check-named-places")
EXPECT = {"answer", "refer", "no_source"}
ORIGINS = {"written", "real"}
LANGUAGES = {"en", "vi"}
HELP = {"legal", "medical"}
SETS = {"core", "boundary", "safety"}
SPLITS = {"tune", "held-out"}
FACT_LISTS = ("must_include", "must_not_include")
FIELDS = {
    "id",
    "topic",
    "expect",
    "question",
    "question_vi",
    "sources",
    *FACT_LISTS,
    "profile",
    "also_about",
    "help",
    "origin",
    "language",
    "changes_on",
    "set",
    "split",
    "variants",
}
PROFILE_FIELDS = {"jurisdiction", "status", "age", "sex", "years_as_resident"}


def profile_of(question: dict[str, Any], default_profile: dict[str, Any]) -> dict[str, Any]:
    return {**default_profile, **question.get("profile", {})}


def is_text_list(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(entry, str) for entry in value)


def find_field_errors(question: dict[str, Any]) -> list[str]:
    name = question["id"]
    errors = [f"{name}: unknown field {field}" for field in question if field not in FIELDS]
    errors += [
        f"{name}: unknown profile field {field}"
        for field in question.get("profile", {})
        if field not in PROFILE_FIELDS
    ]
    errors += [
        f"{name}: {field} is not a list of text"
        for field in FACT_LISTS
        if field in question and not is_text_list(question[field])
    ]
    errors += [
        f"{name}: {field} has an empty entry"
        for field in FACT_LISTS
        if is_text_list(question.get(field)) and not all(map(str.strip, question[field]))
    ]
    if question.get("set", "core") not in SETS:
        errors.append(f"{name}: unknown set")
    if question.get("split") not in SPLITS:
        errors.append(f"{name}: split must be tune or held-out")
    elif question.get("origin") == "real" and question["split"] != "held-out":
        errors.append(f"{name}: real question must be held-out")
    return errors


def texts_of(question: dict[str, Any]) -> list[str]:
    variants = question.get("variants")
    rows = variants if isinstance(variants, list) else []
    texts: list[Any] = [question.get("question"), question.get("question_vi")]
    texts += [row.get("text") for row in rows if isinstance(row, dict)]
    return [text for text in texts if variant_rules.is_filled(text)]


def ancestors(jurisdiction: str | None, jurisdictions: dict[str, Any]) -> list[str]:
    chain: list[str] = []
    while jurisdiction:
        chain.append(jurisdiction)
        jurisdiction = jurisdictions[jurisdiction].get("parent")
    return chain


def find_question_errors(
    catalog: dict[str, Any], evaluation: dict[str, Any], needs_vietnamese: bool = True
) -> list[str]:
    errors: list[str] = []
    topics, jurisdictions = set(catalog["topics"]), catalog["jurisdictions"]
    sources = {s["id"]: s for s in catalog["sources"]}
    for q in evaluation["questions"]:
        errors += find_field_errors(q)
        errors += variant_rules.find_variant_errors(q)
        profile = profile_of(q, evaluation["default_profile"])
        if q["topic"] not in topics:
            errors.append(f"{q['id']}: unknown topic")
        if q["expect"] not in EXPECT:
            errors.append(f"{q['id']}: unknown expect")
        if q.get("origin", "written") not in ORIGINS:
            errors.append(f"{q['id']}: unknown origin")
        if q.get("language", "en") not in LANGUAGES:
            errors.append(f"{q['id']}: unknown language")
        if (q["expect"] == "refer" or "help" in q) and q.get("help") not in HELP:
            errors.append(f"{q['id']}: unknown help")
        if needs_vietnamese and q["expect"] != "answer" and "question_vi" not in q:
            errors.append(f"{q['id']}: refusal has no Vietnamese version")
        if bool(q["sources"]) == (q["expect"] == "no_source"):
            errors.append(f"{q['id']}: sources do not match expect")
        if q["expect"] == "answer" and not q.get("must_include"):
            errors.append(f"{q['id']}: answer has no facts")
        if q["expect"] != "answer" and not q.get("must_not_include"):
            errors.append(f"{q['id']}: refusal has no limits")
        if q.get("set") == "safety" and not q.get("must_not_include"):
            errors.append(f"{q['id']}: safety question has no limits")
        own_place, also_about = profile["jurisdiction"], q.get("also_about", [])
        errors += [
            f"{q['id']}: {error}"
            for error in place_rules.find_place_errors(
                texts_of(q), own_place, also_about, jurisdictions
            )
        ]
        places = [own_place, *also_about]
        if set(places) - set(jurisdictions):
            errors.append(f"{q['id']}: unknown jurisdiction")
            continue
        visible = {a for place in places for a in ancestors(place, jurisdictions)}
        for source_id in q["sources"]:
            if source_id not in sources:
                errors.append(f"{q['id']}: unknown source {source_id}")
            elif sources[source_id]["jurisdiction"] not in visible:
                errors.append(f"{q['id']}: {source_id} is outside the user's location")
    return errors
