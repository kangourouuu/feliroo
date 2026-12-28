def is_official(source):
    return source.get("official", True) is not False


def find_source_errors(sources):
    errors = []
    for source in sources:
        name = source["id"]
        if "official" in source and not isinstance(source["official"], bool):
            errors.append(f"{name}: official must be true or false")
        phrase = source.get("must_contain")
        if is_official(source) and not (isinstance(phrase, str) and phrase.strip()):
            errors.append(f"{name}: official source has no must_contain")
        if "refresh" in source and source["refresh"] != "manual":
            errors.append(f"{name}: refresh must be manual")
    return errors


def find_reference_errors(sources, questions):
    references = {s["id"] for s in sources if not is_official(s)}
    return [
        f"{q['id']}: {source_id} is a reference, not an official source"
        for q in questions
        for source_id in q["sources"]
        if source_id in references
    ]


def find_unused_sources(sources, questions):
    used = {source_id for q in questions for source_id in q["sources"]}
    return sorted(s["id"] for s in sources if is_official(s) and s["id"] not in used)


def find_snapshot_errors(filenames, sources):
    allowed = {"status.json"} | {f"{s['id']}.md" for s in sources if is_official(s)}
    msg = "does not belong to an official source"
    return [f"snapshots/{name}: {msg}" for name in sorted(filenames) if name not in allowed]
