import json
import runpy
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import yaml

S = SimpleNamespace(**runpy.run_path(str(Path(__file__).with_name("test_refresh_push_and_pr.py"))))
RefreshCase: Any = S.RefreshCase


def _row(result: str, reason: Any, origin: str | None = None) -> dict[str, Any]:
    return {
        "origin": origin,
        "captured_on": None,
        "last_checked": "2026-12-30",
        "result": result,
        "reason": reason,
    }


def _table(*rows: str) -> str:
    return "\n".join(
        ["## Missing snapshots", "", "| Source | URL | Reason |", "| --- | --- | --- |", *rows]
    )


class RefreshMissingTableTests(RefreshCase):
    def write_state(
        self, wt: Path, status: Any, sources: Any = None, snaps: dict[str, str] | None = None
    ) -> None:
        snap = wt / "data" / "snapshots"
        snap.mkdir(parents=True, exist_ok=True)
        if status is not None:
            raw_st = status if isinstance(status, str) else json.dumps(status)
            (snap / "status.json").write_text(raw_st, "utf-8")
        if sources is not None:
            raw = sources if isinstance(sources, str) else yaml.safe_dump({"sources": sources})
            (wt / "data" / "sources.yaml").write_text(raw, "utf-8")
        for name, content in (snaps or {}).items():
            (snap / name).write_text(content, "utf-8")

    def test_table_includes_only_missing_official_skipped_and_no_file_rows(self):
        wt = Path(self.enterContext(tempfile.TemporaryDirectory()))
        sources = [
            {"id": "alpha-src", "url": "https://example.gov/alpha"},
            {"id": "beta-src", "url": "https://example.gov/beta"},
            {"id": "gamma-src", "url": "https://example.gov/gamma"},
            {"id": "delta-src", "url": "https://example.gov/delta"},
            {"id": "ref-src", "official": False, "url": "https://example.org/ref"},
        ]
        status = {
            "alpha-src": _row("skipped", "manual refresh"),
            "beta-src": _row("no-file", "HTTP 403 | blocked"),
            "gamma-src": _row("saved", ""),
            "delta-src": _row("skipped", "kept old"),
            "ref-src": _row("no-file", "HTTP 404"),
            "removed-src": _row("no-file", "removed"),
            "bad-row": "not-a-dict",
        }
        snaps = {"gamma-src.md": "ok\n", "delta-src.md": "k\n"}
        self.write_state(wt, status, sources=sources, snaps=snaps)
        expected = (
            "## Missing snapshots\n\n"
            "| Source | URL | Reason |\n"
            "| --- | --- | --- |\n"
            "| alpha-src | https://example.gov/alpha | manual refresh |\n"
            r"| beta-src | https://example.gov/beta | HTTP 403 \| blocked |"
        )
        self.assertEqual(expected, self.mod.build_missing_table(wt))

    def test_falls_back_to_status_origin_and_omits_when_none_missing(self):
        wt = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.assertEqual("", self.mod.build_missing_table(wt))
        self.write_state(wt, {"solo": _row("no-file", "timeout", origin="https://example.gov/s")})
        table = self.mod.build_missing_table(wt)
        self.assertIn("| solo | https://example.gov/s | timeout |", table)
        srcs = [{"id": "a", "url": "https://e.gov/a"}]
        self.write_state(wt, {"a": _row("saved", "")}, sources=srcs, snaps={"a.md": "ok\n"})
        body = self.mod.build_pr_body("check-sources: ok", "ok: 1", worktree=wt)
        self.assertNotIn("## Missing snapshots", body)
        self.mod.validate_pr_body(body, S.TPL)
        self.write_state(wt, "{not-json", sources="not: [valid")
        self.assertEqual("", self.mod.build_missing_table(wt))

    def test_build_pr_body_places_missing_table_before_proof_and_validates(self):
        wt = Path(self.enterContext(tempfile.TemporaryDirectory()))
        srcs = [{"id": "a", "url": "https://e.gov/a"}]
        self.write_state(wt, {"a": _row("no-file", "HTTP 403")}, sources=srcs)
        body = self.mod.build_pr_body("check-sources: ok", "ok: 1", worktree=wt)
        self.assertIn("| Source | URL | Reason |", body)
        self.assertIn("| a | https://e.gov/a | HTTP 403 |", body)
        self.assertLess(body.index("## How it works"), body.index("## Missing snapshots"))
        self.assertLess(body.index("## Missing snapshots"), body.index("## Proof it works"))
        self.mod.validate_pr_body(body, S.TPL)
        self.assertEqual(self.check_template(body, S.TPL), (True, "every section is filled"))
        self.assertEqual(body, self.mod.with_missing_section(body, wt))

    def test_publish_pull_request_injects_missing_table_from_worktree(self):
        work = self.make_repo("pub", commit=False)
        self.write_state(work, None, sources=[{"id": "ca-missing", "url": "https://e.gov/m"}])
        S.git(work, "checkout", "develop")
        S.git(work, "add", "data/sources.yaml")
        S.git(work, "commit", "-m", "[chore] Seed sources")
        S.git(work, "update-ref", "refs/remotes/origin/develop", "HEAD")
        S.git(work, "checkout", S.SNAPSHOT_BRANCH)
        S.git(work, "merge", "--ff-only", "develop")
        st = {"ca-dmv": _row("saved", ""), "ca-missing": _row("no-file", "HTTP 403")}
        self.write_state(work, st, snaps={"ca-dmv.md": "ok\n"})
        S.git(work, "add", "data/snapshots/ca-dmv.md", "data/snapshots/status.json")
        S.git(work, "commit", "-m", "[chore] Update snapshots")
        runner, calls = self.make_runner(S.OK)
        self.call(work, runner)
        gh_body = next(c["body"] for c in calls if c["cmd"][0] == "gh")
        self.assertIn("| ca-missing | https://e.gov/m | HTTP 403 |", gh_body)
        self.assertLess(gh_body.index("## Missing snapshots"), gh_body.index("## Proof it works"))
        self.mod.validate_pr_body(gh_body, S.TPL)

    def test_symlinked_status_file_is_not_read(self):
        wt = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.write_state(wt, None)
        (wt / "data" / "outside.json").write_text(
            json.dumps({"a": _row("no-file", "HTTP 403")}), "utf-8"
        )
        (wt / "data" / "snapshots" / "status.json").symlink_to("../outside.json")
        self.assertEqual("", self.mod.build_missing_table(wt))

    def test_symlinked_sources_file_is_not_read_and_status_origin_is_used(self):
        wt = Path(self.enterContext(tempfile.TemporaryDirectory()))
        status = {"a": _row("no-file", "HTTP 403", origin="https://example.gov/a")}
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
        status = {"solo": _row("no-file", "timeout", origin="https://example.gov/s")}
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
                self.write_state(wt, {"bad": {**_row("no-file", "HTTP 403"), "result": result}})
                self.assertEqual("", self.mod.build_missing_table(wt))

    def _worktree_with_missing_snapshot(self) -> Path:
        wt = Path(self.enterContext(tempfile.TemporaryDirectory()))
        srcs = [{"id": "a", "url": "https://e.gov/a"}]
        self.write_state(wt, {"a": _row("no-file", "HTTP 403")}, sources=srcs)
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
