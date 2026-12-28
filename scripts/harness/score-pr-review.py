import argparse
import json
import re
import runpy
import subprocess  # nosec B404
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PR_FIELDS = "baseRefOid,headRefOid,comments"
CHECKS = runpy.run_path(f"{REPO_ROOT}/scripts/harness/review-checks.py")


def score_review(diff: str, pr: dict, head: str, repo_root: Path) -> dict:
    verdict = CHECKS["newest_verdict"](pr)
    errors = []
    first = verdict.splitlines()[0] if verdict.splitlines() else ""
    if first not in ("PASS", "CHANGES NEEDED"):
        errors.append("newest trusted verdict must begin with exact PASS or CHANGES NEEDED")
    if not CHECKS["has_reviewed_commit"](verdict, head):
        errors.append(f"the verdict must have an unindented Reviewed commit line naming {head}")
    codes = CHECKS["quality_gate_codes"](verdict)
    if first == "PASS" and codes != [0]:
        errors.append("PASS requires exactly one quality-gate.py exit code: 0")
    elif first == "CHANGES NEEDED" and (not codes or len(set(codes)) != 1):
        errors.append("CHANGES NEEDED requires one or more non-conflicting quality-gate.py codes")
    grouped = CHECKS["finding_locations"](CHECKS["finding_lines"](verdict))
    files = CHECKS["diff_locations"](diff)
    if first == "PASS" and any(grouped):
        errors.append("PASS findings must not cite file:line locations")
    elif first == "CHANGES NEEDED":
        primary_touched = False
        for group in grouped:
            for position, item in enumerate(group):
                valid, touched = CHECKS["check_location"](item, files, repo_root)
                primary_touched |= position == 0 and touched
                if not valid:
                    errors.append(f"finding location is not a valid file line: {item[0]}:{item[1]}")
        if not primary_touched:
            errors.append("no primary finding cites a valid line in a changed file")
    findings = [
        f"{p}:{start}" + (f"-{end}" if end != start else "")
        for group in grouped
        if group
        for p, start, end in group[:1]
    ]
    return {"passed": not errors, "errors": errors, "verdict": first, "findings": findings}


def save_case(
    case_dir: Path, diff: str, output: str, head: str, base: str | None, repo_root: Path = REPO_ROOT
) -> dict:
    pr = {"comments": [{"authorAssociation": "OWNER", "createdAt": "1", "body": output}]}
    result = score_review(diff, pr, head, repo_root)
    expected = {
        "findings": result["findings"],
        "reminder": "Draft only; confirm ground truth before committing to evals/reviewer/.",
    }
    if base:
        expected["base_oid"] = base
    case_dir.mkdir(parents=True, exist_ok=True)
    for name, text in (
        ("diff.patch", diff),
        ("output.md", output),
        ("expected.json", json.dumps(expected, indent=2) + "\n"),
    ):
        (case_dir / name).write_text(text, encoding="utf-8")
    return result


def validate_comments(comments: object) -> bool:
    return isinstance(comments, list) and all(
        isinstance(item, dict)
        and all(
            isinstance(item.get(key), str) for key in ("authorAssociation", "createdAt", "body")
        )
        for item in comments
    )


def read_gh(repo_root: Path, *args: str) -> str:
    result = subprocess.run(
        ["gh", *args], cwd=repo_root, capture_output=True, text=True, check=False
    )  # nosec B603, B607
    if result.returncode:
        raise ValueError(f"gh {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def read_live_pr(number: int, repo_root: Path = REPO_ROOT) -> tuple[str, dict, str, str]:
    data = json.loads(read_gh(repo_root, "pr", "view", str(number), "--json", PR_FIELDS))
    if not isinstance(data, dict) or not validate_comments(data.get("comments")):
        raise ValueError("gh pr view returned malformed PR data")
    head, base = str(data.get("headRefOid")), str(data.get("baseRefOid"))
    if not valid_oid(head) or not valid_oid(base):
        raise ValueError("gh pr view returned malformed base or head OID")
    diff = read_gh(repo_root, "pr", "diff", str(number))
    if not diff.startswith("diff --git ") or not CHECKS["diff_locations"](diff):
        raise ValueError("gh pr diff returned malformed diff data")
    return diff, data, head, base


def valid_oid(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-fA-F]{40}", value) is not None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="score-pr-review.py")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--pr", type=int)
    source.add_argument("--diff-file")
    parser.add_argument("--comments-file")
    parser.add_argument("--head-oid")
    parser.add_argument("--base-oid")
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--save", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.pr is not None:
            if args.pr <= 0:
                raise ValueError("pr must be greater than zero")
            diff, pr, head, base = read_live_pr(args.pr, args.repo_root)
        else:
            if not args.comments_file or not valid_oid(args.head_oid):
                raise ValueError(
                    "offline mode requires --comments-file and a full 40-character --head-oid"
                )
            diff = Path(args.diff_file).read_text(encoding="utf-8")
            comments = json.loads(Path(args.comments_file).read_text(encoding="utf-8"))
            if isinstance(comments, dict):
                comments = comments.get("comments")
            if not validate_comments(comments):
                raise ValueError("comments file must contain a JSON array or comments object")
            if args.base_oid and not valid_oid(args.base_oid):
                raise ValueError("--base-oid must be a full 40-character object ID")
            pr, head, base = {"comments": comments}, args.head_oid, args.base_oid or ""
        result = (
            save_case(args.save, diff, CHECKS["newest_verdict"](pr), head, base, args.repo_root)
            if args.save
            else score_review(diff, pr, head, args.repo_root)
        )
    except (OSError, TypeError, ValueError) as error:
        print(f"cannot score PR review: {error}", file=sys.stderr)
        return 1
    for message in result["errors"]:
        print(f"FAIL {message}")
    if result["passed"]:
        print(f"PASS {result['verdict']} review on {head}")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
