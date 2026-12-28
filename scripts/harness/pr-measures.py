import re
import runpy
from collections import Counter
from pathlib import Path


def load(name: str) -> dict:
    return runpy.run_path(str(Path(__file__).with_name(name)))


gates = load("check-merge-gates.py")
is_protected = load("approval-scope.py")["is_protected"]
tiers = load("pick-review-tier.py")
TRUSTED = gates["review_checks"]["TRUSTED_ASSOCIATIONS"]
CLASSES = ("guardrail", "plans", "product docs and data", "product code")
SIZES = ("up to 100 lines", "101 to 400 lines", "over 400 lines")
LABELS = {"corrects": "Corrects a defect from PR", "reverts": "Reverts PR"}
LINE_RE = re.compile(rf" {{0,3}}- \*\*({'|'.join(LABELS.values())}):\*\*(.*)")
VALUE_RE = re.compile(r"(?i:none)|#\d+(?:\s*,\s*#\d+)*")
NUMBER_RE = re.compile(r"#(\d+)")
NESTED_ITEM_RE = re.compile(r"\s+(?:[-*+]|\d+[.)])\s")
CHANGES_RE = re.compile(
    r"""[^\w>"'`“‘]*(?:Verdict[\s*_]*:[\s*_`]*)?CHANGES NEEDED\b""", re.IGNORECASE
)
HEADER = (
    "group",
    "PRs",
    "first pass",
    "reworked",
    "rounds",
    "no approval",
    "escaped",
    "reverted",
    "clean in a row",
)


def change_class(pr: dict) -> str:
    paths = [file["path"] for file in pr["files"]]
    renamed = any(file.get("changeType") == "RENAMED" for file in pr["files"])
    if renamed or len(paths) < pr["changedFiles"] or any(map(is_protected, paths)):
        return "guardrail"
    if paths and all(path.startswith("plans/") for path in paths):
        return "plans"
    lines = pr["additions"] + pr["deletions"]
    tier = tiers["pick_review_tier"]("pr", "claude", lines, paths, business_rule=False).get("tier")
    return "product docs and data" if tier == tiers["SMALL"] else "product code"


def label_values(number: int, body: str) -> dict[str, list[str]]:
    values: dict[str, list[str]] = {label: [] for label in LABELS.values()}
    label = value = ""
    parted = False
    for line, fenced in gates["visible_lines"](body):
        if not fenced and (match := LINE_RE.fullmatch(line.rstrip())):
            label, value, parted = match[1], match[2].strip(), False
            if value:
                values[label].append(value)
        elif not fenced and (gates["HEADING_RE"].match(line) or gates["LABEL_RE"].match(line)):
            label = ""
        elif not line.strip():
            parted = bool(value)
        elif label and re.search(r"\w", line):
            if parted and not (NESTED_ITEM_RE.match(line) and NUMBER_RE.search(line)):
                label = ""
            elif not value or NUMBER_RE.search(line):
                text = line.strip()
                raise ValueError(f"PR #{number}: text below '{label}' is not read: {text!r}")
    return values


def named_prs(number: int, body: str) -> dict[str, list[int] | None]:
    values = label_values(number, body)
    named: dict[str, list[int] | None] = {}
    for key, label in LABELS.items():
        for value in values[label]:
            if not VALUE_RE.fullmatch(value):
                expected = "none or #<number>, separated by commas"
                raise ValueError(f"PR #{number}: '{label}' must be {expected}: {value!r}")
        found = [int(cause) for value in values[label] for cause in NUMBER_RE.findall(value)]
        if number in found:
            raise ValueError(f"PR #{number} names itself in '{label}'")
        named[key] = found if values[label] else None
    return named


def measure(pr: dict, view: dict) -> dict:
    before = [c for c in view["comments"] if c["createdAt"] < pr["mergedAt"]]
    refusals = [
        c["authorAssociation"] in TRUSTED and bool(CHANGES_RE.match(c["body"])) for c in before
    ]
    rounds = sum(refusals)
    read = [c | {"body": "CHANGES NEEDED"} if no else c for c, no in zip(before, refusals)]
    verdict = gates["newest_verdict"]({"comments": read})
    approved = gates["check_verdict"](verdict, view["headRefOid"])[0]
    lines = view["additions"] + view["deletions"]
    return {
        "number": pr["number"],
        "merged_at": pr["mergedAt"],
        "class": change_class(view),
        "lines": lines,
        "size": SIZES[(lines > 100) + (lines > 400)],
        "rounds": rounds,
        "approved": approved,
        "first_pass": approved and not rounds,
    }


def check_causes(merged: list[dict], named: dict) -> None:
    merged_at = {pr["number"]: pr["mergedAt"] for pr in merged}
    for number, records in named.items():
        for key, causes in records.items():
            for cause in causes or []:
                if merged_at.get(cause, merged_at[number]) >= merged_at[number]:
                    raise ValueError(
                        f"PR #{number} names #{cause} in '{LABELS[key]}', "
                        "which is not an earlier merged pull request"
                    )


def build_rows(merged: list[dict], views: dict[int, dict]) -> list[dict]:
    named = {pr["number"]: named_prs(pr["number"], pr["body"] or "") for pr in merged}
    check_causes(merged, named)
    rows = []
    for pr in sorted(merged, key=lambda item: item["number"]):
        if (number := pr["number"]) not in views:
            continue
        row = measure(pr, views[number]) | named[number]
        later = [other["number"] for other in merged if other["mergedAt"] > pr["mergedAt"]]
        row["later"] = len(later)
        for key, column in (("corrects", "corrected_by"), ("reverts", "reverted_by")):
            row[column] = sorted(n for n in later if number in (named[n][key] or []))
            row[f"later_without_{key}"] = sum(named[n][key] is None for n in later)
        failed = not row["approved"] or row["corrected_by"] or row["reverted_by"]
        unrecorded = None in named[number].values()
        row["clean"] = "no" if failed else "not recorded" if unrecorded else "yes"
        rows.append(row)
    return rows


def known_count(rows: list[dict], column: str, key: str) -> str:
    named = sum(bool(row[column]) for row in rows)
    oldest = min(rows, key=lambda row: row["merged_at"], default={})
    missing = oldest.get(f"later_without_{key}", 0)
    if not missing:
        return str(named)
    if not named and missing == oldest["later"]:
        return "not recorded"
    return f"{named} ({missing} not recorded)"


def clean_in_a_row(rows: list[dict]) -> int:
    count = 0
    for row in sorted(rows, key=lambda item: item["merged_at"], reverse=True):
        if row["clean"] != "yes":
            break
        count += 1
    return count


def summarize_group(name: str, rows: list[dict], streak: int | str) -> dict:
    total, first = len(rows), sum(row["first_pass"] for row in rows)
    return {
        "group": name,
        "prs": total,
        "first_pass": f"{first}/{total}" + (f" ({first / total:.0%})" if total else ""),
        "reworked": sum(row["rounds"] > 0 for row in rows),
        "rounds": sum(row["rounds"] for row in rows),
        "unapproved": sum(not row["approved"] for row in rows),
        "escaped": known_count(rows, "corrected_by", "corrects"),
        "reverted": known_count(rows, "reverted_by", "reverts"),
        "clean": streak,
    }


def summarize(rows: list[dict]) -> list[dict]:
    groups = [summarize_group("all", rows, "-")]
    for size in SIZES:
        groups.append(summarize_group(size, [r for r in rows if r["size"] == size], "-"))
    for name in CLASSES:
        members = [row for row in rows if row["class"] == name]
        groups.append(summarize_group(name, members, clean_in_a_row(members)))
    return groups


def render(rows: list[dict]) -> str:
    table = [HEADER, *([str(value) for value in group.values()] for group in summarize(rows))]
    widths = [max(map(len, column)) for column in zip(*table)]
    lines = ["  ".join(map(str.ljust, cells, widths)).rstrip() for cells in table]
    unapproved = ", ".join(f"#{row['number']}" for row in rows if not row["approved"])
    most = Counter({row["number"]: row["rounds"] for row in rows if row["rounds"]}).most_common(3)
    rounds = ", ".join(f"#{number} {count}" for number, count in most)
    lines += [
        "",
        f"Merged without approval by review: {unapproved or 'none'}",
        f"Most CHANGES NEEDED rounds: {rounds or 'none'}",
    ]
    return "\n".join(lines)
