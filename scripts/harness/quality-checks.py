import ast
import re
import sys
import tokenize
from collections.abc import Callable, Iterator
from pathlib import Path, PurePath

Problem = tuple[str, int, str]
MAX_LINES = 199
KEBAB_CASE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*\.py")
SNAKE_CASE = re.compile(r"[a-z0-9]+(_[a-z0-9]+)*\.py")
DIRECTIVE = re.compile(r"#\s*(nosec\b|noqa\b|type:)")
SYMLINK_MODE = "120000"
EXTERNAL_TOOLS = {
    "uv",
    "gh",
    "orca",
    "bandit",
    "ruff",
    "mypy",
    "pip-audit",
    "detect-secrets-hook",
}
NETWORK_MODULES = ("socket", "ssl", "requests", "urllib.request", "http.client")
PROCESS_FUNCTIONS = {
    f"subprocess.{name}"
    for name in (
        "run",
        "call",
        "check_call",
        "check_output",
        "Popen",
        "getoutput",
        "getstatusoutput",
    )
}


def find_long_files(name: str) -> Iterator[Problem]:
    if "fixtures" in PurePath(name).parts:
        return
    with open(name, "rb") as file:
        count = sum(1 for _ in file)
    if count > MAX_LINES:
        yield name, MAX_LINES + 1, f"file has {count} lines; stay under {MAX_LINES + 1}"


def find_bad_names(name: str) -> Iterator[Problem]:
    path = PurePath(name)
    words = re.split(r"[-_]", path.stem)
    if path.match("test_*.py"):
        return
    if "test" in (words[0], words[-1]):
        yield name, 1, "name test files test_*.py so they are discovered"
    elif path.parts[0] == "backend":
        if not SNAKE_CASE.fullmatch(path.name):
            yield name, 1, "use snake_case"
    elif not KEBAB_CASE.fullmatch(path.name):
        yield name, 1, "use kebab-case"


def find_comments(name: str) -> Iterator[Problem]:
    with open(name, "rb") as file:
        for token in tokenize.tokenize(file.readline):
            line = token.start[0]
            shebang = token.start == (1, 0) and token.string.startswith("#!")
            comment = token.type == tokenize.COMMENT
            if comment and not shebang and not DIRECTIVE.match(token.string):
                yield name, line, "remove the comment; only tool directives are allowed"


def imported_names(tree: ast.AST) -> Iterator[tuple[int, str, str]]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.asname or alias.name, alias.name
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            for alias in node.names:
                yield node.lineno, alias.asname or alias.name, f"{node.module}.{alias.name}"


def started_program(call: ast.Call) -> str:
    named = [keyword.value for keyword in call.keywords if keyword.arg == "args"]
    command = next(iter([*call.args, *named]), None)
    while isinstance(command, ast.BinOp):
        command = command.left
    if isinstance(command, ast.List | ast.Tuple) and command.elts:
        command = command.elts[0]
    if isinstance(command, ast.Constant) and isinstance(command.value, str):
        return PurePath(command.value.partition(" ")[0]).name
    return ""


def find_external_use(name: str) -> Iterator[Problem]:
    if not PurePath(name).match("test_*.py"):
        return
    tree = ast.parse(Path(name).read_bytes())
    aliases = {}
    for line, local, imported in imported_names(tree):
        aliases[local] = imported
        for module in NETWORK_MODULES:
            if f"{imported}.".startswith(f"{module}."):
                yield name, line, f"test imports {module}; tests never use the network"
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            local, dot, attribute = ast.unparse(node.func).partition(".")
            function = f"{aliases.get(local, local)}{dot}{attribute}"
            tool = started_program(node)
            if function in PROCESS_FUNCTIONS and tool in EXTERNAL_TOOLS:
                yield name, node.lineno, f"test starts {tool}; use a fake runner"


def find_symlink(entry: str) -> Iterator[Problem]:
    details, _, name = entry.partition("\t")
    if details.startswith(f"{SYMLINK_MODE} "):
        yield name, 1, "replace the symlink with a regular file"


CHECKS: dict[str, Callable[[str], Iterator[Problem]]] = {
    "line-limit": find_long_files,
    "names": find_bad_names,
    "comments": find_comments,
    "test-isolation": find_external_use,
    "symlinks": find_symlink,
}


def find_problems(check: str, target: str) -> Iterator[Problem]:
    if check != "symlinks" and Path(target).is_symlink():
        return
    try:
        yield from CHECKS[check](target)
    except SyntaxError as error:
        yield target, error.lineno or 1, f"cannot parse the file: {error.msg}"
    except tokenize.TokenError as error:
        message, (line, _) = error.args
        yield target, line, f"cannot parse the file: {message}"


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in CHECKS:
        print(f"usage: quality-checks.py {{{','.join(CHECKS)}}} [target ...]", file=sys.stderr)
        return 2
    check, *targets = argv
    problems = [problem for target in targets for problem in find_problems(check, target)]
    for name, line, text in problems:
        print(f"{name}:{line}: {check}: {text}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
