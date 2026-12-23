import json
import tempfile
import unittest
import urllib.error
from contextlib import contextmanager
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import support  # noqa: E402
from unittest.mock import patch

import httpx

import fetcher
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
PUBLIC = "93.184.216.34"


def page(body):
    return "<html><body><nav>Menu Pricing Login</nav><main>" + body + "</main><footer>© Acme</footer></body></html>"


class FakeWeb:
    """A stand-in internet. Web pages (HTML strings, or a status code) are served to our own scraper
    over HTTP; JSON (job-board APIs) is served through http_get. Every request is recorded."""

    def __init__(self, pages, robots="", fail=()):
        self.pages, self.robots, self.fail, self.calls = pages, robots, set(fail), []

    def __call__(self, url, headers=None, limit=0, timeout=0, body=None):      # http_get: APIs only
        self.calls.append(url)
        content = self.pages.get(url)
        if not isinstance(content, (dict, list)):
            raise http_error(url, 404, "Not Found")
        return url, "utf-8", json.dumps(content).encode()

    def handle(self, request):                                                   # our scraper's HTTP
        url = str(request.url)
        self.calls.append(url)
        if url in self.fail:
            raise httpx.ConnectError("connection refused", request=request)
        if url.endswith("/robots.txt"):
            return httpx.Response(200, text=self.robots, headers={"content-type": "text/plain"})
        content = self.pages.get(url, 404)
        if isinstance(content, int):
            return httpx.Response(content, text="", headers={"content-type": "text/html"})
        if not isinstance(content, str):
            return httpx.Response(404)
        return httpx.Response(200, text=content, headers={"content-type": "text/html; charset=utf-8"})


def reader(web, resolve=lambda host: [PUBLIC]):
    client = httpx.Client(transport=httpx.MockTransport(web.handle))
    return fetcher.Scraper(client, s.USER_AGENT, sleep=lambda seconds: None, resolve=resolve)


@contextmanager
def serve(web, resolve=lambda host: [PUBLIC]):
    with patch.object(s, "http_get", web), patch.object(s, "reader", reader(web, resolve), create=True):
        yield web


class ScraperTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(s, "CACHE_PATH", Path(self.temp.name) / "cache.sqlite3")]
        for p in self.patches:
            p.start()
        support.isolate_database(self)

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.temp.cleanup()

    def test_pages_are_read_by_our_own_scraper(self):
        with serve(FakeWeb({"https://acme.com/": page('<h2>Trust</h2><a href="/careers">Careers</a> ' + WORDS)})) as web:
            result = s.fetch_page("https://acme.com/")
        self.assertEqual(result["method"], "plain")
        self.assertIn("Trust Careers word", result["text"])
        self.assertNotIn("#", result["text"])                    # heading marks are not page text
        self.assertIn("https://acme.com/careers", result["links"])
        self.assertIn("https://acme.com/", web.calls)

    def test_page_with_no_text_without_javascript_is_empty_and_cached(self):
        with serve(FakeWeb({"https://acme.com/trust": page("<div id=root></div>").replace("<nav>Menu Pricing Login</nav>", "").replace("© Acme", "")})) as web:
            first = s.fetch_page("https://acme.com/trust")
            again = s.fetch_page("https://acme.com/trust")
        self.assertEqual((first["method"], first["text"]), ("empty", ""))
        self.assertTrue(again["cached"])
        self.assertEqual(web.calls.count("https://acme.com/trust"), 1)

    def test_not_found_screen_served_as_a_page_is_not_evidence(self):
        with serve(FakeWeb({"https://acme.com/pricing": "<html><body>Oops! Page not found. Go home.</body></html>"})):
            result = s.fetch_page("https://acme.com/pricing")
        self.assertEqual((result["method"], result["text"]), ("empty", ""))

    def test_short_real_page_is_kept_and_its_certification_found(self):
        short = "Acme is SOC 2 Type II certified and ISO 27001 certified. Request our report."
        with serve(FakeWeb({"https://acme.com/trust": f"<html><body><p>{short}</p></body></html>"})):
            result = s.fetch_page("https://acme.com/trust")
        self.assertEqual((result["method"], result["text"]), ("plain", short))
        self.assertIn("SOC 2 Type II certified", s.certification(result["text"]))

    def test_missing_page(self):
        with serve(FakeWeb({})):
            self.assertEqual(s.fetch_page("https://acme.com/pricing")["method"], "missing")

    def test_bot_protection_is_respected_and_cached(self):
        with serve(FakeWeb({"https://acme.com/": 403})) as web:
            first = s.fetch_page("https://acme.com/")
            s.fetch_page("https://acme.com/")
        self.assertEqual(first["method"], "blocked")
        self.assertEqual(web.calls.count("https://acme.com/"), 1)

    def test_rate_limited_page_is_not_cached(self):
        with serve(FakeWeb({"https://acme.com/pricing": 429})):
            first = s.fetch_page("https://acme.com/pricing")
        self.assertEqual(first["method"], "blocked")
        self.assertIsNone(s.cached("https://acme.com/pricing"))     # tried again next run

    def test_network_error_is_not_cached(self):
        with serve(FakeWeb({}, fail={"https://acme.com/"})):
            result = s.fetch_page("https://acme.com/")
        self.assertEqual(result["method"], "error")
        self.assertIsNone(s.cached("https://acme.com/"))

    def test_internal_address_is_never_read(self):
        with serve(FakeWeb({"https://acme.com/": page(WORDS)}), resolve=lambda host: ["10.0.0.5"]) as web:
            result = s.fetch_page("https://acme.com/")
        self.assertEqual(result["method"], "error")
        self.assertEqual(web.calls, [])

    def test_certification_ignores_buttons_in_other_sentences(self):
        self.assertTrue(s.certification("Get started today. Acme is SOC 2 Type II certified."))
        self.assertTrue(s.certification("We are SOC 2 certified. Get a demo"))
        self.assertIsNone(s.certification("We are working toward SOC 2 certification."))
        self.assertIsNone(s.certification("Sprinto helps you become SOC 2 compliant in weeks."))

    def test_internal_addresses_are_refused(self):
        for url in ("http://localhost/", "http://127.0.0.1/admin", "http://192.168.1.1/", "http://169.254.169.254/"):
            with self.assertRaises(ValueError):
                s.check_public(url)

    def test_robots_txt_is_respected(self):
        web = FakeWeb({"https://acme.com/careers": page(WORDS)}, robots="User-agent: *\nDisallow: /careers")
        with serve(web):
            result = s.fetch_page("https://acme.com/careers")
        self.assertEqual(result["method"], "robots")
        self.assertNotIn("https://acme.com/careers", web.calls)

    def test_pages_are_cached(self):
        web = FakeWeb({"https://acme.com/": page(WORDS)})
        with serve(web):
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
        with serve(web):
            board = s.job_board(["https://boards.greenhouse.io/embed/job_board?for=acme"])
        self.assertEqual(board["open_roles"], 2)
        self.assertEqual(board["security_roles"], 1)
        self.assertIn("Compliance Manager", board["text"])

    def test_research_keeps_reading_after_a_certification_claim(self):
        # Certified companies are leads too (pitched on staying compliant), so hiring and pricing still count.
        web = FakeWeb({
            "https://acme.com/": page('<a href="/trust">Trust</a><a href="/careers">Careers</a> ' + WORDS),
            "https://acme.com/trust": page("Acme is SOC 2 Type II certified. " + WORDS),
            "https://acme.com/careers": page('<a href="https://jobs.ashbyhq.com/acme">Jobs</a> ' + WORDS),
            "https://api.ashbyhq.com/posting-api/job-board/acme": {"jobs": [{"title": "GRC Analyst"}]},
            "https://acme.com/pricing": page("Enterprise plan with SAML SSO. " + WORDS),
        })
        with serve(web):
            result = s.research_company("acme.com")
        self.assertIn("SOC 2", result["certified"])
        self.assertIn("https://acme.com/careers", web.calls)
        self.assertIn("https://acme.com/pricing", web.calls)
        self.assertEqual(result["security_titles"], ["GRC Analyst"])

    def test_job_board_is_found_by_the_company_name_when_no_link_shows_it(self):
        web = FakeWeb({
            "https://acme.com/": page(WORDS),
            "https://boards-api.greenhouse.io/v1/boards/acme/jobs": {"jobs": [{"title": "Security Engineer"},
                                                                            {"title": "Account Executive"}]},
        })
        with serve(web):
            result = s.research_company("acme.com")
        self.assertEqual(result["open_roles"], 2)
        self.assertEqual(result["security_titles"], ["Security Engineer"])
        board = [d for d in result["docs"] if "open roles" in d["label"]][0]
        self.assertIn("found by its name", board["label"])

    def test_a_board_with_no_roles_found_by_name_is_not_used(self):
        web = FakeWeb({"https://acme.com/": page(WORDS),
                       "https://api.ashbyhq.com/posting-api/job-board/acme": {"jobs": []}})
        with serve(web):
            result = s.research_company("acme.com")
        self.assertIsNone(result["open_roles"])

    def test_workable_and_recruitee_boards_are_read(self):
        web = FakeWeb({
            "https://apply.workable.com/api/v1/widget/accounts/acme": {"name": "Acme", "jobs": [{"title": "Privacy Counsel"}]},
            "https://beta.recruitee.com/api/offers/": {"offers": [{"title": "Risk Analyst"}, {"title": "Designer"}]},
        })
        with serve(web):
            workable = s.job_board(["https://apply.workable.com/acme/"])
            recruitee = s.job_board(["https://beta.recruitee.com/o/designer"])
        self.assertEqual((workable["board"], workable["open_roles"], workable["security_roles"]), ("Workable", 1, 1))
        self.assertEqual((recruitee["board"], recruitee["open_roles"], recruitee["security_roles"]), ("Recruitee", 2, 1))

    def test_same_page_is_not_fetched_twice(self):
        # "company" is an About keyword, so /company/careers matches both Careers and About.
        web = FakeWeb({
            "https://acme.com/": page('<a href="/company/careers">Careers</a> ' + WORDS),
            "https://acme.com/company/careers": page(WORDS),
            "https://acme.com/about": page("About Acme. " + WORDS),
        })
        with serve(web):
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
        with serve(web):
            result = s.research_company("acme.com")
        self.assertIsNone(result["certified"])
        self.assertEqual(result["open_roles"], 1)
        self.assertEqual(result["security_titles"], ["Head of Security"])   # named in the score
        labels = " ".join(doc["label"] for doc in result["docs"])
        for expected in ("Homepage", "Trust and security", "Careers", "Lever", "Pricing"):
            self.assertIn(expected, labels)
        fetched = [entry for entry in result["log"] if entry["method"] != "api"]
        self.assertLessEqual(len(fetched), s.MAX_PAGES)


if __name__ == "__main__":
    unittest.main()
