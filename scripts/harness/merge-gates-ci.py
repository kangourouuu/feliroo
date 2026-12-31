import argparse
import json
import runpy
import sys
from pathlib import Path

gate = runpy.run_path(str(Path(__file__).with_name("check-merge-gates.py")))
CI_CHECK_NAME = "merge-gates"
NOT_CHECKED = "not checked in CI: the run log stays on the orchestrator's machine"
NOT_CHECKED_EVALUATION = "not checked in CI: the evaluation gate runs in the local merge gate"
WAITING_DETAILS = {
    "review verdict": ("no verdict comment",),
    "user approval": (f"no review by {gate['approval_review']['OWNER_LOGIN']} on GitHub",),
}


def without_own_check(checks: list[dict]) -> list[dict]:
    return [check for check in checks if check["name"] != CI_CHECK_NAME]


def ci_results(results: dict) -> dict:
    return {
        **results,
        "worker reports": (True, NOT_CHECKED),
        "evaluation": (True, NOT_CHECKED_EVALUATION),
    }


def waits_on(name: str, detail: str) -> bool:
    return any(detail.startswith(prefix) for prefix in WAITING_DETAILS.get(name, ()))


def is_waiting(results: dict) -> bool:
    return all(passed or waits_on(name, detail) for name, (passed, detail) in results.items())


def status(name: str, passed: bool, detail: str) -> str:
    if passed:
        return "PASS"
    return "WAITING" if waits_on(name, detail) else "FAIL"


def merges_on_github(number: int) -> bool:
    mergeable = json.loads(gate["read_gh"]("pr", "view", str(number), "--json", "mergeable"))
    return mergeable["mergeable"] == "MERGEABLE"


def build_facts(number: int) -> dict:
    pr = gate["read_pr"](number)
    checks = json.loads(gate["read_gh"]("pr", "checks", str(number), "--json", "name,bucket,link"))
    return {
        "pr": pr,
        "checks": without_own_check(checks),
        "reviews": gate["read_reviews"](number),
        "cited_prs": gate["pr_provenance"]["read_cited_prs"](pr, gate["read_gh"]),
        "run_log": [],
        "template": gate["TEMPLATE"].read_text(encoding="utf-8"),
        "merges_cleanly": pr["baseRefName"] == "develop" and merges_on_github(number),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="merge-gates-ci.py")
    parser.add_argument("pr", type=int)
    number = parser.parse_args(argv).pr
    if number <= 0:
        parser.error("pr must be greater than zero")
    try:
        facts = build_facts(number)
    except (OSError, ValueError) as error:
        print(f"cannot check the merge gates: {error}", file=sys.stderr)
        return 1
    results = ci_results(gate["evaluate_gates"](facts))
    for position, (name, (passed, detail)) in enumerate(results.items(), start=1):
        print(f"{status(name, passed, detail)} {position}. {name}: {detail}")
    return 0 if is_waiting(results) else 1


if __name__ == "__main__":
    sys.exit(main())
