import re
import runpy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES_PATH = ROOT / "data" / "sources.yaml"
ENTRY = re.compile(r"([a-z0-9-]+):\s*\{([^}]*)\}")
names_place = runpy.run_path(str(ROOT / "scripts" / "check-named-places.py"))["names_place"]


def load_jurisdictions(path: Path = SOURCES_PATH) -> dict[str, dict[str, str]]:
    text = path.read_text(encoding="utf-8")
    block = text.partition("\njurisdictions:")[2].partition("\nsources:")[0]
    return {
        place: dict(field.strip().split(": ", 1) for field in body.split(","))
        for place, body in ENTRY.findall(block)
    }


def chain(city_id: str, places: dict[str, dict[str, str]]) -> list[str]:
    if places.get(city_id, {}).get("level") != "city":
        raise ValueError(f"not a supported city: {city_id}")
    found = []
    current = city_id
    while current:
        found.append(current)
        current = places[current].get("parent", "")
    return found


def named_cities(question: str, places: dict[str, dict[str, str]]) -> list[str]:
    return [
        place
        for place, details in places.items()
        if details["level"] == "city" and names_place(question, details["name"])
    ]


def search_jurisdictions(
    home_id: str, question: str, places: dict[str, dict[str, str]]
) -> list[str]:
    found = chain(home_id, places)
    for city in named_cities(question, places):
        found += [place for place in chain(city, places) if place not in found]
    return found
