import contextlib
import tempfile
import unittest
from pathlib import Path

from scripts.snapshots.test_refresh_publish_worktree import load_module


class RefreshPublishWorktreeSafetyTests(unittest.TestCase):
    def test_rejects_overlapping_relative_and_symlink_paths_before_fetch(self) -> None:
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        sandbox = root / "sandbox"
        repo = sandbox / "feliroo"
        (repo / "data").mkdir(parents=True)
        for p in (repo / "README.md", repo / "data" / "keep.txt"):
            p.write_text("keep\n", encoding="utf-8")
        parent_link, repo_link = root / "parent-link", root / "repo-link"
        parent_link.symlink_to(sandbox)
        repo_link.symlink_to(repo)
        calls: list[list[str]] = []

        def spy(cmd, cwd, env):
            calls.append(cmd)
            raise AssertionError(f"unexpected command: {cmd}")

        mod = load_module()
        cases = [(repo, repo), (repo, repo / "data"), (repo, sandbox), (repo, repo_link)]
        cases += [(repo, repo_link / "data"), (repo, parent_link / "feliroo" / "data")]
        cases += [(parent_link / "feliroo", repo / "data")]
        with contextlib.chdir(repo):
            cases += [(Path("."), w) for w in (Path("."), Path("data"), Path(".."))]
            for r, w in cases:
                for fn in (mod.prepare_publish_worktree, mod.remove_publish_worktree):
                    with self.assertRaises(ValueError):
                        fn(r, w, runner=spy)
        self.assertEqual([], calls)
        self.assertTrue((repo / "README.md").exists() and (repo / "data" / "keep.txt").exists())
