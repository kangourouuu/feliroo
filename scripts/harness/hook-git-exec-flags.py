import runpy
from pathlib import Path
from typing import Any

require = runpy.run_path(str(Path(__file__).with_name("hook-guard-tools.py")))["require"]
GIT_EXEC_LONG = ("--upload-pack", "--receive-pack", "--exec", "--extcmd")
CLEAN_SHORT_LETTERS = set("ndq")
CLEAN_LONG_FLAGS = {"--dry-run", "--quiet"}


def before_double_dash(args: list[str]) -> list[str]:
    return args[: args.index("--")] if "--" in args else args


def guard_exec_flags(action: str, args: list[str]) -> None:
    for arg in before_double_dash(args):
        name = arg.partition("=")[0]
        short = arg.startswith("-") and not arg.startswith("--")
        exec_flag = (
            any(len(name) > 2 and option.startswith(name) for option in GIT_EXEC_LONG)
            or (action in ("rebase", "difftool", "mergetool") and short and "x" in arg[1:])
            or (action in ("ls-remote", "fetch", "clone") and short and "u" in arg[1:])
        )
        require(not exec_flag, f"git {action} {arg} can run arbitrary commands")


def guard_clean(args: list[str], git_option_names: Any) -> None:
    require("-c" not in git_option_names, "git -c can change what git clean does")
    flags = [arg for arg in before_double_dash(args) if arg.startswith("-")]
    for flag in flags:
        is_long = flag.startswith("--")
        allowed = flag in CLEAN_LONG_FLAGS if is_long else set(flag[1:]) <= CLEAN_SHORT_LETTERS
        require(allowed, f"git clean {flag} can delete files; only git clean -n is allowed")
    dry_run = any(
        flag == "--dry-run" or (not flag.startswith("--") and "n" in flag) for flag in flags
    )
    require(dry_run, "git clean is allowed only as a dry run with -n or --dry-run")
