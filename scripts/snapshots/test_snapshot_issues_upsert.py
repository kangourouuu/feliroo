from test_snapshot_issues import DAY, FakeGh, SyncCase, issue, row, source


class UpsertTests(SyncCase):
    def test_first_failure_creates_one_issue_with_title_and_body_fields(self):
        fake = FakeGh()
        rows = {"uscis-address-change": row("kept", reason="Page changed")}
        self.assertEqual(self.sync(fake, rows=rows, sources=[source("uscis-address-change")]), 0)
        self.assertEqual(len(fake.issues), 1)
        self.assertEqual(fake.issues[0]["title"], "[snapshot] uscis-address-change fetch failed")
        self.assertEqual(fake.issues[0]["state"], "OPEN")
        self.assertIn("<!-- snapshot-source: uscis-address-change -->", fake.issues[0]["body"])
        for expected in ("uscis-address-change", DAY, "kept", "Page changed"):
            self.assertIn(expected, fake.issues[0]["body"])

    def test_repeated_failure_edits_same_issue_and_creates_no_second(self):
        fake = FakeGh([issue(7, "a")])
        rows = {"a": row("no-file", reason="Missing")}
        self.assertEqual(self.sync(fake, rows=rows, sources=[source("a")]), 0)
        self.assertEqual([item["number"] for item in fake.issues], [7])
        self.assertIn("Missing", fake.issues[0]["body"])
        self.assertEqual([write[:3] for write in fake.writes], [["issue", "edit", "7"]])

    def test_closed_issue_is_reopened_when_none_open_and_newest_wins(self):
        fake = FakeGh([issue(3, "a", state="CLOSED")])
        rows = {"a": row("kept", reason="Changed")}
        self.assertEqual(self.sync(fake, rows=rows, sources=[source("a")]), 0)
        self.assertEqual(fake.issues[0]["state"], "OPEN")
        self.assertIn("Changed", fake.issues[0]["body"])
        self.assertEqual([write[1] for write in fake.writes], ["reopen", "edit"])
        for order in ([3, 5], [5, 3]):
            fake = FakeGh([issue(n, "a", state="CLOSED") for n in order])
            self.sync(fake, rows={"a": row("kept")}, sources=[source("a")])
            states = {item["number"]: item["state"] for item in fake.issues}
            self.assertEqual(states, {3: "CLOSED", 5: "OPEN"}, str(order))

    def test_open_issue_wins_over_newer_closed_and_closed_stays_closed(self):
        fake = FakeGh([issue(2, "a"), issue(9, "a", state="CLOSED", body="closed body")])
        rows = {"a": row("kept", reason="Changed")}
        self.assertEqual(self.sync(fake, rows=rows, sources=[source("a")]), 0)
        self.assertEqual((fake.find(2)["state"], "Changed" in fake.find(2)["body"]), ("OPEN", True))
        self.assertEqual((fake.find(9)["state"], fake.find(9)["body"]), ("CLOSED", "closed body"))
        self.assertEqual([write[2] for write in fake.writes], ["2"])

    def test_duplicate_open_issues_keep_newest_and_close_older(self):
        rows = {"a": row("kept", reason="Changed")}
        for order in ([2, 5, 8], [8, 5, 2]):
            fake = FakeGh([issue(n, "a") for n in order])
            self.assertEqual(self.sync(fake, rows=rows, sources=[source("a")]), 0, str(order))
            self.assertEqual(fake.find(8)["state"], "OPEN")
            self.assertIn("Changed", fake.find(8)["body"])
            self.assertEqual([fake.find(n)["state"] for n in (2, 5)], ["CLOSED", "CLOSED"])
            self.assertEqual([fake.comments[n] for n in (2, 5)], [["Duplicate of #8."]] * 2)

    def test_title_must_fullmatch_source_name(self):
        unrelated = {4: "Re: [snapshot] a fetch failed again", 5: "[snapshot] a fetch failed again"}
        fake = FakeGh([dict(issue(n, "a"), title=t, body="keep me") for n, t in unrelated.items()])
        self.assertEqual(self.sync(fake, rows={"a": row("kept")}, sources=[source("a")]), 0)
        created = ["issue", "create", "--title", "[snapshot] a fetch failed"]
        self.assertEqual([write[:4] for write in fake.writes], [created])
        kept = [(i["number"], i["body"], i["state"]) for i in fake.issues[:2]]
        self.assertEqual(kept, [(4, "keep me", "OPEN"), (5, "keep me", "OPEN")])

    def test_failure_rows_kept_and_no_file_each_create_one_issue(self):
        for result in ("kept", "no-file"):
            fake = FakeGh()
            rows = {"a": row(result)}
            self.assertEqual(self.sync(fake, rows=rows, sources=[source("a")]), 0, result)
            self.assertEqual(len(fake.issues), 1)
            self.assertEqual(fake.issues[0]["title"], "[snapshot] a fetch failed")

    def test_skipped_and_manual_sources_cause_no_write(self):
        cases = {
            "skipped": ({"a": row("skipped")}, [source("a")]),
            "manual source": ({"a": row("kept")}, [source("a", refresh="manual")]),
        }
        for name, (rows, sources) in cases.items():
            fake = FakeGh([issue(4, "a", body="keep me")])
            self.assertEqual((self.sync(fake, rows, sources), fake.writes), (0, []), name)
            self.assertEqual((fake.find(4)["body"], fake.find(4)["state"]), ("keep me", "OPEN"))
