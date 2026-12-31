import re
import runpy
from pathlib import Path

OPUS, NEON = "Reviewer: claude-opus-5-6", "Reviewer: gemini-4-neon"
FALLBACK = "Fallback: Claude has no allowance"
COMMIT_RE = re.compile(r"\b[0-9a-fA-F]{40}\b")
FINDINGS_H2_RE = re.compile(r" {0,3}##[ \t]+Findings[ \t]*")
BACKTICK_RE = re.compile(r"`([^`]+)`")
PARSER = runpy.run_path(str(Path(__file__).with_name("finding-parser.py")))
visible_lines = PARSER["visible_lines"]
finding_lines, LOCATION_RE = PARSER["finding_lines"], PARSER["LOCATION_RE"]


def has_backticked_finding(rest: str) -> bool:
    for line in finding_lines(rest):
        for token in BACKTICK_RE.findall(line):
            if m := LOCATION_RE.fullmatch(token):
                s = int(m["start"])
                if s >= 1 and int(m["end"] or s) >= s:
                    return True
    return False


def check_verdict(verdict: str, head: str) -> tuple[bool, str]:
    lines = verdict.splitlines() if verdict else []
    if not lines:
        return False, "no verdict comment"
    first = lines[0]
    if first not in ("PASS", "CHANGES NEEDED"):
        return False, f"line 1 must be exact PASS or CHANGES NEEDED, got {first!r}"
    if len(lines) < 2 or lines[1] not in (OPUS, NEON):
        return False, f"line 2 must be '{OPUS}' or '{NEON}'"
    header_end = 3 if lines[1] == NEON else 2
    if lines[1] == NEON and (len(lines) < 3 or lines[2] != FALLBACK):
        return False, f"line 3 must be '{FALLBACK}' for gemini-4-neon"
    rest = "\n".join(lines[header_end:])
    tagged = visible_lines(rest)
    tag = "Reviewed commit"
    for ln, f in tagged:
        if not f and ln.startswith(tag) and COMMIT_RE.search(ln):
            break
        if lines[1] == OPUS and not f and ln.lstrip().lower().startswith("fallback:"):
            return False, "Fallback line is not allowed for claude-opus-5-6"
    commits = [x for x, f in tagged if not f and x.startswith(tag) and COMMIT_RE.search(x)]
    if not commits:
        return False, "missing a visible 'Reviewed commit' line with a 40-character commit hash"
    if first == "CHANGES NEEDED":
        if not any(not f and FINDINGS_H2_RE.fullmatch(ln) for ln, f in tagged):
            return False, "CHANGES NEEDED must include a '## Findings' heading"
        if not has_backticked_finding(rest):
            return False, "CHANGES NEEDED must list a finding with a backticked 'path:line'"
        return False, "the newest verdict is CHANGES NEEDED"
    if not COMMIT_RE.fullmatch(head) or not any(head in ln for ln in commits):
        return False, f"the newest PASS does not name the full head commit {head}"
    return True, f"PASS on {head}"


def check_legacy_verdict(verdict: str, head: str) -> tuple[bool, str]:
    if not verdict:
        return False, "no verdict comment"
    if verdict.strip().splitlines()[0].strip() != "PASS":
        return False, "the first line of the newest verdict is not exactly PASS"
    reviewed = [ln for ln in verdict.splitlines() if "reviewed commit" in ln.lower()]
    if head not in ("\n".join(reviewed) if reviewed else verdict):
        return False, f"the newest PASS does not name the full head commit {head}"
    return True, f"PASS on {head}"
