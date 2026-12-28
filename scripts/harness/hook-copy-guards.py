import posixpath
import re
from pathlib import PurePath
from typing import Any

Operands = list[tuple[str, bool]]
VALUE_LETTERS = {"cp": "S", "mv": "S", "ln": "S", "install": "Smog"}


def option_letters(arg: str) -> str:
    return arg[1:] if arg.startswith("-") and not arg.startswith("--") else ""


def read_target_option(program: str, arg: str) -> tuple[bool, str | None]:
    letters = VALUE_LETTERS.get(program)
    if letters is None:
        return False, None
    name, equals, value = arg.partition("=")
    if len(name) > 2 and "--target-directory".startswith(name):
        return True, value if equals else None
    group = re.match(rf"-[^-{letters}]*?t(.*)", arg, re.DOTALL)
    return bool(group), (group[1] or None) if group else None


def parse_copy_args(
    program: str, args: list[str], arg_dynamic: list[bool]
) -> tuple[Operands, Operands]:
    dyn = arg_dynamic if len(arg_dynamic) == len(args) else [False] * len(args)
    operands, dirs, after_sep, index = [], [], False, 0
    while index < len(args):
        arg, is_dyn = args[index], dyn[index]
        is_target, value = (False, None) if after_sep else read_target_option(program, arg)
        if not after_sep and arg == "--":
            after_sep = True
        elif is_target and value is not None:
            dirs.append((value, is_dyn))
        elif is_target and index + 1 < len(args):
            dirs.append((args[index + 1], dyn[index + 1]))
            index += arg in ("-t", "--target-directory")
        elif after_sep or not arg.startswith("-"):
            operands.append((arg, is_dyn))
        index += 1
    return operands, dirs


def copier_targets(program: str, args: list[str], arg_dynamic: list[bool]) -> Operands:
    operands, dirs = parse_copy_args(program, args, arg_dynamic)
    dests = [*dirs, *(operands[1:] if len(operands) > 1 else operands)]
    copies = [
        (posixpath.join(dest, PurePath(src).name), dest_dyn or src_dyn)
        for dest, dest_dyn in dests
        for src, src_dyn in [*operands, *dirs]
    ]
    return [*copies, *dests]


def copy_sources(program: str, args: list[str], arg_dynamic: list[bool]) -> Operands:
    operands, dirs = parse_copy_args(program, args, arg_dynamic)
    if dirs:
        return operands
    return operands[:-1] if len(operands) > 1 else []


def is_recursive(program: str, args: list[str]) -> bool:
    if program == "rsync":
        return True
    letters = {letter for arg in args for letter in option_letters(arg)}
    if program == "install" and ("d" in letters or "--directory" in args):
        return True
    return bool(letters & set("rRa")) or "--recursive" in args or "--archive" in args


def is_hard_link(program: str, args: list[str]) -> bool:
    if program not in ("cp", "install"):
        return False
    return any(arg == "--link" or "l" in option_letters(arg) for arg in args)


def is_symbolic_link(program: str, args: list[str]) -> bool:
    if program == "ln":
        return True
    return program == "cp" and any(
        arg == "--symbolic-link" or "s" in option_letters(arg) for arg in args
    )


def link_sources(program: str, args: list[str], arg_dynamic: list[bool]) -> Operands:
    operands, dirs = parse_copy_args(program, args, arg_dynamic)
    if dirs:
        return operands
    return operands[:-1] or operands


def guard_copies(
    program: str, args: list[str], arg_dynamic: list[bool], cwds: tuple[str, ...], guard_path: Any
) -> None:
    recursive = is_recursive(program, args)
    for target, is_dyn in copier_targets(program, args, arg_dynamic):
        for dir_cwd in cwds:
            guard_path(target, dir_cwd, removes=recursive, dynamic=is_dyn)
    if is_symbolic_link(program, args):
        for source, is_dyn in link_sources(program, args, arg_dynamic):
            for dir_cwd in cwds:
                guard_path(source, dir_cwd, removes=True, dynamic=is_dyn, links=True)
        return
    moves_source = program == "rsync" and "--remove-source-files" in args
    if not (moves_source or is_hard_link(program, args)):
        return
    for source, is_dyn in copy_sources(program, args, arg_dynamic):
        for dir_cwd in cwds:
            guard_path(source, dir_cwd, removes=moves_source or recursive, dynamic=is_dyn)
