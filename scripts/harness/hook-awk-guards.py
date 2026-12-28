import re
import runpy
from pathlib import Path
from typing import Any

state = runpy.run_path(str(Path(__file__).with_name("hook-command-state.py")))
FD_PATH = state["FD_PATH"]
SHELL_ARG_UNSAFE = state["SHELL_ARG_UNSAFE"]
normalize_script_path = state["normalize_script_path"]
awk_runs_command = runpy.run_path(str(Path(__file__).with_name("hook-awk-syntax.py")))[
    "awk_runs_command"
]
PATH_IN_CODE = re.compile(r"[\w./~-]+")
AWK_ASSIGN_RE = re.compile(r"[A-Za-z_]\w*=")


def guard_stdin_path(program: str, target: str, stdin: str | None, cwds: tuple[str, ...]) -> None:
    for dir_cwd in cwds:
        normalized = normalize_script_path(target, dir_cwd)
        if normalized in ("/dev/stdin", "/dev/fd/0", "/proc/self/fd/0"):
            if stdin is None:
                raise ValueError(f"cannot read {program} code from piped or missing stdin")
        elif FD_PATH.fullmatch(normalized):
            raise ValueError(f"cannot read {program} code from {normalized}")


def check_awk_script_file(
    program: str, val: str, is_dyn: bool, stdin: str | None, cwds: tuple[str, ...]
) -> None:
    if is_dyn or SHELL_ARG_UNSAFE.search(val):
        raise ValueError(f"cannot read {program} argument {val}")
    if val == "-":
        if stdin is None:
            raise ValueError(f"cannot read {program} code from piped or missing stdin")
    else:
        guard_stdin_path(program, val, stdin, cwds)


def is_option_word(word: str) -> bool:
    return word.startswith("-") and word != "-"


def guard_awk(step: Any, arg_dyn: list[bool], cwds: tuple[str, ...], guard_path: Any) -> None:
    program, args = step.program, step.args
    snippets, has_prog, after_sep, index = [], False, False, 0
    while index < len(args):
        arg, is_dyn = args[index], arg_dyn[index]
        if not after_sep and arg == "--":
            after_sep = True
        elif not after_sep and arg in (
            "-F",
            "-v",
            "-f",
            "--file",
            "-e",
            "--source",
            "-i",
            "--include",
        ):
            val = args[index + 1] if index + 1 < len(args) else ""
            val_dyn = arg_dyn[index + 1] if index + 1 < len(args) else False
            if is_dyn or val_dyn:
                raise ValueError(f"cannot read dynamic {program} code")
            if arg in ("-i", "--include") and is_option_word(val):
                index += 1
                continue
            if arg in ("-f", "--file"):
                check_awk_script_file(program, val, False, step.stdin, cwds)
                has_prog = True
            elif arg in ("-i", "--include"):
                check_awk_script_file(program, val, False, step.stdin, cwds)
                snippets.append(val)
            elif arg in ("-v", "-e", "--source"):
                snippets.append(val)
                has_prog = has_prog or arg != "-v"
            index += 1
        elif not after_sep and arg.startswith(("-v", "-e", "--source=")):
            if is_dyn:
                raise ValueError(f"cannot read dynamic {program} code")
            snippets.append(arg.partition("=")[2] if arg.startswith("--") else arg[2:])
            has_prog = has_prog or not arg.startswith("-v")
        elif not after_sep and arg.startswith(("-f", "--file=")):
            val = arg.partition("=")[2] if arg.startswith("--") else arg[2:]
            check_awk_script_file(program, val, is_dyn, step.stdin, cwds)
            has_prog = True
        elif not after_sep and arg.startswith(("-i", "--include=")):
            val = arg.partition("=")[2] if arg.startswith("--") else arg[2:]
            if is_option_word(val):
                raise ValueError(f"cannot read {program} include option {val}")
            check_awk_script_file(program, val, is_dyn, step.stdin, cwds)
            snippets.append(val)
        elif not after_sep and arg.startswith("-") and arg != "-":
            if is_dyn:
                raise ValueError(f"cannot read dynamic {program} code")
        elif has_prog and AWK_ASSIGN_RE.match(arg):
            if is_dyn:
                raise ValueError(f"cannot read dynamic {program} code")
            snippets.append(arg.partition("=")[2])
        elif not has_prog:
            if is_dyn:
                raise ValueError(f"cannot read dynamic {program} code")
            snippets.append(arg)
            has_prog = True
        index += 1
    if step.stdin:
        snippets.append(step.stdin)
    for text in snippets:
        if awk_runs_command(text):
            raise ValueError(f"cannot run shell commands from {program}")
        if "ENVIRON" in text and ">" in text:
            raise ValueError(f"cannot write to a file named by ENVIRON in {program}")
        for path in set(PATH_IN_CODE.findall(text)):
            for dir_cwd in cwds:
                guard_path(path, dir_cwd, removes=True)
