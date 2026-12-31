import argparse
import json
import posixpath
import re
import runpy
import sys
from pathlib import Path, PurePosixPath

SMALL = "Small"
NORMAL = "Normal"
HIGH_TRUST = "High trust"
MAX_SMALL_OR_NORMAL_LINES = 400

REVIEWERS = {
    (SMALL, "antigravity"): ("claude", "claude-opus-5-6"),
    (SMALL, "claude"): ("claude", "claude-opus-5-6"),
    (NORMAL, "antigravity"): ("claude", "claude-opus-5-6"),
    (NORMAL, "claude"): ("claude", "claude-opus-5-6"),
    (HIGH_TRUST, "antigravity"): ("claude", "claude-opus-5-6"),
    (HIGH_TRUST, "claude"): ("claude", "claude-opus-5-6"),
}

HIGH_TRUST_WORD = re.compile(
    r"(?P<quote>quotes?)|(?P<number>numbers?)|(?P<city>cit(?:y|ies))|(?P<county>count(?:y|ies))"
    r"|(?P<security>\w*securit(?:y|ies))|(?P<auth>o?auths?|authent\w*|authoriz\w*|authoris\w*)"
    r"|(?P<jurisdiction>jurisdictions?)|(?P<passage>passages?)|(?P<verify>verify)"
)
PROTECTED_PATHS = runpy.run_path(str(Path(__file__).with_name("protected-paths.py")))
GUARDED_HARNESS_PATHS = frozenset(
    f"scripts/harness/{name}".lower() for name in PROTECTED_PATHS["GUARDED_HARNESS"]
)
HIGH_TRUST_EXACT_FILES = (
    ".claude/settings.json",
    ".agents/hooks.json",
)
HIGH_TRUST_DIRS = (
    "agent-config/agy-plugin",
    ".github/workflows",
    "data/snapshots",
)
NON_DOC_PREFIXES = (
    ".github/",
    ".claude/",
    ".agents/",
    "agent-config/",
)
DOC_EXTENSIONS = frozenset({".md", ".txt", ".rst"})
DATA_EXTENSIONS = frozenset(
    {
        ".csv",
        ".htm",
        ".html",
        ".json",
        ".jsonl",
        ".md",
        ".tsv",
        ".txt",
        ".xml",
        ".yaml",
        ".yml",
    }
)


def normalize_path(raw_path: str) -> str:
    cleaned = raw_path.strip().replace("\\", "/")
    if not cleaned:
        return ""
    normalized = posixpath.normpath(cleaned).lstrip("/")
    return "" if normalized == "." else normalized


def high_trust_reason(path: str) -> str | None:
    lowered = normalize_path(path).lower()
    for word in re.split(r"[\W\d_]+", lowered):
        match = HIGH_TRUST_WORD.fullmatch(word)
        if match is not None:
            return f"path contains high-trust keyword '{match.lastgroup}': {path}"
    if lowered in GUARDED_HARNESS_PATHS or lowered in HIGH_TRUST_EXACT_FILES:
        return f"high-trust path: {path}"
    for directory in HIGH_TRUST_DIRS:
        if lowered == directory or lowered.startswith(f"{directory}/"):
            return f"high-trust path: {path}"
    return None


def is_snapshot_path(path: str) -> bool:
    return normalize_path(path).lower().startswith("data/snapshots/")


def is_doc_or_data_path(path: str) -> bool:
    lowered = normalize_path(path).lower()
    if any(lowered.startswith(prefix) for prefix in NON_DOC_PREFIXES):
        return False
    suffix = PurePosixPath(lowered).suffix
    if lowered.startswith("data/"):
        return suffix in DATA_EXTENSIONS
    return suffix in DOC_EXTENSIONS


def build_result(tier: str, author: str, reason: str) -> dict[str, str]:
    reviewer_agent, reviewer_model = REVIEWERS[(tier, author)]
    return {
        "tier": tier,
        "reviewer_agent": reviewer_agent,
        "reviewer_model": reviewer_model,
        "reason": reason,
    }


def pick_review_tier(
    stage: str,
    author: str,
    lines: int | None = None,
    files: list[str] | None = None,
    business_rule: bool = True,
) -> dict[str, str]:
    if stage == "plan":
        return build_result(NORMAL, author, "plan stage always uses Normal tier")

    if lines is None or lines < 0:
        raise ValueError("lines must be a non-negative integer for pr stage")
    changed_files = [path for path in (files or []) if normalize_path(path)]
    snapshot_only = bool(changed_files) and all(is_snapshot_path(path) for path in changed_files)
    if lines > MAX_SMALL_OR_NORMAL_LINES and not snapshot_only:
        return {
            "action": "split",
            "reason": (
                f"PR has {lines} changed lines, more than {MAX_SMALL_OR_NORMAL_LINES}; "
                "split it into smaller PRs"
            ),
        }

    for path in changed_files:
        reason = high_trust_reason(path)
        if reason is not None:
            return build_result(HIGH_TRUST, author, reason)

    if not business_rule and changed_files and all(is_doc_or_data_path(p) for p in changed_files):
        return build_result(
            SMALL,
            author,
            "docs or data only within 400 lines and no business rule",
        )

    if business_rule:
        reason = "business rule change requires at least Normal tier"
    else:
        reason = "change includes code, CI, or config files"
    return build_result(NORMAL, author, reason)


def parse_file_list(raw_files: list[str]) -> list[str]:
    parsed: list[str] = []
    for entry in raw_files:
        for line in entry.splitlines():
            for item in line.split(","):
                stripped = item.strip()
                if normalize_path(stripped):
                    parsed.append(stripped)
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pick-review-tier.py")
    parser.add_argument("--stage", required=True, choices=("plan", "pr"))
    parser.add_argument("--author", required=True, choices=("antigravity", "claude"))
    parser.add_argument("--lines", type=int, default=None)
    parser.add_argument("--files", nargs="+", action="extend", default=[])
    parser.add_argument("--business-rule", choices=("yes", "no"), default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.lines is not None and args.lines < 0:
        parser.error("--lines must be a non-negative integer")
    files = parse_file_list(args.files)
    if args.stage == "pr":
        if args.lines is None:
            parser.error("--lines is required when --stage is pr")
        if not files:
            parser.error("--files must include at least one file when --stage is pr")
    business_rule = args.business_rule != "no"
    result = pick_review_tier(
        stage=args.stage,
        author=args.author,
        lines=args.lines,
        files=files,
        business_rule=business_rule,
    )
    print(json.dumps(result))
    return 1 if result.get("action") == "split" else 0


if __name__ == "__main__":
    sys.exit(main())
