import getopt
import re
import runpy
import tempfile
from pathlib import Path
from typing import Any

HARNESS_DIR = Path(__file__).resolve().parent
tools = runpy.run_path(str(HARNESS_DIR / "hook-guard-tools.py"))
require, run_script = tools["require"], tools["run_script"]
run_command, require_literal = tools["run_command"], tools["require_literal"]
files = runpy.run_path(str(HARNESS_DIR / "hook-file-guards.py"))
guard_path, guard_writes = files["guard_path"], files["guard_writes"]
drive_path = files["drive_path"]
guard_git = runpy.run_path(str(HARNESS_DIR / "hook-git-guards.py"))["guard_git"]
state = runpy.run_path(str(HARNESS_DIR / "hook-command-state.py"))
OVERRIDE_RE, runs_external_script = state["OVERRIDE_RE"], state["runs_external_script"]
read_command = runpy.run_path(str(HARNESS_DIR / "hook-command-parser.py"))["read_command"]
guard_protected_text = runpy.run_path(str(HARNESS_DIR / "hook-protected-text.py"))[
    "guard_protected_text"
]
tilde_paths = runpy.run_path(str(HARNESS_DIR / "hook-tilde-paths.py"))
build_tools = runpy.run_path(str(HARNESS_DIR / "hook-build-tool-guards.py"))
MERGE_OPTIONS = (
    "author-email= body= body-file= merge rebase squash subject= match-head-commit= help"
)
MERGE_API_RE = re.compile(
    r"pulls/[^/]+/(merge|update-branch)\b|/merges\b|/merge-upstream\b|\bgit/refs\b"
    r"|(?:/|^)contents(?:/|\?|$)|(?:^|-[fF]|=)query=@|^--input(?:=|$)"
    r"|mergePullRequest|mergeBranch|AutoMerge|createCommitOnBranch|(create|update|delete)Refs?\b"
)
GH_COMMANDS = """auth browse codespace discussion gist issue org pr project release repo skill cache run
    workflow co agent-task api attestation completion config copilot extension gpg-key label
    licenses preview ruleset search secret ssh-key status variable help --help --version"""
TASK_ID_RE = re.compile(r"task_\w+")


def guard_merge(args: list[str], step: Any, run: Any, dyn: list[bool] | None = None) -> None:
    require_literal(args, dyn)
    repo, words = getopt.getopt(args, "R:h", ["repo=", "help"])
    if words[:1] == ["merge"]:
        options, prs = getopt.gnu_getopt(words[1:], "A:b:F:mrst:", MERGE_OPTIONS.split())
        if "--help" in dict(options):
            return
        named = not repo and len(prs) == 1 and prs[0].isdecimal()
        require(named, "name one pull request of this repository by number")
        run_script(run, step.cwd, "check-merge-gates.py", prs[0])


def guard_gh(step: Any, run: Any, earlier: set[str]) -> None:
    command = "".join(step.args[:1])
    full_dyn = step.arg_dynamic if len(step.arg_dynamic) == len(step.args) else None
    require_literal(step.args[:1], full_dyn[:1] if full_dyn is not None else None)
    require(
        not command or command in GH_COMMANDS.split(), f"gh {command} can hide a guarded command"
    )
    rest_dyn = full_dyn[1:] if full_dyn is not None else None
    if command == "api":
        merges = any(MERGE_API_RE.search(arg) for arg in step.args)
        require(not merges, "use git or gh pr merge instead of gh api mutations, so the gates run")
        require_literal(step.args[1:], rest_dyn)
    elif command == "pr":
        overrides = ", ".join(sorted({"GH_REPO", "GH_HOST"} & earlier))
        require(not overrides, f"{overrides} can change which repository gh pr uses")
        guard_merge(step.args[1:], step, run, rest_dyn)
    if command == "co" or step.args[:2] == ["pr", "checkout"]:
        earlier.add("gh pr checkout")


def guard_orca(step: Any, run: Any, earlier: set[str]) -> None:
    args = step.args
    full_dyn = step.arg_dynamic if len(step.arg_dynamic) == len(args) else None
    has_spec_file = any(arg == "--spec-file" or arg.startswith("--spec-file=") for arg in args)
    if has_spec_file and "file_write" in earlier:
        raise ValueError("cannot use --spec-file after a file write")
    action = next((arg for arg in args if arg in ("task-create", "worker-start")), None)
    if action is None:
        require_literal(args, full_dyn)
        return
    if args[args.index(action) + 1 :] == ["--help"]:
        return
    require_literal(args, full_dyn)
    given: dict[str, list[str]] = {"--spec": [], "--spec-file": [], "--task": [], "--retry-of": []}
    for word, following in zip(args, [*args[1:], ""], strict=True):
        name, equals, value = word.partition("=")
        if name in given:
            given[name].append(value if equals else following)
    tasks, specs = given["--task"], [drive_path(path, step.cwd) for path in given["--spec-file"]]
    require(all(map(TASK_ID_RE.fullmatch, tasks)), "--task needs a task id")
    require(tasks or not given["--retry-of"], "--retry-of needs --task")
    has_task = tasks and action == "worker-start"
    require(given["--spec"] or specs or has_task, f"{action} needs a spec")
    require("-" not in specs, "a hook cannot read stdin; use --spec-file <path>")
    with tempfile.TemporaryDirectory() as temp:
        for number, text in enumerate(given["--spec"]):
            inline = Path(temp, f"spec-{number}.md")
            inline.write_text(text, encoding="utf-8")
            specs.append(str(inline))
        for path in specs:
            run_script(run, step.cwd, "spec-check.py", path, "--kind", "spec")


def guard_printf(args: list[str]) -> None:
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--":
            break
        if arg == "-v":
            name = args[index + 1] if index + 1 < len(args) else ""
            index += 2
        elif arg.startswith("-v"):
            name = arg[2:]
            index += 1
        elif arg.startswith("-") and arg != "-":
            require_literal([arg])
            index += 1
            continue
        else:
            require_literal([arg])
            break
        require_literal([name])
        require("[" not in name, "cannot read indexed argument")
        if OVERRIDE_RE.fullmatch(name):
            raise ValueError("cannot assign override variable")


def guard_getopts(args: list[str]) -> None:
    rest = args[1:] if args[:1] == ["--"] else args
    require_literal(rest[:2])
    if len(rest) >= 2:
        name = rest[1]
        require("[" not in name, "cannot read indexed argument")
        if OVERRIDE_RE.fullmatch(name):
            raise ValueError("cannot assign override variable")


def names_override_variable(arg: str) -> bool:
    if arg.startswith("-"):
        return any(OVERRIDE_RE.fullmatch(arg[index:]) for index in range(1, len(arg)))
    return bool(OVERRIDE_RE.fullmatch(arg))


def guard_command(command: str, cwd: str, run: Any) -> None:
    earlier: set[str] = set()
    home_assigned, sources_file = False, False
    literal_tilde = tilde_paths["has_literal_tilde"](command)
    for step in read_command(command, cwd):
        sources_file = sources_file or step.program in ("source", ".")
        earlier |= set(filter(OVERRIDE_RE.fullmatch, step.variables))
        home_assigned = home_assigned or bool(tilde_paths["HOME_VARIABLES"] & set(step.variables))
        if home_assigned or literal_tilde:
            step = tilde_paths["mark_tilde_words_dynamic"](step, literal_tilde)
        wrote_before = "file_write" in earlier
        writes_files = re.fullmatch(
            r"python[\d.]*|node|ruby|perl|php|[gmn]?awk|tee|cp|mv|sed", step.program
        )
        in_place = step.program == "sed" and any(
            re.match(r"-\w*i|--in-place", arg) for arg in step.args
        )
        file_outputs = any(not re.fullmatch(r"&\d+|/dev/null", target) for target in step.outputs)
        guard_writes(step)
        build_tools["guard_build_tools"](step)
        require(step.program not in ("eval", "alias"), f"{step.program} hides the real command")
        require(not OVERRIDE_RE.fullmatch(step.raw_program), "cannot assign override variable")
        if wrote_before and (runs_external_script(step) or "PATH" in earlier):
            raise ValueError("cannot run a script after a file write in the same command")
        if step.program == "git":
            guard_git(step, run, earlier)
        elif step.program == "gh":
            guard_gh(step, run, earlier)
        elif step.program == "orca":
            guard_orca(step, run, earlier)
        elif step.program in ("read", "unset", "readarray", "mapfile"):
            dyn = step.arg_dynamic if len(step.arg_dynamic) == len(step.args) else None
            require_literal(step.args, dyn)
            require(not any("[" in arg for arg in step.args), "cannot read indexed argument")
            if any(map(names_override_variable, step.args)):
                raise ValueError("cannot assign override variable")
        elif step.program == "wait" and any(map(names_override_variable, step.args)):
            raise ValueError("cannot assign override variable")
        elif step.program == "printf":
            guard_printf(step.args)
        elif step.program == "getopts":
            guard_getopts(step.args)
        if (
            file_outputs
            or writes_files
            or step.program in {"truncate", "ln", "install", "rsync", "dd"}
            or in_place
        ):
            earlier.add("file_write")
    guard_protected_text(command, cwd)
    require(not sources_file, "agents do not source files; the guard cannot read what they set")
