import argparse
import json
import re
import runpy
import subprocess  # nosec B404
import sys
from collections.abc import Iterator
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
run_log_path = runpy.run_path(str(Path(__file__).with_name("run-log-path.py")))["run_log_path"]
TEMPLATE = REPO_ROOT / ".github" / "pull_request_template.md"
PR_FIELDS = (
    "number,title,body,baseRefName,headRefName,headRefOid,changedFiles,files,commits,comments,"
    "author"
)
approval_scope = runpy.run_path(str(Path(__file__).with_name("approval-scope.py")))
PROTECTED_PATHS = approval_scope["PROTECTED_PATHS"]
SUBJECT_RE = re.compile(r"\[(?:feature|bug|fix|chore)\] \S.*")
HEADING_RE = re.compile(r" {0,3}(#{1,6})(?:\s|$)")
LABEL_RE = re.compile(r"- \*\*[^*]+:\*\*")

GateResult = tuple[bool, str]
review_checks = runpy.run_path(f"{REPO_ROOT}/scripts/harness/review-checks.py")
visible_lines, newest_verdict = review_checks["visible_lines"], review_checks["newest_verdict"]
names_head, latest_checks = review_checks["names_head"], review_checks["latest_checks"]
approval_review = runpy.run_path(str(Path(__file__).with_name("github-approval-review.py")))
gate_reports = runpy.run_path(str(Path(__file__).with_name("merge-gate-reports.py")))
review_format = runpy.run_path(str(Path(__file__).with_name("review-comment-format.py")))
pr_provenance = runpy.run_path(str(Path(__file__).with_name("pr-provenance.py")))
pr_evidence = runpy.run_path(str(Path(__file__).with_name("pr-body-evidence.py")))
snapshot_gates = runpy.run_path(str(Path(__file__).with_name("merge-gate-snapshots.py")))
check_verdict = review_format["check_legacy_verdict"]


def check_subjects(pr: dict) -> GateResult:
    if not pr["commits"] or pr["commits"][-1]["oid"] != pr["headRefOid"]:
        return False, "the commit list does not end at the head commit"
    subjects = [pr["title"], *(commit["messageHeadline"] for commit in pr["commits"])]
    wrong = [subject for subject in subjects if not SUBJECT_RE.fullmatch(subject)]
    return not wrong, f"not '[type] Short description': {wrong}" if wrong else "format is correct"


def template_sections(text: str) -> Iterator[tuple[str, str, str]]:
    heading = label = ""
    for line, in_fence in visible_lines(text):
        content = line.strip()
        if not in_fence and (match := HEADING_RE.match(line)):
            heading = content if len(match[1]) <= 2 else heading
            label = content = ""
        elif not in_fence and (match := LABEL_RE.match(line)):
            label, content = match.group(), line[match.end() :].strip()
        yield heading, label, content


def check_template(body: str, template: str) -> GateResult:
    expected = list(template_sections(template))
    instructions = {content for _, _, content in expected}
    filled: set[tuple[str, str]] = set()
    for heading, label, content in template_sections(body):
        if content not in instructions and re.search(r"\w", content):
            filled.update({(heading, ""), (heading, label)})
    required = {(heading, label) for heading, label, _ in expected}
    empty = [(label or heading).strip("#-*: ") for heading, label in required - filled]
    return not empty, f"missing or empty: {sorted(empty)}" if empty else "every section is filled"


def check_checks(checks: list[dict]) -> GateResult:
    if not checks:
        return False, "no checks reported"
    waiting = [check for check in checks if check["bucket"] not in ("pass", "skipping")]
    return not waiting, f"not green: {waiting}" if waiting else f"{len(checks)} checks are green"


def check_quality_gate(checks: list[dict]) -> GateResult:
    harness = [check for check in checks if check.get("name") == "harness-checks"]
    if not harness:
        return False, "missing harness-checks CI check"
    ok = all(check.get("bucket") == "pass" for check in harness)
    return ok, "harness-checks passed" if ok else f"harness-checks is not passing: {harness}"


def check_approval(pr: dict, reviews: list[dict]) -> GateResult:
    notes = approval_scope["approval_notes"](pr) + snapshot_gates["snapshot_approval_notes"](pr)
    if not notes:
        return True, "no guardrail or dependency path changed, no approval needed"
    approved, reason = approval_review["decide_approval"](pr, reviews)
    return approved, "; ".join([reason, *notes])


def check_reports(pr: dict, run_log: list[dict]) -> GateResult:
    numbered = {entry.get("dispatch") for entry in run_log if entry.get("pr") is not None}
    dispatches = {
        entry.get("dispatch")
        for entry in run_log
        if entry.get("pr") == pr["number"]
        or (entry.get("dispatch") not in numbered and entry.get("branch") == pr["headRefName"])
    }
    if not dispatches:
        return False, "no dispatch record for this PR; record-run.py writes one for each worker"
    return gate_reports["check_latest_records"](run_log, dispatches, pr["number"])


def evaluate_gates(facts: dict) -> dict[str, GateResult]:
    pr, run_log, checks = facts["pr"], facts["run_log"], latest_checks(facts["checks"])
    review = review_format["check_verdict"](newest_verdict(pr), pr["headRefOid"])
    merges, base_ref = facts.get("merges_cleanly", True), pr["baseRefName"]
    clean = f"{'merges cleanly into' if merges else 'conflicts with'} origin/develop"
    base = (merges, clean) if base_ref == "develop" else (False, f"base is {base_ref}")
    prov = pr_provenance["check_provenance"](pr, facts.get("lookup_pr"), facts.get("cited_prs"))
    return {
        "review verdict": review,
        "base branch": base,
        "title and commits": check_subjects(pr),
        "PR template": check_template(pr["body"], facts["template"]),
        "checks": check_checks(checks),
        "quality gate": check_quality_gate(checks),
        "user approval": check_approval(pr, facts["reviews"]),
        "worker reports": check_reports(pr, run_log),
        "provenance": prov,
        "pr evidence": pr_evidence["check_evidence"](pr, checks),
        "evaluation": snapshot_gates["check_evaluation"](pr, facts.get("evaluation")),
    }


def read_gh(*args: str) -> str:
    result = subprocess.run(  # nosec B603, B607
        ["gh", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=False
    )
    if args[1] == "checks" and "no checks reported" in result.stderr:
        return "[]"
    if result.returncode != 0 and not (args[1] == "checks" and result.stdout.strip()):
        raise ValueError(f"gh {args[0]} {args[1]} failed: {result.stderr.strip()}")
    return result.stdout


def read_pr(number: int) -> dict:
    pr = json.loads(read_gh("pr", "view", str(number), "--json", PR_FIELDS))
    renamed = any(file.get("changeType") == "RENAMED" for file in pr["files"])
    if renamed or len(pr["files"]) < pr["changedFiles"]:
        endpoint = f"repos/{{owner}}/{{repo}}/pulls/{number}/files"
        old_paths = ".[].previous_filename // empty"
        pr["previousPaths"] = read_gh("api", endpoint, "--paginate", "--jq", old_paths).splitlines()
    pr["inlineScriptPaths"] = approval_scope["inline_script_paths"](number, read_gh)
    return pr


def read_reviews(number: int) -> list[dict]:
    endpoint = f"repos/kangourouuu/feliroo/pulls/{number}/reviews"
    return approval_review["parse_reviews"](read_gh("api", endpoint, "--paginate"))


def read_run_log(path: Path) -> list[dict]:
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    entries = [json.loads(line) for line in lines if line.strip()]
    if not all(isinstance(entry, dict) for entry in entries):
        raise ValueError(f"run log has a line that is not an object: {path}")
    return entries


def merges_cleanly(head: str) -> bool:
    cmd = ["git", "merge-tree", "--write-tree", "origin/develop", head]
    done = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, check=False)  # nosec B603
    return done.returncode == 0


def main(argv: list[str] | None = None, run_log: Path | None = None) -> int:
    parser = argparse.ArgumentParser(prog="check-merge-gates.py")
    parser.add_argument("pr", type=int)
    number = parser.parse_args(argv).pr
    if number <= 0:
        parser.error("pr must be greater than zero")
    try:
        pr = read_pr(number)
        checks_json = read_gh("pr", "checks", str(number), "--json", "name,bucket,link")
        facts = {
            "pr": pr,
            "checks": json.loads(checks_json),
            "reviews": read_reviews(number),
            "cited_prs": pr_provenance["read_cited_prs"](pr, read_gh),
            "run_log": read_run_log(run_log or run_log_path()),
            "template": TEMPLATE.read_text(encoding="utf-8"),
            "merges_cleanly": pr["baseRefName"] == "develop" and merges_cleanly(pr["headRefOid"]),
            "evaluation": snapshot_gates["load_eval"](pr, REPO_ROOT),
        }
    except (OSError, ValueError) as error:
        print(f"cannot check the merge gates: {error}", file=sys.stderr)
        return 1
    results = evaluate_gates(facts)
    for position, (name, (passed, detail)) in enumerate(results.items(), start=1):
        print(f"{'PASS' if passed else 'FAIL'} {position}. {name}: {detail}")
    return 0 if all(passed for passed, _ in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
