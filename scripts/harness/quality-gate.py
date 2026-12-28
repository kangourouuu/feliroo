import argparse
import os
import runpy
import subprocess  # nosec B404
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

BASELINE = ".secrets.baseline"
CHECKS_SCRIPT = Path(__file__).resolve().with_name("quality-checks.py")
unchecked_code = runpy.run_path(str(CHECKS_SCRIPT.with_name("unchecked-code.py")))
secret_scan_scope = runpy.run_path(str(CHECKS_SCRIPT.with_name("secret-scan-scope.py")))
CODE_DIR: str = unchecked_code["CODE_DIR"]
FILE_CHECKS = ("line-limit", "names", "comments", "test-isolation")
LINK_CHECK = "symlinks"
LINK_DIRS = ("scripts", ".agents", ".claude")
TOOL_PYTHON = "3.14"
TOOL_VERSIONS = {
    "ruff": "0.17.7",
    "mypy": "2.4.1",
    "bandit": "1.9.4",
    "detect-secrets": "1.5.0",
}
OUTDATED_BASELINE_EXIT = 3
OUTDATED_BASELINE_HELP = (
    f"{BASELINE} needs a reviewed update in its own commit. Make it with: "
    f"detect-secrets scan --baseline {BASELINE}"
)
Runner = Callable[[list[str], Path, dict[str, str]], subprocess.CompletedProcess[str]]


def tool_command(tool: str, *args: str) -> list[str]:
    requirement = f"{tool}=={TOOL_VERSIONS[tool]}"
    return [
        "uv",
        "run",
        "--quiet",
        "--no-project",
        "--python",
        TOOL_PYTHON,
        "--with",
        requirement,
        "--",
        *args,
    ]


def environment_without_git() -> dict[str, str]:
    return {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}


def git(root: Path, *args: str, env: dict[str, str] | None = None) -> str:
    done = subprocess.run(  # nosec B603, B607
        ["git", *args], cwd=root, env=env, check=True, capture_output=True, text=True
    )
    return done.stdout


def list_changed_files(root: Path, quick: bool, base: str, head: str) -> list[str]:
    revisions = ["--cached", head] if quick else [git(root, "merge-base", base, head).strip(), head]
    names = git(root, "diff", "--name-only", "-z", "--diff-filter=d", *revisions, "--")
    return [name for name in names.split("\0") if name]


def list_tracked_files(root: Path, head: str) -> list[str]:
    names = git(root, "ls-tree", "-r", "-z", "--name-only", head)
    return [name for name in names.split("\0") if name]


def index_environment(root: Path, quick: bool, head: str, temp: Path) -> dict[str, str]:
    env = dict(os.environ)
    if not quick:
        env["GIT_INDEX_FILE"] = str(temp / "index")
        git(root, "read-tree", head, env=env)
    return env


def export_content(root: Path, temp: Path, env: dict[str, str]) -> Path:
    tree = temp / "tree"
    tree.mkdir()
    git(tree, "init", "--quiet", env=environment_without_git())
    git(root, "checkout-index", "--all", f"--prefix={tree}/", env=env)
    return tree


def list_index_entries(root: Path, env: dict[str, str]) -> dict[str, str]:
    listing = git(root, "ls-files", "-s", "-z", "--", *LINK_DIRS, env=env)
    return {entry.partition("\t")[2]: entry for entry in listing.split("\0") if entry}


def run_command(
    command: list[str], cwd: Path, env: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # nosec B603
        command, cwd=cwd, env=env, check=False, capture_output=True, text=True
    )


def run_check(name: str, command: list[str], tree: Path, temp: Path, runner: Runner) -> bool:
    env = environment_without_git() | {"PYTHONPYCACHEPREFIX": str(temp / "pycache")}
    try:
        done = runner(command, tree, env)
    except FileNotFoundError:
        print(f"{name}: FAIL (missing tool: {command[0]})")
        return False
    if done.returncode == 0:
        print(f"{name}: pass")
        return True
    print(f"{name}: FAIL (exit {done.returncode})")
    outdated_baseline = name == "secrets" and done.returncode == OUTDATED_BASELINE_EXIT
    print(OUTDATED_BASELINE_HELP if outdated_baseline else (done.stdout or done.stderr).strip())
    return False


def check_secrets(
    root: Path, head: str, files: list[str], tree: Path, temp: Path, runner: Runner
) -> bool:
    baseline = temp / "baseline.json"
    try:
        baseline.write_text(git(root, "show", f"{head}:{BASELINE}"), encoding="utf-8")
    except subprocess.CalledProcessError:
        print(f"secrets: FAIL (no {BASELINE} in the head commit)")
        return False
    hook = ("detect-secrets-hook", "--baseline", str(baseline), "--", *files)
    return run_check("secrets", tool_command("detect-secrets", *hook), tree, temp, runner)


def run_gate(root: Path, quick: bool, base: str, temp: Path, runner: Runner) -> bool:
    head = git(root, "rev-parse", "--verify", "HEAD").strip()
    changed = list_changed_files(root, quick, base, head)
    index = index_environment(root, quick, head, temp)
    tree = export_content(root, temp, index)
    print(f"checking {'staged files on' if quick else 'commit'} {head}")

    judged = changed if quick else list_tracked_files(root, head)
    linted = [name for name in judged if name.endswith(".py")]
    python = [n for n in changed if n.startswith(f"{CODE_DIR}/") and n.endswith(".py")]
    entries = list_index_entries(root, index)
    reviewed = [name for name in entries if not quick or name in changed]
    scripts = [n for n in reviewed if n.startswith(f"{CODE_DIR}/") and n.endswith(".py")]
    checks = [
        ("lint", linted, tool_command("ruff", "ruff", "check", "--no-cache", "--", *linted)),
        (
            "format",
            linted,
            tool_command("ruff", "ruff", "format", "--check", "--no-cache", "--", *linted),
        ),
    ]
    if not quick:
        bandit = ("bandit", "-q", "-x", "nothing//excluded", "--", *scripts)
        mypy = ("mypy", f"--cache-dir={os.devnull}", "--", *scripts)
        checks += [
            ("types", python, tool_command("mypy", *mypy)),
            ("build", python, [sys.executable, "-m", "compileall", "-q", CODE_DIR]),
            ("security", python, tool_command("bandit", *bandit)),
        ]

    links = [entries[name] for name in reviewed]
    script = [sys.executable, str(CHECKS_SCRIPT)]
    checks += [(check, scripts, [*script, check, *scripts]) for check in FILE_CHECKS]
    checks.append((LINK_CHECK, links, [*script, LINK_CHECK, *links]))

    results = [unchecked_code["report_unchecked_code"](judged)]
    for name, files, command in checks:
        if files:
            results.append(run_check(name, command, tree, temp, runner))
        else:
            print(f"{name}: not applicable")
    scanned = secret_scan_scope["files_to_scan_for_secrets"](changed)
    if scanned:
        results.append(check_secrets(root, head, scanned, tree, temp, runner))
    else:
        print("secrets: not applicable")
    return all(results)


def main(argv: list[str] | None = None, runner: Runner = run_command) -> int:
    parser = argparse.ArgumentParser(prog="quality-gate.py")
    parser.add_argument("--base", default="origin/develop", help="full mode only")
    parser.add_argument(
        "--quick", action="store_true", help="lint, format, secrets on staged files"
    )
    args = parser.parse_args(argv)
    try:
        root = Path(git(Path.cwd(), "rev-parse", "--show-toplevel").strip())
        with tempfile.TemporaryDirectory() as temp:
            passed = run_gate(root, args.quick, args.base, Path(temp), runner)
    except FileNotFoundError as error:
        print(f"missing tool: {error.filename}", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as error:
        print(f"{' '.join(error.cmd)} failed: {error.stderr.strip()}", file=sys.stderr)
        return 1
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
