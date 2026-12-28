import html
import importlib
import json
import re
import subprocess  # nosec B404
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import yaml

rules = importlib.import_module("check-source-rules")
question_rules = importlib.import_module("check-question-rules")
planted_rules = importlib.import_module("check-planted-passages")
conversation_rules = importlib.import_module("check-conversations")
DATA = Path(__file__).resolve().parent.parent / "data"
USER_AGENT = "feliroo-source-check/0.1"
ACCESS = {"auto", "blocked"}
KINDS = {"guidance", "regulation", "statute", "directory"}
INLINE = re.compile(r"(?i)</?(a|abbr|b|em|i|small|span|strong|u)\b")
HIDDEN = r"<(script|style)\b.*?</\1\s*>|<!--.*?-->"
MARKUP = re.compile(rf"""(?is){HIDDEN}|<[a-z/!?]("[^"]*"|'[^']*'|[^'">])*>""")


def find_errors(catalog, evaluation):
    errors = []
    topics, jurisdictions = set(catalog["topics"]), catalog["jurisdictions"]
    sources = {s["id"]: s for s in catalog["sources"]}
    questions = evaluation["questions"]
    for name, rows in (("source", catalog["sources"]), ("question", questions)):
        errors += [
            f"duplicate {name} id: {i}" for i, n in Counter(r["id"] for r in rows).items() if n > 1
        ]
    errors += [
        f"duplicate url: {u}"
        for u, n in Counter(s["url"] for s in sources.values()).items()
        if n > 1
    ]

    errors += rules.find_source_errors(catalog["sources"])
    errors += rules.find_reference_errors(catalog["sources"], questions)

    for s in sources.values():
        if s["jurisdiction"] not in jurisdictions:
            errors.append(f"{s['id']}: unknown jurisdiction")
        if s["access"] not in ACCESS:
            errors.append(f"{s['id']}: unknown access")
        if s["kind"] not in KINDS:
            errors.append(f"{s['id']}: unknown kind")
        if not s["topics"] or set(s["topics"]) - topics:
            errors.append(f"{s['id']}: bad topics")
        if not s["url"].startswith("https://"):
            errors.append(f"{s['id']}: url is not https")

    errors += question_rules.find_question_errors(catalog, evaluation)
    return errors


def needs_reading(source):
    return source["access"] == "blocked" and "archive_copy" not in source


def curl(url, *extra):
    command = ["curl", "-sLg", "--compressed", "--max-time", "30", "--retry", "4", "-A", USER_AGENT]
    command += [*extra, url]
    done = subprocess.run(command, check=False, capture_output=True, text=True)  # nosec B603
    if done.returncode == 23:
        sys.exit(f"check failed: curl could not write the reply for {url}")
    return done.stdout


def readable(text):
    text = html.unescape(MARKUP.sub(lambda tag: "" if INLINE.match(tag[0]) else " ", text))
    return " ".join(re.sub(r"\]\([^)]*\)|[*_\\\[\]]", "", text).casefold().split())


def find_refusal(source, status, final_url, body):
    if status != "200":
        return f"HTTP {status}"
    if final_url.removesuffix("/") != source.get("fetch_url", source["url"]).removesuffix("/"):
        return f"moved to {final_url}"
    on_page = readable(source.get("must_contain", "")) in readable(body)
    return None if on_page else "phrase not on the page"


def access_from_response(source, status, final_url, body):
    return "blocked" if find_refusal(source, status, final_url, body) else "auto"


def find_access_changes(sources):
    titles = json.loads(curl("https://www.ecfr.gov/api/versioner/v1/titles.json"))["titles"]
    ecfr_date = min(t["up_to_date_as_of"] for t in titles if t["number"] in (8, 20))

    def check(source):
        url = source.get("fetch_url", source["url"]).replace("{ecfr_date}", ecfr_date)
        with tempfile.NamedTemporaryFile(
            "r", encoding="utf-8", errors="replace", delete_on_close=False
        ) as page:
            written = curl(url, "-o", page.name, "-w", "%{http_code} %{url_effective}")
            reply = (source | {"fetch_url": url}, *written.split(" ", 1), page.read())
        as_recorded = access_from_response(*reply) == source["access"]
        got = find_refusal(*reply) or "HTTP 200"
        return None if as_recorded else f"{source['id']}: expected {source['access']}, got {got}"

    with ThreadPoolExecutor(6) as pool:
        return [change for change in pool.map(check, sources) if change]


def main():
    catalog = yaml.safe_load((DATA / "sources.yaml").read_text(encoding="utf-8"))
    evaluation = yaml.safe_load((DATA / "eval-questions.yaml").read_text(encoding="utf-8"))
    path = DATA / "eval-conversations.yaml"
    talks = yaml.safe_load(path.read_text("utf-8"))["conversations"] if path.exists() else []
    errors = find_errors(catalog, evaluation)
    planted_path = DATA / "eval-planted-passages.yaml"
    if planted_path.exists():
        planted = yaml.safe_load(planted_path.read_text(encoding="utf-8"))
        questions = evaluation["questions"]
        errors += planted_rules.find_passage_errors(catalog["sources"], questions, planted)
    errors += conversation_rules.find_conversation_errors(catalog, evaluation, talks)
    if (snap := DATA / "snapshots").exists():
        errors += rules.find_snapshot_errors([p.name for p in snap.iterdir()], catalog["sources"])
        errors += rules.find_snapshot_text_errors(snap, catalog["sources"])
    if errors:
        sys.exit("\n".join(errors))

    sources, questions = {s["id"]: s for s in catalog["sources"]}, evaluation["questions"]
    turns = conversation_rules.turns_of(talks)
    asked = questions + turns
    print(f"{len(sources)} sources", dict(Counter(s["access"] for s in sources.values())))
    print(f"{len(questions)} questions", dict(Counter(q["expect"] for q in questions)))
    in_vietnamese = sum("question_vi" in q or q.get("language") == "vi" for q in questions)
    print(
        f"{in_vietnamese} asked in Vietnamese,",
        sum(q.get("origin") == "real" for q in questions),
        "from real people",
    )
    print("by topic", dict(Counter(q["topic"] for q in questions)))
    print("by set", dict(Counter(q.get("set", "core") for q in questions)))
    print("by split", dict(Counter(q["split"] for q in questions)))
    profiles = [question_rules.profile_of(q, evaluation["default_profile"]) for q in questions]
    print("by city", dict(Counter(p["jurisdiction"] for p in profiles)))
    kinds = Counter(v["kind"] for q in questions for v in q.get("variants", []))
    print("variants by kind", dict(kinds))
    print(f"{len(talks)} conversations, {len(turns)} turns")
    print("unused sources:", rules.find_unused_sources(catalog["sources"], asked) or "none")
    unread = [
        q
        for q in asked
        if q["expect"] == "answer" and any(needs_reading(sources[i]) for i in q["sources"])
    ]
    print(f"\nfacts nobody has read on the page or an archive copy ({len(unread)}):")
    for q in unread:
        print(f"\n{q['id']}: {q['question']}")
        print("\n".join(f"  [ ] {fact}" for fact in q["must_include"]))
        print(
            "\n".join(f"  {sources[i]['url']}" for i in q["sources"] if needs_reading(sources[i]))
        )
    print()
    due = [s["id"] for s in sources.values() if s.get("recheck_on", date.max) <= date.today()]
    due += [q["id"] for q in asked if q.get("changes_on", date.max) <= date.today()]
    print("due for recheck today:", due or "none")

    if "--urls" in sys.argv:
        changes = find_access_changes(sources.values())
        if changes:
            sys.exit("\n".join(changes))
        print("all urls behave as recorded")


if __name__ == "__main__":
    main()
