import re
import runpy
from pathlib import Path
from typing import Any

state = runpy.run_path(str(Path(__file__).with_name("hook-command-state.py")))
awk_mod = runpy.run_path(str(Path(__file__).with_name("hook-awk-guards.py")))
INTERPRETER_INFO_FLAGS = state["INTERPRETER_INFO_FLAGS"]
SHELL_ARG_UNSAFE = state["SHELL_ARG_UNSAFE"]
PATH_IN_CODE, guard_stdin_path = awk_mod["PATH_IN_CODE"], awk_mod["guard_stdin_path"]
CODE_OPTIONS = {
    "python": re.compile(r"-[a-zA-Z]*c"),
    "php": re.compile(r"-[a-zA-Z]*[ceEpr]"),
}
SCRIPT_CODE_OPTION = re.compile(r"-[a-zA-Z]*[ceEp]|--(?:eval|print)(?:=|$)")
VALUE_FLAGS = {
    "python": {"-W", "-X", "--check-hash-based-pycs"},
    "node": {
        "-C",
        "-r",
        "--conditions",
        "--require",
        "--import",
        "--loader",
        "--experimental-loader",
    },
    "ruby": {"-C", "-I", "-r"},
    "perl": {"-I"},
    "php": {"-d", "-z"},
}
LOADER_FLAGS = {"-r", "--require", "--import", "--loader", "--experimental-loader"}
DATA_URL = re.compile(r"(?:^|=)data:")
REMOTE_OR_FILE_URL = re.compile(r"(?:^|=)(?:https?|file):", re.IGNORECASE)


def interpreter_target(
    program: str, args: list[str], arg_dyn: list[bool], code_re: Any, check_loader: Any
) -> str | None:
    python = program.startswith("python")
    info = INTERPRETER_INFO_FLAGS | (set() if python else {"-v"})
    values = VALUE_FLAGS.get(program.rstrip("0123456789."), set())
    index, after_sep = 0, False
    while index < len(args):
        arg, is_dyn = args[index], arg_dyn[index]
        if is_dyn and not code_re.match(arg):
            raise ValueError(f"cannot read dynamic {program} argument: {arg}")
        if after_sep or arg == "-" or not arg.startswith("-"):
            if SHELL_ARG_UNSAFE.search(arg):
                raise ValueError(f"cannot read {program} argument {arg}")
            return arg
        name, equals, inline = arg.partition("=")
        if arg == "--":
            after_sep = True
        elif arg in info:
            return "INFO"
        elif code_re.match(arg):
            return "CODE"
        elif python and arg.startswith("-m"):
            if arg == "-m" and index + 1 < len(args):
                if arg_dyn[index + 1]:
                    raise ValueError(f"cannot read dynamic {program} argument: {args[index + 1]}")
                if SHELL_ARG_UNSAFE.search(args[index + 1]):
                    raise ValueError(f"cannot read {program} argument {args[index + 1]}")
            return "MODULE"
        elif name in values:
            if equals:
                value, value_dyn = inline, is_dyn
            else:
                index += 1
                value = args[index] if index < len(args) else ""
                value_dyn = index < len(args) and arg_dyn[index]
            if value_dyn or SHELL_ARG_UNSAFE.search(value):
                raise ValueError(f"cannot read dynamic {program} argument: {value}")
            if name in LOADER_FLAGS:
                check_loader(value)
        index += 1
    return None


def guard_interpreter(
    step: Any, arg_dyn: list[bool], cwds: tuple[str, ...], guard_path: Any
) -> None:
    program, args = step.program, step.args
    family = program.rstrip("0123456789.")
    code_re = CODE_OPTIONS.get(family, SCRIPT_CODE_OPTION)
    inline = any(code_re.match(arg) for arg in args)
    if inline and any(is_dyn or arg == "$" for arg, is_dyn in zip(args, arg_dyn, strict=True)):
        raise ValueError(f"cannot read dynamic {program} code")
    if family == "node" and any(DATA_URL.search(arg) for arg in args):
        raise ValueError(f"cannot read {program} modules from data: URLs")
    if family == "node" and any(REMOTE_OR_FILE_URL.search(arg) for arg in args):
        raise ValueError(f"cannot read {program} modules from http:, https: or file: URLs")

    def check_loader(value: str) -> None:
        guard_stdin_path(program, value, step.stdin, cwds)
        for dir_cwd in cwds:
            guard_path(value, dir_cwd, removes=True)

    target = interpreter_target(program, args, arg_dyn, code_re, check_loader)
    if target == "-" or (target is None and not inline):
        if step.stdin is None:
            raise ValueError(f"cannot read {program} code from piped or missing stdin")
    elif target not in (None, "CODE", "INFO", "MODULE"):
        guard_stdin_path(program, target, step.stdin, cwds)
    code = " ".join([step.stdin or "", *(args if inline else [])])
    for path in set(PATH_IN_CODE.findall(code)):
        for dir_cwd in cwds:
            guard_path(path, dir_cwd, removes=True)
