import argparse
import json
import re
import runpy
import sys
from pathlib import Path
from typing import Any, NoReturn

HERE = Path(__file__).resolve().parent
TRUSTED: tuple[str, ...] = runpy.run_path(str(HERE / "review-checks.py"))["TRUSTED_ASSOCIATIONS"]
TBD_RE: re.Pattern[str] = runpy.run_path(str(HERE / "spec-placeholder-rules.py"))["TBD_RE"]
MALFORMED = "comments file is malformed"
SPEC_TEMPLATE = """**Status:** READY

## Target
- Repository: Feliroo (`kangourouuu/feliroo`), PR #{pr}
- Base commit: `{base}`
- Branch: `chore/rules-from-pr-{pr}`
- Goal: Extract repository rules from trusted `CHANGES NEEDED` comments on PR #{pr}.

## Change
1. Read copied comments oldest first; act on at most 5 findings per `Reviewed commit` (and 5 across comments without one), listing the rest as not read.
2. Run `rule-scope.py match --rules-dir .agents/rules` on cited paths, read matched files (or best-fit existing file), and add a new domain file only when one would reach 200 lines.
3. Per finding: `add` a bullet, `merge` a new example into a matching check, `drop` an exact duplicate, or `refuse` a one-off defect or owner decision.
4. Write each bullet as one `- ` line with `Why:`; keep every `.agents/rules/*.md` file at 20 bullets or fewer and 199 lines or fewer (split past 20 bullets).
5. Run Evidence checks; if a rule file changed, push `chore/rules-from-pr-{pr}` and open one PR into `develop` with `.github/pull_request_template.md` filled before writing `.agent-runs/report.md`.

{fence}
{batch}
{fence}

## Allowed files
- `.agents/rules/*.md`
- `.claude/rules/*.md`
- `.agent-runs/report.md`

## Constraints
- Edit only Allowed files; enforce 5 findings per commit, 20 bullets, and 199 lines.
- Open no PR if no rule changed; otherwise push `chore/rules-from-pr-{pr}` into `develop`.
- Write `.agent-runs/report.md` with `**Dispatch:**` and pass `spec-check.py --kind report`.

## Evidence
```sh
python3 scripts/harness/sync-agent-rules.py
python3 scripts/harness/sync-agent-rules.py --check
python3 scripts/harness/rule-scope.py check --rules-dir .agents/rules
python3 scripts/harness/spec-check.py .agent-runs/report.md --kind report
```

## Business rule
yes
"""


def fail(code: int, message: str) -> NoReturn:
    print(message, file=sys.stderr)
    sys.exit(code)


def load_selected_comments(path: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError, UnicodeDecodeError:
        fail(2, "cannot read comments file")
    except ValueError, RecursionError:
        fail(2, MALFORMED)
    comments = data.get("comments") if isinstance(data, dict) else None
    if not isinstance(comments, list) or any(
        not isinstance(c, dict)
        or not isinstance(c.get("body"), str)
        or not isinstance(c.get("createdAt", ""), str)
        for c in comments
    ):
        fail(2, MALFORMED)
    selected = [
        c
        for c in comments
        if c.get("authorAssociation") in TRUSTED
        and c["body"].split("\n", 1)[0].rstrip(" \t\r") == "CHANGES NEEDED"
    ]
    if not selected:
        fail(1, "no trusted CHANGES NEEDED comment")
    return sorted(selected, key=lambda c: c.get("createdAt", ""))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="rule-spec.py")
    p.add_argument("comments_file")
    p.add_argument("--pr", type=int, required=True)
    p.add_argument("--base-commit", required=True)
    p.add_argument("--output", "-o", default=None)
    args = p.parse_args(argv)
    base = args.base_commit.strip()
    bad = not base or any(c.isspace() for c in base) or "<" in base or ">" in base
    if args.pr <= 0 or bad or TBD_RE.search(base):
        fail(2, "invalid --pr or --base-commit")
    batch = "\n\n".join(c["body"] for c in load_selected_comments(Path(args.comments_file)))
    fence = "`" * max(4, max((len(r) for r in re.findall(r"`+", batch)), default=0) + 1)
    spec = SPEC_TEMPLATE.format(pr=args.pr, base=base, fence=fence, batch=batch)
    if (out_arg := args.output) is None:
        sys.stdout.write(spec)
        return 0
    if (out := Path(out_arg)).is_symlink():
        fail(2, f"refusing symlink output path: {out}")
    try:
        out.write_text(spec, encoding="utf-8")
    except OSError as error:
        fail(2, f"cannot write spec file: {error}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
