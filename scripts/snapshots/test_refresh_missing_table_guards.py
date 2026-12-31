import json
import runpy
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import yaml

B = SimpleNamespace(
    **runpy.run_path(str(Path(__file__).with_name("test_refresh_missing_table.py")))
)
RefreshCase: Any = B.RefreshCase


def _table(*rows: str) -> str:
    return "\n".join(
        ["## Missing snapshots", "", "| Source | URL | Reason |", "| --- | --- | --- |", *rows]
    )


class RefreshMissingTableGuardTests(RefreshCase):
    write_state = B.RefreshMissingTableTests.write_state

    def test_symlinked_status_file_is_not_read(self):
        wt = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.write_state(wt, None)
        (wt / "data" / "outside.json").write_text(
            json.dumps({"a": B._row("no-file", "HTTP 403")}), "utf-8"
        )
        (wt / "data" / "snapshots" / "status.json").symlink_to("../outside.json")
        self.assertEqual("", self.mod.build_missing_table(wt))

    def test_symlinked_sources_file_is_not_read_and_status_origin_is_used(self):
        wt = Path(self.enterContext(tempfile.TemporaryDirectory()))
        status = {"a": B._row("no-file", "HTTP 403", origin="https://example.gov/a")}
        self.write_state(wt, status)
        outside = [{"id": "a", "url": "https://e.gov/a", "official": False}]
        (wt / "data" / "outside-sources.yaml").write_text(
            yaml.safe_dump({"sources": outside}), "utf-8"
        )
        (wt / "data" / "sources.yaml").symlink_to("outside-sources.yaml")
        self.assertEqual(
            _table("| a | https://example.gov/a | HTTP 403 |"), self.mod.build_missing_table(wt)
        )

    def _assert_solo_row_uses_status_origin(self, sources_raw: str) -> None:
        wt = Path(self.enterContext(tempfile.TemporaryDirectory()))
        status = {"solo": B._row("no-file", "timeout", origin="https://example.gov/s")}
        self.write_state(wt, status, sources=sources_raw)
        self.assertEqual(
            _table("| solo | https://example.gov/s | timeout |"), self.mod.build_missing_table(wt)
        )

    def test_malformed_sources_yaml_falls_back_to_status_origin(self):
        self._assert_solo_row_uses_status_origin("not: [valid")

    def test_non_list_sources_falls_back_to_status_origin(self):
        self._assert_solo_row_uses_status_origin("sources: bad")

    def test_non_string_result_rows_are_skipped_without_error(self):
        wt = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for result in (["no-file"], {}):
            with self.subTest(result=result):
                self.write_state(wt, {"bad": {**B._row("no-file", "HTTP 403"), "result": result}})
                self.assertEqual("", self.mod.build_missing_table(wt))

    def _worktree_with_missing_snapshot(self) -> Path:
        wt = Path(self.enterContext(tempfile.TemporaryDirectory()))
        srcs = [{"id": "a", "url": "https://e.gov/a"}]
        self.write_state(wt, {"a": B._row("no-file", "HTTP 403")}, sources=srcs)
        return wt

    def test_blank_pr_body_stays_unchanged_with_missing_snapshot(self):
        wt = self._worktree_with_missing_snapshot()
        self.assertEqual("", self.mod.with_missing_section("", wt))
        self.assertEqual(" \n\t\n", self.mod.with_missing_section(" \n\t\n", wt))

    def test_pr_body_without_proof_heading_gets_missing_section_appended(self):
        wt = self._worktree_with_missing_snapshot()
        expected = "## What changes\n\nUpdate.\n\n" + _table("| a | https://e.gov/a | HTTP 403 |")
        self.assertEqual(
            expected + "\n", self.mod.with_missing_section("## What changes\n\nUpdate.\n", wt)
        )


if __name__ == "__main__":
    unittest.main()
