import re
import runpy
from collections.abc import Iterator
from dataclasses import replace
from itertools import takewhile
from pathlib import Path
from typing import Any

lexer = runpy.run_path(str(Path(__file__).with_name("hook-command-lexer.py")))
state = runpy.run_path(str(Path(__file__).with_name("hook-command-state.py")))
dirs_mod = runpy.run_path(str(Path(__file__).with_name("hook-command-dirs.py")))
launchers = runpy.run_path(str(Path(__file__).with_name("hook-command-launchers.py")))
LAUNCHERS, LAUNCHED = launchers["LAUNCHERS"], launchers["LAUNCHED"]
DirState, advance_dirs = dirs_mod["DirState"], dirs_mod["advance_dirs"]
Step: Any = state["Step"]
step_case, require_command = state["step_case"], state["require_command"]
check_export_args, name_of = state["check_export_args"], state["name_of"]
shell_script, check_xargs_args = state["shell_script"], state["check_xargs_args"]
WRAPPERS, UNREADABLE, OVERRIDE_RE = state["WRAPPERS"], state["UNREADABLE"], state["OVERRIDE_RE"]
INTERPRETER_RE, AWK_RE = state["INTERPRETER_RE"], state["AWK_RE"]
KEYWORDS = {"if", "then", "elif", "else", "while", "until", "do", "!", "-", "noglob", "nocorrect"}
START_KEYWORDS = (KEYWORDS | {"time"}) - {"-", "noglob", "nocorrect"}
CONTROL_OPEN = {"if", "while", "until", "for", "select", "case"}
CONTROL_CLOSE = {"fi", "done", "esac"}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "mksh", "csh", "tcsh", "fish", "yash", "nu", "xonsh"}
ASSIGNMENT = re.compile(r"(\w+)(?:\[[^]]*\])?\+?=", re.ASCII)


def unwrap(step: Step) -> Step:
    words, expansions, bare_words, dynamic = (
        step.words,
        step.expansions,
        step.bare_words,
        step.arg_dynamic,
    )
    pos, variables = 0, list[str]()
    while pos < len(words):
        if match := ASSIGNMENT.match(words[pos]):
            variables.append(match[1])
            pos += 1
        elif words[pos] in KEYWORDS:
            pos += 1
        elif (
            name := name_of(
                words[pos], expansions[pos] if pos < len(expansions) else (False, False)
            )
        ) in WRAPPERS:
            flags, skipped = WRAPPERS[name]
            rest = words[pos + 1 :]
            options, remaining = state["split_wrapper_options"](name, rest, flags)
            if name == "command" and {"-v", "-V"} & dict(options).keys():
                return replace(step, program=name, args=remaining)
            pos += 1 + skipped + len(rest) - len(remaining)
        else:
            tail = words[pos:]
            require_command(name, tail, bare_words[pos:] or [True])
            if name in ("export", "declare", "typeset", "local", "readonly"):
                variables += [match[1] for word in tail if (match := ASSIGNMENT.match(word))]
            if name in ("export", "readonly", "local"):
                check_export_args(tail, expansions[pos:], UNREADABLE)
            return replace(
                step,
                program=name,
                args=tail[1:],
                variables=variables,
                arg_dynamic=dynamic[pos + 1 :],
                raw_program=tail[0],
            )
    return replace(step, variables=variables, arg_dynamic=[])


def expand(step: Step) -> Iterator[Step]:
    step = unwrap(step)
    yield step
    if step.program in LAUNCHERS:
        dynamic_stdin = step.program in ("xargs", "parallel")
        extra = ["$"] if dynamic_stdin else []
        cmd_pos = check_xargs_args(step) if dynamic_stdin else -1
        for position, word in enumerate(step.args):
            target = word.rpartition("/")[2].casefold()
            is_path_cmd = dynamic_stdin and position == cmd_pos and "/" in word
            if (
                target in WRAPPERS
                or target in LAUNCHERS
                or LAUNCHED.fullmatch(target)
                or is_path_cmd
            ):
                if dynamic_stdin and (
                    target in SHELLS
                    or target in LAUNCHERS
                    or INTERPRETER_RE.fullmatch(target)
                    or AWK_RE.fullmatch(target)
                ):
                    raise ValueError(f"cannot tell which program runs: {step.program} {word}")
                launched = list(
                    expand(Step(step.cwd, [*step.args[position:], *extra], cwds=step.cwds))
                )
                if extra and (not launched or not launched[0].program):
                    raise ValueError(f"cannot tell which program runs: {step.program} {word}")
                yield from launched
    if step.program == "find":
        for position, word in enumerate(step.args):
            if word in {"-exec", "-execdir", "-ok", "-okdir"}:
                words = list(
                    takewhile(lambda arg: arg not in (";", "+"), step.args[position + 1 :])
                )
                dyn = ["{}" in arg for arg in words]
                yield from expand(Step(step.cwd, words, cwds=step.cwds, arg_dynamic=dyn))
    if step.program in SHELLS or (step.program in ("source", ".") and step.args):
        if script := shell_script(step):
            yield from read_steps(lexer["tokenize"](script), step.cwd, step.cwds)
    elif step.program == "trap":
        yield from trap_steps(step)


def trap_steps(step: Step) -> list[Step]:
    skip = int(step.args[:1] == ["--"])
    signals = "\n".join(re.sub(r"(?i)^sig", "", a).casefold() for a in step.args[skip + 1 :])
    if any(step.arg_dynamic) or re.search(r"(?m)^debug$", signals):
        raise ValueError("cannot follow a trap on DEBUG or an expanded argument")
    if any(not re.fullmatch(r"[A-Za-z0-9 ./_:=,+@%-]*", a) for a in step.args[skip:]):
        raise ValueError("cannot follow a trap with characters outside the plain set")
    tokens = lexer["tokenize"](" ".join(step.args[skip : skip + 1]))
    handler = list(read_steps(tokens, step.cwd, step.cwds)) if tokens else []
    if any(s.program in ("cd", "pushd", "popd") for s in handler):
        raise ValueError("cannot follow a trap that changes directory")
    return handler


def read_steps(script: list[Any], cwd: str, init_cwds: tuple[str, ...] = ()) -> Iterator[Step]:
    dirs, control_depth = DirState(cwd, init_cwds or (cwd,)), 0
    step, redirect, testing, start = Step(cwd, cwds=dirs.cwds), "", False, True
    outer, cases = list[Any](), list[list[Any]]()
    tokens = [*script, lexer["Token"](";", operator=True)]
    for index, token in enumerate(tokens):
        for nested in token.scripts:
            yield from read_steps(nested, step.cwd, step.cwds)
        kw = token.text if token.bare and not redirect else ""
        separates = token.operator and not set(token.text) & set("<>")
        if start and kw in CONTROL_OPEN:
            control_depth += 1
        elif start and kw in CONTROL_CLOSE and control_depth:
            control_depth -= 1
        if kw in ("for", "select") and start and index + 1 < len(tokens):
            target = tokens[index + 1]
            if not target.operator and (
                OVERRIDE_RE.fullmatch(target.text) or UNREADABLE.search(target.text)
            ):
                raise ValueError("cannot assign override variable")
        if token.operator and token.text == "(" and (token.glued or (step.words and not start)):
            raise ValueError("cannot read shell function or glob qualifier")
        if kw == "[[" and start and not token.quoted:
            raise ValueError("cannot read [[")
        if not testing and step_case(cases, token, kw, len(outer), start):
            step, start = Step(step.cwd, cwds=dirs.cwds), True
        elif testing or (kw == "[[" and start):
            testing = kw != "]]"
        elif token.operator and not separates:
            redirect = token.text
        elif not separates and kw not in ("{", "}"):
            if redirect in (">", ">>", ">|", "&>", "&>>", "<>") or (
                redirect == ">&" and token.text != "-" and not token.text.isdecimal()
            ):
                step.outputs.append(token.text)
                step.output_dynamic.append(token.dynamic)
            if redirect in ("<<", "<<-", "<<<"):
                step = replace(step, stdin=token.text)
            elif redirect in ("<", "<&", "<>"):
                step = replace(step, stdin=None)
            elif not redirect:
                step.words.append(token.text)
                step.expansions.append(
                    (token.unquoted_expansion or bool(token.scripts), token.quoted_expansion)
                )
                step.bare_words.append(token.bare)
                step.arg_dynamic.append(token.dynamic)
            time_flag = kw in ("-p", "--") and "time" in step.words
            start = start and not redirect and (kw in START_KEYWORDS or time_flag)
            redirect = ""
        else:
            steps = list(expand(step))
            yield from steps
            dirs = advance_dirs(dirs, steps, token.text, step.cwd, control_depth)
            if token.text == "(":
                outer.append(dirs.snapshot())
            elif token.text == ")" and outer:
                dirs = outer.pop()
            if token.text in (";;", ";&", ";;&") and cases and cases[-1] == [len(outer), "body"]:
                cases[-1][1] = "pat0"
            step, start = Step(dirs.cwd, cwds=dirs.cwds), True
    if testing or cases:
        raise ValueError("cannot find the end of [[ or case")


def read_command(command: str, cwd: str) -> Iterator[Step]:
    yield from read_steps(lexer["tokenize"](command), cwd)
