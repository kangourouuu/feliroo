import argparse
import json
import runpy
import subprocess  # nosec B404
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
measures = runpy.run_path(str(Path(__file__).with_name("pr-measures.py")))
MERGED_PRS = "repos/{owner}/{repo}/pulls?state=closed&base=develop&per_page=100"
MERGED_JQ = ".[] | select(.merged_at) | {number, mergedAt: .merged_at, body}"
VIEW_FIELDS = "headRefOid,additions,deletions,changedFiles,files,comments"


def read_gh(*args: str) -> str:
    result = subprocess.run(  # nosec B603, B607
        ["gh", *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if result.returncode:
        raise ValueError(f"gh {args[0]} {args[1]} failed: {result.stderr.strip()}")
    return result.stdout


def read_rows(first: int, last: float) -> list[dict]:
    listed = read_gh("api", MERGED_PRS, "--paginate", "--jq", MERGED_JQ)
    merged = [json.loads(line) for line in listed.split("\n") if line.strip()]
    views = {
        number: json.loads(read_gh("pr", "view", str(number), "--json", VIEW_FIELDS))
        for number in sorted(pr["number"] for pr in merged)
        if first <= number <= last
    }
    return measures["build_rows"](merged, views)


def positive_int(value: str) -> int:
    number = int(value)
    if number <= 0:
        raise ValueError
    return number


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="measure-prs.py")
    parser.add_argument("--from", dest="first", type=positive_int, default=1)
    parser.add_argument("--to", dest="last", type=positive_int, default=float("inf"))
    parser.add_argument("--json", action="store_true", help="print one raw row for each PR")
    args = parser.parse_args(argv)
    try:
        rows = read_rows(args.first, args.last)
    except (OSError, ValueError) as error:
        print(f"cannot measure: {error}", file=sys.stderr)
        return 1
    print(json.dumps(rows, indent=2) if args.json else measures["render"](rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
