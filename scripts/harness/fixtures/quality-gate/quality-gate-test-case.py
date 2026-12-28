import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess  # nosec B404
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[4]
SCRIPT_PATH = REPO_ROOT / "scripts" / "harness" / "quality-gate.py"
RECORDED = json.loads(Path(__file__).with_name("recorded-tool-results.json").read_text())
SCAN = "secrets"
SAMPLE = "scripts/harness/sample.py"
CLEAN = "count: int = 1\n"
ACCESS_KEY_LINE = 'aws = "AKIA' + 'IOSFODNN7EXAMPLQ"\n'
GIT = shutil.which("git") or "git"
TOOL_CHECKS = {
    ("ruff", "check"): "lint",
    ("ruff", "format"): "format",
    ("mypy", f"--cache-dir={os.devnull}"): "types",
    ("bandit", "-q"): "security",
    ("detect-secrets-hook", "--baseline"): SCAN,
}


def read_exported(tree: Path, name: str) -> str:
    path = tree / name
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def recorded_tool_result(check: str, tool: list[str], tree: Path) -> tuple[int, str]:
    names = tool[tool.index("--") + 1 :]
    if check != SCAN:
        for name in names:
            if read_exported(tree, name) == RECORDED[check]["source"]:
                return 1, RECORDED[check]["output"].replace(SAMPLE, name)
        return 0, ""
    baseline = Path(tool[2])
    known = json.loads(baseline.read_text(encoding="utf-8"))["results"]
    for name in names:
        lines = read_exported(tree, name).splitlines(keepends=True)
        if ACCESS_KEY_LINE in lines and name not in known:
            return 1, RECORDED["new-secret"]["output"]
        if ACCESS_KEY_LINE in lines and known[name] != lines.index(ACCESS_KEY_LINE) + 1:
            baseline.write_text("updated by the hook", encoding="utf-8")
            return 3, RECORDED["outdated-baseline"]["output"]
    return 0, ""


class QualityGateTestCase(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("quality_gate", SCRIPT_PATH)
        self.gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.gate)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.repo = self.temp / "repo"
        self.repo.mkdir()
        git_config = self.temp / "gitconfig"
        git_config.write_text("[user]\nname = Test\nemail = test@example.com\n")
        env = self.gate.environment_without_git() | {"GIT_CONFIG_GLOBAL": str(git_config)}
        self.uv_calls, self.real_run = [], subprocess.run
        for patch in (
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch.object(subprocess, "run", self.run_without_uv),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.git("init", "-q", "-b", "main")
        self.write({"pyproject.toml": "", ".secrets.baseline": '{"results": {}}\n'})
        self.commit({SAMPLE: CLEAN, ".gitignore": "ignored.txt\n"})
        self.git("update-ref", "refs/remotes/origin/develop", "HEAD")

    def run_without_uv(self, command, **options):
        if command[0] == "uv":
            self.uv_calls.append(command)
            raise FileNotFoundError(2, "No such file or directory", "uv")
        return self.real_run(command, **options)

    def fake_runner(self, command, cwd, env):
        if command[0] != "uv":
            return self.gate.run_command(command, cwd, env)
        tool = command[command.index("--") + 1 :]
        code, output = recorded_tool_result(TOOL_CHECKS[tuple(tool[:2])], tool, cwd)
        return subprocess.CompletedProcess(command, code, output, "")

    def git(self, *args):
        return subprocess.check_output([GIT, *args], cwd=self.repo, text=True)  # nosec B603

    def write(self, files):
        for name, content in files.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")

    def commit(self, files):
        self.write(files)
        self.git("add", "--all")
        self.git("commit", "-q", "--allow-empty", "-m", "[chore] Change files")

    def run_gate(self, *args, **options):
        runner = options.get("runner", self.fake_runner)
        injected = {"runner": runner} if runner else {}
        output = io.StringIO()
        streams = contextlib.redirect_stdout(output), contextlib.redirect_stderr(output)
        with contextlib.chdir(self.repo), streams[0], streams[1]:
            code = self.gate.main(list(args), **injected)
        return code, output.getvalue()

    def assert_gate(self, expected_code, expected_results, *args, **options):
        code, output = self.run_gate(*args, **options)
        lines = output.splitlines()
        for check, result in expected_results.items():
            self.assertIn(f"{check}: {result}", lines, output)
        self.assertEqual(code, expected_code, output)
        return output
