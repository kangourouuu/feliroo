import re
import runpy
from pathlib import Path
from typing import Any

HARNESS_DIR = Path(__file__).resolve().parent
read_command = runpy.run_path(str(HARNESS_DIR / "hook-command-parser.py"))["read_command"]
tokenize = runpy.run_path(str(HARNESS_DIR / "hook-command-lexer.py"))["tokenize"]
GIT_READ_ONLY = runpy.run_path(str(HARNESS_DIR / "hook-git-paths.py"))["READ_ONLY"] | {
    "diff",
    "rev-parse",
    "ls-remote",
    "cat-file",
}
READ_ONLY_PROGRAMS = {
    "cat",
    "head",
    "tail",
    "grep",
    "rg",
    "ls",
    "stat",
    "file",
    "wc",
    "diff",
    "echo",
    "pwd",
    "which",
}
BRANCH_WRITE_SHORT = set("dDmMcCfu")
BRANCH_WRITE_LONG = {
    "--delete",
    "--move",
    "--copy",
    "--force",
    "--set-upstream-to",
    "--unset-upstream",
    "--edit-description",
}
PROTECTED_NAMES = ("settings.json", "settings.local.json", "hooks.json", "run-log.jsonl")
RECORDER_CALL = re.compile(r"python3 scripts/harness/record-run\.py(?=\s|$)")
GIT_DIR_TOKEN = re.compile(r"(?<![\w.-])\.git(?![\w.-])")
SHELL_STRING = re.compile(
    r"(?<![\w.-])(?:sh|bash|zsh|dash|ksh|mksh|csh|tcsh|fish|nu|xonsh|yash)(?=[ \t])"
    r"[^\n]*?[ \t](?:-[a-z]*c[a-z]*|--command)(?=[ \t\n]|$)"
)
LAUNCHER_STRING_PROGRAMS = {"npx", "watch", "flock", "parallel"}
LAUNCHER_STRING_OPTION = re.compile(
    r"-[A-Za-z]*c[A-Za-z]*|--call(?:=.*)?|--command(?:=.*)?", re.DOTALL
)
SHELL_METACHARACTER = re.compile(r"[ \t\n;&|<>$`]")
ASSIGNMENT_WORD = re.compile(r"[A-Za-z_]\w*(?:\[[^]]*\])?\+?=", re.ASCII)


def launches_string(step: Any) -> bool:
    if step.program not in LAUNCHER_STRING_PROGRAMS:
        return False
    return any(
        LAUNCHER_STRING_OPTION.fullmatch(arg) or SHELL_METACHARACTER.search(arg)
        for arg in step.args
    )


def has_assignment_prefix(step: Any) -> bool:
    leading = step.words[: len(step.words) - len(step.args) - 1]
    return any(ASSIGNMENT_WORD.match(word) for word in leading)


def is_branch_write(arg: str) -> bool:
    name = arg.partition("=")[0]
    if name.startswith("--"):
        return name in BRANCH_WRITE_LONG
    return name.startswith("-") and bool(set(name[1:]) & BRANCH_WRITE_SHORT)


def git_is_read_only(args: list[str]) -> bool:
    action = args[0] if args else ""
    if action == "branch":
        return not any(is_branch_write(arg) for arg in args[1:])
    return action in GIT_READ_ONLY


def is_read_only_step(step: Any) -> bool:
    program, args = step.program, step.args
    if has_assignment_prefix(step):
        return False
    if program == "git":
        return git_is_read_only(args)
    if program == "command":
        return args[:1] == ["-v"]
    if program == "rg":
        return not any(arg == "--pre" or arg.startswith("--pre=") for arg in args)
    return program in READ_ONLY_PROGRAMS


def is_read_only(command: str, cwd: str) -> bool:
    if ">" in command:
        return False
    try:
        return all(is_read_only_step(step) for step in read_command(command, cwd))
    except ValueError:
        return False


def decoded_text(tokens: list[Any]) -> str:
    parts: list[str] = []
    for token in tokens:
        parts += [decoded_text(script) for script in token.scripts]
        if not token.operator:
            parts.append(token.text)
        elif set(token.text) & set("<>"):
            parts.append(" ")
        else:
            parts.append("\n")
    return " ".join(parts)


def guard_protected_text(command: str, cwd: str) -> None:
    if is_read_only(command, cwd):
        return
    text = decoded_text(tokenize(command)).casefold()
    names: tuple[str, ...] = PROTECTED_NAMES
    if RECORDER_CALL.match(command):
        names = tuple(name for name in PROTECTED_NAMES if name != "run-log.jsonl")
    if any(name in text for name in names) or GIT_DIR_TOKEN.search(text):
        raise ValueError("a command that writes must not name a protected file")
    if SHELL_STRING.search(text):
        raise ValueError("a command must not run a shell string; run the program directly")
    if any(launches_string(step) for step in read_command(command, cwd)):
        raise ValueError("a launcher must not run a command string; run the program directly")
