import ast
import os
import runpy
import subprocess  # nosec B404
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path
from typing import Any, NamedTuple

runs = runpy.run_path(str(Path(__file__).with_name("run-test-in-copy.py")))
run_test = runs["run_test"]
PASSED, FAILED = runs["PASSED"], runs["FAILED"]
TOO_LONG, STOPPED, UNSTABLE = runs["TOO_LONG"], runs["STOPPED"], "unstable"
LEAST_SECONDS = 30.0
SLOWER_THAN_BEFORE = 4
NO_TEST, UNNOTICED, NOT_VALID = "no test selected", "unnoticed", "not valid"
NOT_TRIED, NOTICED = "not tried", "noticed"


class Trial(NamedTuple):
    path: str
    content: bytes
    tests: list[str]


class Outcome(NamedTuple):
    result: str
    test: str = ""
    relies_on: frozenset[str] = frozenset()


class Results(NamedTuple):
    outcomes: list[Outcome]
    failing: list[str]
    unstable: list[str]
    slow: list[str]


def git(folder: Path, *args: str) -> str:
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    done = subprocess.run(  # nosec B603, B607
        ["git", *args], cwd=folder, env=env, check=True, stdout=subprocess.PIPE
    )
    return done.stdout.decode("utf-8", "surrogateescape")


def copy_commit(root: Path, commit: str, copy: Path) -> None:
    git(root, "clone", "--quiet", "--shared", "--no-checkout", str(root), str(copy))
    git(copy, "checkout", "--quiet", "--detach", commit)
    git(copy, "remote", "remove", "origin")


def is_python(content: bytes) -> bool:
    try:
        ast.parse(content)
    except SyntaxError:
        return False
    return True


class Trials:
    def __init__(self, session: Any, jobs: int) -> None:
        self.session, self.jobs = session, jobs
        self.before: dict[str, Any] = {}
        self.unstable: set[str] = set()

    def run_unchanged(self, test: str) -> Any:
        return run_test(self.session, test, self.session.seconds_left() / 2)

    def run_changed(self, trial: Trial, test: str) -> str:
        limit = max(LEAST_SECONDS, SLOWER_THAN_BEFORE * self.before[test].seconds)
        edit = runs["Edit"](trial.path, trial.content)
        first = run_test(self.session, test, limit, edit).state
        if first in (PASSED, STOPPED):
            return first
        unchanged = run_test(self.session, test, limit).state
        again = run_test(self.session, test, limit, edit).state if unchanged == PASSED else PASSED
        if STOPPED in (unchanged, again):
            return STOPPED
        if again == PASSED:
            self.unstable.add(test)
            return UNSTABLE
        return first

    def try_change(self, trial: Trial) -> Outcome:
        if not trial.tests:
            return Outcome(NO_TEST)
        if not is_python(trial.content):
            return Outcome(NOT_VALID)
        passed, is_complete = set(), True
        for test in trial.tests:
            state = self.before[test].state
            if state == FAILED or test in self.unstable:
                continue
            if state == PASSED:
                state = self.run_changed(trial, test)
                if state in (FAILED, TOO_LONG):
                    note = f"{test}, {state}" if state == TOO_LONG else test
                    return Outcome(NOTICED, note, frozenset([test]))
            if state == PASSED:
                passed.add(test)
            elif state != UNSTABLE:
                is_complete = False
        if not is_complete:
            return Outcome(NOT_TRIED)
        return Outcome(UNNOTICED, "", frozenset(passed)) if passed else Outcome(NOT_VALID)

    def try_all(self, trials: list[Trial]) -> list[Outcome]:
        outcomes = self.run_together(self.try_change, trials)
        while doubtful := [
            number
            for number, outcome in enumerate(outcomes)
            if outcome.relies_on and outcome.relies_on <= self.unstable
        ]:
            repeated = self.run_together(self.try_change, [trials[number] for number in doubtful])
            for number, outcome in zip(doubtful, repeated, strict=True):
                outcomes[number] = outcome
        return outcomes

    def run_together[Item, Result](
        self, function: Callable[[Item], Result], items: list[Item]
    ) -> list[Result]:
        with ThreadPoolExecutor(self.jobs) as pool:
            try:
                futures = [pool.submit(function, item) for item in items]
                while wait(futures, timeout=0.2).not_done:
                    continue
            except BaseException:
                self.session.stop.set()
                pool.shutdown(wait=False, cancel_futures=True)
                raise
        return [future.result() for future in futures]


def try_changes(copy: Path, trials: list[Trial], jobs: int, deadline: float) -> Results:
    work = Trials(runs["Session"](copy, threading.Event(), deadline), jobs)
    tests = list(dict.fromkeys(test for trial in trials for test in trial.tests))
    work.before = dict(zip(tests, work.run_together(work.run_unchanged, tests), strict=True))
    outcomes = work.try_all(trials)
    states = {test: run.state for test, run in sorted(work.before.items())}
    failing = [test for test, state in states.items() if state == FAILED]
    slow = [test for test, state in states.items() if state in (TOO_LONG, STOPPED)]
    return Results(outcomes, failing, sorted(work.unstable), slow)
