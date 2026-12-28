import json
import runpy
import tempfile
import types
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from unittest import TestCase, mock

import yaml

SNAPSHOTS = Path(__file__).resolve().parent
DEFAULT_SOURCES = SNAPSHOTS.parents[1] / "data" / "sources.yaml"
DAY = "2026-12-28"
FIELDS = "number,title,body,state"
LISTING = ["issue", "list", "--state", "all", "--limit", "1000", "--json", FIELDS]
ISSUES = types.SimpleNamespace(**runpy.run_path(str(SNAPSHOTS / "snapshot-issues.py")))


def row(result, last_checked=DAY, reason="Source page changed"):
    return {"last_checked": last_checked, "result": result, "reason": reason}


def source(sid, **extra):
    return {"id": sid, "url": f"https://example.gov/{sid}", **extra}


def issue(n, sid, state="OPEN", body="stale body"):
    return {"number": n, "title": f"[snapshot] {sid} fetch failed", "body": body, "state": state}


class FakeGh:
    def __init__(self, issues=(), fail_write_at=None, list_raw=None):
        self.issues, self.comments, self.calls = [dict(item) for item in issues], {}, []
        self.fail_write_at, self.list_raw = fail_write_at, list_raw

    @property
    def writes(self):
        return [call for call in self.calls if call[:2] != ["issue", "list"]]

    def __call__(self, args):
        self.calls.append(args)
        if args[:2] == ["issue", "list"]:
            if isinstance(self.list_raw, Exception):
                raise self.list_raw
            return self.list_raw or json.dumps(self.issues)
        if len(self.writes) == self.fail_write_at:
            raise ISSUES.GhError("write failed")
        self.apply(args)
        return ""

    def apply(self, args):
        verb = args[1]
        if verb == "create":
            number = max((item["number"] for item in self.issues), default=0) + 1
            title, body = args[args.index("--title") + 1], args[args.index("--body") + 1]
            self.issues.append({"number": number, "title": title, "body": body, "state": "OPEN"})
            return
        item = self.find(args[2])
        if verb == "edit":
            item["body"] = args[args.index("--body") + 1]
        elif verb == "close":
            item["state"] = "CLOSED"
            self.comments.setdefault(item["number"], []).append(args[args.index("--comment") + 1])
        elif verb == "reopen":
            item["state"] = "OPEN"

    def find(self, number):
        return next(item for item in self.issues if item["number"] == int(number))


class SyncCase(TestCase):
    def setUp(self):
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def sync(self, gh, rows=None, sources=None, raw_status=None, raw_sources=None):
        status_path, sources_path = self.dir / "status.json", self.dir / "sources.yaml"
        status_path.write_text(raw_status or json.dumps(rows or {}), encoding="utf-8")
        sources_path.write_text(raw_sources or yaml.safe_dump({"sources": sources or []}))
        return ISSUES.main([str(status_path), "--sources-file", str(sources_path)], gh=gh)


class CommandLineAndValidationTests(SyncCase):
    def test_malformed_status_exits_2_before_any_gh_call(self):
        cases = {
            "invalid json": {"raw_status": "{not json"},
            "not an object": {"raw_status": "[]"},
            "row not an object": {"rows": {"a": "kept"}},
            "row missing last_checked": {"rows": {"a": {"result": "kept", "reason": "x"}}},
            "row missing reason": {"rows": {"a": {"last_checked": DAY, "result": "kept"}}},
            "unknown result": {"rows": {"a": row("bogus")}},
            "list result": {"rows": {"a": row(["kept"])}},
            "object result": {"rows": {"a": row({"kept": True})}},
        }
        for name, kwargs in cases.items():
            fake = FakeGh()
            code = self.sync(fake, sources=[source("a")], **kwargs)
            self.assertEqual((code, fake.calls), (2, []), name)

    def test_malformed_sources_exits_2_before_any_gh_call(self):
        cases = {
            "invalid yaml": "sources: [\n",
            "no sources list": "other: 1\n",
            "sources file not a mapping": "[]\n",
            "source entry not a mapping": "sources: [a]\n",
            "entry without id": yaml.safe_dump({"sources": [{"url": "x"}]}),
            "non-string id": yaml.safe_dump({"sources": [{"id": 5}]}),
            "official source missing row": yaml.safe_dump({"sources": [{"id": "a"}, {"id": "b"}]}),
        }
        for name, raw in cases.items():
            fake = FakeGh()
            code = self.sync(fake, rows={"a": row("kept")}, raw_sources=raw)
            self.assertEqual((code, fake.calls), (2, []), name)

    def test_unreadable_files_exit_2_before_any_gh_call(self):
        status = self.dir / "status.json"
        status.write_text(json.dumps({"a": row("kept")}), encoding="utf-8")
        missing = str(self.dir / "missing")
        for args in ([missing], [str(status), "--sources-file", missing]):
            fake = FakeGh()
            self.assertEqual((ISSUES.main(args, gh=fake), fake.calls), (2, []), str(args))

    def test_bad_listing_exits_1_before_any_write(self):
        cases = {
            "listing failure": FakeGh(list_raw=ISSUES.GhError("listing failed")),
            "not json": FakeGh(list_raw="{not json"),
            "not an array": FakeGh(list_raw=json.dumps({"number": 1})),
            "empty object": FakeGh(list_raw="{}"),
            "item not an issue": FakeGh(list_raw=json.dumps([1])),
            "issue without title": FakeGh(list_raw=json.dumps([{"number": 1, "state": "OPEN"}])),
            "issue without state": FakeGh(list_raw=json.dumps([{"number": 1, "title": "x"}])),
            "number not an integer": FakeGh(
                list_raw=json.dumps([{"number": "1", "title": "x", "state": "OPEN"}])
            ),
            "truncated": FakeGh(list_raw=json.dumps([issue(n, "x") for n in range(1000)])),
        }
        for name, fake in cases.items():
            code = self.sync(fake, rows={"a": row("kept")}, sources=[source("a")])
            self.assertEqual((code, fake.writes), (1, []), name)

    def test_cli_defaults_and_listing_command(self):
        self.assertEqual(ISSUES.parse_args(["status.json"]).sources_file, DEFAULT_SOURCES)
        fake = FakeGh()
        self.assertEqual(self.sync(fake, rows={"a": row("saved")}, sources=[source("a")]), 0)
        self.assertEqual(fake.calls, [LISTING])

    def test_failed_write_exits_1_and_stops_further_writes(self):
        rows = {"a": row("kept"), "b": row("no-file"), "c": row("kept")}
        for fail_at, landed in ((1, 0), (2, 1)):
            fake = FakeGh(fail_write_at=fail_at)
            with redirect_stderr(StringIO()) as stderr:
                self.assertEqual(self.sync(fake, rows=rows, sources=[source(s) for s in "abc"]), 1)
            self.assertEqual(len(fake.writes), fail_at)
            self.assertIn(f"{landed} write(s) already landed", stderr.getvalue())

    @mock.patch("subprocess.run")
    def test_nonzero_gh_exit_returns_1_and_skips_later_writes(self, run):
        run.side_effect = [
            mock.Mock(returncode=0, stdout="[]"),
            mock.Mock(returncode=1, stderr="HTTP 403"),
            mock.Mock(returncode=0),
        ]
        rows, sources = {"a": row("kept"), "b": row("no-file")}, [source("a"), source("b")]
        with redirect_stderr(StringIO()) as stderr:
            code = self.sync(ISSUES.run_gh, rows=rows, sources=sources)
        self.assertEqual((code, run.call_count, "HTTP 403" in stderr.getvalue()), (1, 2, True))
