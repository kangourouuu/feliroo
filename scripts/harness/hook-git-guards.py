import getopt
import os
import re
import runpy
from dataclasses import replace
from pathlib import Path
from typing import Any

tools = runpy.run_path(str(Path(__file__).with_name("hook-guard-tools.py")))
guard_git_paths = runpy.run_path(str(tools["HARNESS_DIR"] / "hook-git-paths.py"))["guard_git_paths"]
tilde_paths = runpy.run_path(str(tools["HARNESS_DIR"] / "hook-tilde-paths.py"))
exec_flags = runpy.run_path(str(tools["HARNESS_DIR"] / "hook-git-exec-flags.py"))
gates, require, run_script = tools["gates"], tools["require"], tools["run_script"]
BRANCH_RE = re.compile(r"(?:feature|bug|fix|chore)/\S+")
DELETE_FLAG_RE = re.compile(r"-[a-zA-Z]*[dD][a-zA-Z]*|--d\w*")
REDIRECTING_KEY_RE = re.compile(
    r"(alias|push|url|include|includeif|branch|credential|filter|difftool|mergetool)\b"
    r"|remote\..*(?:push\w*|url|mirror)\b"
    r"|core\.(?:hookspath|fsmonitor|sshcommand|editor|askpass|gitproxy)\b"
    r"|diff\.(?:external|.*\.textconv|.*\.command)\b"
    r"|merge\..*\.driver\b|gpg\..*program\b|sequence\.editor\b|protocol\.",
    re.IGNORECASE,
)
KEEPS_STATE = {"status", "diff", "log", "show", "rev-parse", "fetch", "commit", "push"}
REF_WRITERS = ("update-ref", "send-pack", "http-push")
GIT_OPTIONS = ["no-pager", "no-optional-locks", "version", "help", "config-env=", "exec-path="]
COMMIT_OPTIONS = "message= file= all amend no-edit allow-empty author= date= trailer= signoff quiet"
PUSH_OPTIONS = "delete dry-run quiet verbose set-upstream tags atomic porcelain progress force"
CONFIG_READ_FLAGS = {"--get", "--get-all", "--get-regexp", "--get-urlmatch", "--list", "-l"}
CONFIG_VALUE_FLAGS = {"--blob", "--type", "--default", "--comment", "--value", "--url"}
CONFIG_WRITE_SUBCMDS = {"set", "unset", "unset-all", "rename-section", "remove-section"}


def guard_deletion(command: str, branch: str, step: Any, run: Any) -> None:
    git_dir = run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], step.cwd)
    log = gates["read_run_log"](Path(git_dir.strip()).parent / ".agent-runs" / "run-log.jsonl")
    names = ("branch", "created_on_branch", "checked_out_branch")
    prs = [item["pr"] for item in log if item.get("pr") and branch in map(item.get, names)]
    require(prs, f"the run log links no pull request to branch {branch}")
    plan = run_script(run, step.cwd, "cleanup-pr-branches.py", str(prs[-1]))
    planned = f"{command} {branch}" in map(str.strip, plan.splitlines())
    require(planned, f"the cleanup dry run for PR {prs[-1]} does not remove {branch}")


def guard_branch(args: list[str], step: Any, run: Any) -> None:
    if any(DELETE_FLAG_RE.fullmatch(arg) for arg in args):
        for branch in (arg for arg in args if not arg.startswith("-")):
            guard_deletion("git branch -D", branch, step, run)


def guard_branch_name(branch: str) -> None:
    require(BRANCH_RE.fullmatch(branch), f"branch {branch} is not named <type>/<description>")


def current_branch(step: Any, run: Any) -> str:
    return run(["git", "branch", "--show-current"], step.cwd).strip()


def guard_push(args: list[str], step: Any, run: Any) -> None:
    long_options = [*PUSH_OPTIONS.split(), "force-with-lease=?", "force-if-includes"]
    options, words = getopt.gnu_getopt(args, "dnqvuf", long_options)
    deleting = {"-d", "--delete"} & dict(options).keys()
    for ref in words[1:] or ["HEAD"]:
        source, colon, target = ref.removeprefix("+").partition(":")
        branch = (target or source).removeprefix("refs/heads/")
        if deleting or (colon and not source):
            guard_deletion(f"git push {words[0]} --delete", branch, step, run)
        else:
            guard_branch_name(current_branch(step, run) if branch in ("HEAD", "@") else branch)


def commit_subject(options: list[tuple[str, str]], step: Any, run: Any) -> str:
    for name, value in options:
        if name in ("-F", "--file"):
            message = Path(step.cwd, tilde_paths["drive_path"](value, step.cwd))
            value = step.stdin or "" if value == "-" else message.read_text("utf-8")
        if name in ("-m", "--message", "-F", "--file"):
            return value.strip().partition("\n")[0]
    keeps_message = {"--amend", "--no-edit"} <= dict(options).keys()
    return run(["git", "log", "-1", "--format=%s"], step.cwd).strip() if keeps_message else ""


def guard_commit(args: list[str], step: Any, run: Any) -> None:
    options, paths = getopt.gnu_getopt(args, "am:F:qs", COMMIT_OPTIONS.split())
    staged = not paths and not {"-a", "--all"} & dict(options).keys()
    require(staged, "stage files with git add in an earlier command, so the gate can check them")
    subject = commit_subject(options, step, run)
    valid = gates["SUBJECT_RE"].fullmatch(subject)
    require(valid, f"commit subject {subject!r} is not '[feature|bug|fix|chore] Description'")
    guard_branch_name(current_branch(step, run))
    run_script(run, step.cwd, "quality-gate.py", "--quick")


def guard_config(args: list[str], step: Any, run: Any) -> None:
    before = args[: args.index("--")] if "--" in args else args
    reads, skip, target_files, first_pos = False, False, [], ""
    for index, arg in enumerate(before):
        if skip:
            skip = False
        elif arg in ("-f", "--file"):
            if index + 1 < len(before):
                target_files.append(before[index + 1])
            skip = True
        elif arg.startswith("--file="):
            target_files.append(arg.partition("=")[2])
        elif arg.startswith("-f") and len(arg) > 2:
            target_files.append(arg[2:])
        elif arg in CONFIG_VALUE_FLAGS:
            skip = True
        elif arg in ("-e", "--edit"):
            raise ValueError("agents do not edit git config interactively")
        elif arg in CONFIG_READ_FLAGS and not first_pos:
            reads = True
        elif not arg.startswith("-") and not first_pos:
            first_pos = arg
    if first_pos == "edit":
        raise ValueError("agents do not edit git config interactively")
    if not (reads and first_pos not in CONFIG_WRITE_SUBCMDS):
        guard_git_paths("config", target_files, None, step)
        for arg in args:
            require(not REDIRECTING_KEY_RE.match(arg), f"agents do not change git config {arg}")


def guard_remote(args: list[str], step: Any, run: Any) -> None:
    words = [arg for arg in args if arg not in ("-v", "--verbose")]
    if words and words[0] not in ("show", "get-url"):
        raise ValueError(f"agents do not change git remote ({words[0]})")


GUARDS = {
    "commit": guard_commit,
    "push": guard_push,
    "branch": guard_branch,
    "config": guard_config,
    "remote": guard_remote,
}


def guard_git(step: Any, run: Any, earlier: set[str]) -> None:
    options, words = getopt.getopt(step.args, "C:c:Ph", GIT_OPTIONS)
    folders = tilde_paths["git_folders"](options, step.cwd)
    if folders:
        cwds = tuple(
            os.path.join(dir_cwd, *found) if dir_cwd or any(map(os.path.isabs, found)) else ""
            for dir_cwd in (step.cwds or (step.cwd,))
            for found in [tilde_paths["git_folders"](options, dir_cwd)]
        )
        step = replace(step, cwd=os.path.join(step.cwd, *folders), cwds=cwds)
    action, args = "".join(words[:1]), words[1:]
    prefix_len = len(step.args) - len(args)
    full_dyn = step.arg_dynamic if len(step.arg_dynamic) == len(step.args) else None
    prefix_dyn = full_dyn[:prefix_len] if full_dyn is not None else None
    args_dyn = full_dyn[prefix_len:] if full_dyn is not None else None
    tools["require_literal"](step.args[:prefix_len], prefix_dyn)
    require(action not in REF_WRITERS, f"git {action} skips the branch checks")
    opt_names = dict(options).keys()
    require(
        not ({"--config-env", "--exec-path"} & opt_names),
        "git --config-env and --exec-path can run arbitrary commands",
    )
    overrides = ", ".join(sorted(filter(str.isupper, earlier)))
    require(not overrides, f"{overrides} can change what git {action} does")
    exec_flags["guard_exec_flags"](action, args)
    if action in GUARDS:
        if action == "commit" and "file_write" in earlier:
            require(
                not any(re.match(r"-(?:[^-]*F|-file(?:=|$))", arg) for arg in args),
                "do not use git commit -F after a file write in the same command",
            )
        require("-c" not in opt_names, f"git -c can change what git {action} does")
        tools["require_literal"](args, args_dyn)
        if action in ("commit", "push"):
            changing = ", ".join(sorted(earlier - KEEPS_STATE))
            require(not changing, f"run git {action} in its own command, after {changing}")
        GUARDS[action](args, step, run)
    elif action:
        if action == "clean":
            exec_flags["guard_clean"](args, opt_names)
        guard_git_paths(action, args, args_dyn, step)
        known = run(["git", "--list-cmds=main,others"], str(tools["HARNESS_DIR"])).split()
        require(action in known, f"git {action} is not a git command; aliases are not allowed")
        for key in (value.partition("=")[0] for name, value in options if name == "-c"):
            require(not REDIRECTING_KEY_RE.match(key), f"git -c {key} can run hooks or commands")
    require(
        not any(arg.startswith("ext::") for arg in step.args),
        "git ext:: helper URLs can run arbitrary commands",
    )
    earlier.add(action)
