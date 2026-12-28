import os
import posixpath
import re
import sys
import tempfile
from itertools import accumulate

GIT_BASH_DRIVE = re.compile(r"^(?:/proc/cygdrive|/cygdrive)?/([A-Za-z])(?=/)", re.IGNORECASE)
BARE_DRIVE_ROOT = re.compile(
    r"(?:/proc)?/cygdrive|(?:/proc/cygdrive|/cygdrive)?/[A-Za-z]", re.IGNORECASE
)
WINDOWS_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")
HOME_PREFIX = re.compile(r"~(?=/|$)")
STDIN_NAME = re.compile(
    r"(?:\.\./)*(?:(?:dev/)?stdin|(?:(?:(?:dev|(?:proc/)?self)/)?fd/)?(?P<number>\d+))",
    re.IGNORECASE,
)
STDIN_DEVICE = re.compile(r"/{1,2}dev/(?:stdin|fd/(?P<number>\d+))", re.IGNORECASE)
ACCEPTED_DEVICE = re.compile(r"/dev/(?:null|stdin|stdout|stderr|tty|fd/[0-9]+)?|/proc/")
PROCESS_DRIVE = re.compile(r"/proc/cygdrive/[a-z]/", re.IGNORECASE)


def with_slashes(path: str) -> str:
    if sys.platform != "win32" or path.startswith("\\"):
        return path
    return path.replace("\\", "/")


def is_drive_root(path: str) -> bool:
    normal = posixpath.normpath(with_slashes(path))
    return sys.platform == "win32" and bool(BARE_DRIVE_ROOT.fullmatch(normal))


def expand_home(path: str) -> str:
    home = os.environ.get("HOME")
    if os.name == "nt" and home and HOME_PREFIX.match(path):
        return home + path[1:]
    return os.path.expanduser(path)


def temporary_folder() -> str:
    named = os.environ.get("TMP") or os.environ.get("TEMP") or ""
    return named if named or os.name == "nt" else tempfile.gettempdir()


def escapes(path: str) -> bool:
    parts = path.replace("\\", "/").split("/")
    depths = accumulate(-1 if part == ".." else int(part not in ("", ".")) for part in parts)
    return min(depths) < 0


def leaves_root(cwd: str, path: str) -> bool:
    if not WINDOWS_DRIVE.match(cwd):
        return False
    temp = temporary_folder()
    roots = (cwd[:2], temp, temp and os.path.realpath(temp))
    folder, *starts = (text.replace("\\", "/").rstrip("/").casefold() for text in (cwd, *roots))
    inside = [start for start in starts if f"{folder}/".startswith(f"{start}/")]
    return any(escapes(f"{folder[len(start) :]}/{path}") for start in inside)


def path_below(path: str, folder: list[str]) -> str | None:
    seen: list[str] = []
    parts = path.split("/") if path.startswith("/") else []
    for index, part in enumerate(parts, start=1):
        if part == "..":
            del seen[-1:]
        elif part not in ("", "."):
            seen.append(part.casefold())
        if seen == folder:
            return "/".join(parts[index:])
    return None


def refuse_special_folders(path: str) -> None:
    if sys.platform != "win32" or ACCEPTED_DEVICE.fullmatch(path):
        return
    named = with_slashes(path)
    drive = PROCESS_DRIVE.match(named)
    if drive and not escapes(named[drive.end() :]):
        return
    if any(path_below(named, [folder]) is not None for folder in ("proc", "dev")):
        raise ValueError(
            f"agents do not reach files through /proc or /dev; cannot verify the folder of {path}"
        )


def drive_path(path: str, cwd: str = "") -> str:
    if sys.platform != "win32":
        return path
    path = with_slashes(path)
    if not path.startswith("/"):
        in_home = HOME_PREFIX.match(path)
        base, rest = (expand_home("~"), path[1:]) if in_home else (cwd, path)
        if leaves_root(base, rest):
            raise ValueError(f"cannot verify {path}, which climbs above the drive root or /tmp")
        return path
    below = path_below(path, ["tmp"])
    if below is not None:
        if escapes(below):
            raise ValueError(f"cannot verify {path}, which climbs out of /tmp")
        temp = temporary_folder()
        if not temp:
            raise ValueError(f"cannot verify the folder of {path} without TMP or TEMP")
        return f"{temp}/{below}"
    normal = posixpath.join(posixpath.normpath(path), *[""] * path.endswith("/"))
    return GIT_BASH_DRIVE.sub(lambda match: f"{match[1].upper()}:", normal, count=1)


def path_readings(path: str, cwd: str) -> list[str]:
    refuse_special_folders(path)
    readings = [expand_home(drive_path(path, cwd))]
    native = os.path.expanduser(with_slashes(path))
    if cwd or os.path.isabs(native):
        readings.append(native)
    return list(dict.fromkeys(readings))


def normalize_script_path(path: str, cwd: str) -> str:
    if sys.platform == "win32":
        path = with_slashes(path)
        by_folder = not cwd or leaves_root(cwd, path)
        name = STDIN_NAME.fullmatch(posixpath.normpath(path)) if by_folder else None
        if ".." not in path:
            name = name or STDIN_DEVICE.fullmatch(posixpath.normpath(path))
        if name:
            return f"/dev/fd/{name['number']}" if name["number"] else "/dev/stdin"
        refuse_special_folders(path)
    joined = path if path.startswith("/") else posixpath.join(cwd, path)
    normalized = posixpath.normpath(joined)
    return "/" + normalized.lstrip("/") if normalized.startswith("/") else normalized
