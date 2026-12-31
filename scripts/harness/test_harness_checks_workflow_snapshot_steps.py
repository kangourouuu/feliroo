import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "harness-checks.yml"
PINS = ROOT / "requirements-snapshots.txt"
RUN_LINE = re.compile(r"(?m)^        run: (.*)$")
JOB = re.compile(r"(?ms)^  ([\w-]+):\n(    .*?)(?=^  \S|\Z)")
SYSTEM_INSTALL = "python3 -m pip install --quiet --require-hashes -r requirements-snapshots.txt"
MAKE_ENVIRONMENT = "uv venv --quiet --python 3.14 .venv"
FILL_ENVIRONMENT = "uv pip install --quiet --require-hashes -r requirements-snapshots.txt"
UV_COVERAGE = "uv run --quiet --no-project --python 3.14 --with coverage==7.18.0 --"
SNAPSHOT_TESTS = (
    f'{UV_COVERAGE} coverage run -m unittest discover -s scripts/snapshots -p "test_*.py"'
)
COMBINE = f"{UV_COVERAGE} coverage combine"
SNAPSHOT_REPORT = f'{UV_COVERAGE} coverage report --fail-under=80 --include="scripts/snapshots/*"'
STEPS_IN_ORDER = {
    "harness-checks": (
        SYSTEM_INSTALL,
        MAKE_ENVIRONMENT,
        FILL_ENVIRONMENT,
        SNAPSHOT_TESTS,
        COMBINE,
        SNAPSHOT_REPORT,
    ),
    "code-evidence": (SYSTEM_INSTALL,),
}
INSTALLS = (SYSTEM_INSTALL, MAKE_ENVIRONMENT, FILL_ENVIRONMENT)
TEST_RUN = re.compile(r"unittest|run-harness-tests\.py|check-test-strength\.py")
WITH_OPTION = re.compile(r"--with(?:-\S+)?[ =]\S+")
PIN = re.compile(r"[a-z0-9-]+==\S+(?: --hash=sha256:[0-9a-f]{64})+")


def find_order_problems(job: str, commands: list[str]) -> list[str]:
    steps = STEPS_IN_ORDER[job]
    problems = [f"{job}: not there once: {step}" for step in steps if commands.count(step) != 1]
    if problems:
        return problems
    positions = [commands.index(step) for step in steps]
    if positions != sorted(positions):
        problems.append(f"{job}: steps out of order")
    first_test = next(i for i, command in enumerate(commands) if TEST_RUN.search(command))
    if any(commands.index(step) > first_test for step in steps if step in INSTALLS):
        problems.append(f"{job}: tests run before an install")
    return problems


def find_workflow_problems(text: str) -> list[str]:
    jobs = dict(JOB.findall(text.partition("\njobs:\n")[2]))
    problems = []
    for job in STEPS_IN_ORDER:
        problems += find_order_problems(job, RUN_LINE.findall(jobs.get(job, "")))
    if set(WITH_OPTION.findall(text)) != {"--with coverage==7.18.0"}:
        problems.append("another --with option")
    if set(re.findall(r"coverage==[^\s\"]+", text)) != {"coverage==7.18.0"}:
        problems.append("another coverage version")
    if "pyyaml" in text.lower():
        problems.append("pyyaml is named")
    return problems


def find_pin_problems(text: str) -> list[str]:
    lines = re.sub(r"\\\n\s*", "", text).splitlines()
    packages = [line for line in lines if line.strip() and not line.lstrip().startswith("#")]
    problems = [f"not pinned with a hash: {p[:40]}" for p in packages if not PIN.fullmatch(p)]
    yaml_pins = [p.split()[0] for p in packages if p.lower().startswith("pyyaml")]
    if yaml_pins != ["pyyaml==6.0.4"]:
        problems.append(f"pyyaml pins: {yaml_pins}")
    return problems


class SnapshotStepsTest(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def assert_change_is_reported(self, old: str, new: str, problem: str) -> None:
        self.assertIn(old, self.text)
        self.assertIn(problem, find_workflow_problems(self.text.replace(old, new, 1)))

    def test_the_test_environment_is_installed_with_hashes(self):
        self.assertEqual([], find_workflow_problems(self.text))

    def test_removing_a_step_from_either_job_is_reported(self):
        for job, steps in STEPS_IN_ORDER.items():
            before, name, after = self.text.partition(f"\n  {job}:\n")
            for step in steps:
                with self.subTest(job=job, step=step):
                    line = f"        run: {step}\n"
                    self.assertIn(line, after)
                    mutated = before + name + after.replace(line, "", 1)
                    problem = f"{job}: not there once: {step}"
                    self.assertIn(problem, find_workflow_problems(mutated))

    def test_an_install_without_hashes_is_reported(self):
        for step in (SYSTEM_INSTALL, FILL_ENVIRONMENT):
            with self.subTest(step=step):
                loose = step.replace("--require-hashes ", "")
                problem = f"harness-checks: not there once: {step}"
                self.assert_change_is_reported(step, loose, problem)

    def test_filling_the_environment_before_making_it_is_reported(self):
        swapped = self.text.replace(MAKE_ENVIRONMENT, "SWAP", 1)
        swapped = swapped.replace(FILL_ENVIRONMENT, MAKE_ENVIRONMENT, 1)
        swapped = swapped.replace("SWAP", FILL_ENVIRONMENT, 1)
        self.assertIn("harness-checks: steps out of order", find_workflow_problems(swapped))

    def test_running_tests_before_an_install_is_reported(self):
        cases = (
            ("harness-checks", "        run: python3 -m unittest\n"),
            ("harness-checks", "        run: python3 scripts/harness/run-harness-tests.py\n"),
            ("code-evidence", "        run: python3 -m unittest\n"),
        )
        for job, early in cases:
            with self.subTest(job=job, early=early.strip()):
                start = f"\n  {job}:\n"
                self.assertIn(start, self.text)
                mutated = self.text.replace(start, f"{start}    steps:\n{early}", 1)
                problem = f"{job}: tests run before an install"
                self.assertIn(problem, find_workflow_problems(mutated))

    def test_another_way_to_add_packages_is_reported(self):
        used = "--with coverage==7.18.0"
        for extra in ("--with-requirements requirements-snapshots.txt", "--with bs4"):
            with self.subTest(extra=extra):
                self.assert_change_is_reported(used, f"{used} {extra}", "another --with option")

    def test_another_coverage_version_is_reported(self):
        self.assert_change_is_reported(
            "coverage==7.18.0", "coverage==7.17.0", "another coverage version"
        )

    def test_installing_pyyaml_on_its_own_is_reported(self):
        self.assert_change_is_reported('"uv==', '"PyYAML==6.0.4" "uv==', "pyyaml is named")


class SnapshotPinsTest(unittest.TestCase):
    def setUp(self):
        self.text = PINS.read_text(encoding="utf-8")

    def test_every_package_is_pinned_with_a_hash(self):
        self.assertEqual([], find_pin_problems(self.text))

    def test_a_package_without_a_version_or_hash_is_reported(self):
        for added in ("lxml==6.0.0\n", "lxml>=6 --hash=sha256:" + "0" * 64 + "\n"):
            with self.subTest(added=added):
                problem = f"not pinned with a hash: {added.strip()[:40]}"
                self.assertIn(problem, find_pin_problems(self.text + added))

    def test_another_pyyaml_version_is_reported(self):
        mutated = self.text.replace("pyyaml==6.0.4", "pyyaml==6.0.3", 1)
        self.assertIn("pyyaml pins: ['pyyaml==6.0.3']", find_pin_problems(mutated))


if __name__ == "__main__":
    unittest.main()
