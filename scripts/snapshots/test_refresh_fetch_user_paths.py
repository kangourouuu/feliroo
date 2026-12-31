import os
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest import mock

MODULE_PATH = Path(__file__).resolve().with_name("refresh-fetch-run.py")


class RefreshFetchUserPathsTests(unittest.TestCase):
    def test_stale_sources_paths_rejected_and_valid_sources_accepted(self):
        run_fetch = runpy.run_path(str(MODULE_PATH))["run_fetch"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            checkout = root / "srv" / "feliroo"
            (snaps := checkout / "data" / "snapshots").mkdir(parents=True)
            stale = checkout / "data" / "sources.yaml"
            stale.write_text("sources: []\n", encoding="utf-8")
            (valid := root / "sources.yaml").write_text("sources: []\n", encoding="utf-8")
            (link := root / "link-sources.yaml").symlink_to(stale)
            runner, noop = mock.Mock(return_value=0), mock.Mock()
            kw = {"snapshots_dir": snaps, "output_root": root / "out", "runner": runner}
            unnorm = checkout / "data" / ".." / "data" / "sources.yaml"
            cases = (
                (Path("data/sources.yaml"), stale),
                (unnorm, stale),
                (link, stale),
                (stale, unnorm),
            )
            prev_cwd = Path.cwd()
            try:
                os.chdir(checkout)
                for bad, target in cases:
                    p = mock.patch.dict(run_fetch.__globals__, STALE_SOURCES_PATH=target)
                    with p, self.assertRaisesRegex(ValueError, "^refusing stale sources file: "):
                        run_fetch(sources_file=bad, chown_user=noop, **kw)
            finally:
                os.chdir(prev_cwd)
            runner.assert_not_called()
            with mock.patch.dict(run_fetch.__globals__, STALE_SOURCES_PATH=stale):
                self.assertTrue(run_fetch(sources_file=valid, chown_user=noop, **kw).publish)
            runner.assert_called_once()
