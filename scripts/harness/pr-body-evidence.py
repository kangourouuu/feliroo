import argparse
import json
import re
import runpy
import subprocess  # nosec B404
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

RC = runpy.run_path(str(Path(__file__).with_name("review-checks.py")))
visible_lines, latest_checks, check_run_id = (
    RC[k] for k in ("visible_lines", "latest_checks", "check_run_id")
)
FULL_HASH_RE = re.compile(r"[0-9a-fA-F]{40}")
HEAD_LABEL_RE = re.compile(r"^ {0,3}(- \*\*Head commit:\*\*|(?:- )?Head commit:)(.*)$")
BACKTICK_HASH_RE = re.compile(r"^`([0-9a-fA-F]{40})`(?=\s|[.,;:]|$)")
PUBLIC_RUNS_RE = re.compile(
    r"^( {0,3}(?:[-*+]\s+)?(?:\*\*)?Public GitHub Actions runs on\b.*?\b`?)"
    r"[0-9a-fA-F]{7,40}(`?(?:[^\w]|$).*)$"
)
H12_RE = re.compile(r"^ {0,3}(#{1,2})(?:[ \t]+(.+?))?\s*$")
FENCE_OPEN_RE = re.compile(r"^[ \t]*(?:(?:[-*+]|\d+[.)])[ \t]+)*(`{3,}(?=[^`]*$)|~{3,})")
FENCE_CLOSE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})[ \t]*$")
TEST_CMD_RE = re.compile(r"\b(?:python3|pytest|unittest)\b")
EVIDENCE_CHECKS = ("harness-checks", "code-evidence")
GateResult = tuple[bool, str]


def validate_inputs(pr: object, checks: object) -> tuple[str, str, list[dict[str, Any]]]:
    if not isinstance(pr, dict):
        raise TypeError("PR payload must be a JSON object")
    body, head = pr.get("body"), pr.get("headRefOid")
    if not isinstance(body, str):
        raise TypeError("PR body must be a string")
    if not isinstance(head, str):
        raise TypeError("PR headRefOid must be a string")
    if not FULL_HASH_RE.fullmatch(head):
        raise ValueError("PR headRefOid must be a 40-character commit hash")
    if not isinstance(checks, list) or not all(isinstance(item, dict) for item in checks):
        raise TypeError("checks must be a list of objects")
    return body, head, checks


def missing_run_evidence(
    visible_text: str, checks: list[dict[str, Any]]
) -> list[tuple[str, int, str]]:
    seen, missing = set(), []
    for check in latest_checks(checks):
        name, run_id = check.get("name"), check_run_id(check)
        if name in EVIDENCE_CHECKS and run_id is not None and (name, run_id) not in seen:
            seen.add((name, run_id))
            if not re.search(rf"(?<!\d){run_id}(?!\d)", visible_text):
                link = check.get("link")
                missing.append((name, run_id, link if isinstance(link, str) else ""))
    return missing


def check_evidence(pr: object, checks: object) -> GateResult:
    try:
        body, head, check_rows = validate_inputs(pr, checks)
    except (TypeError, ValueError) as error:
        return False, str(error)
    tagged = visible_lines(body)
    saw_head = has_proof = in_proof = False
    proof: list[str] = []
    for line, fenced in tagged:
        if not fenced and (h := H12_RE.match(line)):
            is_h2 = h[1] == "##" and (h[2] or "").strip().lower() == "proof it works"
            in_proof = not in_proof and not has_proof and is_h2
            has_proof = has_proof or in_proof
        elif in_proof:
            proof.append(line)
        if fenced or not (match := HEAD_LABEL_RE.match(line)):
            continue
        saw_head, rest = True, match[2].strip()
        if not BACKTICK_HASH_RE.match(rest):
            return False, f"Head commit line must use a backticked 40-char hash: {line.strip()!r}"
        if wrong := [h for h in FULL_HASH_RE.findall(rest) if h.lower() != head.lower()]:
            return False, f"Head commit line names {wrong[0]}, expected {head}"
    if not saw_head:
        return False, "missing Head commit line in PR body"
    if not has_proof:
        return False, "missing '## Proof it works' section"
    if not any(TEST_CMD_RE.search(line) for line in proof):
        return False, "missing test command (python3, pytest, or unittest) in '## Proof it works'"
    if missing := missing_run_evidence("\n".join(x for x, _ in tagged), check_rows):
        joined = ", ".join(f"{name} ({run_id})" for name, run_id, _ in missing)
        return False, f"missing current CI run ID in PR body: {joined}"
    return True, f"verified head {head[:7]} and current PR evidence"


def tag_body_lines(lines: list[str]) -> Iterator[tuple[str, bool]]:
    fence, in_comment = None, False
    for line in lines:
        if in_comment:
            in_comment = "-->" not in line
            yield line, False
        elif fence is not None:
            close = FENCE_CLOSE_RE.match(line)
            if close and close[1][0] == fence[0] and len(close[1]) >= fence[1]:
                fence = None
            yield line, False
        elif opened := FENCE_OPEN_RE.match(line):
            fence = (opened[1][0], len(opened[1]))
            yield line, False
        elif "<!--" in line:
            in_comment = "-->" not in line.split("<!--", 1)[1]
            yield line, not line.strip().startswith("<!--")
        else:
            yield line, True


def refresh_body(body: object, head: object, checks: object) -> str:
    text, oid, check_rows = validate_inputs({"body": body, "headRefOid": head}, checks)
    sep = "\r\n" if "\r\n" in text else "\n"
    updated: list[str] = []
    saw_head, proof_last, in_proof = False, None, False
    for line, active in tag_body_lines(text.splitlines()):
        if active and (match := HEAD_LABEL_RE.match(line)):
            line, saw_head = f"{match[1]} `{oid}`", True
        elif active and (runs := PUBLIC_RUNS_RE.match(line)):
            line = f"{runs[1]}{oid}{runs[2]}"
        elif active and (h := H12_RE.match(line)):
            is_h2 = h[1] == "##" and (h[2] or "").strip().lower() == "proof it works"
            in_proof = proof_last is None and is_h2
            if in_proof:
                proof_last = len(updated)
        updated.append(line)
        if in_proof and line.strip():
            proof_last = len(updated) - 1
    vis = "\n".join(x for x, _ in visible_lines("\n".join(updated)))
    missing = missing_run_evidence(vis, check_rows)
    adds = ([] if saw_head else [f"Head commit: `{oid}`"]) + [
        f"- `{n}`: run {r}" + (f" ({lnk})" if lnk else "") for n, r, lnk in missing
    ]
    if adds:
        if proof_last is not None:
            updated[proof_last + 1 : proof_last + 1] = ["", *adds]
        else:
            while updated and not updated[-1].strip():
                updated.pop()
            block = ["## Proof it works", "", *adds] if missing else adds
            updated.extend([*([""] if updated else []), *block])
    trailing = sep if text.endswith(("\n", "\r")) or (adds and updated) else ""
    return sep.join(updated) + trailing


def read_gh(*args: str, stdin_text: str | None = None) -> str:
    done = subprocess.run(  # nosec B603, B607
        ["gh", *args], input=stdin_text, capture_output=True, text=True, check=False
    )
    if len(args) > 1 and args[1] == "checks" and "no checks reported" in done.stderr:
        return "[]"
    if done.returncode != 0 and not (len(args) > 1 and args[1] == "checks" and done.stdout.strip()):
        raise ValueError(f"gh {' '.join(args[:2])} failed: {done.stderr.strip()}")
    return done.stdout


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="pr-body-evidence.py")
    p.add_argument("command", choices=("check", "update"))
    p.add_argument("pr", type=int)
    p.add_argument("--apply", action="store_true")
    args = p.parse_args(argv)
    if args.pr <= 0:
        p.error("pr must be greater than zero")
    try:
        pr = json.loads(read_gh("pr", "view", str(args.pr), "--json", "body,headRefOid"))
        checks = json.loads(read_gh("pr", "checks", str(args.pr), "--json", "name,bucket,link"))
        if args.command == "check":
            ok, detail = check_evidence(pr, checks)
            print(f"{'PASS' if ok else 'FAIL'}: {detail}")
            return 0 if ok else 1
        refreshed = refresh_body(pr.get("body"), pr.get("headRefOid"), checks)
        if args.apply:
            read_gh("pr", "edit", str(args.pr), "--body-file", "-", stdin_text=refreshed)
        else:
            print(refreshed, end="")
    except (OSError, TypeError, ValueError, json.JSONDecodeError) as error:
        print(f"pr-body-evidence failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
