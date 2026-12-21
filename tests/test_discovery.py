import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import discovery as d

NO_RESEARCH = {"docs": [], "log": [], "certified": None, "open_roles": None, "security_roles": None}
HOMEPAGE_ONLY = {**NO_RESEARCH, "docs": [{"label": "Homepage (direct)", "url": "https://example.com/",
                                          "text": "Example builds an enterprise SaaS platform."}]}


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = patch.object(d, "DB_PATH", Path(self.temp.name) / "test.sqlite3")
        self.path.start()
        d.init_db()

    def tearDown(self):
        self.path.stop()
        self.temp.cleanup()

    def wait(self, run_id):
        for _ in range(100):
            snap = d.snapshot(run_id)
            if snap["runs"][0]["status"] != "running":
                return snap
            time.sleep(.02)
        return snap

    def test_only_live_runs_exist(self):
        with self.assertRaises(ValueError):
            d.start_run("demo")
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}), self.assertRaises(ValueError):
            d.start_run()

    def test_run_stores_live_leads(self):
        lead = {"name": "Acme", "domain": "acme.com", "stage": "B", "points": [25, 25, 15, 0, 10, 10],
                "score": 85, "status": "qualified"}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
             patch.object(d, "live_pipeline", return_value=[lead]):
            snap = self.wait(d.start_run())
        self.assertEqual(snap["runs"][0]["status"], "completed")
        self.assertEqual(snap["runs"][0]["mode"], "live")
        self.assertEqual([l["name"] for l in snap["leads"]], ["Acme"])

    def test_old_demo_runs_are_removed(self):
        with d.connect() as db:
            run_id = db.execute("INSERT INTO runs(started,mode,trigger,status) VALUES('x','demo','sample','completed')").lastrowid
            db.execute("INSERT INTO leads(run_id,domain,payload) VALUES(?,?,?)", (run_id, "fake.example", "{}"))
        d.init_db()
        self.assertEqual(d.snapshot()["runs"], [])
        with d.connect() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM leads").fetchone())

    def test_scheduled_day_deduplication(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
             patch.object(d, "live_pipeline", return_value=[]):
            self.wait(d.start_run("live", "scheduled", "2026-12-18"))
            with self.assertRaises(ValueError):
                d.start_run("live", "scheduled", "2026-12-18")

    def test_roles_and_grounding(self):
        self.assertLess(d.role_rank("Head of Compliance", 100), d.role_rank("CTO", 100))
        self.assertEqual(d.role_rank("Head of Compliance", 40), 999)
        self.assertLess(d.role_rank("CTO", 40), 999)
        self.assertLess(d.role_rank("Head of IT", 100), d.role_rank("VP Engineering", 100))
        self.assertLess(d.role_rank("VP Engineering", 100), d.role_rank("Founder", 100))
        docs = [{"text": "Acme raised a Series B round for its SaaS platform."}]
        self.assertTrue(d.grounded("Series B round", docs, 0))
        self.assertFalse(d.grounded("Invented evidence", docs, 0))
        self.assertFalse(d.valid_domain("localhost"))
        self.assertTrue(d.valid_domain("example.com"))

    def test_live_pipeline_with_mock_providers(self):
        docs = [{"label": "Test", "url": "https://example.com/news",
                 "text": "Acme raised a Series B round for its enterprise SaaS platform."}]
        candidate = {"companies": [{"name": "Acme", "stage": "B", "source_index": 0,
                                     "quote": "Acme raised a Series B round"}]}
        score = {"b2b": True, "saas": True, "size": 100, "summary": "Enterprise SaaS platform.",
                 "certified": {"status": "no_claim", "source_index": 0, "quote": ""},
                 "signals": [{"points": maximum, "source_index": 0, "reason": "test",
                              "quote": "enterprise SaaS platform"} for _, maximum in d.SIGNALS]}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
             patch.object(d, "read_feed", return_value=docs), \
             patch.object(d, "gemini", side_effect=[candidate, score]), \
             patch.object(d, "find_domain", return_value="example.com"), \
             patch.object(d.scraper, "research_company", return_value=HOMEPAGE_ONLY), \
             patch.object(d, "indexed_signals", return_value=[]), \
             patch.object(d, "find_contact", return_value={"contact": "Alex Lee", "role": "CTO", "email": "alex@example.com"}):
            leads = d.live_pipeline([])
        self.assertEqual(len(leads), 1)
        self.assertEqual(leads[0]["score"], 92)          # homepage read, no trust page: certification gap 7
        self.assertEqual(leads[0]["status"], "qualified")
        self.assertEqual(len(leads[0]["signal_evidence"]), 6)

    def test_gemini_defaults_to_flash_lite_and_retries_once_on_rate_limit(self):
        import json
        import urllib.error
        reply = json.dumps({"candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}]}).encode()
        calls = []

        def fake_request(url, headers=None, body=None, **kwargs):
            calls.append(url)
            if len(calls) == 1:
                raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)
            return reply

        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
             patch.object(d, "request_bytes", side_effect=fake_request), \
             patch.object(d, "GEMINI_GAP", 0), patch.object(d, "GEMINI_RETRY", 0):
            os.environ.pop("GEMINI_MODEL", None)
            self.assertEqual(d.gemini("hi", {}), {"ok": True})
        self.assertEqual(len(calls), 2)
        self.assertIn("gemini-3.5-flash-lite", calls[0])

    def test_gemini_calls_are_spaced(self):
        with patch.object(d, "GEMINI_GAP", 0.05):
            d._gemini_next[0] = 0.0
            start = time.monotonic()
            for _ in range(3):
                d.gemini_pace()
            self.assertGreaterEqual(time.monotonic() - start, 0.1)

    def test_companies_are_scored_in_parallel_and_keep_order(self):
        docs = [{"label": "Test", "url": "https://example.com/news", "text": "Acme raised a Series B. Beta raised a Series A."}]
        candidate = {"companies": [
            {"name": "Acme", "stage": "B", "source_index": 0, "quote": "Acme raised a Series B"},
            {"name": "Beta", "stage": "A", "source_index": 0, "quote": "Beta raised a Series A"}]}

        def slow_eval(name, stage, news, domain, warnings):
            time.sleep(0.2)
            return {"name": name}

        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
             patch.object(d, "read_feed", return_value=docs), \
             patch.object(d, "gemini", return_value=candidate), \
             patch.object(d, "find_domain", side_effect=["acme.com", "beta.com"]), \
             patch.object(d, "evaluate_company", side_effect=slow_eval):
            start = time.monotonic()
            leads = d.live_pipeline([])
        self.assertLess(time.monotonic() - start, 0.35)
        self.assertEqual([lead["name"] for lead in leads], ["Acme", "Beta"])

    def test_failures_record_a_reason(self):
        import io
        import json
        import urllib.error
        body = io.BytesIO(json.dumps({"error": {"message": "Quota exceeded for requests per minute."}}).encode())
        limited = urllib.error.HTTPError("https://x", 429, "Too Many Requests", {}, body)
        self.assertIn("rate limit", d.why(limited))
        self.assertIn("Quota exceeded", d.why(limited))
        self.assertIn("not valid JSON", d.why(json.JSONDecodeError("x", "", 0)))
        self.assertIn("no content", d.why(KeyError("candidates")))

        docs = [{"label": "Test", "url": "https://example.com/news", "text": "Acme raised a Series B."}]
        candidate = {"companies": [{"name": "Acme", "stage": "B", "source_index": 0, "quote": "Acme raised a Series B"}]}
        warnings = []
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
             patch.object(d, "read_feed", return_value=docs), \
             patch.object(d, "gemini", side_effect=[candidate, KeyError("candidates")]), \
             patch.object(d, "find_domain", return_value=""), \
             patch.object(d, "indexed_signals", return_value=[]):
            leads = d.live_pipeline(warnings)
        self.assertEqual(leads, [])
        self.assertTrue(any("Evaluation failed for Acme: reply had no content" in w for w in warnings), warnings)

    def test_unexpected_error_skips_one_company_not_the_run(self):
        warnings = []
        with patch.object(d, "evaluate_company", side_effect=RuntimeError("boom")):
            self.assertIsNone(d.evaluate_safely(("Acme", "B", {}, ""), warnings))
        self.assertIn("Could not assess Acme: RuntimeError: boom", warnings[0])

    def test_pasted_websites_are_cleaned(self):
        self.assertEqual(d.parse_domains(["https://www.InvoiceQ.com/about?x=1\nplanqc.eu, planqc.eu;linear.app:443"]),
                         ["invoiceq.com", "planqc.eu", "linear.app"])
        with self.assertRaises(ValueError) as error:
            d.parse_domains("acme.com not-a-site localhost")
        self.assertIn("not-a-site", str(error.exception))
        with self.assertRaises(ValueError):
            d.parse_domains("   ")
        with self.assertRaises(ValueError):
            d.parse_domains(" ".join(f"site{i}.com" for i in range(d.LIST_LIMIT + 1)))
        self.assertEqual(d.brand("acme-labs.io"), "Acme Labs")

    def list_score(self, stage, quote, points=(25, 25, 15, 0, 10, 10)):
        page = {"label": "Homepage (direct)", "url": "https://acme.com/",
                "text": "Acme helps enterprise finance teams pass customer security reviews. Acme raised a $20M Series B led by Example Ventures."}
        research = {**NO_RESEARCH, "docs": [page]}
        signals = [{"points": p, "source_index": 0, "quote": "Acme helps enterprise finance teams",
                    "reason": "test"} for p in points]
        score = {"b2b": True, "saas": True, "size": 120, "summary": "Finance SaaS.", "signals": signals,
                 "certified": {"status": "no_claim", "source_index": 0, "quote": ""},
                 "company_name": "Acme Finance", "funding": {"stage": stage, "source_index": 0, "quote": quote}}
        return research, score

    def run_list(self, research, score, contact=None):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
             patch.object(d.scraper, "research_company", return_value=research), \
             patch.object(d, "funding_news", return_value=[]), \
             patch.object(d, "indexed_signals", return_value=[]), \
             patch.object(d, "gemini", return_value=score) as gemini, \
             patch.object(d, "find_contact", return_value=contact or {}) as find_contact:
            leads = d.list_pipeline(["acme.com"], [])
        return leads[0], gemini, find_contact

    def test_listed_company_with_confirmed_stage_qualifies(self):
        research, score = self.list_score("B", "Acme raised a $20M Series B")
        lead, gemini, find_contact = self.run_list(research, score, {"contact": "Priya Shah", "role": "CISO", "email": "p@acme.com"})
        self.assertEqual(lead["status"], "qualified")
        self.assertEqual((lead["name"], lead["stage"], lead["domain"]), ("Acme Finance", "B", "acme.com"))
        self.assertEqual(lead["stage_quote"], "Acme raised a $20M Series B")
        self.assertIs(gemini.call_args[0][1], d.LIST_SCORE_SCHEMA)
        find_contact.assert_called_once()

    def test_unconfirmed_stage_never_spends_hunter(self):
        research, score = self.list_score("B", "Invented funding quote that is not in any source")
        lead, _, find_contact = self.run_list(research, score)
        self.assertEqual(lead["stage"], "unknown")
        self.assertEqual(lead["status"], "fit_review")
        self.assertIn("Funding stage not confirmed", lead["evidence"])
        find_contact.assert_not_called()

    def test_stage_outside_a_to_c_is_dropped(self):
        research, score = self.list_score("later", "Acme raised a $20M Series B")   # quote grounded, stage says D+
        lead, _, find_contact = self.run_list(research, score)
        self.assertEqual(lead["status"], "dropped")
        self.assertIn("Outside Series A–C", lead["evidence"])
        find_contact.assert_not_called()

    def test_unreadable_site_with_no_sources_is_flagged_not_scored(self):
        blocked = {**NO_RESEARCH, "unreadable": "blocked", "log": [{"url": "https://acme.com/", "method": "blocked",
                                                                     "cached": False, "words": 0}]}
        lead, gemini, _ = self.run_list(blocked, {})
        self.assertEqual(lead["status"], "fit_review")
        self.assertIn("blocks automated visitors", lead["evidence"])
        gemini.assert_not_called()

    def test_list_run_is_stored(self):
        lead = {"name": "Acme", "domain": "acme.com", "stage": "B", "points": [0] * 6, "score": 0, "status": "dropped"}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
             patch.object(d, "list_pipeline", return_value=[lead]) as pipeline:
            snap = self.wait(d.start_run("list", domains=["https://acme.com"]))
        pipeline.assert_called_once()
        self.assertEqual(pipeline.call_args[0][0], ["acme.com"])
        self.assertEqual(snap["runs"][0]["mode"], "list")

    def test_points_snap_down_to_rubric_tiers(self):
        self.assertEqual([d.snap(v, [0, 10, 25]) for v in (25, 24, 10, 9, 0, -3)], [25, 10, 10, 0, 0, 0])
        research, score = self.list_score("B", "Acme raised a $20M Series B", points=(24, 25, 14, 15, 9, 10))
        lead, _, _ = self.run_list(research, score)
        # 24->10, 25, 14->7, gap computed (homepage only: 7), 9->5, 10
        self.assertEqual(lead["points"], [10, 25, 7, 7, 5, 10])

    def test_not_saas_is_dropped_without_hunter(self):
        research, score = self.list_score("B", "Acme raised a $20M Series B")
        lead, _, find_contact = self.run_list(research, {**score, "saas": False})
        self.assertEqual(lead["status"], "dropped")
        self.assertIn("Not a SaaS company", lead["evidence"])
        self.assertFalse(lead["saas"])
        find_contact.assert_not_called()

    def test_model_spots_certification_badge(self):
        research, score = self.list_score("B", "Acme raised a $20M Series B")
        research["docs"][0]["text"] += " Trust badges: ISO 27001, GDPR ready."
        certified = {"status": "yes", "source_index": 0, "quote": "Trust badges: ISO 27001"}
        lead, _, find_contact = self.run_list(research, {**score, "certified": certified})
        self.assertEqual(lead["status"], "dropped")
        self.assertIn("ISO 27001", lead["evidence"])
        find_contact.assert_not_called()

    def test_certified_claim_needs_a_real_certification_quote(self):
        research, score = self.list_score("B", "Acme raised a $20M Series B")
        vague = {"status": "yes", "source_index": 0, "quote": "Acme helps enterprise finance teams"}
        lead, _, _ = self.run_list(research, {**score, "certified": vague}, {"contact": "A B", "role": "CTO", "email": "a@acme.com"})
        self.assertNotEqual(lead["status"], "dropped")

    def test_certification_gap_needs_the_trust_page_for_full_points(self):
        research, score = self.list_score("B", "Acme raised a $20M Series B")
        research["docs"].append({"label": "Trust and security page (direct)", "url": "https://acme.com/security",
                                 "text": "We encrypt data at rest and in transit."})
        lead, _, _ = self.run_list(research, score)
        gap = [e for e in lead["signal_evidence"] if e["signal"] == "Certification gap"][0]
        self.assertEqual((lead["points"][d.GAP], gap["url"]), (15, "https://acme.com/security"))

    def test_unreadable_site_goes_to_fit_review_not_dropped(self):
        # tldraw in run #6: empty homepage, robots.txt blocks the rest; scored 32 from news alone.
        log = [{"url": "https://acme.com/", "method": "empty", "cached": False, "words": 0},
               {"url": "https://acme.com/trust", "method": "robots", "cached": False, "words": 0}]
        news = [{"label": "Funding news", "url": "https://news.example/1",
                 "text": "Acme helps enterprise finance teams. Acme raised a $20M Series B led by Example Ventures."}]
        _, score = self.list_score("B", "Acme raised a $20M Series B", points=(10, 0, 7, 0, 5, 10))
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
             patch.object(d.scraper, "research_company", return_value={**NO_RESEARCH, "log": log}), \
             patch.object(d, "funding_news", return_value=news), \
             patch.object(d, "indexed_signals", return_value=[]), \
             patch.object(d, "gemini", return_value=score), \
             patch.object(d, "find_contact") as find_contact:
            lead = d.list_pipeline(["acme.com"], [])[0]
        self.assertEqual(lead["status"], "fit_review")         # not "dropped" for missing evidence
        self.assertIn("empty even after rendering; its robots.txt disallows", lead["evidence"])
        self.assertEqual(lead["site_unread"], d.unread_reason("acme.com", log))
        find_contact.assert_not_called()

    def test_unreadable_site_is_never_qualified_or_looked_up(self):
        log = [{"url": "https://acme.com/", "method": "blocked", "cached": False, "words": 0}]
        news = [{"label": "Funding news", "url": "https://news.example/1",
                 "text": "Acme helps enterprise finance teams. Acme raised a $20M Series B led by Example Ventures."}]
        _, score = self.list_score("B", "Acme raised a $20M Series B")       # a high score, from news only
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
             patch.object(d.scraper, "research_company", return_value={**NO_RESEARCH, "log": log}), \
             patch.object(d, "funding_news", return_value=news), \
             patch.object(d, "indexed_signals", return_value=[]), \
             patch.object(d, "gemini", return_value=score), \
             patch.object(d, "find_contact") as find_contact:
            lead = d.list_pipeline(["acme.com"], [])[0]
        self.assertEqual(lead["status"], "fit_review")
        self.assertIn("blocks automated visitors", lead["evidence"])
        find_contact.assert_not_called()

    def test_unreadable_site_outside_a_to_c_is_still_dropped(self):
        log = [{"url": "https://acme.com/", "method": "robots", "cached": False, "words": 0}]
        news = [{"label": "Funding news", "url": "https://news.example/1", "text": "Acme raised a $3M seed round to grow."}]
        _, score = self.list_score("seed", "Acme raised a $3M seed round")
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
             patch.object(d.scraper, "research_company", return_value={**NO_RESEARCH, "log": log}), \
             patch.object(d, "funding_news", return_value=news), \
             patch.object(d, "indexed_signals", return_value=[]), \
             patch.object(d, "gemini", return_value=score):
            lead = d.list_pipeline(["acme.com"], [])[0]
        self.assertEqual(lead["status"], "dropped")            # a quoted seed round is a fact, not a gap

    def test_certified_company_stops_before_scoring(self):
        docs = [{"label": "Test", "url": "https://example.com/news",
                 "text": "Acme raised a Series B round for its enterprise SaaS platform."}]
        candidate = {"companies": [{"name": "Acme", "stage": "B", "source_index": 0,
                                     "quote": "Acme raised a Series B round"}]}
        research = {**NO_RESEARCH, "certified": "Acme is SOC 2 Type II certified"}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
             patch.object(d, "read_feed", return_value=docs), \
             patch.object(d, "gemini", side_effect=[candidate]) as gemini, \
             patch.object(d, "find_domain", return_value="example.com"), \
             patch.object(d.scraper, "research_company", return_value=research), \
             patch.object(d, "find_contact") as find_contact:
            leads = d.live_pipeline([])
        self.assertEqual(leads[0]["status"], "dropped")
        self.assertIn("SOC 2", leads[0]["evidence"])
        self.assertEqual(gemini.call_count, 1)       # only candidate extraction, no scoring call
        find_contact.assert_not_called()


if __name__ == "__main__":
    unittest.main()
