import json

OWNER_LOGIN = "kangourouuu"
GateResult = tuple[bool, str]


def parse_reviews(text: str) -> list[dict]:
    decoder = json.JSONDecoder()
    reviews: list[dict] = []
    position = 0
    while position < len(text):
        if text[position].isspace():
            position += 1
            continue
        page, position = decoder.raw_decode(text, position)
        if not isinstance(page, list) or not all(isinstance(item, dict) for item in page):
            raise ValueError("the reviews response is not a list of objects")
        reviews.extend(page)
    return reviews


def decide_approval(pr: dict, reviews: list[dict]) -> GateResult:
    author = (pr.get("author") or {}).get("login")
    if author == OWNER_LOGIN:
        return False, f"the PR author is {OWNER_LOGIN}, so the owner cannot approve it"
    owned = [review for review in reviews if (review.get("user") or {}).get("login") == OWNER_LOGIN]
    if not owned:
        return False, f"no review by {OWNER_LOGIN} on GitHub"
    newest = owned[-1]
    if newest.get("commit_id") != pr["headRefOid"]:
        commit = newest.get("commit_id")
        return False, f"the newest review by {OWNER_LOGIN} is on {commit}, not the head"
    if newest.get("state") != "APPROVED":
        return False, f"the newest review by {OWNER_LOGIN} on the head is {newest.get('state')}"
    return True, f"{OWNER_LOGIN} approved the head on GitHub"
