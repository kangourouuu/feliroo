import json
import runpy
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SPEC_CHECK = runpy.run_path(str(REPO_ROOT / "scripts/harness/spec-check.py"))
GATE_CHECKS = runpy.run_path(str(REPO_ROOT / "scripts/harness/check-merge-gates.py"))


def read_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def run_handoff_case(folder: Path) -> tuple[bool, str]:
    expected = read_json(folder / "expected.json")
    if not isinstance(expected, dict):
        raise TypeError("expected must be a JSON object")
    kind, accept = expected["kind"], expected["accept"]
    if kind not in ("spec", "report"):
        raise ValueError(f"unknown handoff kind: {kind!r}")
    if type(accept) is not bool:
        raise TypeError("accept must be a boolean")
    text = (folder / "input.md").read_text(encoding="utf-8")
    errors = (
        SPEC_CHECK["find_spec_errors"](text)
        if kind == "spec"
        else SPEC_CHECK["find_report_errors"](text)
    )
    accepted = not errors
    detail = f"{kind} {'accepted' if accepted else 'rejected'}"
    if errors:
        detail += ": " + "; ".join(errors)
    return accepted == accept, detail


def read_gate_base(folder: Path) -> dict:
    config = read_json(folder.parent / "base.json")
    if not isinstance(config, dict):
        raise TypeError("gate base must be a JSON object")
    source = REPO_ROOT / config["facts_dir"]
    return {
        "pr": read_json(source / "pr-view.json"),
        "checks": read_json(source / "pr-checks.json"),
        "reviews": read_json(source / "reviews.json"),
        "run_log": [
            json.loads(line)
            for line in (source / "run-log.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ],
        "template": (REPO_ROOT / config["template"]).read_text(encoding="utf-8"),
    }


def run_gate_case(folder: Path) -> tuple[bool, str]:
    expected = read_json(folder / "expected.json")
    overrides = read_json(folder / "facts.json")
    if not isinstance(expected, dict) or not isinstance(overrides, dict):
        raise TypeError("gate expected and facts must be JSON objects")
    wanted = expected["failed"]
    rule = expected["rule"]
    if not isinstance(wanted, list):
        raise TypeError("failed must be a list of gate numbers")
    if len(set(wanted)) != len(wanted):
        raise ValueError("failed gate numbers must be unique")
    if not isinstance(rule, str) or not rule.strip():
        raise ValueError("rule must be a non-empty string")
    facts = read_gate_base(folder)
    if "pr" in overrides:
        if not isinstance(overrides["pr"], dict):
            raise TypeError("pr override must be a JSON object")
        facts["pr"].update(overrides["pr"])
    for name in ("checks", "reviews", "run_log", "template"):
        if name in overrides:
            facts[name] = overrides[name]
    results = GATE_CHECKS["evaluate_gates"](facts)
    gate_count = len(results)
    if any(type(number) is not int or number < 1 or number > gate_count for number in wanted):
        raise ValueError(f"failed must contain gate numbers from 1 through {gate_count}")
    failed = [number for number, (passed, _) in enumerate(results.values(), start=1) if not passed]
    return failed == wanted, f"{rule}; failed gates {failed}, expected {wanted}"
