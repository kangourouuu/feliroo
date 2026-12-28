import contextlib
import importlib.util
import io
import json
import shutil
import subprocess  # nosec B404
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HARNESS_DIR = Path(__file__).resolve().parent
SCRIPT_PATH = HARNESS_DIR / "run-evals.py"
EVALS_DIR = HARNESS_DIR.parents[1] / "evals"


def load_module():
    spec = importlib.util.spec_from_file_location("run_evals", SCRIPT_PATH)
    if spec is None or spec.loader is None:
        raise FileNotFoundError(SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MultiSetRunnerTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()

    def run_main(self, root: Path) -> tuple[int, str]:
        output = io.StringIO()
        with (
            mock.patch.object(subprocess, "run", side_effect=AssertionError("network call")),
            mock.patch("urllib.request.urlopen", side_effect=AssertionError("network call")),
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(output),
        ):
            code = self.mod.main([], root=root)
        return code, output.getvalue()

    def test_saved_sets_have_case_and_set_summaries(self):
        code, output = self.run_main(EVALS_DIR)
        self.assertEqual(code, 0, output)
        for name in ("reviewer", "handoff", "gates"):
            self.assertRegex(output, rf"{name}: \d+ of \d+ cases passed")

    def test_failures_in_handoff_and_gate_sets_fail_the_run(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "evals"
            shutil.copytree(EVALS_DIR / "reviewer", root / "reviewer")
            handoff = root / "handoff" / "invalid-spec"
            handoff.mkdir(parents=True)
            (handoff / "expected.json").write_text(
                json.dumps({"kind": "spec", "accept": True}), encoding="utf-8"
            )
            (handoff / "input.md").write_text("", encoding="utf-8")
            gates = root / "gates"
            gate_case = gates / "invalid-facts"
            gate_case.mkdir(parents=True)
            (gates / "base.json").write_text("{}", encoding="utf-8")
            (gate_case / "expected.json").write_text(
                json.dumps({"failed": [], "rule": "all gates pass"}), encoding="utf-8"
            )
            (gate_case / "facts.json").write_text("{}", encoding="utf-8")
            code, output = self.run_main(root)
        self.assertEqual(code, 1, output)
        self.assertIn("FAIL invalid-spec", output)
        self.assertIn("FAIL invalid-facts", output)

    def test_saved_report_cases_name_their_dispatch(self):
        cases = sorted((EVALS_DIR / "handoff").glob("report-*"))
        self.assertEqual(len(cases), 8)
        for case in cases:
            with self.subTest(case=case.name):
                lines = (case / "input.md").read_text(encoding="utf-8").splitlines()
                self.assertIn("**Dispatch:** ctx_1", lines)


if __name__ == "__main__":
    unittest.main()
