import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

import scraper as s

_errors = []


def http_error(url, code, message):
    """An HTTPError closed after the tests (an open one leaves a ResourceWarning)."""
    error = urllib.error.HTTPError(url, code, message, {}, None)
    _errors.append(error)
    return error


def tearDownModule():
    for error in _errors:
        error.close()

WORDS = " ".join(["word"] * 120)


def page(body):
    return "<html><body><nav>Menu Pricing Login</nav><main>" + body + "</main><footer>© Acme</footer></body></html>"


class FakeWeb:
    """Serve canned responses by URL and record every request."""

    def __init__(self, pages, robots="", firecrawl=None):
        self.pages, self.robots, self.firecrawl, self.calls = pages, robots, firecrawl, []

    def __call__(self, url, headers=None, limit=0, timeout=0, body=None):
        self.calls.append(url)
        if url == s.FIRECRAWL_URL:
            if self.firecrawl is None:
                raise http_error(url, 402, "Payment Required")
            return url, "utf-8", json.dumps(self.firecrawl).encode()
        if url.endswith("/robots.txt"):
            return url, "utf-8", self.robots.encode()
        if url not in self.pages:
            raise http_error(url, 404, "Not Found")
        content = self.pages[url]
        return url, "utf-8", (content if isinstance(content, str) else json.dumps(content)).encode()


class ScraperTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(s, "CACHE_PATH", Path(self.temp.name) / "cache.sqlite3"),
                        patch.object(s, "FIRECRAWL_GAP", 0),
                        patch.dict(os.environ, {"FIRECRAWL_API_KEY": "test-key"})]
        for p in self.patches:
            p.start()
        s._robots.clear()
        s.firecrawl_problem[0] = None

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.temp.cleanup()

    def test_plain_fetch_strips_menus_and_keeps_links(self):
        web = FakeWeb({"https://acme.com/": page('<a href="/careers">Careers</a> ' + WORDS)})
        with patch.object(s, "http_get", web):
            result = s.fetch_page("https://acme.com/")
        self.assertEqual(result["method"], "plain")
        self.assertNotIn("Menu", result["text"])
        self.assertIn("https://acme.com/careers", result["links"])
        self.assertNotIn(s.FIRECRAWL_URL, web.calls)

    def test_thin_page_falls_back_to_firecrawl(self):
        rendered = {"success": True, "data": {"markdown": "# Trust\n" + WORDS + " [Docs](https://acme.com/docs)",
                                              "links": ["https://acme.com/docs"], "metadata": {"statusCode": 200}}}
        web = FakeWeb({"https://acme.com/trust": page("<div id=root></div>")}, firecrawl=rendered)
        with patch.object(s, "http_get", web):
            result = s.fetch_page("https://acme.com/trust")
        self.assertEqual(result["method"], "firecrawl")
        self.assertIn("Docs", result["text"])
        self.assertNotIn("](", result["text"])
        self.assertIn("https://acme.com/docs", result["links"])

    def test_page_still_empty_after_rendering_is_not_evidence_and_is_cached(self):
        not_found = {"success": True, "data": {"markdown": "Oops! Page not found. Go home.",
                                               "links": [], "metadata": {"statusCode": 200}}}
        web = FakeWeb({"https://acme.com/pricing": page("<div id=root></div>")}, firecrawl=not_found)
        with patch.object(s, "http_get", web):
            first = s.fetch_page("https://acme.com/pricing")
            again = s.fetch_page("https://acme.com/pricing")
        self.assertEqual(first["method"], "empty")
        self.assertEqual(first["text"], "")
        self.assertTrue(again["cached"])                      # no second Firecrawl credit
        self.assertEqual(web.calls.count(s.FIRECRAWL_URL), 1)

    def test_short_real_page_is_kept_and_its_certification_found(self):
        # Review finding: a 13-word trust page was emptied after Firecrawl, hiding a certification.
        short = "Acme is SOC 2 Type II certified and ISO 27001 certified. Request our report."
        rendered = {"success": True, "data": {"markdown": short, "links": [], "metadata": {"statusCode": 200}}}
        web = FakeWeb({"https://acme.com/trust": page(short)}, firecrawl=rendered)
        with patch.object(s, "http_get", web):
            result = s.fetch_page("https://acme.com/trust")
        self.assertEqual(result["text"], short)
        self.assertNotEqual(result["method"], "empty")
        self.assertIn("SOC 2 Type II certified", s.certification(result["text"]))

    def test_certification_ignores_buttons_in_other_sentences(self):
        self.assertTrue(s.certification("Get started today. Acme is SOC 2 Type II certified."))
        self.assertTrue(s.certification("We are SOC 2 certified. Get a demo"))
        self.assertIsNone(s.certification("We are working toward SOC 2 certification."))
        self.assertIsNone(s.certification("Sprinto helps you become SOC 2 compliant in weeks."))

    def test_internal_addresses_are_refused(self):
        for url in ("http://localhost/", "http://127.0.0.1/admin", "http://192.168.1.1/", "http://169.254.169.254/"):
            with self.assertRaises(ValueError):
                s.check_public(url)

    def test_rate_limited_page_is_not_cached(self):
        def limited(url, headers=None, limit=0, timeout=0, body=None):
            if url.endswith("/robots.txt"):
                return url, "utf-8", b""
            raise http_error(url, 429, "Too Many Requests")
        with patch.object(s, "http_get", limited):
            first = s.fetch_page("https://acme.com/pricing")
        self.assertEqual(first["method"], "blocked")
        self.assertIsNone(s.cached("https://acme.com/pricing"))     # tried again next run

    def test_missing_page_does_not_spend_firecrawl(self):
        web = FakeWeb({})
        with patch.object(s, "http_get", web):
            result = s.fetch_page("https://acme.com/pricing")
        self.assertEqual(result["method"], "missing")
        self.assertNotIn(s.FIRECRAWL_URL, web.calls)

    def test_no_key_keeps_thin_text_and_is_not_cached(self):
        web = FakeWeb({"https://acme.com/trust": page("Loading")})
        with patch.dict(os.environ, {"FIRECRAWL_API_KEY": ""}), patch.object(s, "http_get", web):
            first = s.fetch_page("https://acme.com/trust")
            s.fetch_page("https://acme.com/trust")
        self.assertTrue(first["thin"])
        self.assertNotIn(s.FIRECRAWL_URL, web.calls)
        self.assertEqual(web.calls.count("https://acme.com/trust"), 2)   # retried, not cached

    def test_used_up_credits_switch_firecrawl_off_for_the_run(self):
        web = FakeWeb({"https://acme.com/a": page("Loading"), "https://acme.com/b": page("Loading")})
        with patch.object(s, "http_get", web):
            s.fetch_page("https://acme.com/a")
            s.fetch_page("https://acme.com/b")
        self.assertEqual(web.calls.count(s.FIRECRAWL_URL), 1)
        self.assertIn("credits", s.firecrawl_problem[0])

    def test_robots_txt_is_respected(self):
        web = FakeWeb({"https://acme.com/careers": page(WORDS)}, robots="User-agent: *\nDisallow: /careers")
        with patch.object(s, "http_get", web):
            result = s.fetch_page("https://acme.com/careers")
        self.assertEqual(result["method"], "robots")
        self.assertNotIn("https://acme.com/careers", web.calls)

    def test_pages_are_cached(self):
        web = FakeWeb({"https://acme.com/": page(WORDS)})
        with patch.object(s, "http_get", web):
            s.fetch_page("https://acme.com/")
            again = s.fetch_page("https://acme.com/")
        self.assertTrue(again["cached"])
        self.assertEqual(web.calls.count("https://acme.com/"), 1)

    def test_certification_check(self):
        self.assertTrue(s.certification("Security: Acme is SOC 2 Type II certified and audited yearly."))
        self.assertTrue(s.certification("We are ISO 27001 certified."))
        self.assertIsNone(s.certification("We are working toward SOC 2 certification this year."))
        self.assertIsNone(s.certification("Sprinto helps you become SOC 2 compliant in weeks."))
        self.assertIsNone(s.certification("Enterprise plans include SSO."))

    def test_greenhouse_embed_is_read_from_public_api(self):
        api = "https://boards-api.greenhouse.io/v1/boards/acme/jobs"
        web = FakeWeb({api: {"jobs": [{"title": "Compliance Manager"}, {"title": "Backend Engineer"}]}})
        with patch.object(s, "http_get", web):
            board = s.job_board(["https://boards.greenhouse.io/embed/job_board?for=acme"])
        self.assertEqual(board["open_roles"], 2)
        self.assertEqual(board["security_roles"], 1)
        self.assertIn("Compliance Manager", board["text"])

    def test_research_stops_when_already_certified(self):
        web = FakeWeb({
            "https://acme.com/": page('<a href="/trust">Trust</a><a href="/careers">Careers</a> ' + WORDS),
            "https://acme.com/trust": page("Acme is SOC 2 Type II certified. " + WORDS),
            "https://acme.com/careers": page(WORDS),
        })
        with patch.object(s, "http_get", web):
            result = s.research_company("acme.com")
        self.assertIn("SOC 2", result["certified"])
        self.assertNotIn("https://acme.com/careers", web.calls)

    def test_same_page_is_not_fetched_twice(self):
        # "company" is an About keyword, so /company/careers matches both Careers and About.
        web = FakeWeb({
            "https://acme.com/": page('<a href="/company/careers">Careers</a> ' + WORDS),
            "https://acme.com/company/careers": page(WORDS),
            "https://acme.com/about": page("About Acme. " + WORDS),
        })
        with patch.object(s, "http_get", web):
            result = s.research_company("acme.com")
        urls = [entry["url"] for entry in result["log"]]
        self.assertEqual(urls.count("https://acme.com/company/careers"), 1)
        self.assertIn("https://acme.com/about", urls)       # About falls back to its next option

    def test_research_collects_evidence_within_the_page_limit(self):
        web = FakeWeb({
            "https://acme.com/": page('<a href="/company/careers">Join us</a> ' + WORDS),
            "https://acme.com/security": page("Security overview. " + WORDS),
            "https://acme.com/company/careers": page('<a href="https://jobs.lever.co/acme">Open roles</a> ' + WORDS),
            "https://api.lever.co/v0/postings/acme?mode=json": [{"text": "Head of Security"}],
            "https://acme.com/pricing": page("Enterprise plan with SSO. " + WORDS),
        })
        with patch.object(s, "http_get", web):
            result = s.research_company("acme.com")
        self.assertIsNone(result["certified"])
        self.assertEqual(result["open_roles"], 1)
        labels = " ".join(doc["label"] for doc in result["docs"])
        for expected in ("Homepage", "Trust and security", "Careers", "Lever", "Pricing"):
            self.assertIn(expected, labels)
        fetched = [entry for entry in result["log"] if entry["method"] != "api"]
        self.assertLessEqual(len(fetched), s.MAX_PAGES)


if __name__ == "__main__":
    unittest.main()
