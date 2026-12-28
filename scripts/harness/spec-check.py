import argparse
import re
import runpy
import sys
from pathlib import Path

SPEC_SECTIONS = (
    "Target",
    "Change",
    "Allowed files",
    "Constraints",
    "Evidence",
    "Business rule",
)
REPORT_SUBSECTIONS = (
    "Changed files",
    "Open items",
    "Evidence",
)
SPEC_STATUSES = ("READY",)
REPORT_STATUSES = (
    "DONE",
    "DONE_WITH_CONCERNS",
    "BLOCKED",
    "NEEDS_CONTEXT",
    "WAITING",
)

FENCE_OPEN_RE = re.compile(r"^[ \t]*(?:(?:[-*+]|\d+[.)])[ \t]+)*(`{3,}(?=[^`]*$)|~{3,})")
FENCE_CLOSE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})[ \t]*$")
H1_RE = re.compile(r"^ {0,3}#\s+")
H2_RE = re.compile(r"^ {0,3}##\s+(.+)$")
H3_RE = re.compile(r"^ {0,3}###\s+(.+)$")
STATUS_RE = re.compile(r"^ {0,3}\*\*Status:\*\*(?:\s+(.*))?$")
DISPATCH_RE = re.compile(r"^ {0,3}\*\*Dispatch:\*\*[ \t]+([A-Za-z0-9_-]+)[ \t]*$")
LEADING_BULLET_RE = re.compile(r"^(?:[-*+]\s+)+")
INLINE_MARKUP_RE = re.compile(r"[*_`]")
BUSINESS_RULE_RE = re.compile(r"^(yes|no)(?:$|[\s.,:;—–-])", re.IGNORECASE)
AMBIGUOUS_RULE_RE = re.compile(r"^(yes|no)\s*(?:/|\||\bor\b)\s*(yes|no)\b", re.IGNORECASE)
PLACEHOLDER_RULES = runpy.run_path(str(Path(__file__).with_name("spec-placeholder-rules.py")))


def iter_tagged_lines(text):
    fence_char = None
    fence_len = 0
    for line in text.splitlines():
        if fence_char is not None:
            close_match = FENCE_CLOSE_RE.match(line)
            if (
                close_match
                and close_match.group(1)[0] == fence_char
                and len(close_match.group(1)) >= fence_len
            ):
                fence_char = None
                fence_len = 0
                continue
            yield line, True
            continue
        match = FENCE_OPEN_RE.match(line)
        if match:
            fence_char = match.group(1)[0]
            fence_len = len(match.group(1))
            continue
        yield line, False


def parse_sections(tagged_lines, heading_re, stop_res):
    sections = {}
    current = None
    for line, in_fence in tagged_lines:
        if not in_fence:
            candidate = line.rstrip()
            heading_match = heading_re.match(candidate)
            if heading_match:
                current = heading_match.group(1).strip().lower()
                sections.setdefault(current, [])
                continue
            if any(pattern.match(candidate) for pattern in stop_res):
                current = None
                continue
        if current is not None:
            sections[current].append((line, in_fence))
    return sections


def has_section_content(body):
    return any(
        line.strip() and (in_fence or not STATUS_RE.match(line.rstrip())) for line, in_fence in body
    )


def is_valid_business_rule(body):
    first = next(
        (
            INLINE_MARKUP_RE.sub("", LEADING_BULLET_RE.sub("", line.strip())).strip()
            for line, in_fence in body
            if not in_fence and line.strip() and not STATUS_RE.match(line.rstrip())
        ),
        "",
    )
    if not first or AMBIGUOUS_RULE_RE.match(first):
        return False
    return bool(BUSINESS_RULE_RE.match(first))


def find_status_errors(tagged_lines, allowed_statuses):
    statuses = [
        match.group(1)
        for line, in_fence in tagged_lines
        if not in_fence and (match := STATUS_RE.match(line.rstrip()))
    ]
    if not statuses:
        return ["missing status: **Status:**"]
    if len(statuses) > 1:
        return ["multiple status lines: **Status:**"]
    value = (statuses[0] or "").strip()
    if value not in allowed_statuses:
        allowed = ", ".join(allowed_statuses)
        return [f"invalid status: {value or '<empty>'} (expected {allowed})"]
    return []


def find_spec_errors(text):
    tagged_lines = list(iter_tagged_lines(text))
    sections = parse_sections(tagged_lines, H2_RE, (H1_RE,))
    errors = list(PLACEHOLDER_RULES["find_placeholder_errors"](tagged_lines))
    for name in SPEC_SECTIONS:
        key = name.lower()
        if key not in sections:
            errors.append(f"missing section: ## {name}")
            continue
        body = sections[key]
        if not has_section_content(body):
            errors.append(f"empty section: ## {name}")
            continue
        if key == "business rule" and not is_valid_business_rule(body):
            errors.append("invalid section: ## Business rule (expected yes or no)")
    errors.extend(find_status_errors(tagged_lines, SPEC_STATUSES))
    return errors


def named_dispatches(text):
    lines = [line for line, in_fence in iter_tagged_lines(text) if not in_fence]
    return [match.group(1) for line in lines if (match := DISPATCH_RE.match(line))]


def find_report_errors(text):
    tagged_lines = list(iter_tagged_lines(text))
    h2_sections = parse_sections(tagged_lines, H2_RE, (H1_RE,))
    errors = []
    if "handoff" not in h2_sections:
        errors.append("missing section: ## Handoff")
    handoff_lines = h2_sections.get("handoff", [])
    subsections = parse_sections(handoff_lines, H3_RE, (H1_RE, H2_RE))
    for name in REPORT_SUBSECTIONS:
        key = name.lower()
        if key not in subsections:
            errors.append(f"missing subsection: ### {name}")
            continue
        if not has_section_content(subsections[key]):
            errors.append(f"empty subsection: ### {name}")
    if not named_dispatches(text):
        errors.append("missing dispatch: **Dispatch:**")
    errors.extend(find_status_errors(tagged_lines, REPORT_STATUSES))
    return errors


def read_document(path):
    try:
        return Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        print(f"missing file: {path}", file=sys.stderr)
        return None
    except OSError, UnicodeDecodeError:
        print(f"unreadable file: {path}", file=sys.stderr)
        return None


def parse_args(argv=None):
    parser = argparse.ArgumentParser(prog="spec-check.py")
    parser.add_argument("file")
    parser.add_argument("--kind", required=True, choices=("spec", "report"))
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    text = read_document(args.file)
    if text is None:
        return 2
    errors = find_spec_errors(text) if args.kind == "spec" else find_report_errors(text)
    if errors:
        print("\n".join(errors))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
