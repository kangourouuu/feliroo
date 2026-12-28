import runpy
from pathlib import Path
from typing import Any

guard_path = runpy.run_path(str(Path(__file__).with_name("hook-file-guards.py")))["guard_path"]
READ_ONLY = {"status", "log", "show", "blame", "ls-files"}


def is_output_option(arg: str) -> bool:
    name = arg.partition("=")[0]
    return name.startswith(("-o", "--output")) or (len(name) > 3 and "--output".startswith(name))


def output_indexes(args: list[str]) -> set[int]:
    found: set[int] = set()
    for index, arg in enumerate(args):
        if is_output_option(arg):
            found.add(index)
            if "=" not in arg and index + 1 < len(args):
                found.add(index + 1)
    return found


def guard_git_paths(action: str, args: list[str], dynamic: list[bool] | None, step: Any) -> None:
    reads_only = action in READ_ONLY or (action == "diff" and not output_indexes(args))
    indexes = output_indexes(args) if reads_only else set(range(len(args)))
    if not reads_only:
        for arg in args:
            if arg.startswith(":"):
                raise ValueError(f"agents do not use git pathspec magic in {arg}; name the path")
    flags = dynamic if dynamic is not None and len(dynamic) == len(args) else [False] * len(args)
    removes = action != "add"
    for index in sorted(indexes):
        arg = args[index]
        for candidate in {arg, arg.partition("=")[2], arg.removeprefix("-o")} - {""}:
            for dir_cwd in step.cwds or (step.cwd,):
                guard_path(candidate, dir_cwd, removes=removes, dynamic=flags[index])
