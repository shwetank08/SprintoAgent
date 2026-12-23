import gzip
import http.client
import json
import os
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import support  # noqa: E402
from unittest.mock import patch

import discovery
import reply_agent
import server
import store
from server import Handler


class QuietHandler(Handler):
    def log_message(self, *args):
        pass


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = patch.object(discovery, "DB_PATH", Path(self.temp.name) / "test.sqlite3")
        self.path.start()
        support.isolate_database(self)
        discovery.init_db()
        store.init()
        server._agent.clear()
        # A stand-in for the React build, so these tests don't need npm.
        self.dist = Path(self.temp.name) / "dist"
        (self.dist / "assets").mkdir(parents=True)
        (self.dist / "index.html").write_text("<div id=root></div><!-- Sprinto app -->", encoding="utf-8")
        (self.dist / "assets" / "app-1a2b.js").write_text("console.log('Sprinto app');" * 20, encoding="utf-8")
        self.dist_patch = patch.object(server, "DIST", self.dist)
        self.dist_patch.start()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()
        self.dist_patch.stop()
        self.path.stop()
        self.temp.cleanup()

    def request(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        headers = {"Content-Type": "application/json"} if body else {}
        try:
            conn.request(method, path, body=body, headers=headers)
            response = conn.getresponse()
            return response.status, response.read()
        finally:
            conn.close()

    def test_replies_are_checked_whenever_a_mailbox_is_connected(self):
        class Stop:                      # lets the loop run once, then stops it
            def __init__(self):
                self.waits = 0

            def wait(self, seconds):
                self.waits += 1
                return self.waits > 1

        polled = []
        fake_agent = type("A", (), {"poll": lambda self: polled.append(1)})()
        with patch.object(server.adapters, "mail_connected", return_value=True), \
             patch.object(server, "agent", return_value=fake_agent):
            server.poll_mail(Stop(), every=1)
        self.assertEqual(polled, [1])

    def test_the_live_view_checks_the_inbox_at_most_once_per_interval(self):
        # On Vercel nothing runs between requests, so the dashboard's 2-second refresh drives the inbox check.
        polled = []
        fake_agent = type("A", (), {"poll": lambda self: polled.append(1)})()
        with patch.object(server.adapters, "mail_connected", return_value=True), \
             patch.object(server, "agent", return_value=fake_agent):
            for _ in range(3):
                self.assertEqual(self.request("GET", "/api/live")[0], 200)
        self.assertEqual(polled, [1])

    def test_vercel_entry_point_serves_the_api_and_prepares_the_tables(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("vercel_entry", discovery.ROOT / "api" / "index.py")
        entry = importlib.util.module_from_spec(spec)
        with patch.object(store, "init", wraps=store.init) as init:
            spec.loader.exec_module(entry)
        self.assertTrue(issubclass(entry.handler, server.Handler))
        init.assert_called_once()

    def import_lead(self, crm):
        with discovery.connect() as db:
            run_id = db.execute("INSERT INTO runs (started, mode, trigger, status) VALUES (?,?,?,?)",
                                (discovery.now(), "list", "manual", "completed")).lastrowid
            lead = {"name": "Acme", "domain": "acme.com", "stage": "B", "status": "qualified",
                    "points": [25, 20, 10, 15, 5, 5], "contact": "Jane Doe", "role": "CTO", "email": "jane@acme.com"}
            lead_id = db.execute("INSERT INTO leads (run_id, domain, payload) VALUES (?,?,?)",
                                 (run_id, "acme.com", json.dumps(lead))).lastrowid
        with patch.object(server.adapters, "crm", return_value=crm):
            status, body = self.request("POST", "/api/workspace/import", json.dumps({"lead_ids": [lead_id]}))
        return status, json.loads(body)

    def test_approve_fit_through_the_api(self):
        with patch.object(server.discovery, "approve_fit", return_value={"id": 7, "status": "qualified"}) as approve:
            status, body = self.request("POST", "/api/leads/approve", json.dumps({"id": 7}))
        self.assertEqual((status, json.loads(body)["lead"]["status"]), (200, "qualified"))
        approve.assert_called_once_with(7)
        with patch.object(server.discovery, "approve_fit", side_effect=ValueError("Only fit-review companies can be approved.")):
            status, body = self.request("POST", "/api/leads/approve", json.dumps({"id": 8}))
        self.assertEqual(status, 400)

    def test_imported_leads_are_sent_to_the_crm(self):
        synced = []
        crm = type("C", (), {"name": "hubspot", "sync_leads": lambda self, leads: synced.extend(leads) or len(leads)})()
        status, body = self.import_lead(crm)
        self.assertEqual((status, body["added"], [lead["name"] for lead in synced]), (200, 1, ["Acme"]))
        self.assertEqual(body["crm_warning"], "")

    def test_a_crm_failure_does_not_stop_the_import(self):
        def refuse(self, leads):
            raise server.adapters.PermanentError("HubSpot refused the access token (HTTP 401).")
        crm = type("C", (), {"name": "hubspot", "sync_leads": refuse})()
        status, body = self.import_lead(crm)
        self.assertEqual((status, body["added"]), (200, 1))
        self.assertIn("HubSpot refused the access token", body["crm_warning"])

    def test_static_files_are_gzipped_and_revalidated(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            conn.request("GET", "/assets/app-1a2b.js", headers={"Accept-Encoding": "gzip"})
            response = conn.getresponse()
            body = response.read()
            self.assertEqual(response.getheader("Content-Encoding"), "gzip")
            self.assertIn(b"Sprinto app", gzip.decompress(body))
            self.assertIn("immutable", response.getheader("Cache-Control"))     # hashed build assets
            etag = response.getheader("ETag")
            conn.request("GET", "/assets/app-1a2b.js", headers={"If-None-Match": etag})
            response = conn.getresponse()
            response.read()
            self.assertEqual(response.status, 304)
        finally:
            conn.close()

    def test_client_routes_get_the_app_and_paths_stay_inside_dist(self):
        for path in ("/", "/review", "/prospects/12", "/learning?pair=3"):
            status, page = self.request("GET", path)
            self.assertEqual(status, 200, path)
            self.assertIn(b"Sprinto app", page)
        for path in ("/assets/missing.js", "/../discovery.py", "/assets/..%2f..%2fdiscovery.py", "/api/nothing"):
            status, page = self.request("GET", path)
            self.assertEqual(status, 404, path)
            self.assertNotIn(b"import", page)

    def test_missing_build_explains_how_to_build(self):
        with patch.object(server, "DIST", Path(self.temp.name) / "not-built"):
            status, page = self.request("GET", "/review")
        self.assertEqual(status, 503)
        self.assertIn(b"npm --prefix web run build", page)

    def test_leads_settings_and_cached_page_api(self):
        status, body = self.request("GET", "/api/settings")
        settings = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual(sum(s["max"] for s in settings["signals"]), 100)
        self.assertFalse(settings["providers"]["gmail"])                 # not built: never claimed
        self.assertIn("mail", settings["providers"])                     # the connected mailbox's name, or ""
        self.assertEqual(settings["providers"]["crm"], "local")          # "hubspot" once its token is set
        status, body = self.request("GET", "/api/live")
        live = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual(sorted(live), ["counters", "log", "meetings", "operator", "providers", "recipient", "threads", "workspace"])
        status, body = self.request("GET", "/api/leads")
        self.assertEqual((status, json.loads(body)), (200, {"leads": []}))
        status, _ = self.request("GET", "/api/page?url=file:///etc/passwd")
        self.assertEqual(status, 404)                                     # only cached http(s) pages
        page = {"url": "https://acme.com/trust", "method": "plain", "text": "We are SOC 2 certified."}
        with patch.object(discovery.scraper, "cached", return_value=page):
            status, body = self.request("GET", "/api/page?url=https%3A%2F%2Facme.com%2Ftrust")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["words"], 5)

    def test_dashboard_and_discovery_api(self):
        status, page = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"Sprinto app", page)
        status, body = self.request("POST", "/api/discovery/run", json.dumps({"mode": "demo"}))
        self.assertEqual(status, 400)                       # demo mode no longer exists
        status, body = self.request("POST", "/api/discovery/run", json.dumps({}))
        self.assertEqual(status, 400)                       # no mode: nothing that spends credits starts
        lead = {"name": "Acme", "domain": "acme.com", "stage": "B", "points": [0] * 6, "score": 0, "status": "dropped"}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
             patch.object(discovery, "live_pipeline", return_value=[lead]):
            status, body = self.request("POST", "/api/discovery/run", json.dumps({"mode": "live"}))
            self.assertEqual(status, 202)
            run_id = json.loads(body)["run_id"]
            for _ in range(100):
                status, body = self.request("GET", f"/api/discovery?run={run_id}")
                snap = json.loads(body)
                if snap["runs"][0]["status"] != "running":
                    break
                time.sleep(.02)
        self.assertEqual(status, 200)
        self.assertEqual(snap["runs"][0]["status"], "completed")
        self.assertEqual([l["name"] for l in snap["leads"]], ["Acme"])
        status, body = self.request("GET", "/api/leads")
        leads = json.loads(body)["leads"]
        self.assertEqual([(l["name"], l["run_id"]) for l in leads], [("Acme", run_id)])

    def test_review_and_reply_flow_through_the_api(self):
        with discovery.connect() as db:
            run_id = db.execute("INSERT INTO runs (started, mode, trigger, status) VALUES (?,?,?,?)",
                                ("2026-12-21T09:00:00+05:30", "list", "manual", "completed")).lastrowid
            lead = {"name": "Acme", "domain": "acme.com", "stage": "B", "status": "qualified", "points": [25, 25, 20],
                    "score": 70, "evidence": "Acme sells to banks.", "contact": "Jane Doe", "role": "CTO",
                    "email": "jane@acme.com"}
            lead_id = db.execute("INSERT INTO leads (run_id, domain, payload) VALUES (?,?,?)",
                                 (run_id, "acme.com", json.dumps(lead))).lastrowid
        status, body = self.request("POST", "/api/workspace/import", json.dumps({"lead_ids": [lead_id, 999]}))
        company = json.loads(body)["workspace"]["companies"][0]
        self.assertEqual((status, company["status"]), (200, "pending"))
        status, body = self.request("POST", "/api/workspace/decide",
                                    json.dumps({"id": company["id"], "kind": "edited", "text": company["draft"] + "!", "reason": ""}))
        self.assertEqual((status, json.loads(body)["field"]), (400, "reason"))
        status, body = self.request("POST", "/api/workspace/decide",
                                    json.dumps({"id": company["id"], "kind": "approved", "text": company["draft"], "reason": ""}))
        result = json.loads(body)
        self.assertEqual((status, result["kind"], result["thread"]["provider"]), (200, "approved", "local"))
        server._agent[:] = [reply_agent.ReplyAgent(classify=lambda *a: {"intent": "interested", "option": 0,
                                                                          "requested_time": ""}, sleep=lambda s: None)]
        thread_id = result["thread"]["id"]
        status, body = self.request("POST", f"/api/threads/{thread_id}/reply", json.dumps({"text": "Happy to talk"}))
        thread = json.loads(body)["thread"]
        self.assertEqual((status, thread["reply_status"], thread["reply_round"]), (200, "interested", 1))
        self.assertEqual(len(thread["times_proposed"]), 3)
        status, body = self.request("GET", "/api/threads")
        data = json.loads(body)
        self.assertEqual(data["rules"]["retries"]["check_calendar"], 3)
        self.assertFalse(data["providers"]["gmail"])
        self.assertEqual(data["recipient"], "info@dayoneconsulting.in")
        with patch.dict(os.environ, {"GMAIL_POLL_SECONDS": "10"}):
            self.assertEqual(server.poll_seconds(), 10)
        with patch.dict(os.environ, {"GMAIL_POLL_SECONDS": "1"}):
            self.assertEqual(server.poll_seconds(), 3)    # never hammer Gmail
        status, _ = self.request("POST", "/api/threads/999/reply", json.dumps({"text": "hi"}))
        self.assertEqual(status, 404)
        with patch.object(discovery, "gemini", return_value={"body": "Hi Jane,\n\nShall we talk in April?\n\nBest,\nSprinto Growth"}):
            status, body = self.request("POST", f"/api/threads/{thread_id}/followup-draft", "{}")
        self.assertEqual((status, json.loads(body)["draft"].startswith("Hi Jane")), (200, True))
        status, body = self.request("POST", f"/api/threads/{thread_id}/followup", json.dumps({"text": "Shall we talk in April?"}))
        thread = json.loads(body)["thread"]
        self.assertEqual((status, thread["messages"][-1]["body"]), (200, "Shall we talk in April?"))
        status, body = self.request("POST", f"/api/threads/{thread_id}/followup", json.dumps({"text": " "}))
        self.assertEqual(status, 400)

    def test_list_run_rejects_bad_websites(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}):
            status, body = self.request("POST", "/api/discovery/run",
                                        json.dumps({"mode": "list", "domains": ["acme.com\nnot a website"]}))
        self.assertEqual(status, 400)
        self.assertIn("Not a website", json.loads(body)["error"])


if __name__ == "__main__":
    unittest.main()
