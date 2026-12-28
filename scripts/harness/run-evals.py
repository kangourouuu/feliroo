import json
import re
import runpy
import sys
from collections.abc import Callable
from pathlib import Path

EVALS_DIR = Path(__file__).resolve().parents[2] / "evals"
finding_lines = runpy.run_path(str(Path(__file__).with_name("finding-parser.py")))["finding_lines"]
VERDICT_RE = re.compile(r"\A\W*(PASS|CHANGES NEEDED)\b")
LOCATION_RE = re.compile(r"`([^`\s:]+):(\d+)(?:-(\d+))?`")

CaseResult = tuple[bool, str]


def read_output(text: str) -> tuple[str, list[tuple[str, int, int]]]:
    verdict = VERDICT_RE.match(text)
    body = "\n".join(finding_lines(text))
    places = LOCATION_RE.findall(body)
    return (
        verdict[1] if verdict else "",
        [(name, int(first), int(last or first)) for name, first, last in places],
    )


def expected_findings(expected: dict[str, object]) -> list[tuple[str, int]]:
    if "findings" in expected:
        if "file" in expected or "line" in expected:
            raise ValueError("use either findings or file/line, not both")
        raw = expected["findings"]
        if not isinstance(raw, list) or not raw:
            raise ValueError("findings must be a non-empty list")
    else:
        raw = [expected]
    items: list[tuple[str, int]] = []
    for item in raw:
        if not isinstance(item, dict):
            raise TypeError("each finding must be a JSON object")
        name = item["file"]
        line = item["line"]
        if not isinstance(name, str) or not name:
            raise TypeError("finding file must be a non-empty string")
        if isinstance(line, bool) or not isinstance(line, int) or line < 1:
            raise TypeError("finding line must be a positive integer")
        items.append((name, line))
    return items


def score_reviewer_case(expected: object, output: str) -> CaseResult:
    if not isinstance(expected, dict):
        raise TypeError("expected must be a JSON object")
    wanted_verdict = expected["verdict"]
    if wanted_verdict not in ("PASS", "CHANGES NEEDED"):
        raise ValueError(f"unknown verdict: {wanted_verdict!r}")
    wanted = [] if wanted_verdict == "PASS" else expected_findings(expected)
    verdict, places = read_output(output)
    if verdict != wanted_verdict:
        return False, f"verdict is {verdict or 'missing'}, expected {wanted_verdict}"
    if verdict == "PASS":
        return (not places, "no findings" if not places else f"findings on a clean case: {places}")
    missing = [
        f"{file}:{line}"
        for file, line in wanted
        if not any(name == file and first <= line <= last for name, first, last in places)
    ]
    if not missing:
        joined = ", ".join(f"{file}:{line}" for file, line in wanted)
        return True, f"names {joined}"
    return False, f"does not name {', '.join(missing)}; named {places}"


def run_reviewer_case(folder: Path) -> CaseResult:
    expected = json.loads((folder / "expected.json").read_text(encoding="utf-8"))
    output = (folder / "output.md").read_text(encoding="utf-8")
    return score_reviewer_case(expected, output)


def run_set(folder: Path, run_case: Callable[[Path], CaseResult]) -> list[bool]:
    cases = sorted(path for path in folder.iterdir() if path.is_dir()) if folder.is_dir() else []
    if not cases:
        print(f"FAIL {folder.name}: no cases in {folder}")
        print(f"{folder.name}: 0 of 0 cases passed")
        return [False]
    results = []
    for case in cases:
        try:
            passed, detail = run_case(case)
        except (OSError, ValueError, KeyError, TypeError) as error:
            passed, detail = False, f"cannot run the case: {error}"
        print(f"{'PASS' if passed else 'FAIL'} {case.name}: {detail}")
        results.append(passed)
    print(f"{folder.name}: {sum(results)} of {len(results)} cases passed")
    return results


def main(argv: list[str] | None = None, root: Path = EVALS_DIR) -> int:
    if argv:
        print("usage: run-evals.py", file=sys.stderr)
        return 2
    extra_cases = runpy.run_path(str(Path(__file__).with_name("eval-sets.py")))
    results = []
    for name, run_case in (
        ("reviewer", run_reviewer_case),
        ("handoff", extra_cases["run_handoff_case"]),
        ("gates", extra_cases["run_gate_case"]),
    ):
        results.extend(run_set(root / name, run_case))
    print(f"{sum(results)} of {len(results)} cases passed across 3 sets")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
