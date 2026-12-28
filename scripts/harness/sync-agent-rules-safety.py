import os
import runpy
from pathlib import Path

copies = runpy.run_path(str(Path(__file__).with_name("sync-agent-copies.py")))


def require_unlinked_paths(source: Path, target: Path) -> None:
    source, target = Path(os.path.abspath(source)), Path(os.path.abspath(target))
    stop_at = copies["ancestor_stop"](source, target)
    for label, path in (("source", source), ("target", target)):
        linked = copies["find_symlink_ancestor"](path, stop_at)
        if linked is not None:
            raise ValueError(f"{linked}: symlinked {label} path is not allowed")


def read_rule_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise ValueError(f"{path.name}: not valid UTF-8, {error.reason}") from error
