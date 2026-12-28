import runpy
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "quality-gate"
fixture = runpy.run_path(str(FIXTURES / "quality-gate-test-case.py"))
QualityGateTestCase: Any = fixture["QualityGateTestCase"]
CLEAN, SAMPLE = fixture["CLEAN"], fixture["SAMPLE"]
UNCHANGED = (
    "scripts/reader.py",
    "scripts/reader/sample.py",
    "scripts/pages.github/call-a.py",
    "scripts/-dash.py",
    "scripts/thẻ-xanh.py",
)
PATHS_THAT_TOOLS_SKIP_BY_NAME = (
    "scripts/pages.github/call-a.py",
    "scripts/tool.eggs/call-a.py",
    "scripts/MYCVS/call-a.py",
    "scripts/dev/null.py",
)


class ToolFilesTest(QualityGateTestCase):
    def setUp(self):
        super().setUp()
        self.commit(dict.fromkeys((*UNCHANGED, "outside.py", "scripts/notes.md"), CLEAN))
        self.git("update-ref", "refs/remotes/origin/develop", "HEAD")
        self.commit({SAMPLE: "count: int = 2\n"})
        self.write({"scripts/untracked.py": CLEAN})

    def tool_call(self, name):
        calls = []

        def recording_runner(command, cwd, env):
            tool = command[command.index("--") + 1 :] if command[0] == "uv" else []
            if tool[:1] == [name]:
                calls.append(tool)
            return self.fake_runner(command, cwd, env)

        self.run_gate(runner=recording_runner)
        self.assertEqual(len(calls), 1)
        return calls[0]

    def test_types_and_security_get_every_tracked_python_file_in_the_scripts_folder(self):
        for name in ("mypy", "bandit"):
            with self.subTest(tool=name):
                tool = self.tool_call(name)
                files = tool[tool.index("--") + 1 :] if "--" in tool else tool
                self.assertCountEqual(files, [SAMPLE, *UNCHANGED])

    def test_security_replaces_the_default_exclusions_with_one_that_matches_no_path(self):
        tool = self.tool_call("bandit")
        self.assertIn("-x", tool)
        excluded = tool[tool.index("-x") + 1]
        self.assertNotIn(",", excluded)
        for path in PATHS_THAT_TOOLS_SKIP_BY_NAME:
            with self.subTest(path=path):
                self.assertNotIn(excluded, path)
