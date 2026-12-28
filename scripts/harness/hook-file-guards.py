import functools
import os
import re
import runpy
import subprocess  # nosec B404
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

tools = runpy.run_path(str(Path(__file__).with_name("hook-guard-tools.py")))
state = runpy.run_path(str(Path(__file__).with_name("hook-command-state.py")))
awk_mod = runpy.run_path(str(Path(__file__).with_name("hook-awk-guards.py")))
interp = runpy.run_path(str(Path(__file__).with_name("hook-interpreter-guards.py")))
protected = runpy.run_path(str(Path(__file__).with_name("protected-paths.py")))
copy_guards = runpy.run_path(str(Path(__file__).with_name("hook-copy-guards.py")))
AWK_RE, INTERPRETER = state["AWK_RE"], state["INTERPRETER_RE"]
guard_awk, guard_interpreter = awk_mod["guard_awk"], interp["guard_interpreter"]
guard_copies = copy_guards["guard_copies"]
bash_paths = runpy.run_path(str(Path(__file__).with_name("hook-git-bash-paths.py")))
drive_path = bash_paths["drive_path"]
HOOK_DENY, APPROVAL_ONLY = protected["HOOK_DENY"], protected["APPROVAL_ONLY"]
REMOVERS = {"mv", "rm", "rmdir", "unlink", "shred"}
WRITERS = {"tee", "truncate"}
COPIERS = {"cp", "mv", "ln", "install", "rsync"}
DYNAMIC_PATH = re.compile(r"\{[^}]*(?:,|\.\.)[^}]*\}|[*?\[]|^~(?!/|$)")
GIT_TIMEOUT_SECONDS = 5


def git_output(args: list[str], cwd: str) -> str:
    try:
        done = subprocess.run(  # nosec B603 B607
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
            timeout=GIT_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError(f"cannot run git {' '.join(args)}: {error}") from error
    if done.returncode != 0:
        raise ValueError(f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


def project_dir() -> str:
    env_project = os.environ.get("CLAUDE_PROJECT_DIR")
    return os.path.realpath(env_project or Path(__file__).resolve().parents[2])


def checkout_root(project: str) -> Path:
    start = Path(os.path.realpath(project))
    return next((path for path in (start, *start.parents) if (path / ".git").exists()), start)


@functools.cache
def repo_context(project: str) -> tuple[tuple[Path, ...], Path | None, Path]:
    own_root = checkout_root(project)
    if not (own_root / ".git").exists():
        return (own_root,), None, own_root
    listed = git_output(["worktree", "list", "--porcelain"], project).splitlines()
    common_dir = Path(
        os.path.realpath(
            git_output(["rev-parse", "--path-format=absolute", "--git-common-dir"], project).strip()
        )
    )
    worktrees = [
        Path(line.removeprefix("worktree ")) for line in listed if line.startswith("worktree ")
    ]
    candidates = [own_root, *worktrees, common_dir.parent]
    roots = sorted({Path(os.path.realpath(path)) for path in candidates if path.exists()})
    return tuple(roots), common_dir, own_root


def protected_by(relative: str, entry: str, removes: bool) -> bool:
    name, target = entry.casefold(), relative.casefold()
    if name.endswith("/"):
        base = name.rstrip("/")
        inside = target == base or target.startswith(f"{base}/")
    else:
        inside = target == name
    gone = removes and (
        target == ""
        or name.startswith(f"{target}/")
        or fnmatchcase(name, target)
        or fnmatchcase(name, f"{target}/*")
    )
    return inside or gone


def user_settings(path: Path) -> bool:
    name, folder = path.name.casefold(), path.parent.name.casefold()
    return name in ("settings.json", "settings.local.json") and folder.startswith(".claude")


def fold(path: Path) -> Path:
    return Path(str(path).casefold())


def user_claude_folder(path: Path) -> bool:
    home = fold(Path(os.path.realpath(Path.home())))
    return fold(path.parent) == home and path.name.casefold().startswith(".claude")


def guard_path(
    path: str, cwd: str, removes: bool = False, dynamic: bool = False, links: bool = False
) -> None:
    bare_root = bash_paths["is_drive_root"](path)
    tools["require"](not (removes and bare_root), f"agents do not remove the drive root {path}")
    for expanded in bash_paths["path_readings"](path, cwd):
        guard_reading(path, expanded, cwd, removes, dynamic, links)


def guard_reading(
    path: str, expanded: str, cwd: str, removes: bool, dynamic: bool, links: bool
) -> None:
    if not cwd and not os.path.isabs(expanded) and path != "/dev/null":
        raise ValueError(f"cannot verify relative path {path} after unknown directory change")
    real_path = Path(os.path.realpath(os.path.join(cwd, expanded)))
    project = project_dir()
    roots, common_dir, own_root = repo_context(project)
    for root in roots:
        relative = os.path.relpath(str(real_path).casefold(), str(root).casefold())
        relative = relative.replace(os.sep, "/")
        relative = "" if relative == "." else relative
        for item in HOOK_DENY:
            tools["require"](
                not protected_by(relative, item, removes),
                f"agents do not edit {item}; ask the user",
            )
        if root != own_root:
            for item in APPROVAL_ONLY:
                tools["require"](
                    not protected_by(relative, item, removes),
                    f"agents do not edit {item} in another checkout; ask the user",
                )
        tools["require"](
            not (removes and fold(root).is_relative_to(fold(real_path))),
            f"agents do not remove {real_path}, which contains the repository; ask the user",
        )
    dynamic_target = dynamic or path == "$" or "{}" in path or DYNAMIC_PATH.search(path)
    tools["require"](not dynamic_target, f"cannot verify dynamic file target: {path}")
    tools["require"](
        common_dir is None or not fold(real_path).is_relative_to(fold(common_dir)),
        "agents do not edit the git directory; ask the user",
    )
    tools["require"](not user_settings(real_path), f"agents do not edit {real_path}; ask the user")
    tools["require"](
        not (removes and user_claude_folder(real_path)),
        f"agents do not remove, move or overwrite {real_path}; ask the user",
    )
    home = fold(Path(os.path.realpath(Path.home())))
    tools["require"](
        not (links and home.is_relative_to(fold(real_path))),
        f"agents do not link {real_path}, which holds the user's Claude folder; ask the user",
    )


def guard_writes(step: Any) -> None:
    program, args = step.program, step.args
    cwds = step.cwds or (step.cwd,)
    out_dyn = (
        step.output_dynamic
        if len(step.output_dynamic) == len(step.outputs)
        else [False] * len(step.outputs)
    )
    arg_dyn = step.arg_dynamic if len(step.arg_dynamic) == len(args) else [False] * len(args)
    for target, is_dyn in zip(step.outputs, out_dyn, strict=True):
        for dir_cwd in cwds:
            guard_path(target, dir_cwd, dynamic=is_dyn)
    if program == "find" and "-delete" in args:
        raise ValueError("cannot use find -delete; remove specific files instead")
    in_place = program == "sed" and any(re.match(r"-\w*i|--in-place", arg) for arg in args)
    if program in REMOVERS | WRITERS or program == "ln" or in_place:
        for target, is_dyn in zip(args, arg_dyn, strict=True):
            for dir_cwd in cwds:
                guard_path(
                    target, dir_cwd, removes=program in REMOVERS or program == "ln", dynamic=is_dyn
                )
    if program == "sed":
        for arg, is_dyn in zip(args, arg_dyn, strict=True):
            tools["require"](not re.match(r"-\w*f|--file", arg), "cannot verify sed script file")
            for tail in re.findall(r"(?=[wW]([^\n]*))", arg):
                for dir_cwd in cwds:
                    guard_path(tail.strip(), dir_cwd, dynamic=is_dyn)
    if program in COPIERS and args:
        guard_copies(program, args, arg_dyn, cwds, guard_path)
    if program == "dd":
        tools["require_literal"](args, step.arg_dynamic or None)
        for arg, is_dyn in zip(args, arg_dyn, strict=True):
            if arg.startswith("of="):
                for dir_cwd in cwds:
                    guard_path(arg[3:], dir_cwd, dynamic=is_dyn)
    if INTERPRETER.fullmatch(program):
        guard_interpreter(step, arg_dyn, cwds, guard_path)
    elif AWK_RE.fullmatch(program):
        guard_awk(step, arg_dyn, cwds, guard_path)
