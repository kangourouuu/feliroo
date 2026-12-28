from __future__ import annotations

import os
import re
import runpy
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

bash_paths = runpy.run_path(str(Path(__file__).with_name("hook-git-bash-paths.py")))
drive_path, expand_home = bash_paths["drive_path"], bash_paths["expand_home"]
UNSAFE_DIR = re.compile(r"[$`*?\[\]]|[<>]\(")
TILDE_FORM = re.compile(r"~(?!/|$)")


@dataclass
class DirState:
    cwd: str
    cwds: tuple[str, ...]
    prev_cwds: tuple[str, ...] = ("",)
    dirstack: list[str] = field(default_factory=list)
    stack_entries: tuple[str, ...] = ()
    stack_certain: bool = True
    chain_entry: tuple[str, ...] = ()
    chain_prev: tuple[str, ...] = ()
    chain_stack_dirty: bool = False
    prev_sep: str = ""
    has_cdpath: bool = False
    home_set: bool = False

    def snapshot(self) -> DirState:
        return replace(self, dirstack=list(self.dirstack))


def resolve_target_dir(cwd: str, target: str, has_cdpath: bool) -> str:
    if UNSAFE_DIR.search(target) or TILDE_FORM.match(target):
        return ""
    if has_cdpath and not target.startswith(("/", ".", "~")):
        return ""
    try:
        target = drive_path(target, cwd)
    except ValueError:
        return ""
    if sys.platform == "win32" and target.startswith("/"):
        return ""
    expanded = expand_home(target)
    return os.path.join(cwd, expanded) if cwd or os.path.isabs(expanded) else ""


def dir_targets(
    step: Any,
    dirs: DirState,
    cdpath: bool,
) -> tuple[str, tuple[str, ...], tuple[str, ...], list[str], bool]:
    program, args = step.program, step.args
    if program == "cd":
        targets = [arg for arg in args if arg == "-" or not arg.startswith("-")]
        if len(targets) > 1 or any(re.fullmatch(r"[+-]\d+", arg) for arg in args):
            return "", ("",), dirs.cwds, [], False
        target = targets[0] if targets else "~"
        if target == "-":
            dest = dirs.prev_cwds[0] if dirs.prev_cwds else ""
            return dest, dirs.prev_cwds or ("",), dirs.cwds, dirs.dirstack, dirs.stack_certain
        if target.startswith("~") and dirs.home_set:
            return "", ("",), dirs.cwds, dirs.dirstack, dirs.stack_certain
        dest = resolve_target_dir(step.cwd, target, cdpath)
        dests = tuple(dict.fromkeys(resolve_target_dir(c, target, cdpath) for c in dirs.cwds))
        return dest, dests or (dest,), dirs.cwds, dirs.dirstack, dirs.stack_certain
    if "-n" in args:
        return step.cwd, dirs.cwds, dirs.prev_cwds, dirs.dirstack, False
    if any(re.fullmatch(r"[+-]\d+", arg) or UNSAFE_DIR.search(arg) for arg in args):
        return "", ("",), dirs.cwds, [], False
    if program == "pushd":
        targets = [arg for arg in args if not arg.startswith("-")]
        if len(targets) > 1:
            return "", ("",), dirs.cwds, [], False
        if targets:
            dest = resolve_target_dir(step.cwd, targets[0], False)
            dests = tuple(
                dict.fromkeys(resolve_target_dir(c, targets[0], False) for c in dirs.cwds)
            )
            return dest, dests or (dest,), dirs.cwds, [*dirs.dirstack, step.cwd], dirs.stack_certain
        if dirs.stack_certain and dirs.dirstack:
            top = dirs.dirstack[-1]
            return top, (top,), dirs.cwds, [*dirs.dirstack[:-1], step.cwd], True
        possible = tuple(dict.fromkeys([*dirs.stack_entries, *dirs.dirstack, ""]))
        return "", possible, dirs.cwds, [], False
    if dirs.stack_certain and dirs.dirstack:
        top = dirs.dirstack[-1]
        return top, (top,), dirs.cwds, dirs.dirstack[:-1], True
    possible = tuple(dict.fromkeys([*dirs.stack_entries, *dirs.dirstack, ""]))
    return "", possible, dirs.cwds, [], False


def advance_dirs(
    dirs: DirState,
    steps: list[Any],
    separator: str,
    cwd: str,
    control_depth: int,
) -> DirState:
    if any("OLDPWD" in step.variables for step in steps):
        dirs = replace(dirs, prev_cwds=("",))
    if any("HOME" in step.variables for step in steps):
        dirs = replace(dirs, home_set=True)
    has_cdpath = dirs.has_cdpath or any("CDPATH" in s.variables for s in steps)
    next_chain = tuple(dict.fromkeys([*dirs.chain_entry, *dirs.cwds])) if separator == "&&" else ()
    next_chain_prev = (
        tuple(dict.fromkeys([*dirs.chain_prev, *dirs.prev_cwds])) if separator == "&&" else ()
    )
    if not steps or steps[0].program not in ("cd", "pushd", "popd"):
        if separator == "&&":
            return replace(
                dirs,
                cwd=cwd,
                chain_entry=next_chain,
                chain_prev=next_chain_prev,
                prev_sep=separator,
                has_cdpath=has_cdpath,
            )
        merged = tuple(dict.fromkeys([*dirs.chain_entry, *dirs.cwds]))
        merged_prev = tuple(dict.fromkeys([*dirs.prev_cwds, *dirs.chain_prev]))
        return replace(
            dirs,
            cwd=cwd,
            cwds=merged,
            prev_cwds=merged_prev,
            stack_certain=dirs.stack_certain and not dirs.chain_stack_dirty,
            chain_entry=(),
            chain_prev=(),
            chain_stack_dirty=False,
            prev_sep=separator,
            has_cdpath=has_cdpath,
        )
    step = steps[0]
    cdpath = has_cdpath or "CDPATH" in step.variables
    dest, dests, next_prev, next_stack, next_certain = dir_targets(step, dirs, cdpath)
    in_pipe = separator in ("|", "|&") or dirs.prev_sep in ("|", "|&")
    definite = (
        separator == "&&"
        and not in_pipe
        and dirs.prev_sep != "||"
        and control_depth == 0
        and len(dirs.cwds) == 1
    )
    if definite:
        entries = tuple(dict.fromkeys([*dirs.stack_entries, *next_stack]))
        dirty = dirs.chain_stack_dirty or step.program in ("pushd", "popd")
        return DirState(
            dest,
            dests,
            next_prev,
            next_stack,
            entries,
            next_certain,
            next_chain,
            next_chain_prev,
            dirty,
            separator,
            has_cdpath,
            home_set=dirs.home_set,
        )
    merged = tuple(dict.fromkeys([*dirs.chain_entry, *dirs.cwds, *dests]))
    merged_prev = tuple(dict.fromkeys([*dirs.cwds, *dirs.prev_cwds, *dirs.chain_prev]))
    entries = tuple(dict.fromkeys([*dirs.stack_entries, *dirs.dirstack, *dirs.cwds]))
    certain = (
        dirs.stack_certain and step.program not in ("pushd", "popd") and not dirs.chain_stack_dirty
    )
    next_cwd = cwd if (in_pipe or separator == "||") else dest
    keep_chain = separator == "&&"
    return DirState(
        next_cwd,
        merged,
        merged_prev,
        dirs.dirstack if (in_pipe or separator == "||") else next_stack,
        entries,
        certain,
        next_chain if keep_chain else (),
        next_chain_prev if keep_chain else (),
        dirs.chain_stack_dirty if keep_chain else False,
        separator,
        has_cdpath,
        home_set=dirs.home_set,
    )
