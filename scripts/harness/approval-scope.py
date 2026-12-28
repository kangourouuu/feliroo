import base64
import re
import runpy
from collections.abc import Callable
from fnmatch import fnmatchcase
from pathlib import Path

LISTS = runpy.run_path(str(Path(__file__).with_name("protected-paths.py")))
PROTECTED_PATHS = LISTS["HOOK_DENY"] + LISTS["APPROVAL_ONLY"]
GATE_SEVEN_PATHS = PROTECTED_PATHS + LISTS["GUARDRAIL_PATHS"]
NAMES_AT_ANY_DEPTH = {name.lower() for name in LISTS["GUARDRAIL_NAMES_AT_ANY_DEPTH"]}
FOLDERS_AT_ANY_DEPTH = {name.lower() for name in LISTS["GUARDRAIL_FOLDERS_AT_ANY_DEPTH"]}
ROOT_DEPENDENCY_FILES = LISTS["ROOT_DEPENDENCY_FILES"]
INLINE_SCRIPT_RE = re.compile(r"^﻿?# /// script[ \t]*\r?$", re.MULTILINE)
CHANGED_FILES_JQ = '.[] | select(.status != "removed") | .sha + " " + .filename'


def is_protected(path: str) -> bool:
    folded = path.lower()
    if folded.startswith(tuple(entry.lower() for entry in GATE_SEVEN_PATHS)):
        return True
    *folders, name = folded.split("/")
    if name in NAMES_AT_ANY_DEPTH or FOLDERS_AT_ANY_DEPTH.intersection(folders):
        return True
    return "/" not in folded and any(fnmatchcase(folded, name) for name in ROOT_DEPENDENCY_FILES)


def inline_script_paths(number: int, read_gh: Callable[..., str]) -> list[str]:
    endpoint = f"repos/{{owner}}/{{repo}}/pulls/{number}/files?per_page=100"
    listed = read_gh("api", endpoint, "--paginate", "--jq", CHANGED_FILES_JQ).splitlines()
    found = []
    for sha, path in (line.split(" ", 1) for line in listed if line.strip()):
        blob = read_gh("api", f"repos/{{owner}}/{{repo}}/git/blobs/{sha}", "--jq", ".content")
        if INLINE_SCRIPT_RE.search(base64.b64decode(blob).decode("utf-8", errors="replace")):
            found.append(path)
    return found


def approval_notes(pr: dict) -> list[str]:
    paths = [*(file["path"] for file in pr["files"]), *pr.get("previousPaths", [])]
    notes = [f"changes protected path: {path}" for path in paths if is_protected(path)]
    notes += [f"changes inline script metadata: {path}" for path in pr.get("inlineScriptPaths", [])]
    if len(pr["files"]) < pr["changedFiles"]:
        notes.append(f"protected paths checked in {len(pr['files'])} of {pr['changedFiles']} files")
    return notes
