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

import yaml

SNAPSHOTS = Path(__file__).resolve().parent
FIXTURES = SNAPSHOTS / "fixtures" / "refresh"
SCRIPT = SNAPSHOTS / "refresh-write-snapshots.py"
TIP_A, TIP_B = "a" * 40, "b" * 40


def load_writer():
    spec = importlib.util.spec_from_file_location("refresh_write_snapshots", SCRIPT)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fake_git(tip=TIP_A, ref="refs/heads/develop", code=0, stderr=""):
    calls = []

    def runner(cmd, cwd):
        calls.append((list(cmd), Path(cwd)))
        out = f"{tip}\t{ref}\n" if tip and code == 0 else ""
        return subprocess.CompletedProcess(cmd, code, stdout=out, stderr=stderr)

    return runner, calls


class RefreshWritesTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.output, self.repo = self.root / "output", self.root / "worktree"
        data = self.repo / "data"
        self.snaps, self.sources = data / "snapshots", data / "sources.yaml"
        shutil.copytree(FIXTURES / "output", self.output)
        shutil.copytree(FIXTURES / "old-snapshots", self.snaps)
        shutil.copy2(FIXTURES / "sources.yaml", self.sources)

    def run_cli(self, runner, tip=TIP_A, branch="develop", **paths):
        mod, err = load_writer(), io.StringIO()
        pairs = (
            ("output-dir", paths.get("out", self.output)),
            ("snapshots-dir", paths.get("snaps", self.snaps)),
            ("sources-file", paths.get("sources", self.sources)),
            ("repo-dir", self.repo),
            ("recorded-tip", tip),
            ("branch", branch),
        )
        argv = [part for flag, val in pairs for part in (f"--{flag}", str(val))]
        with contextlib.redirect_stderr(err):
            code = mod.main(argv, runner=runner)
        return code, err.getvalue()

    def snapshot_bytes(self):
        return {p.name: p.read_bytes() for p in sorted(self.snaps.iterdir())}

    def test_full_run_writes_only_official_names(self):
        runner, calls = fake_git()
        code, err = self.run_cli(runner)
        self.assertEqual((0, ""), (code, err))
        self.assertEqual(
            (["git", "ls-remote", "origin", "refs/heads/develop"], self.repo), calls[0]
        )
        self.assertEqual(
            ["failed-kept-src.md", "saved-src.md", "status.json"],
            sorted(p.name for p in self.snaps.iterdir()),
        )
        self.assertTrue(all(p.is_file() and not p.is_symlink() for p in self.snaps.iterdir()))
        self.assertEqual(
            (self.output / "saved-src.md").read_bytes(), (self.snaps / "saved-src.md").read_bytes()
        )
        status = json.loads((self.snaps / "status.json").read_text(encoding="utf-8"))
        self.assertEqual(["failed-kept-src", "missing-src", "saved-src"], list(status))

    def test_failed_source_keeps_old_file_and_reason(self):
        old_kept = (FIXTURES / "old-snapshots" / "failed-kept-src.md").read_bytes()
        fresh_snaps = self.root / "fresh-snaps"
        code, _ = self.run_cli(fake_git()[0], snaps=fresh_snaps)
        self.assertEqual(0, code)
        self.assertEqual(old_kept, (fresh_snaps / "failed-kept-src.md").read_bytes())
        status = json.loads((fresh_snaps / "status.json").read_text(encoding="utf-8"))
        keys = ("origin", "captured_on", "last_checked", "result", "reason")
        want = dict(
            zip(keys, ("live", "2026-12-10", "2026-12-20", "kept", "HTTP 503"), strict=True)
        )
        self.assertEqual(want, status["failed-kept-src"])
        missing = status["missing-src"]
        self.assertEqual(("no-file", "HTTP 403"), (missing["result"], missing["reason"]))

    def test_deletes_removed_source_file(self):
        self.assertTrue((self.snaps / "removed-src.md").is_file())
        self.assertTrue((self.snaps / "ref-src.md").is_file())
        code, _ = self.run_cli(fake_git()[0])
        self.assertEqual(0, code)
        self.assertFalse((self.snaps / "removed-src.md").exists())
        self.assertFalse((self.snaps / "ref-src.md").exists())

    def test_status_json_written_last(self):
        mod = load_writer()
        atomic = mod._store.atomic_write_bytes
        with mock.patch.object(mod._store, "atomic_write_bytes", wraps=atomic) as writes:
            mod.publish_snapshots(
                self.output, self.snaps, self.sources, self.repo, TIP_A, runner=fake_git()[0]
            )
        self.assertEqual(
            ["failed-kept-src.md", "saved-src.md", "status.json"],
            [call.args[0].name for call in writes.call_args_list],
        )

    def test_refuses_parent_path_names(self):
        before, runner = self.snapshot_bytes(), fake_git()[0]
        bad_sources = self.root / "bad-sources.yaml"
        for bad_id in ("../escape", "..", "sub/page"):
            bad_sources.write_text(yaml.safe_dump({"sources": [{"id": bad_id}]}), encoding="utf-8")
            code, err = self.run_cli(runner, sources=bad_sources)
            self.assertEqual((1, True), (code, "id" in err))
            self.assertEqual(before, self.snapshot_bytes())
        for kw in (
            {"snaps": self.snaps / ".." / "snapshots"},
            {"sources": self.repo / ".." / "sources.yaml"},
            {"out": self.root / "missing-output"},
        ):
            code, err = self.run_cli(runner, **kw)
            self.assertEqual((1, True), (code, bool(err.strip())))
            self.assertEqual(before, self.snapshot_bytes())

    def test_refuses_symlink_in_snapshot_folder(self):
        outside = self.root / "outside.md"
        outside.write_text("outside", encoding="utf-8")
        (self.snaps / "saved-src.md").symlink_to(outside)
        before_names = sorted(p.name for p in self.snaps.iterdir())
        code, err = self.run_cli(fake_git()[0])
        self.assertEqual((1, True), (code, "symlink" in err))
        self.assertEqual(before_names, sorted(p.name for p in self.snaps.iterdir()))
        self.assertEqual("outside", outside.read_text(encoding="utf-8"))
        link_dir = self.root / "link-snaps"
        link_dir.symlink_to(self.snaps)
        code, err = self.run_cli(fake_git()[0], snaps=link_dir)
        self.assertEqual((1, True), (code, "symlink" in err))

    def test_refuses_subfolder(self):
        (self.snaps / "nested").mkdir()
        before_names = sorted(p.name for p in self.snaps.iterdir())
        code, err = self.run_cli(fake_git()[0])
        self.assertEqual((1, True), (code, "subfolder" in err))
        self.assertEqual(before_names, sorted(p.name for p in self.snaps.iterdir()))
        (self.snaps / "nested").rmdir()
        (self.output / "sub").mkdir()
        code, err = self.run_cli(fake_git()[0])
        self.assertEqual((1, True), (code, "subfolder" in err))

    def test_publish_refused_when_branch_tip_moved(self):
        before = self.snapshot_bytes()
        for runner, _ in (
            fake_git(tip=TIP_B),
            fake_git(tip="", code=0),
            fake_git(tip="", code=1, stderr="remote failed"),
        ):
            code, err = self.run_cli(runner)
            self.assertEqual((1, True), (code, bool(err.strip())))
            self.assertEqual(before, self.snapshot_bytes())
        code, err = self.run_cli(fake_git()[0], tip="  ")
        self.assertEqual((1, True), (code, "recorded tip" in err))
        self.assertEqual(before, self.snapshot_bytes())


if __name__ == "__main__":
    unittest.main()
