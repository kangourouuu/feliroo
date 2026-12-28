import os
import runpy
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SNAPSHOTS = Path(__file__).resolve().parent
MODULE_PATH = SNAPSHOTS / "refresh-fetch-run.py"


class RefreshFetchUserTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.worktree = self.root / "origin-develop-worktree"
        self.snaps = self.worktree / "data" / "snapshots"
        self.sources = self.worktree / "data" / "sources.yaml"
        self.output_root = self.root / "snapshot-output"
        self.fetcher = self.root / "fake-fetch-official-pages.py"
        self.snaps.mkdir(parents=True)
        self.sources.write_text("sources: []\n", encoding="utf-8")
        self.fetcher.write_text("print('ok')\n", encoding="utf-8")
        (self.snaps / "existing.md").write_text("keep\n", encoding="utf-8")
        self.mod = SimpleNamespace(**runpy.run_path(str(MODULE_PATH)))

    def make_runner(self, exit_code=0, write_files=False):
        calls = []

        def fake_runner(command, env):
            out_dir = None
            entries = None
            if "--output-dir" in command:
                out_dir = Path(command[command.index("--output-dir") + 1])
                entries = [p.name for p in out_dir.iterdir()] if out_dir.is_dir() else None
            calls.append((tuple(command), dict(env), out_dir, entries))
            if write_files and out_dir is not None:
                (out_dir / "status.json").write_text("{}\n", encoding="utf-8")
                (out_dir / "sample.md").write_text("body\n", encoding="utf-8")
            return exit_code

        return fake_runner, calls

    def run_with(self, runner, *, check_only=False, chowns=None, **extra):
        chown_fn = (
            (lambda p, u: chowns.append((p, u))) if chowns is not None else (lambda _p, _u: None)
        )
        kw = {
            "sources_file": self.sources,
            "snapshots_dir": None if check_only else self.snaps,
            "output_root": self.output_root,
            "check_only": check_only,
            "fetcher_path": self.fetcher,
            "runner": runner,
            "chown_user": chown_fn,
        }
        kw.update(extra)
        return self.mod.run_fetch(**kw)

    def test_fetcher_runs_as_fetch_user_in_full_and_check_only(self):
        self.assertEqual(self.mod.FETCH_USER, "snapshot-fetch")
        self.assertEqual(self.mod.DEFAULT_OUTPUT_ROOT, Path("/var/lib/feliroo/snapshot-output"))
        self.assertEqual(self.mod.DEFAULT_FETCHER_PATH, SNAPSHOTS / "fetch-official-pages.py")
        runner, calls = self.make_runner(exit_code=0)
        py = "/usr/bin/python3.14"
        base = ("runuser", "-u", "snapshot-fetch", "--", py, str(self.fetcher))

        full = self.run_with(runner, python_executable=py)
        exp_full = (
            *base,
            "--snapshots-dir",
            str(self.snaps),
            "--output-dir",
            str(full.output_dir),
            "--sources-file",
            str(self.sources),
        )
        self.assertEqual((full.command, calls[0][0]), (exp_full, exp_full))

        check = self.run_with(runner, check_only=True, python_executable=py)
        exp_check = (*base, "--check-only", "--sources-file", str(self.sources))
        self.assertEqual((check.command, calls[1][0]), (exp_check, exp_check))

        with self.assertRaises(ValueError):
            self.mod.run_fetch(sources_file=self.sources, snapshots_dir=self.snaps, check_only=True)
        with self.assertRaises(ValueError):
            self.mod.run_fetch(sources_file=self.sources, snapshots_dir=self.root / "missing")
        with self.assertRaises(ValueError):
            self.mod.build_fetch_command(sources_file=self.sources, check_only=False)

        with mock.patch("subprocess.run", return_value=SimpleNamespace(returncode=7)) as sub:
            self.assertEqual(self.mod._default_runner(["cmd"], {"A": "1"}), 7)
            sub.assert_called_once_with(["cmd"], env={"A": "1"}, check=False)
        pw_row = SimpleNamespace(pw_uid=101, pw_gid=102)
        with mock.patch("pwd.getpwnam", return_value=pw_row) as pw, mock.patch("os.chown") as chown:
            self.mod._default_chown(self.root, "snapshot-fetch")
            pw.assert_called_once_with("snapshot-fetch")
            chown.assert_called_once_with(self.root, 101, 102)

    def test_token_absent_from_fetcher_arguments_and_environment(self):
        sample = "isolated-auth-val"
        env = {"PATH": "/usr/bin", "GH_TOKEN": sample, "GITHUB_TOKEN": f"{sample}-2"}
        runner, calls = self.make_runner(exit_code=0)
        for check_only in (False, True):
            self.run_with(runner, check_only=check_only, env=env)
        for command, child_env, _, _ in calls:
            self.assertEqual(child_env, {"PATH": "/usr/bin"})
            self.assertNotIn(sample, child_env.values())
            self.assertTrue(all("TOKEN" not in arg and sample not in arg for arg in command))
        with mock.patch.dict(os.environ, {"GH_TOKEN": sample, "KEEP_VAR": "ok"}, clear=True):
            self.assertEqual(self.mod.clean_fetcher_env(), {"KEEP_VAR": "ok"})

    def test_output_folder_is_new_and_empty_each_run(self):
        self.output_root.mkdir(mode=0o700)
        runner, calls = self.make_runner(exit_code=0)
        chowns = []
        res = self.run_with(runner, chowns=chowns)
        out_dir = calls[0][2]
        self.assertEqual(
            (res.output_dir, out_dir.parent, calls[0][3]), (out_dir, self.output_root, [])
        )
        self.assertEqual(self.output_root.stat().st_mode & 0o777, 0o755)
        self.assertEqual(chowns, [(out_dir, "snapshot-fetch")])

        nested_root = self.root / "nested" / "output"
        self.mod.prepare_output_dir(nested_root, chown_user=lambda _p, _u: None)
        self.assertTrue(nested_root.is_dir())
        link_root = self.root / "link-root"
        link_root.symlink_to(self.output_root)
        with self.assertRaises(ValueError):
            self.mod.prepare_output_dir(link_root, chown_user=lambda _p, _u: None)

    def test_second_run_does_not_refuse_on_previous_output(self):
        runner1, _ = self.make_runner(exit_code=0, write_files=True)
        first = self.run_with(runner1)
        (self.output_root / "stray.txt").write_text("old\n", encoding="utf-8")
        (link := self.output_root / "dir-link").symlink_to(self.snaps, target_is_directory=True)
        runner2, calls2 = self.make_runner(exit_code=0, write_files=True)
        second = self.run_with(runner2)
        self.assertNotEqual(first.output_dir, second.output_dir)
        self.assertEqual((first.output_dir.exists(), link.is_symlink()), (False, False))
        self.assertTrue((self.snaps / "existing.md").is_file())
        self.assertEqual(list(self.output_root.iterdir()), [second.output_dir])
        self.assertEqual(calls2[0][3], [])

    def test_fetcher_writes_only_under_output_root(self):
        before_snaps = {p.name: p.read_bytes() for p in self.snaps.iterdir()}
        before_sources = self.sources.read_bytes()
        runner, _ = self.make_runner(exit_code=0, write_files=True)
        res = self.run_with(runner)
        self.assertTrue(res.output_dir.resolve().is_relative_to(self.output_root.resolve()))
        self.assertEqual({p.name: p.read_bytes() for p in self.snaps.iterdir()}, before_snaps)
        self.assertEqual(self.sources.read_bytes(), before_sources)
        self.assertEqual(list(self.output_root.iterdir()), [res.output_dir])

        unused_root = self.root / "unused-output"
        self.run_with(runner, check_only=True, output_root=unused_root)
        self.assertFalse(unused_root.exists())

        inside_out = self.output_root / "snaps"
        inside_out.mkdir(parents=True)
        with self.assertRaises(ValueError):
            self.mod.run_fetch(
                sources_file=self.sources, snapshots_dir=inside_out, output_root=self.output_root
            )
        with self.assertRaises(ValueError):
            self.mod.run_fetch(
                sources_file=self.sources, snapshots_dir=self.snaps, output_root=self.snaps / "out"
            )

    def test_nonzero_fetcher_exit_publishes_nothing(self):
        before_snaps = {p.name: p.read_bytes() for p in self.snaps.iterdir()}
        for code in (1, 2, 3):
            runner, _ = self.make_runner(exit_code=code, write_files=True)
            res = self.run_with(runner)
            self.assertEqual((res.exit_code, res.publish, res.output_dir), (code, False, None))
            self.assertEqual({p.name: p.read_bytes() for p in self.snaps.iterdir()}, before_snaps)
        runner_ok, _ = self.make_runner(exit_code=0)
        check = self.run_with(runner_ok, check_only=True)
        self.assertEqual((check.exit_code, check.publish, check.output_dir), (0, False, None))

    def test_exit_zero_is_the_only_publish(self):
        runner, _ = self.make_runner(exit_code=0, write_files=True)
        res = self.run_with(runner)
        self.assertEqual((res.exit_code, res.publish), (0, True))
        self.assertTrue((res.output_dir / "status.json").is_file())

    def test_fetcher_receives_sources_file_from_origin_develop(self):
        runner, calls = self.make_runner(exit_code=0)
        cmd = self.run_with(runner).command
        self.assertEqual(cmd[cmd.index("--sources-file") + 1], str(self.sources))
        p = mock.patch.dict(self.mod.run_fetch.__globals__, STALE_SOURCES_PATH=self.sources)
        with p, self.assertRaisesRegex(ValueError, "^refusing stale sources file: "):
            self.run_with(runner, sources_file=self.sources)
        with self.assertRaisesRegex(ValueError, "^missing sources file: "):
            self.run_with(runner, sources_file=self.root / "missing.yaml")
        self.assertEqual(len(calls), 1)
