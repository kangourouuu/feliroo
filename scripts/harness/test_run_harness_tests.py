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


def load_module():
    spec = importlib.util.spec_from_file_location("run_harness_tests", SCRIPT)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_test(folder: Path, name: str, body: str) -> Path:
    path = folder / name
    path.write_text(body, encoding="utf-8")
    return path


class RunHarnessTestsUnitTest(unittest.TestCase):
    def setUp(self):
        self.module = load_module()

    def test_find_test_files_and_parse_ran_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_test(root, "test_disc_b.py", "")
            write_test(
                root,
                "test_disc_a.py",
                "import unittest\nclass D(unittest.TestCase):\n    def test_d(self): pass\n",
            )
            write_test(root, "helper.py", "")
            (root / "test_dir.py").mkdir()
            found = [p.name for p in self.module.find_test_files(root)]
            self.assertEqual(found, ["test_disc_a.py", "test_disc_b.py"])
            self.assertEqual(self.module.count_discovered_tests(root), 1)
        self.assertEqual(self.module.parse_ran_count("Ran 1 test in 0.001s\nOK\n"), 1)
        self.assertEqual(
            self.module.parse_ran_count("Ran 2 tests in 0.01s\nRan 16 tests in 0.25s\n"), 16
        )
        self.assertIsNone(self.module.parse_ran_count("no summary line"))

    def test_child_env_and_invalid_workers(self):
        folder = Path("/tmp/sample-harness")
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(self.module.child_env(folder)["PYTHONPATH"], str(folder))
        with mock.patch.dict(os.environ, {"PYTHONPATH": "/existing/path"}, clear=True):
            self.assertEqual(
                self.module.child_env(folder)["PYTHONPATH"], f"{folder}{os.pathsep}/existing/path"
            )
        for bad in ("0", "-2"):
            with self.subTest(bad=bad), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    self.module.main(["--workers", bad])
                self.assertNotEqual(raised.exception.code, 0)

    def test_fails_when_no_test_file_is_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = self.module.main(["--workers", "2"], folder=Path(tmp))
            self.assertEqual(code, 1)
            self.assertIn("no test_*.py", err.getvalue())

    def test_runs_files_in_parallel_and_checks_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_test(root, "test_p1.py", "")
            write_test(root, "test_p2.py", "")
            barrier = threading.Barrier(2, timeout=2.0)

            def fake_runner(path: Path, _folder: Path):
                barrier.wait()
                return self.module.FileResult(path, 0, 3, "", "Ran 3 tests in 0.01s\n")

            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = self.module.main(
                    ["--workers", "2"], folder=root, runner=fake_runner, discover=lambda _: 6
                )
            self.assertEqual(code, 0)
            self.assertIn("Ran 6 tests across 2 files", out.getvalue())

    def test_fails_on_file_failure_missing_count_or_count_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p1, p2 = write_test(root, "test_m1.py", ""), write_test(root, "test_m2.py", "")
            cases = (
                ("nonzero", {p1: (1, 1, "boom"), p2: (0, 1, "")}, 2),
                ("missing_count", {p1: (0, None, ""), p2: (0, 1, "")}, 2),
                ("mismatch", {p1: (0, 1, ""), p2: (0, 1, "")}, 3),
            )
            for label, mapping, discovered in cases:
                with self.subTest(label=label):
                    err = io.StringIO()

                    def fake_runner(path: Path, _folder: Path, m=mapping):
                        return self.module.FileResult(path, m[path][0], m[path][1], "", m[path][2])

                    with contextlib.redirect_stderr(err):
                        code = self.module.main(
                            ["--workers", "2"],
                            folder=root,
                            runner=fake_runner,
                            discover=lambda _, d=discovered: d,
                        )
                    self.assertEqual(code, 1)
                    self.assertTrue(err.getvalue())

    def test_run_file_invokes_coverage_unittest_with_pythonpath(self):
        folder = Path("/tmp/fake-harness")
        done = subprocess.CompletedProcess(
            ["python3"], 0, stdout="", stderr="Ran 2 tests in 0.01s\n"
        )
        with mock.patch("subprocess.run", return_value=done) as run_mock:
            result = self.module.run_file(folder / "test_sample.py", folder)
        self.assertEqual((result.returncode, result.ran), (0, 2))
        cmd = [sys.executable, "-m", "coverage", "run", "-m", "unittest", "test_sample"]
        self.assertEqual(run_mock.call_args.args[0], cmd)
        self.assertTrue(run_mock.call_args.kwargs["env"]["PYTHONPATH"].startswith(str(folder)))


class RunHarnessTestsSubprocessTest(unittest.TestCase):
    def setUp(self):
        self.module = load_module()

    def run_unittest_only(self, path: Path, folder: Path):
        done = subprocess.run(  # nosec B603
            [sys.executable, "-m", "unittest", path.stem],
            check=False,
            env=self.module.child_env(folder),
            capture_output=True,
            text=True,
        )
        ran = self.module.parse_ran_count(done.stderr)
        return self.module.FileResult(path, done.returncode, ran, done.stdout, done.stderr)

    def test_neighbor_imports_and_failing_subprocess_with_real_unittest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            s1 = "import unittest\ndef h(): return 42\nclass B(unittest.TestCase):\n    def test_b(self): self.assertEqual(h(), 42)\n"
            s2 = "import unittest\nfrom test_nb_base import h\nclass U(unittest.TestCase):\n    def test_u(self): self.assertEqual(h(), 42)\n"
            s3 = "import unittest\nclass F(unittest.TestCase):\n    def test_f(self): self.fail('x')\n"
            write_test(root, "test_nb_base.py", s1)
            write_test(root, "test_nb_user.py", s2)
            kw = {"folder": root, "runner": self.run_unittest_only}
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    self.module.main(["--workers", "2"], **kw, discover=lambda _: 2), 0
                )
            write_test(root, "test_nb_fail.py", s3)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(
                    self.module.main(["--workers", "2"], **kw, discover=lambda _: 3), 1
                )

    @unittest.skipUnless(importlib.util.find_spec("coverage"), "coverage not installed")
    def test_per_process_coverage_files_combine_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            tests = base / "tests"
            tests.mkdir()
            (base / "pyproject.toml").write_text(
                "[tool.coverage.run]\nparallel = true\nsource = ['.']\n", encoding="utf-8"
            )
            s1 = "import unittest\nclass A(unittest.TestCase):\n    def test_a(self): pass\n"
            s2 = "import unittest\nfrom test_cov_one import A\nclass B(unittest.TestCase):\n    def test_b(self): self.assertIsNotNone(A)\n"
            t1, t2 = (
                write_test(tests, "test_cov_one.py", s1),
                write_test(tests, "test_cov_two.py", s2),
            )
            with contextlib.chdir(base):
                r1, r2 = self.module.run_file(t1, tests), self.module.run_file(t2, tests)
                self.assertEqual((r1.returncode, r2.returncode), (0, 0))
                self.assertEqual(len(list(base.glob(".coverage.*"))), 2)
                cmd = [sys.executable, "-m", "coverage", "combine"]
                combined = subprocess.run(cmd, check=False, capture_output=True, text=True)  # nosec B603
                self.assertEqual(combined.returncode, 0, combined.stderr)
                self.assertTrue((base / ".coverage").is_file())


if __name__ == "__main__":
    unittest.main()
