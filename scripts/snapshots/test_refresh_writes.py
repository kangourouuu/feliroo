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
        out = f"{tip}\t{ref}\n" if tip else ""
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
        argv = ["--repo-dir", str(self.repo), "--recorded-tip", tip, "--branch", branch]
        for flag, key, default in (
            ("--output-dir", "out", self.output),
            ("--snapshots-dir", "snaps", self.snaps),
            ("--sources-file", "sources", self.sources),
        ):
            argv.extend((flag, str(paths.get(key, default))))
        with contextlib.redirect_stderr(err):
            return mod.main(argv, runner=runner), err.getvalue()

    def assert_fails(self, needle, **kw):
        code, err = self.run_cli(kw.pop("runner", fake_git()[0]), **kw)
        self.assertEqual((1, True), (code, needle in err if needle else bool(err.strip())))

    def snapshot_bytes(self):
        return {p.name: p.read_bytes() for p in sorted(self.snaps.iterdir())}

    def test_full_run_writes_only_official_names(self):
        runner, calls = fake_git()
        self.assertEqual((0, ""), self.run_cli(runner))
        cmd = ["git", "ls-remote", "origin", "refs/heads/develop"]
        self.assertEqual((cmd, self.repo), calls[0])
        names = sorted(p.name for p in self.snaps.iterdir())
        self.assertEqual(["failed-kept-src.md", "saved-src.md", "status.json"], names)
        self.assertTrue(all(p.is_file() and not p.is_symlink() for p in self.snaps.iterdir()))
        want_md = (self.output / "saved-src.md").read_bytes()
        self.assertEqual(want_md, (self.snaps / "saved-src.md").read_bytes())
        status = json.loads((self.snaps / "status.json").read_text(encoding="utf-8"))
        self.assertEqual(["failed-kept-src", "missing-src", "saved-src"], list(status))

    def test_failed_source_keeps_old_file_and_reason(self):
        old_kept = (FIXTURES / "old-snapshots" / "failed-kept-src.md").read_bytes()
        fresh_snaps = self.root / "fresh-snaps"
        self.assertEqual(0, self.run_cli(fake_git()[0], snaps=fresh_snaps)[0])
        self.assertEqual(old_kept, (fresh_snaps / "failed-kept-src.md").read_bytes())
        status = json.loads((fresh_snaps / "status.json").read_text(encoding="utf-8"))
        want = {"origin": "live", "captured_on": "2026-12-10", "last_checked": "2026-12-20"}
        self.assertEqual(want | {"result": "kept", "reason": "HTTP 503"}, status["failed-kept-src"])
        missing = status["missing-src"]
        self.assertEqual(("no-file", "HTTP 403"), (missing["result"], missing["reason"]))

    def test_deletes_removed_source_file(self):
        self.assertTrue((self.snaps / "removed-src.md").is_file())
        self.assertTrue((self.snaps / "ref-src.md").is_file())
        self.assertEqual(0, self.run_cli(fake_git()[0])[0])
        self.assertFalse((self.snaps / "removed-src.md").exists())
        self.assertFalse((self.snaps / "ref-src.md").exists())

    def test_status_json_written_last(self):
        mod, runner = load_writer(), fake_git()[0]
        atomic = mod._store.atomic_write_bytes
        with mock.patch.object(mod._store, "atomic_write_bytes", wraps=atomic) as writes:
            args = (self.output, self.snaps, self.sources, self.repo, TIP_A)
            mod.publish_snapshots(*args, runner=runner)
        names = [call.args[0].name for call in writes.call_args_list]
        self.assertEqual(["failed-kept-src.md", "saved-src.md", "status.json"], names)

    def test_refuses_parent_path_names(self):
        before, bad_sources = self.snapshot_bytes(), self.root / "bad-sources.yaml"
        sf = self.output / "status.json"
        row = json.loads(sf.read_text(encoding="utf-8"))["missing-src"]
        for bad_id in ("../escape", "..", "sub/page", r"sub\page"):
            bad_sources.write_text(yaml.safe_dump({"sources": [{"id": bad_id}]}), encoding="utf-8")
            sf.write_text(json.dumps({bad_id: row}), encoding="utf-8")
            self.assert_fails("unsafe source id", sources=bad_sources)
        parent_sources = self.repo / "data" / ".." / "data" / "sources.yaml"
        self.assert_fails("parent path", snaps=self.snaps / ".." / "snapshots")
        self.assert_fails("parent path", sources=parent_sources)
        self.assert_fails("does not exist", out=self.root / "missing-output")
        self.assertEqual(before, self.snapshot_bytes())

    def test_refuses_symlink_in_snapshot_folder(self):
        outside = self.root / "outside.md"
        outside.write_text("outside", encoding="utf-8")
        (self.snaps / "saved-src.md").symlink_to(outside)
        before_names = sorted(p.name for p in self.snaps.iterdir())
        self.assert_fails("symlink in snapshots")
        self.assertEqual(before_names, sorted(p.name for p in self.snaps.iterdir()))
        self.assertEqual("outside", outside.read_text(encoding="utf-8"))
        (self.snaps / "saved-src.md").unlink()
        before, link_dir = self.snapshot_bytes(), self.root / "link-snaps"
        link_dir.symlink_to(self.snaps)
        self.assert_fails("is a symlink", snaps=link_dir)
        self.assertEqual(before, self.snapshot_bytes())

    def test_refuses_subfolder(self):
        (self.snaps / "nested").mkdir()
        before_names = sorted(p.name for p in self.snaps.iterdir())
        self.assert_fails("subfolder")
        self.assertEqual(before_names, sorted(p.name for p in self.snaps.iterdir()))
        (self.snaps / "nested").rmdir()
        (self.output / "sub").mkdir()
        self.assert_fails("subfolder")

    def test_publish_refused_when_branch_tip_moved(self):
        before = self.snapshot_bytes()
        cases = (
            (TIP_B, 0, "", "branch tip moved"),
            ("", 0, "", "missing or ambiguous"),
            (TIP_A, 1, "remote failed", "remote failed"),
            (TIP_A, 1, "", "git ls-remote failed"),
        )
        for tip, code, stderr, needle in cases:
            self.assert_fails(needle, runner=fake_git(tip=tip, code=code, stderr=stderr)[0])
        self.assert_fails("recorded tip", tip="  ")
        self.assertEqual(before, self.snapshot_bytes())

    def test_refuses_non_mapping_source_entries(self):
        before, bad_sources = self.snapshot_bytes(), self.root / "bad-sources.yaml"
        cases = (({"sources": ["bad"]}, "invalid source entry"), ({"sources": "bad"}, "catalog"))
        for payload, needle in cases:
            bad_sources.write_text(yaml.safe_dump(payload), encoding="utf-8")
            self.assert_fails(needle, sources=bad_sources)
        self.assertEqual(before, self.snapshot_bytes())

    def test_refuses_unexpected_no_file_markdown(self):
        before = self.snapshot_bytes()
        (self.output / "missing-src.md").write_text("unexpected\n", encoding="utf-8")
        self.assert_fails("unexpected markdown file")
        self.assertEqual(before, self.snapshot_bytes())

    def test_refuses_invalid_status_outputs(self):
        before, sf = self.snapshot_bytes(), self.output / "status.json"
        base = json.loads(sf.read_text(encoding="utf-8"))
        s, m = base["saved-src"], base["missing-src"]
        cases = [
            ({k: v for k, v in base.items() if k != "saved-src"}, "invalid status row"),
            (base | {"saved-src": "bad"}, "invalid status row"),
            (base | {"saved-src": {k: "x" for k in s if k != "reason"}}, "invalid status row"),
            ([], "JSON object"),
            (None, "missing status.json"),
        ]
        for r in (["saved"], {}, "bogus"):
            cases.append((base | {"saved-src": s | {"result": r}}, "invalid status result"))
        for r in ("saved", "unchanged", "kept"):
            cases.append((base | {"missing-src": m | {"result": r}}, "missing markdown file"))
        for payload, needle in cases:
            sf.unlink() if payload is None else sf.write_text(json.dumps(payload), encoding="utf-8")
            self.assert_fails(needle)
        self.assertEqual(before, self.snapshot_bytes())


if __name__ == "__main__":
    unittest.main()
