import re
import unicodedata
from typing import Any

OTHER_PLACES = r"(?<!\w)(west sacramento|elk grove village|san jose del cabo)(?!\w)"
COUNTY_WORDS = r"(?<!\w)(quận hạt|quận|hạt)(?!\w)"


def plain(text: str) -> str:
    letters = unicodedata.normalize("NFD", text).casefold()
    return " ".join("".join(c for c in letters if not unicodedata.combining(c)).split())


def names_place(text: str, name: str) -> bool:
    accented = " ".join(unicodedata.normalize("NFC", text).casefold().split())
    searched = re.sub(OTHER_PLACES, " ", plain(re.sub(COUNTY_WORDS, "county of", accented)))
    pattern = rf"(?<!\w)(?<!county of )(?<!quan hat ){re.escape(plain(name))}(?!\w)(?! county)"
    return re.search(pattern, searched) is not None


def find_place_errors(
    texts: list[str], own_place: str, also_about: list[str], jurisdictions: dict[str, Any]
) -> list[str]:
    errors = []
    for place in also_about:
        if place not in jurisdictions:
            continue
        name = jurisdictions[place]["name"]
        if jurisdictions[place]["level"] != "city":
            errors.append(f"also_about {name} is not a city")
        elif not texts or not all(names_place(text, name) for text in texts):
            errors.append(f"text does not name {name}")
    for place, details in jurisdictions.items():
        if details["level"] != "city" or place in (own_place, *also_about):
            continue
        if any(names_place(text, details["name"]) for text in texts):
            errors.append(f"text names {details['name']}, but also_about does not list it")
    return errors
