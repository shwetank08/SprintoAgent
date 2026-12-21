import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import discovery as d

NO_RESEARCH = {"docs": [], "log": [], "certified": None, "open_roles": None, "security_roles": None}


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
        score = {"b2b": True, "size": 100, "summary": "Enterprise SaaS platform.",
                 "signals": [{"points": maximum, "source_index": 0,
                              "quote": "enterprise SaaS platform"} for _, maximum in d.SIGNALS]}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
             patch.object(d, "read_feed", return_value=docs), \
             patch.object(d, "gemini", side_effect=[candidate, score]), \
             patch.object(d, "find_domain", return_value="example.com"), \
             patch.object(d.scraper, "research_company", return_value=NO_RESEARCH), \
             patch.object(d, "indexed_signals", return_value=[]), \
             patch.object(d, "find_contact", return_value={"contact": "Alex Lee", "role": "CTO", "email": "alex@example.com"}):
            leads = d.live_pipeline([])
        self.assertEqual(len(leads), 1)
        self.assertEqual(leads[0]["score"], 100)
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
