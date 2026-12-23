import io
import json
import os
import tempfile
import threading
import time
from datetime import datetime, timedelta
import unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import support  # noqa: E402
from unittest.mock import patch

import discovery as d

NO_RESEARCH = {"docs": [], "log": [], "certified": None, "open_roles": None, "security_roles": None,
               "security_titles": []}
HOMEPAGE_ONLY = {**NO_RESEARCH, "docs": [{"label": "Homepage (direct)", "url": "https://example.com/",
                                          "text": "Example builds an enterprise SaaS platform."}]}


def fact(quote, index=0):
    """A fact the model reports: true, with the quote that proves it."""
    return {"value": True, "source_index": index, "quote": quote}


NO_FACT = {"value": False, "source_index": 0, "quote": ""}


class DiscoveryTests(unittest.TestCase):
    def http_error(self, url, code):
        """An HTTPError that is closed when the test ends (an open one leaves a ResourceWarning)."""
        import urllib.error
        error = urllib.error.HTTPError(url, code, "test", {}, io.BytesIO())
        self.addCleanup(error.close)
        return error

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = patch.object(d, "DB_PATH", Path(self.temp.name) / "test.sqlite3")
        self.path.start()
        support.isolate_database(self)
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

    def test_each_fact_and_each_point_is_a_row_of_its_own(self):
        facts = {"saas": {"value": True, "quote": "Acme is cloud software", "url": "https://acme.com/", "by": "model"},
                 "months_since_funding": {"value": 6, "quote": "Acme raises $20M", "url": "https://n.example/", "by": "code"},
                 "open_roles": {"value": None, "quote": "", "url": "", "by": "code"}}
        evidence = [{"signal": "Cloud-native stack", "points": 10, "max": 10, "fact": "saas", "by": "model",
                     "rule": "Software delivered over the internet", "quote": "Acme is cloud software",
                     "url": "https://acme.com/"}]
        lead = {"name": "Acme", "domain": "acme.com", "stage": "B", "points": [0, 0, 0, 0, 0, 10], "score": 10,
                "status": "dropped", "facts": facts, "signal_evidence": evidence}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
             patch.object(d, "live_pipeline", return_value=[lead]):
            self.wait(d.start_run())
        with d.connect() as db:
            rows = [tuple(r) for r in db.execute("SELECT fact, value, read_by, quote FROM lead_facts ORDER BY fact")]
            scores = [tuple(r) for r in db.execute("SELECT signal, points, max_points, fact, read_by, rule FROM signal_scores")]
        self.assertEqual(rows, [("months_since_funding", "6", "code", "Acme raises $20M"),
                                ("open_roles", None, "code", ""),
                                ("saas", "true", "model", "Acme is cloud software")])
        self.assertEqual(scores, [("Cloud-native stack", 10, 10, "saas", "model", "Software delivered over the internet")])

    def stored_lead(self, **fields):
        lead = {"name": "Acme", "domain": "acme.com", "stage": "A", "size": 120, "points": [15, 0, 15, 7, 10, 10],
                "score": 57, "status": "fit_review", "evidence": "Finance SaaS.", **fields}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), patch.object(d, "live_pipeline", return_value=[lead]):
            self.wait(d.start_run())
        return d.all_leads()[0]["id"]

    def test_growth_lead_approves_a_fit_review_company_and_the_contact_is_looked_up(self):
        lead_id = self.stored_lead()
        contact = {"contact": "Priya Shah", "role": "CTO", "email": "priya@acme.com"}
        with patch.object(d, "find_contact", return_value=contact) as find_contact:
            lead = d.approve_fit(lead_id)
        find_contact.assert_called_once_with("acme.com", 120)
        self.assertEqual((lead["status"], lead["contact"], lead["approved_by"]), ("qualified", "Priya Shah", "Growth Lead"))
        self.assertEqual(lead["score"], 57)                          # the score is not changed, the decision is
        self.assertEqual(d.all_leads()[0]["status"], "qualified")    # saved

    def test_an_approved_company_with_no_contact_needs_one(self):
        lead_id = self.stored_lead()
        with patch.object(d, "find_contact", return_value={}):
            self.assertEqual(d.approve_fit(lead_id)["status"], "needs_contact")

    def test_a_failed_contact_lookup_leaves_the_company_in_review(self):
        lead_id = self.stored_lead()
        with patch.object(d, "find_contact", side_effect=OSError("timed out")), self.assertRaises(ValueError) as error:
            d.approve_fit(lead_id)
        self.assertIn("Hunter", str(error.exception))
        self.assertEqual(d.all_leads()[0]["status"], "fit_review")

    def test_only_fit_review_companies_can_be_approved(self):
        lead_id = self.stored_lead(status="dropped")
        with patch.object(d, "find_contact") as find_contact, self.assertRaises(ValueError):
            d.approve_fit(lead_id)
        find_contact.assert_not_called()
        with self.assertRaises(ValueError):
            d.approve_fit(99999)

    def test_a_rerun_keeps_the_contact_and_approval_already_found(self):
        lead_id = self.stored_lead()
        with patch.object(d, "find_contact", return_value={"contact": "Priya Shah", "role": "CTO", "email": "priya@acme.com"}):
            d.approve_fit(lead_id)
        self.stored_lead(score=62)                                   # the same company, researched again
        newest = d.all_leads()[0]
        self.assertNotEqual(newest["id"], lead_id)
        self.assertEqual((newest["contact"], newest["email"]), ("Priya Shah", "priya@acme.com"))
        self.assertEqual((newest["status"], newest["approved_by"], newest["score"]), ("qualified", "Growth Lead", 62))

    def test_a_rerun_that_drops_the_company_keeps_the_contact_but_not_the_approval(self):
        lead_id = self.stored_lead()
        with patch.object(d, "find_contact", return_value={"contact": "Priya Shah", "role": "CTO", "email": "priya@acme.com"}):
            d.approve_fit(lead_id)
        self.stored_lead(status="dropped", score=30)
        newest = d.all_leads()[0]
        self.assertEqual((newest["status"], newest["contact"]), ("dropped", "Priya Shah"))
        self.assertNotIn("approved_by", newest)

    def test_a_known_contact_is_reused_instead_of_a_new_hunter_search(self):
        self.stored_lead(contact="Priya Shah", role="CTO", email="priya@acme.com", status="qualified")
        with patch.object(d, "hunter") as hunter:
            self.assertEqual(d.known_contact("acme.com")["email"], "priya@acme.com")
            self.assertEqual(d.known_contact("other.com"), {})
        hunter.assert_not_called()

    def test_restoring_contacts_fixes_leads_saved_before_this_rule(self):
        self.stored_lead(contact="Priya Shah", role="CTO", email="priya@acme.com", status="qualified",
                         approved_by="Growth Lead", approved_at="2026-12-23T08:00:00+00:00")
        with d.connect() as db:                                      # a rerun saved the old way, with no contact
            db.execute("INSERT INTO runs(started,mode,trigger,status) VALUES('2026-12-23','list','manual','completed')")
            run = db.execute("SELECT MAX(id) FROM runs").fetchone()[0]
            db.execute("INSERT INTO leads(run_id,domain,payload) VALUES(?,?,?)", (run, "acme.com", json.dumps(
                {"name": "Acme", "domain": "acme.com", "stage": "A", "points": [0] * 6, "score": 60, "status": "fit_review"})))
        self.assertEqual(d.restore_contacts(), 1)
        newest = d.all_leads()[0]
        self.assertEqual((newest["contact"], newest["status"]), ("Priya Shah", "qualified"))
        self.assertEqual(d.restore_contacts(), 0)                    # running it again changes nothing

    def test_old_demo_runs_are_removed(self):
        with d.connect() as db:
            run_id = db.execute("INSERT INTO runs(started,mode,trigger,status) VALUES('x','demo','sample','completed')").lastrowid
            db.execute("INSERT INTO leads(run_id,domain,payload) VALUES(?,?,?)", (run_id, "fake.example", "{}"))
        d.init_db()
        self.assertEqual(d.snapshot()["runs"], [])
        with d.connect() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM leads").fetchone())

    def test_on_vercel_a_run_finishes_inside_the_request(self):
        ran_in = []
        with patch.dict(os.environ, {"VERCEL": "1", "GEMINI_API_KEY": "k"}), \
             patch.object(d, "execute_run", lambda run_id, domains=None: ran_in.append(threading.get_ident())):
            d.start_run("list", domains=["acme.com"])
        self.assertEqual(ran_in, [threading.get_ident()])

    def test_a_run_stuck_for_ten_minutes_no_longer_blocks_new_runs(self):
        old = (datetime.now().astimezone() - timedelta(minutes=11)).isoformat(timespec="seconds")
        with d.connect() as db:
            stuck = db.execute("INSERT INTO runs(started,mode,trigger,status) VALUES(?,?,?,'running')",
                               (old, "list", "manual")).lastrowid
        with patch.dict(os.environ, {"GEMINI_API_KEY": "k"}), patch.object(d, "execute_run", lambda *a, **k: None):
            d.start_run("list", domains=["acme.com"])
        with d.connect() as db:
            self.assertEqual(db.execute("SELECT status FROM runs WHERE id=?", (stuck,)).fetchone()[0], "interrupted")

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
                 "text": f"Published {d.datetime.now().date().isoformat()}. "
                         "Acme raised a Series B round for its enterprise SaaS platform."}]
        candidate = {"companies": [{"name": "Acme", "stage": "B", "source_index": 0,
                                     "quote": "Acme raised a Series B round"}]}
        quote = "Acme raised a Series B round for its enterprise SaaS platform"
        score = {"b2b": fact(quote), "saas": fact(quote), "enterprise_customers": fact(quote),
                 "personal_data": NO_FACT, "audit_in_progress": NO_FACT, "size": 100,
                 "summary": "Enterprise SaaS platform.", "certified": {"status": "no_claim", "source_index": 0, "quote": ""}}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
             patch.object(d, "read_feed", return_value=docs), \
             patch.object(d, "gemini", side_effect=[candidate, score]), \
             patch.object(d, "find_domain", return_value="example.com"), \
             patch.object(d.scraper, "research_company", return_value=HOMEPAGE_ONLY), \
             patch.object(d, "indexed_signals", return_value=[]), \
             patch.object(d, "find_contact", return_value={"contact": "Alex Lee", "role": "CTO", "email": "alex@example.com"}):
            leads = d.live_pipeline([])
        self.assertEqual(len(leads), 1)
        # Enterprise customers 15, funded today 10, homepage read without a trust page 7, SaaS 10.
        self.assertEqual(leads[0]["points"], [15, 0, 10, 7, 0, 10])
        self.assertEqual((leads[0]["score"], leads[0]["status"]), (42, "fit_review"))
        self.assertEqual({e["by"] for e in leads[0]["signal_evidence"]}, {"code", "model"})

    def test_gemini_defaults_to_flash_lite_and_retries_once_on_rate_limit(self):
        import json
        import urllib.error
        reply = json.dumps({"candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}]}).encode()
        calls = []

        def fake_request(url, headers=None, body=None, **kwargs):
            calls.append(url)
            if len(calls) == 1:
                raise self.http_error(url, 429)
            return reply

        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
             patch.object(d, "request_bytes", side_effect=fake_request), \
             patch.object(d, "GEMINI_GAP", 0), patch.object(d, "GEMINI_RETRY", 0):
            os.environ.pop("GEMINI_MODEL", None)
            self.assertEqual(d.gemini("hi", {}), {"ok": True})
        self.assertEqual(len(calls), 2)
        self.assertIn("gemini-3.5-flash-lite", calls[0])

    def test_gemini_retries_when_busy_then_falls_back_to_a_second_model(self):
        import json
        import urllib.error
        reply = json.dumps({"candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}]}).encode()
        calls = []

        def fake_request(url, headers=None, body=None, **kwargs):
            calls.append(url)
            if "gemini-3.5-flash-lite" in url:
                raise self.http_error(url, 503)
            return reply

        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
             patch.object(d, "request_bytes", side_effect=fake_request), \
             patch.object(d, "GEMINI_GAP", 0), patch.object(d.time, "sleep"):
            os.environ.pop("GEMINI_MODEL", None)
            os.environ.pop("GEMINI_FALLBACK_MODEL", None)
            try:
                result = d.gemini("hi", {})
            except urllib.error.HTTPError as error:
                result = f"raised HTTP {error.code}"
        self.assertEqual(result, {"ok": True})
        self.assertEqual(len(calls), 3)                       # main model twice, then the fallback
        self.assertIn("gemini-3.1-flash-lite", calls[2])

    def test_gemini_does_not_retry_a_bad_request_and_reports_when_all_models_are_busy(self):
        import urllib.error

        def fake_request(url, headers=None, body=None, **kwargs):
            raise self.http_error(url, code)

        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
             patch.object(d, "request_bytes", side_effect=fake_request) as request, \
             patch.object(d, "GEMINI_GAP", 0), patch.object(d.time, "sleep"):
            code = 400
            with self.assertRaises(urllib.error.HTTPError):
                d.gemini("hi", {})
            self.assertEqual(request.call_count, 1)
            code = 503
            with self.assertRaises(urllib.error.HTTPError) as raised:
                d.gemini("hi", {})
            self.assertEqual(raised.exception.code, 503)
            self.assertEqual(request.call_count, 1 + 4)       # 2 tries on each of 2 models

    NEWS = [{"label": "Test", "url": "https://example.com/a", "text": "Published 2026-12-01. Beta launches a new app."},
            {"label": "Test", "url": "https://example.com/b", "text": "Published 2026-12-02. Gamma opens an office."},
            {"label": "Test", "url": "https://example.com/c", "text": "Published 2026-12-03. Acme raises $20M in Series A funding."}]

    def run_news(self, candidates):
        """Run the funding-news pipeline on NEWS with the given model candidates; return (picked, prompt, warnings)."""
        picked, prompts, warnings = [], [], []

        def fake_gemini(prompt, schema):
            prompts.append(prompt)
            return {"companies": candidates}

        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
             patch.object(d, "read_feed", side_effect=[list(self.NEWS), [], []]), \
             patch.object(d, "gemini", side_effect=fake_gemini), \
             patch.object(d, "find_domain", return_value="acme.com"), \
             patch.object(d, "evaluate_safely", side_effect=lambda item, w: picked.append(item)):
            d.live_pipeline(warnings)
        return picked, prompts[0], warnings

    def test_news_company_is_kept_when_the_model_miscounts_its_source(self):
        picked, _, _ = self.run_news([{"name": "Acme", "stage": "A", "source_index": 0,
                                       "quote": "Acme raises $20M in Series A funding"}])
        self.assertEqual([item[0] for item in picked], ["Acme"])
        self.assertEqual(picked[0][2]["url"], "https://example.com/c")     # the article that holds the quote

    def test_each_news_item_is_numbered_for_the_model(self):
        _, prompt, _ = self.run_news([])
        self.assertIn('"index": 2', prompt)                                 # the model reads numbers, not counts

    def test_an_invented_funding_quote_is_skipped_with_a_warning(self):
        picked, _, warnings = self.run_news([{"name": "Acme", "stage": "C", "source_index": 2,
                                              "quote": "Acme raises $90M in Series C funding"}])
        self.assertEqual(picked, [])
        self.assertTrue(any("not found in any article" in w for w in warnings), warnings)

    def test_a_quote_with_a_miscounted_index_is_found_in_its_real_article(self):
        docs = [{"text": "Other news about a product launch"}, {"text": "Published 2026-12-01. Acme raises $20M in Series A funding"}]
        self.assertEqual(d.locate("Acme raises $20M in Series A", docs, 0), 1)      # model said 0, quote is in 1
        self.assertEqual(d.locate("Acme raises $20M in Series A", docs, 1), 1)
        self.assertIsNone(d.locate("Acme raises $90M in Series C", docs, 1))      # invented quote: rejected
        self.assertIsNone(d.locate("short", docs, 1))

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
        self.addCleanup(limited.close)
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

    def list_score(self, stage, quote):
        page = {"label": "Homepage (direct)", "url": "https://acme.com/",
                "text": "Acme helps enterprise finance teams at banks pass customer security reviews. "
                        "Acme raised a $20M Series B led by Example Ventures."}
        careers = {"label": "Careers page (direct)", "url": "https://acme.com/careers",
                   "text": "Open roles: GRC Analyst; Backend Engineer."}
        research = {**NO_RESEARCH, "docs": [page, careers]}
        claim = "Acme helps enterprise finance teams"
        score = {"b2b": fact(claim), "saas": fact(claim), "enterprise_customers": fact(claim),
                 "personal_data": NO_FACT, "audit_in_progress": NO_FACT, "size": 120, "summary": "Finance SaaS.",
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
        research["docs"].append({"label": "Trust and security page (direct)", "url": "https://acme.com/trust",
                                 "text": "We encrypt data at rest and in transit."})      # gap 15: score 75
        lead, gemini, find_contact = self.run_list(research, score, {"contact": "Priya Shah", "role": "CISO", "email": "p@acme.com"})
        self.assertEqual(lead["status"], "qualified")
        self.assertEqual((lead["name"], lead["stage"], lead["domain"]), ("Acme Finance", "B", "acme.com"))
        self.assertEqual(lead["stage_quote"], "Acme raised a $20M Series B")
        self.assertIs(gemini.call_args[0][1], d.LIST_SCORE_SCHEMA)
        find_contact.assert_called_once()

    def sized(self, size):
        research, score = self.list_score("B", "Acme raised a $20M Series B")
        research["docs"].append({"label": "Trust and security page (direct)", "url": "https://acme.com/trust",
                                 "text": "We encrypt data at rest and in transit."})
        lead, _, find_contact = self.run_list(research, {**score, "size": size},
                                              {"contact": "Priya Shah", "role": "CISO", "email": "p@acme.com"})
        return lead, find_contact

    def test_a_mock_run_can_use_its_own_database_file(self):
        with patch.dict(os.environ, {"SQLITE_PATH": "mock/run.sqlite3"}):
            self.assertEqual(d.default_db_path(), d.ROOT / "mock" / "run.sqlite3")
        with patch.dict(os.environ, {"SQLITE_PATH": ""}):
            self.assertEqual(d.default_db_path(), d.ROOT / "data" / "growth.sqlite3")

    def test_settings_show_the_size_band(self):
        self.assertEqual(d.settings()["size_band"], {"band": [50, 200], "limits": [25, 250]})

    def test_a_company_far_outside_the_size_band_is_not_a_lead(self):
        for size in (600, 12):
            lead, find_contact = self.sized(size)
            self.assertEqual(lead["status"], "dropped", size)
            self.assertIn(f"{size} employees", lead["evidence"])
            find_contact.assert_not_called()                      # no Hunter credit on a company we drop

    def test_just_outside_the_band_is_accepted_and_says_so(self):
        for size in (45, 220):
            lead, _ = self.sized(size)
            self.assertEqual(lead["status"], "qualified", size)
            self.assertIn(f"{size} employees", lead["evidence"])
            self.assertIn("close to the 50–200", lead["evidence"])

    def test_inside_the_band_or_unknown_size_changes_nothing(self):
        for size in (120, 0):
            lead, _ = self.sized(size)
            self.assertEqual(lead["status"], "qualified", size)
            self.assertNotIn("close to the 50–200", lead["evidence"])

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

    def test_points_come_from_the_rules_table_not_the_model(self):
        research, score = self.list_score("B", "Acme raised a $20M Series B")
        score["signals"] = [{"signal": "Growth momentum", "points": 15, "source_index": 0, "quote": "x" * 20}]
        lead, _, _ = self.run_list(research, score)
        # Enterprise: customers (model) 15 + security reviews (code) 10. Compliance: GRC Analyst role (code) 15.
        # Growth: no dated funding article, so 0 whatever the model says. Gap: no trust page 7.
        # Security buyers: banks (code) 10. Cloud: SaaS (model) 10.
        self.assertEqual(lead["points"], [25, 15, 0, 7, 10, 10])
        self.assertEqual((lead["score"], lead["status"]), (67, "fit_review"))
        rows = {(e["fact"], e["by"]) for e in lead["signal_evidence"]}
        self.assertIn(("enterprise_controls", "code"), rows)
        self.assertIn(("enterprise_customers", "model"), rows)
        for row in lead["signal_evidence"]:
            self.assertTrue(row["rule"])
        self.assertEqual(lead["facts"]["compliance_hiring"]["quote"], "Open roles: GRC Analyst;")

    def test_a_model_fact_without_a_real_quote_earns_nothing(self):
        research, score = self.list_score("B", "Acme raised a $20M Series B")
        score["enterprise_customers"] = fact("Acme serves the Fortune 500")      # not on any page
        lead, _, _ = self.run_list(research, score)
        self.assertEqual(lead["points"][0], 10)                                  # only the code-read controls
        self.assertFalse(lead["facts"]["enterprise_customers"]["value"])

    def test_feed_items_carry_their_date(self):
        rss = b"""<rss><channel>
          <item><title>Acme raises $20M Series B</title><link>https://news.example/a</link>
                <pubDate>Mon, 02 Nov 2026 08:00:00 GMT</pubDate><description>Acme funding.</description></item>
          <item><title>Undated story</title><link>https://news.example/b</link><description>x</description></item>
        </channel></rss>"""
        with patch.object(d, "request_bytes", return_value=rss):
            items = d.read_feed("Funding news", "https://news.example/rss")
        self.assertTrue(items[0]["text"].startswith("Published 2026-11-02. Acme raises $20M Series B"))
        self.assertTrue(items[1]["text"].startswith("Undated story"))

    def test_scoring_prompt_states_today(self):
        research, score = self.list_score("B", "Acme raised a $20M Series B")
        _, gemini, _ = self.run_list(research, score)
        prompt = gemini.call_args[0][0]
        self.assertIn("Today is " + d.datetime.now().date().isoformat(), prompt)
        self.assertIn("more than 18 months before today, return unknown", prompt)

    def test_internal_names_are_not_websites(self):
        for name in ("nas.local", "router.lan", "metadata.google.internal", "app.localhost"):
            with self.assertRaises(ValueError):
                d.parse_domains([name])

    def test_unread_reason_names_javascript_pages_without_any_paid_renderer(self):
        log = [{"url": "https://acme.com/", "method": "empty"}]
        self.assertEqual(d.unread_reason("acme.com", log), "its pages show no text without JavaScript")
        self.assertNotIn("firecrawl", " ".join(d.UNREAD.values()).lower())
        self.assertNotIn("firecrawl", d.settings()["providers"])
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
        lead, _, _ = self.run_list(research, {**score, "certified": certified})
        self.assertEqual(lead["pitch"], "keep_compliant")       # still a lead, pitched on staying compliant
        self.assertEqual(lead["certified_quote"], "Trust badges: ISO 27001")
        self.assertEqual(lead["points"][3], 0)                  # no certification gap to sell into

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
        self.assertEqual((lead["points"][3], gap["url"]), (15, "https://acme.com/security"))   # 3: Certification gap

    def test_unreadable_site_goes_to_fit_review_not_dropped(self):
        # tldraw in run #6: empty homepage, robots.txt blocks the rest; scored 32 from news alone.
        log = [{"url": "https://acme.com/", "method": "empty", "cached": False, "words": 0},
               {"url": "https://acme.com/trust", "method": "robots", "cached": False, "words": 0}]
        news = [{"label": "Funding news", "url": "https://news.example/1",
                 "text": "Acme helps enterprise finance teams. Acme raised a $20M Series B led by Example Ventures."}]
        _, score = self.list_score("B", "Acme raised a $20M Series B")
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
             patch.object(d.scraper, "research_company", return_value={**NO_RESEARCH, "log": log}), \
             patch.object(d, "funding_news", return_value=news), \
             patch.object(d, "indexed_signals", return_value=[]), \
             patch.object(d, "gemini", return_value=score), \
             patch.object(d, "find_contact") as find_contact:
            lead = d.list_pipeline(["acme.com"], [])[0]
        self.assertEqual(lead["status"], "fit_review")         # not "dropped" for missing evidence
        self.assertIn("show no text without JavaScript; its robots.txt disallows", lead["evidence"])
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

    def test_a_certified_company_is_scored_and_pitched_on_keeping_compliant(self):
        research, score = self.list_score("B", "Acme raised a $20M Series B")
        research["certified"] = "Acme is SOC 2 Type II certified"
        research["docs"].append({"label": "Trust and security page (direct)", "url": "https://acme.com/trust",
                                 "text": "Acme is SOC 2 Type II certified."})
        lead, gemini, _ = self.run_list(research, score, {"contact": "Priya Shah", "role": "CISO", "email": "p@acme.com"})
        gemini.assert_called_once()                             # scored like any other company
        self.assertNotEqual(lead["status"], "dropped")
        self.assertEqual(lead["pitch"], "keep_compliant")
        self.assertEqual(lead["certified_quote"], "Acme is SOC 2 Type II certified")
        self.assertEqual(lead["points"][3], 0)
        self.assertIn("Already certified", lead["evidence"])

    def test_uncertified_companies_keep_the_get_certified_pitch(self):
        research, score = self.list_score("B", "Acme raised a $20M Series B")
        lead, _, _ = self.run_list(research, score)
        self.assertEqual(lead["pitch"], "get_certified")


if __name__ == "__main__":
    unittest.main()
