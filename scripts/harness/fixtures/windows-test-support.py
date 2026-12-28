import shutil
import unittest
from pathlib import Path

WINDOWS_PRIVILEGE_NOT_HELD = 1314


def symlink_or_skip(link, target):
    try:
        link.symlink_to(target, target_is_directory=Path(target).is_dir())
    except OSError as error:
        if getattr(error, "winerror", None) != WINDOWS_PRIVILEGE_NOT_HELD:
            raise
        raise unittest.SkipTest(f"symlink creation refused, Developer Mode needed: {error}")


def find_sh():
    return shutil.which("sh")
