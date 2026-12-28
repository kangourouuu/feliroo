import contextlib
import os
import shutil
import signal
import struct
import subprocess  # nosec B404
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

PASSED, FAILED, TOO_LONG, STOPPED = "passed", "failed", "time limit", "stopped"
if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    JOB_ACCESS = 0x0101
    EXTENDED_LIMITS = 9
    KILL_ON_CLOSE = struct.pack("16xI124x", 0x2000)
    KERNEL = ctypes.WinDLL("kernel32")
    KERNEL.CreateJobObjectW.argtypes = (wintypes.LPVOID, wintypes.LPCWSTR)
    KERNEL.CreateJobObjectW.restype = wintypes.HANDLE
    KERNEL.SetInformationJobObject.argtypes = (
        wintypes.HANDLE,
        ctypes.c_int,
        wintypes.LPCVOID,
        wintypes.DWORD,
    )
    KERNEL.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    KERNEL.OpenProcess.restype = wintypes.HANDLE
    KERNEL.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    KERNEL.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
    KERNEL.CloseHandle.argtypes = (wintypes.HANDLE,)


class Session(NamedTuple):
    source: Path
    stop: threading.Event
    deadline: float

    def seconds_left(self) -> float:
        return self.deadline - time.monotonic()

    def is_over(self) -> bool:
        return self.stop.is_set() or self.seconds_left() <= 0


class Edit(NamedTuple):
    path: str
    content: bytes


class TestRun(NamedTuple):
    state: str
    seconds: float


def clean_environment(scratch: Path) -> dict[str, str]:
    kept = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith(("GIT_", "GITHUB_", "COVERAGE_"))
    }
    folders = dict.fromkeys(("TMPDIR", "TEMP", "TMP"), str(scratch))
    return kept | folders | {"PYTHONDONTWRITEBYTECODE": "1"}


@contextlib.contextmanager
def stop_leftovers(process: subprocess.Popen[bytes]) -> Iterator[None]:
    if sys.platform == "win32":
        job = KERNEL.CreateJobObjectW(None, None)
        KERNEL.SetInformationJobObject(job, EXTENDED_LIMITS, KILL_ON_CLOSE, len(KILL_ON_CLOSE))
        handle = KERNEL.OpenProcess(JOB_ACCESS, False, process.pid)
        KERNEL.AssignProcessToJobObject(job, handle)
        KERNEL.CloseHandle(handle)
        try:
            yield
        finally:
            KERNEL.TerminateJobObject(job, 1)
            KERNEL.CloseHandle(job)
            process.kill()
            process.wait()
    else:
        try:
            yield
        finally:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(process.pid, signal.SIGKILL)
            process.wait()


def wait_for_end(
    process: subprocess.Popen[bytes], session: Session, start: float, limit: float
) -> str:
    while process.poll() is None:
        if session.is_over():
            return STOPPED
        if time.monotonic() - start > limit:
            return TOO_LONG
        session.stop.wait(0.05)
    return PASSED if process.returncode == 0 else FAILED


def run_test(session: Session, test: str, limit: float, edit: Edit | None = None) -> TestRun:
    if session.is_over():
        return TestRun(STOPPED, 0.0)
    parent = session.source.parent
    with tempfile.TemporaryDirectory(
        prefix="run-", dir=parent, ignore_cleanup_errors=True
    ) as folder:
        copy, scratch = Path(folder, "copy"), Path(folder, "scratch")
        shutil.copytree(session.source, copy, symlinks=True)
        scratch.mkdir()
        env = clean_environment(scratch)
        if edit:
            (copy / edit.path).write_bytes(edit.content)
            hide = ["git", "update-index", "--assume-unchanged", "--", edit.path]
            subprocess.run(hide, cwd=copy, env=env, check=True)  # nosec B603
        tests, _, name = test.rpartition("/")
        start = time.monotonic()
        process = subprocess.Popen(  # nosec B603
            [sys.executable, "-m", "unittest", "discover", "-f", "-s", tests, "-p", name],
            cwd=copy,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        with stop_leftovers(process):
            state = wait_for_end(process, session, start, limit)
            seconds = time.monotonic() - start
        return TestRun(state, seconds)
