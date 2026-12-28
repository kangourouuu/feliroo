import email
import importlib.util
import sys
import unittest
from pathlib import Path
from typing import Any

DIR = Path(__file__).resolve().parent
HOST = "https://c.gov"
ROBOTS = f"{HOST}/robots.txt"


def load_requests() -> Any:
    spec: Any = importlib.util.spec_from_file_location(
        "snapshot_requests", DIR / "snapshot-requests.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class FakeResp:
    def __init__(self, body: bytes) -> None:
        self._chunks, self.status = [body], 200
        self.headers = email.message_from_string("")

    def read1(self) -> bytes:
        return self._chunks.pop(0) if self._chunks else b""

    def close(self) -> None:
        return None


class FakeNet:
    def __init__(self, robots: str) -> None:
        self.robots, self.now = robots.encode(), 0.0
        self.sleeps: list[float] = []
        self.urls: list[str] = []

    def sleep(self, sec: float) -> None:
        self.sleeps.append(sec)
        self.now += sec

    def open(self, req: Any, timeout: float | None = None) -> FakeResp:
        self.urls.append(req.full_url)
        return FakeResp(self.robots if req.full_url == ROBOTS else b"page")


def int_limit_message() -> str:
    with unittest.TestCase().assertRaises(ValueError) as ctx:
        int("9" * 5000)
    return str(ctx.exception)


class SnapshotRequestsCrawlDelayTests(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = load_requests()

    def session(self, robots: str) -> tuple[Any, FakeNet]:
        net = FakeNet(robots)
        return self.mod.RequestSession(opener=net, clock=lambda: net.now, sleep=net.sleep), net

    def test_unusable_applicable_crawl_delay_skips_host_and_reads_robots_once(self) -> None:
        for value in ("abc", "-5", "7.5", "10s", ""):
            with self.subTest(value=value):
                s, net = self.session(f"User-agent: *\nCrawl-delay: {value}\n")
                first, second = s.fetch(f"{HOST}/p1"), s.fetch(f"{HOST}/p2")
                self.assertEqual(f"unusable Crawl-delay value {value!r}", first.error)
                self.assertEqual(first.error, second.error)
                self.assertEqual([ROBOTS], net.urls)

    def test_missing_crawl_delay_uses_five_second_default(self) -> None:
        s, net = self.session("User-agent: *\nDisallow: /private/\n")
        self.assertEqual((None, None), (s.fetch(f"{HOST}/a").error, s.fetch(f"{HOST}/b").error))
        self.assertEqual([5.0, 5.0], net.sleeps)

    def test_whole_crawl_delays_set_the_wait(self) -> None:
        for value, wait in (("2", 5.0), ("10", 10.0)):
            with self.subTest(value=value):
                s, net = self.session(f"User-agent: *\nCrawl-delay: {value}\n")
                self.assertEqual(
                    (None, None), (s.fetch(f"{HOST}/a").error, s.fetch(f"{HOST}/b").error)
                )
                self.assertEqual([wait, wait], net.sleeps)

    def test_last_valid_crawl_delay_in_a_group_sets_the_wait(self) -> None:
        for values, wait in ((("10", "30"), 30.0), (("30", "10"), 10.0)):
            with self.subTest(values=values):
                s, net = self.session(
                    "User-agent: *\n" + "".join(f"Crawl-delay: {v}\n" for v in values)
                )
                self.assertEqual(
                    (None, None), (s.fetch(f"{HOST}/a").error, s.fetch(f"{HOST}/b").error)
                )
                self.assertEqual([wait, wait], net.sleeps)

    def test_crawl_delay_over_the_maximum_or_too_long_skips_host(self) -> None:
        cases = (
            ("61", "Crawl-delay of 61 seconds is longer than 60"),
            ("86400", "Crawl-delay of 86400 seconds is longer than 60"),
            ("9" * 5000, int_limit_message()),
        )
        for value, reason in cases:
            with self.subTest(value=value[:8]):
                s, net = self.session(f"User-agent: *\nCrawl-delay: {value}\n")
                self.assertEqual(reason, s.fetch(f"{HOST}/p").error)
                self.assertEqual([ROBOTS], net.urls)

    def test_bad_crawl_delay_in_a_group_that_does_not_apply_is_ignored(self) -> None:
        for bad in ("abc", "9" * 5000):
            with self.subTest(value=bad[:8]):
                robots = (
                    f"User-agent: otherbot\nCrawl-delay: {bad}\nDisallow: /x\n\n"
                    "User-agent: *\nDisallow: /private/\n"
                )
                s, net = self.session(robots)
                self.assertEqual(
                    (None, None), (s.fetch(f"{HOST}/a").error, s.fetch(f"{HOST}/b").error)
                )
                self.assertEqual([5.0, 5.0], net.sleeps)

    def test_feliroo_group_takes_precedence_over_star_group(self) -> None:
        robots = "User-agent: feliroo\nCrawl-delay: 10\n\nUser-agent: *\nCrawl-delay: abc\n"
        s, net = self.session(robots)
        self.assertEqual((None, None), (s.fetch(f"{HOST}/a").error, s.fetch(f"{HOST}/b").error))
        self.assertEqual([10.0, 10.0], net.sleeps)

    def test_inline_comment_after_crawl_delay_is_ignored(self) -> None:
        s, net = self.session("User-agent: *\nCrawl-delay: 10 # seconds between requests\n")
        self.assertEqual((None, None), (s.fetch(f"{HOST}/a").error, s.fetch(f"{HOST}/b").error))
        self.assertEqual([10.0, 10.0], net.sleeps)

    def test_partial_name_group_applies_before_star_group(self) -> None:
        robots = "User-agent: fel\nCrawl-delay: abc\n\nUser-agent: *\nDisallow: /x\n"
        s, net = self.session(robots)
        self.assertEqual("unusable Crawl-delay value 'abc'", s.fetch(f"{HOST}/a").error)
        self.assertEqual([ROBOTS], net.urls)

    def test_exact_feliroo_group_wins_over_partial_match(self) -> None:
        robots = "User-agent: fel\nCrawl-delay: abc\n\nUser-agent: feliroo\nCrawl-delay: 10\n"
        s, net = self.session(robots)
        self.assertEqual((None, None), (s.fetch(f"{HOST}/a").error, s.fetch(f"{HOST}/b").error))
        self.assertEqual([10.0, 10.0], net.sleeps)

    def test_every_applicable_crawl_delay_must_be_usable(self) -> None:
        s, net = self.session("User-agent: *\nCrawl-delay: 10\nCrawl-delay: abc\n")
        self.assertEqual("unusable Crawl-delay value 'abc'", s.fetch(f"{HOST}/a").error)
        self.assertEqual([ROBOTS], net.urls)

    def test_agent_name_match_ignores_case(self) -> None:
        robots = "User-agent: Feliroo\nCrawl-delay: abc\n\nUser-agent: *\nDisallow: /x\n"
        s, net = self.session(robots)
        self.assertEqual("unusable Crawl-delay value 'abc'", s.fetch(f"{HOST}/a").error)
        self.assertEqual([ROBOTS], net.urls)

    def test_user_agent_lines_before_rules_share_one_group(self) -> None:
        s, net = self.session("User-agent: *\nUser-agent: otherbot\nCrawl-delay: abc\n")
        self.assertEqual("unusable Crawl-delay value 'abc'", s.fetch(f"{HOST}/a").error)
        self.assertEqual([ROBOTS], net.urls)

    def test_group_ends_at_a_rule_other_than_crawl_delay(self) -> None:
        for rule in ("Disallow: /x", "Allow: /", "Request-rate: 1/5"):
            with self.subTest(rule=rule):
                robots = f"User-agent: *\n{rule}\nUser-agent: otherbot\nCrawl-delay: abc\n"
                s, net = self.session(robots)
                self.assertEqual(
                    (None, None), (s.fetch(f"{HOST}/a").error, s.fetch(f"{HOST}/b").error)
                )
                self.assertEqual([5.0, 5.0], net.sleeps)

    def test_blanked_crawl_delay_still_ends_its_group(self) -> None:
        s, _ = self.session("User-agent: *\nCrawl-delay: 10\nUser-agent: otherbot\nDisallow: /\n")
        result = s.fetch(f"{HOST}/p")
        self.assertEqual((200, None), (result.status, result.error))

    def test_request_rate_digits_over_the_limit_skip_host_without_raising(self) -> None:
        s, net = self.session(f"User-agent: *\nRequest-rate: {'9' * 5000}/5\n")
        first, second = s.fetch(f"{HOST}/a"), s.fetch(f"{HOST}/b")
        self.assertEqual(int_limit_message(), first.error)
        self.assertEqual(first.error, second.error)
        self.assertEqual([ROBOTS], net.urls)


if __name__ == "__main__":
    unittest.main()
