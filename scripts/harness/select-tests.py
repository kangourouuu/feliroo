import argparse
import ast
import sys
from collections.abc import Iterator
from pathlib import Path, PurePosixPath

CODE_DIR = ("scripts", "backend")
LOADERS = {"run_path", "spec_from_file_location", "SourceFileLoader", "joinpath"}
LONGEST_LINKING_LIST = 3
Links = dict[str, set[str]]


def is_test(path: str) -> bool:
    pure = PurePosixPath(path)
    return pure.match("test_*.py") and "fixtures" not in pure.parts


def imported_names(node: ast.AST) -> Iterator[str]:
    if isinstance(node, ast.Import | ast.ImportFrom):
        module = (node.module or "") if isinstance(node, ast.ImportFrom) else ""
        for name in (module, *(alias.name for alias in node.names)):
            yield name.rpartition(".")[2]


def named_scripts(node: ast.AST, is_path: bool = False, listed: bool = False) -> Iterator[str]:
    if isinstance(node, ast.List | ast.Tuple | ast.Set):
        listed = listed or len(node.elts) > LONGEST_LINKING_LIST
    elif not isinstance(node, ast.Constant | ast.JoinedStr | ast.Dict | ast.Starred):
        listed = False
    yield from imported_names(node)
    text = node.values[-1] if isinstance(node, ast.JoinedStr) and node.values else node
    if isinstance(text, ast.Constant) and isinstance(text.value, str) and not listed:
        _, slash, name = text.value.rpartition("/")
        if (slash and is_path) or (not slash and text is node):
            yield name
    paths = find_path_parts(node)
    for child in ast.iter_child_nodes(node):
        if not (isinstance(node, ast.JoinedStr) and isinstance(child, ast.Constant)):
            yield from named_scripts(child, is_path or child in paths, listed)


def find_path_parts(node: ast.AST) -> list[ast.AST]:
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return [node.right]
    if isinstance(node, ast.Call) and ast.unparse(node.func).rpartition(".")[2] in LOADERS:
        return [*node.args, *node.keywords]
    return []


def build_links(root: Path) -> Links:
    trees: dict[str, ast.AST] = {}
    for file in sorted(file for folder in CODE_DIR for file in (root / folder).rglob("*.py")):
        try:
            trees[file.relative_to(root).as_posix()] = ast.parse(file.read_bytes())
        except SyntaxError:
            continue
    paths: dict[str, set[str]] = {}
    for path in trees:
        for name in (PurePosixPath(path).name, PurePosixPath(path).stem):
            paths.setdefault(name, set()).add(path)
    return {
        path: {linked for name in named_scripts(tree) for linked in paths.get(name, ())}
        for path, tree in trees.items()
    }


def reaches(links: Links, start: str, script: str) -> bool:
    seen, waiting = {start}, [start]
    while waiting:
        found = links.get(waiting.pop(), set()) - seen
        seen |= found
        waiting += found
    return script in seen


def select_tests(links: Links, script: str) -> list[str]:
    tests = [path for path in links if is_test(path) and reaches(links, path, script)]
    return sorted(tests, key=lambda path: (script not in links[path], path))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="select-tests.py")
    parser.add_argument("script", nargs="+", help="path from the repository root")
    links = build_links(Path.cwd())
    for script in parser.parse_args(argv).script:
        print("\n".join(select_tests(links, script)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
