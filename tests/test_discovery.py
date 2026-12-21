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

    def test_demo_and_history(self):
        run_id = d.start_run("demo")
        for _ in range(100):
            snap = d.snapshot(run_id)
            if snap["runs"][0]["status"] != "running":
                break
            time.sleep(.02)
        self.assertEqual(snap["runs"][0]["status"], "completed")
        self.assertEqual(len(snap["leads"]), 10)
        self.assertEqual(sum(l["status"] == "qualified" for l in snap["leads"]), 6)
        self.assertTrue(all(l["score"] == sum(l["points"]) for l in snap["leads"]))
        self.assertTrue(all(l["demo"] for l in snap["leads"]))

    def test_scheduled_day_deduplication(self):
        d.start_run("demo", "scheduled", "2026-12-18")
        for _ in range(100):
            if d.snapshot()["runs"][0]["status"] != "running":
                break
            time.sleep(.02)
        with self.assertRaises(ValueError):
            d.start_run("demo", "scheduled", "2026-12-18")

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
