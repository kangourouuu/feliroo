import json
import subprocess  # nosec B404
import unittest
from pathlib import Path

from test_check_sources_and_questions import wiring_catalog, wiring_evaluation, wiring_question
from test_check_sources_report import MainTestCase, page

TITLES_URL = "https://www.ecfr.gov/api/versioner/v1/titles.json"
TITLES = {
    "titles": [
        {"number": 1, "up_to_date_as_of": "2026-01-01"},
        {"number": 8, "up_to_date_as_of": "2026-12-15"},
        {"number": 20, "up_to_date_as_of": "2026-12-11"},
    ]
}
PHRASE_PAGE = "<p>Report a move within 10 days.</p>"


class FakeCurl:
    def __init__(self, replies):
        self.replies = replies
        self.commands = []

    def __call__(self, command, **_):
        self.commands.append(command)
        url = command[-1]
        if url == TITLES_URL:
            return subprocess.CompletedProcess(command, 0, stdout=json.dumps(TITLES), stderr="")
        defaults = {"status": "200", "final_url": url, "body": PHRASE_PAGE, "exit": 0}
        reply = defaults | self.replies[url]
        if not reply["exit"]:
            Path(command[command.index("-o") + 1]).write_text(reply["body"], encoding="utf-8")
        written = command[command.index("-w") + 1].replace("%{http_code}", reply["status"])
        written = written.replace("%{url_effective}", reply["final_url"])
        return subprocess.CompletedProcess(command, reply["exit"], stdout=written, stderr="")


class UrlAccessTests(MainTestCase):
    def check_urls(self, replies, *sources):
        questions = [
            wiring_question(id=f"q-{s['id']}", sources=[s["id"]], question="How soon?")
            for s in sources
        ]
        curl = FakeCurl(replies)
        catalog, evaluation = wiring_catalog(*sources), wiring_evaluation(*questions)
        code, output = self.run_main(catalog, evaluation, "--urls", curl=curl)
        return code, output, curl.commands

    def test_pages_that_behave_as_recorded_pass(self):
        replies = {"https://example.gov/open": {}, "https://example.gov/shut": {"status": "403"}}
        code, output, _ = self.check_urls(replies, page("open"), page("shut", access="blocked"))
        self.assertIsNone(code)
        self.assertEqual("all urls behave as recorded", output.splitlines()[-1])

    def test_only_pages_that_changed_are_named_with_their_status(self):
        replies = {
            "https://example.gov/open": {},
            "https://example.gov/refused": {"status": "403"},
            "https://example.gov/opened": {},
        }
        sources = [page("open"), page("refused"), page("opened", access="blocked")]
        code, output, _ = self.check_urls(replies, *sources)
        self.assertEqual(
            "refused: expected auto, got HTTP 403\nopened: expected blocked, got HTTP 200", code
        )
        self.assertNotIn("all urls behave as recorded", output)

    def test_moved_page_and_page_without_its_phrase_are_named_with_the_reason(self):
        replies = {
            "https://example.gov/moved": {"final_url": "https://example.gov/"},
            "https://example.gov/rewritten": {"body": "<p>Welcome</p>"},
        }
        code, _, _ = self.check_urls(replies, page("moved"), page("rewritten"))
        self.assertEqual(
            "moved: expected auto, got moved to https://example.gov/\n"
            "rewritten: expected auto, got phrase not on the page",
            code,
        )

    def test_blocked_source_that_redirects_to_the_homepage_is_as_recorded(self):
        replies = {"https://example.gov/register": {"final_url": "https://example.gov/"}}
        code, _, _ = self.check_urls(replies, page("register", access="blocked"))
        self.assertIsNone(code)

    def test_ecfr_page_is_requested_at_the_older_date_of_titles_8_and_20(self):
        dated = "https://www.ecfr.gov/full/2026-12-11/title-8.xml"
        source = page("rule", fetch_url="https://www.ecfr.gov/full/{ecfr_date}/title-8.xml")
        code, _, commands = self.check_urls({dated: {}}, source)
        self.assertIsNone(code)
        self.assertEqual([TITLES_URL, dated], [command[-1] for command in commands])

    def test_reply_curl_cannot_write_fails_the_check_and_not_the_page(self):
        url = "https://example.gov/open"
        for access in ("auto", "blocked"):
            with self.subTest(access=access):
                code, output, _ = self.check_urls({url: {"exit": 23}}, page("open", access=access))
                self.assertEqual(f"check failed: curl could not write the reply for {url}", code)
                self.assertNotIn("all urls behave as recorded", output)

    def test_every_request_says_honestly_who_is_asking(self):
        _, _, commands = self.check_urls({"https://example.gov/open": {}}, page("open"))
        self.assertEqual(2, len(commands))
        for command in commands:
            self.assertEqual("curl", command[0])
            self.assertEqual("feliroo-source-check/0.1", command[command.index("-A") + 1])


class AccessDecisionTest(MainTestCase):
    def decide(self, status="200", final_url="https://example.gov/move", body=PHRASE_PAGE, **more):
        return self.script.access_from_response(page("move") | more, status, final_url, body)

    def test_same_page_with_its_phrase_is_auto(self):
        self.assertEqual("auto", self.decide())

    def test_redirect_to_another_page_is_blocked_even_with_the_phrase(self):
        for final_url in ("https://example.gov/", "https://example.org/move"):
            with self.subTest(final_url=final_url):
                self.assertEqual("blocked", self.decide(final_url=final_url))

    def test_same_page_without_its_phrase_is_blocked(self):
        for body in ("", "<p>Report a move within 11 days.</p>"):
            with self.subTest(body=body):
                self.assertEqual("blocked", self.decide(body=body))

    def test_refused_request_is_blocked_whatever_the_body_says(self):
        for body in (PHRASE_PAGE, ""):
            with self.subTest(body=body):
                self.assertEqual("blocked", self.decide(status="403", body=body))

    def test_source_without_a_phrase_needs_only_the_same_page(self):
        source = page("move")
        del source["must_contain"]
        url = source["url"]
        self.assertEqual("auto", self.script.access_from_response(source, "200", url, "Welcome"))

    def test_trailing_slash_is_the_same_page(self):
        slashed = "https://example.gov/move/"
        self.assertEqual("auto", self.decide(final_url=slashed))
        self.assertEqual("auto", self.decide(url=slashed))

    def test_final_url_is_compared_with_the_requested_url_not_the_cited_one(self):
        requested = "https://example.gov/full/move.xml"
        self.assertEqual("auto", self.decide(final_url=requested, fetch_url=requested))
        self.assertEqual("blocked", self.decide(fetch_url=requested))

    def test_phrase_is_found_through_case_spacing_and_markup(self):
        for body in (
            "WITHIN\n  10 Days",
            "within&nbsp;<strong class='x'>10</strong> days",
            "with<em>in</em> 10<br>days",
            "within **10 days**",
            "within [10 days](https://example.gov/a)",
        ):
            with self.subTest(body=body):
                self.assertEqual("auto", self.decide(body=body))

    def test_phrase_outside_the_readable_text_is_not_found(self):
        for body in (
            "<a href='/a' title='within 10 days'>Moving</a>",
            "<img alt='a > within 10 days'>",
            "<!-- within 10 days -->",
            "<script>const note = 'within 10 days';</script>",
            '[Moving](https://example.gov/a "within 10 days")',
        ):
            with self.subTest(body=body):
                self.assertEqual("blocked", self.decide(body=body))


if __name__ == "__main__":
    unittest.main()
