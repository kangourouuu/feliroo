import getopt
import re
import runpy
from dataclasses import dataclass, field
from itertools import takewhile
from pathlib import Path
from typing import Any

bash_paths = runpy.run_path(str(Path(__file__).with_name("hook-git-bash-paths.py")))
normalize_script_path = bash_paths["normalize_script_path"]
SHELL_OPTION = re.compile(r"[-+]\w+|--(login|norc|noprofile|posix)", re.ASCII)
SHELL_ARG_UNSAFE = re.compile(r"[$`*?\[\]]|[<>]\(")
FD_PATH = re.compile(r"/(?:dev|proc/self)/fd/\d+")
UNREADABLE = re.compile(r"[$`*?\[{})(]")
QUOTED_SCRIPT = re.compile(r"\$(?:[A-Za-z_]\w*|\{[A-Za-z_]\w*\})(?:/[\w.-]+)+\.sh")
ARCH_FLAG = re.compile(r"-\w+", re.ASCII)
LONG_WRAPPER_OPTIONS = ["unset=", "ignore-environment", "user=", "group=", "signal=", "kill-after="]
WRAPPERS = {
    "sudo": ("EHnSkKbAPisu:g:p:", 0),
    "env": ("iu:0v", 0),
    "command": ("pvV", 0),
    "exec": ("cla:", 0),
    "time": ("plh", 0),
    "nice": ("n:", 0),
    "timeout": ("k:s:v", 1),
    "gtimeout": ("k:s:v", 1),
    "repeat": ("", 1),
    "nohup": ("", 0),
    "builtin": ("", 0),
    "coproc": ("", 0),
    "setsid": ("cfw", 0),
    "caffeinate": ("dimsut:w:", 0),
    "arch": ("", 0),
    "sandbox-exec": ("p:f:n:D:", 0),
    "unbuffer": ("p", 0),
    "chronic": ("eo", 0),
    "doas": ("nsC:u:L", 0),
    "busybox": ("", 0),
}


def split_wrapper_options(name: str, rest: list[str], flags: str) -> tuple[list[Any], list[str]]:
    if name == "arch":
        count = len(list(takewhile(ARCH_FLAG.fullmatch, rest)))
        return [], rest[count:]
    return getopt.getopt(rest, flags, LONG_WRAPPER_OPTIONS)


OVERRIDE_RE = re.compile(
    r"GIT_(CONFIG\w*|DIR|WORK_TREE|INDEX_FILE|COMMON_DIR|NAMESPACE|EXEC_PATH"
    r"|EXTERNAL_DIFF|SSH_COMMAND|SSH|PROXY_COMMAND|ASKPASS|TEMPLATE_DIR"
    r"|EDITOR|SEQUENCE_EDITOR)"
    r"|GH_(REPO|HOST)|HOME|USERPROFILE|XDG_CONFIG_HOME|EDITOR|VISUAL|PATH"
)
INTERPRETER_RE = re.compile(r"python[\d.]*|perl|ruby|node|php")
AWK_RE = re.compile(r"[gmn]?awk")
INTERPRETER_INFO_FLAGS = {"-V", "--version", "-h", "--help"}
XARGS_VALUE_FLAGS = {"-E", "-L", "-n", "-P", "-s", "-d", "-a", "-R"}


@dataclass(frozen=True)
class Step:
    cwd: str
    words: list[str] = field(default_factory=list)
    outputs: list[str] = field(default_factory=list)
    variables: list[str] = field(default_factory=list)
    stdin: str | None = None
    program: str = ""
    args: list[str] = field(default_factory=list)
    expansions: list[tuple[bool, bool]] = field(default_factory=list)
    bare_words: list[bool] = field(default_factory=list)
    cwds: tuple[str, ...] = ()
    arg_dynamic: list[bool] = field(default_factory=list)
    output_dynamic: list[bool] = field(default_factory=list)
    raw_program: str = ""


def parse_shell_options(step: Any) -> tuple[list[str], bool, bool]:
    args, reads_command, reads_stdin = list(step.args), False, False
    while args and args[0][:1] in ("-", "+"):
        option = args.pop(0)
        if option in ("-", "--"):
            break
        if not SHELL_OPTION.fullmatch(option):
            raise ValueError(f"cannot read the {step.program} option {option}")
        short = not option.startswith("--")
        reads_command = reads_command or (short and "c" in option)
        reads_stdin = reads_stdin or (short and option.startswith("-") and "s" in option)
        opt_count = (option.count("o") + option.count("O")) if short else 0
        if any(SHELL_ARG_UNSAFE.search(arg) for arg in args[:opt_count]):
            raise ValueError(f"cannot read the {step.program} option argument")
        del args[:opt_count]
    return args, reads_command, reads_stdin


def shell_script(step: Any) -> str:
    args, reads_command, reads_stdin = parse_shell_options(step)
    if reads_command:
        return args[0] if args else ""
    if args and not reads_stdin:
        if SHELL_ARG_UNSAFE.search(args[0]):
            raise ValueError(f"cannot read the {step.program} argument {args[0]}")
        for dir_cwd in step.cwds or (step.cwd,):
            normalized = normalize_script_path(args[0], dir_cwd)
            if normalized in ("/dev/stdin", "/dev/fd/0", "/proc/self/fd/0"):
                if step.stdin is not None:
                    return step.stdin
                raise ValueError("cannot read script from piped or missing stdin")
            if FD_PATH.fullmatch(normalized):
                raise ValueError(f"cannot read script from {normalized}")
        return ""
    if step.stdin is None:
        raise ValueError(f"cannot read the script that {step.program} runs")
    return step.stdin


def runs_external_script(step: Any) -> bool:
    if step.program in {"bash", "sh", "zsh", "dash", "ksh", "source", "."}:
        args, reads_command, reads_stdin = parse_shell_options(step)
        return not reads_command and not reads_stdin and bool(args)
    if step.program in ("chmod", "install") or "/" in step.raw_program:
        return True
    if INTERPRETER_RE.fullmatch(step.program) or AWK_RE.fullmatch(step.program):
        info = INTERPRETER_INFO_FLAGS | (set() if step.program.startswith("python") else {"-v"})
        return not (step.args and set(step.args) <= info)
    return False


def check_xargs_args(step: Any) -> int:
    index = 0
    while index < len(step.args):
        arg = step.args[index]
        if arg == "--":
            return index + 1
        if not arg.startswith("-"):
            return index
        if (
            arg in ("-I", "-i", "-J", "--replace")
            or arg.startswith(("-I", "-i", "-J", "--replace="))
            or re.match(r"-[0oprtvx]+[IiJ]", arg)
        ):
            raise ValueError(f"cannot tell which program runs: {step.program} replace-str")
        index += 2 if arg in XARGS_VALUE_FLAGS else 1
    return len(step.args)


def require_command(name: str, words: list[str], bare_words: list[bool]) -> None:
    if name in {"let", "declare", "typeset", "function"} or name == "[[" and bare_words[0]:
        raise ValueError(f"cannot read {name}")
    if name == "[" and (len(words) < 2 or "]" not in words[1:]):
        raise ValueError("cannot read [[")


def check_export_args(
    words: list[str],
    expansions: list[tuple[bool, bool]],
    unreadable: re.Pattern[str],
) -> None:
    arg_exp = expansions[1:] if len(expansions) == len(words) else [(False, False)] * len(words[1:])
    for word, (unsafe, _) in zip(words[1:], arg_exp, strict=True):
        target = word.partition("=")[0].removesuffix("+")
        if unsafe or unreadable.search(target) or OVERRIDE_RE.fullmatch(target):
            raise ValueError("cannot assign override variable")


def name_of(word: str, expansion: tuple[bool, bool] = (False, False)) -> str:
    unsafe, quoted_var = expansion
    quoted_path = not unsafe and quoted_var and bool(QUOTED_SCRIPT.fullmatch(word))
    if unsafe or (UNREADABLE.search(word) and not quoted_path and word not in ("[", "[[")):
        raise ValueError(f"cannot tell which program runs: {word}")
    name = word.removeprefix("=").rpartition("/")[2].casefold()
    if UNREADABLE.search(name) and name not in ("[", "[["):
        raise ValueError(f"cannot tell which program runs: {word}")
    return name


def step_case(cases: list[list[Any]], token: Any, kw: str, depth: int, start: bool) -> bool:
    state = cases[-1][1] if cases and cases[-1][0] == depth else ""
    op, text = token.operator, token.text
    if (state == "pat0" or (state == "body" and start)) and kw == "esac":
        cases.pop()
    elif state in ("", "body"):
        if not (start and kw == "case"):
            return False
        cases.append([depth, "word"])
    elif nxt := {
        state == "word" and not op: "in",
        state == "in" and kw == "in": "pat0",
        state == "pat" and op and text == ")": "body",
        state in ("pat0", "pat") and (not op or text in ("(", "|")): "pat",
        state != "word" and op and text == "\n": state,
    }.get(True):
        cases[-1][1] = nxt
    else:
        raise ValueError("cannot read case statement")
    return True
