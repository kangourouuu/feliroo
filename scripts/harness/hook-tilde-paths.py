import re
import runpy
from dataclasses import replace
from pathlib import Path
from typing import Any

dirs = runpy.run_path(str(Path(__file__).with_name("hook-command-dirs.py")))
drive_path, TILDE_FORM = dirs["drive_path"], dirs["TILDE_FORM"]
HOME_VARIABLES = {"HOME", "USERPROFILE"}
TILDE_WORD = re.compile(r"(?:^|=)~")
LITERAL_TILDE = re.compile(r"['\"\\]~|~['\"\\]|\$'")


def git_folder(path: str, cwd: str) -> str:
    if TILDE_FORM.match(path):
        raise ValueError(f"cannot verify dynamic file target: {path}")
    dirs["bash_paths"]["refuse_special_folders"](f"{path}/.")
    folder = f"{path}/" if path.startswith("/") else path
    return dirs["expand_home"](drive_path(folder, cwd))


def git_folders(options: list[tuple[str, str]], cwd: str) -> list[str]:
    return [git_folder(value, cwd) for name, value in options if name == "-C"]


def has_literal_tilde(command: str) -> bool:
    return bool(LITERAL_TILDE.search(re.sub(r"\\\r?\n", "", command)))


def mark_tilde_words_dynamic(step: Any, literal_tilde: bool) -> Any:
    tilde_args = [bool(TILDE_WORD.search(arg)) for arg in step.args]
    tilde_outputs = [bool(TILDE_WORD.search(target)) for target in step.outputs]
    if not any(tilde_args + tilde_outputs):
        return step
    aligned = len(step.arg_dynamic) == len(step.args)
    changes_dir = step.program == "pushd" or (literal_tilde and step.program == "cd")
    if changes_dir or (any(tilde_args) and not aligned):
        raise ValueError(f"cannot verify dynamic target in {step.program} {' '.join(step.args)}")
    return replace(
        step,
        arg_dynamic=[a or b for a, b in zip(step.arg_dynamic, tilde_args, strict=True)]
        if aligned
        else step.arg_dynamic,
        output_dynamic=[a or b for a, b in zip(step.output_dynamic, tilde_outputs, strict=True)],
    )
