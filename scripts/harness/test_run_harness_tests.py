import contextlib
import importlib.util
import io
import os
import subprocess  # nosec B404
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().with_name("run-harness-tests.py")
TMPL = "import unittest\n{pre}class T(unittest.TestCase):\n    def test_x(self): {body}\n"


def load_module():
    spec = importlib.util.spec_from_file_location("run_harness_tests", SCRIPT)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RunHarnessTestsTest(unittest.TestCase):
    def setUp(self):
        self.module = load_module()

    def make_dir(self) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name)

    def write_case(self, folder: Path, name: str, pre: str = "", body: str = "") -> Path:
        path = folder / name
        path.write_text(TMPL.format(pre=pre, body=body) if body else pre, encoding="utf-8")
        return path

    def test_discovery_env_and_validation(self):
        root = self.make_dir()
        for name in ("test_disc_b.py", "helper.py"):
            (root / name).touch()
        self.write_case(root, "test_disc_a.py", body="pass")
        (root / "test_dir.py").mkdir()
        files = [p.name for p in self.module.find_test_files(root)]
        self.assertEqual(
            (files, self.module.count_discovered_tests(root)),
            (["test_disc_a.py", "test_disc_b.py"], 1),
        )
        for text, exp in (
            ("Ran 1 test in 0.001s\nOK\n", 1),
            ("Ran 2 tests in 0.01s\nRan 16 tests in 0.25s\n", 16),
            ("bad", None),
        ):
            self.assertEqual(self.module.parse_ran_count(text), exp)
        folder = Path("sample-harness")
        for env, exp in (({}, str(folder)), ({"PYTHONPATH": "old"}, f"{folder}{os.pathsep}old")):
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertEqual(self.module.child_env(folder)["PYTHONPATH"], exp)
        for bad in ("0", "-2"):
            with (
                self.subTest(bad=bad),
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as err,
            ):
                self.module.main(["--workers", bad])
            self.assertNotEqual(err.exception.code, 0)

    def test_runs_files_in_parallel_and_rejects_failures(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(self.module.main(["--workers", "2"], folder=self.make_dir()), 1)
        self.assertIn("no test_*.py", err.getvalue())
        root = self.make_dir()
        p1, p2 = self.write_case(root, "test_p1.py"), self.write_case(root, "test_p2.py")
        barrier = threading.Barrier(2, timeout=2.0)

        def fake_ok(path: Path, _folder: Path):
            barrier.wait()
            return self.module.FileResult(path, 0, 3, "Ran 3 tests in 0.01s")

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.module.main(
                ["--workers", "2"], folder=root, runner=fake_ok, discover=lambda _: 6
            )
        self.assertEqual((code, "Ran 6 tests across 2 files" in out.getvalue()), (0, True))
        cases = (
            ({p1: (1, 1, "boom"), p2: (0, 1, "")}, 2),
            ({p1: (0, None, ""), p2: (0, 1, "")}, 2),
            ({p1: (0, 1, ""), p2: (0, 1, "")}, 3),
        )
        for mapping, disc in cases:
            err = io.StringIO()
            with self.subTest(disc=disc), contextlib.redirect_stderr(err):
                code = self.module.main(
                    ["--workers", "2"],
                    folder=root,
                    runner=lambda p, _f, m=mapping: self.module.FileResult(p, *m[p]),
                    discover=lambda _, d=disc: d,
                )
            self.assertEqual((code, bool(err.getvalue())), (1, True))

    def test_run_file_invokes_coverage_unittest_with_pythonpath(self):
        folder = Path("fake-harness")
        done = subprocess.CompletedProcess(["py"], 0, stdout="", stderr="Ran 2 tests in 0.01s\n")
        with mock.patch("subprocess.run", return_value=done) as run_mock:
            result = self.module.run_file(folder / "test_sample.py", folder)
        self.assertEqual((result.returncode, result.ran), (0, 2))
        cmd = [sys.executable, "-m", "coverage", "run", "-m", "unittest", "test_sample"]
        self.assertEqual(run_mock.call_args.args[0], cmd)
        self.assertTrue(run_mock.call_args.kwargs["env"]["PYTHONPATH"].startswith(str(folder)))

    def test_neighbor_imports_and_failing_subprocess_with_real_unittest(self):
        def run_unit(path: Path, folder: Path):
            cmd = [sys.executable, "-m", "unittest", path.stem]
            env = self.module.child_env(folder)
            done = subprocess.run(cmd, check=False, env=env, capture_output=True, text=True)  # nosec B603
            ran = self.module.parse_ran_count(done.stderr)
            return self.module.FileResult(path, done.returncode, ran, done.stderr)

        root = self.make_dir()
        for name, pre, body in (
            ("test_nb_base.py", "def h(): return 42\n", "self.assertEqual(h(), 42)"),
            ("test_nb_user.py", "from test_nb_base import h\n", "self.assertEqual(h(), 42)"),
        ):
            self.write_case(root, name, pre, body)
        kw = {"folder": root, "runner": run_unit}
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.module.main(["--workers", "2"], **kw, discover=lambda _: 2), 0)
        self.write_case(root, "test_nb_fail.py", body="self.fail('x')")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.module.main(["--workers", "2"], **kw, discover=lambda _: 3), 1)

    @unittest.skipUnless(importlib.util.find_spec("coverage"), "coverage not installed")
    def test_per_process_coverage_files_combine_cleanly(self):
        base = self.make_dir()
        tests = base / "tests"
        tests.mkdir()
        (base / "pyproject.toml").write_text(
            "[tool.coverage.run]\nparallel = true\nsource = ['.']\n", encoding="utf-8"
        )
        t1 = self.write_case(tests, "test_cov_one.py", "V = 7\n", "self.assertEqual(V, 7)")
        t2 = self.write_case(
            tests, "test_cov_two.py", "from test_cov_one import V\n", "self.assertEqual(V, 7)"
        )
        with contextlib.chdir(base):
            self.assertEqual(
                (
                    self.module.run_file(t1, tests).returncode,
                    self.module.run_file(t2, tests).returncode,
                ),
                (0, 0),
            )
            self.assertEqual(len(list(base.glob(".coverage.*"))), 2)
            done = subprocess.run(
                [sys.executable, "-m", "coverage", "combine"],
                check=False,
                capture_output=True,
                text=True,
            )  # nosec B603
            self.assertEqual((done.returncode, (base / ".coverage").is_file()), (0, True))


if __name__ == "__main__":
    unittest.main()
