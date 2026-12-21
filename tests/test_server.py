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
from unittest.mock import patch

import discovery
from server import Handler


class QuietHandler(Handler):
    def log_message(self, *args):
        pass


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = patch.object(discovery, "DB_PATH", Path(self.temp.name) / "test.sqlite3")
        self.path.start()
        discovery.init_db()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()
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

    def test_static_files_are_gzipped_and_revalidated(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            conn.request("GET", "/app.js", headers={"Accept-Encoding": "gzip"})
            response = conn.getresponse()
            body = response.read()
            self.assertEqual(response.getheader("Content-Encoding"), "gzip")
            self.assertIn(b"function render", gzip.decompress(body))
            etag = response.getheader("ETag")
            conn.request("GET", "/app.js", headers={"If-None-Match": etag})
            response = conn.getresponse()
            response.read()
            self.assertEqual(response.status, 304)
        finally:
            conn.close()

    def test_dashboard_and_discovery_api(self):
        status, page = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"Lead Discovery", page)
        for path in ("/motion.js", "/vendor/gsap.min.js"):
            status, _ = self.request("GET", path)
            self.assertEqual(status, 200, path)              # animation scripts are served locally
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

    def test_list_run_rejects_bad_websites(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}):
            status, body = self.request("POST", "/api/discovery/run",
                                        json.dumps({"mode": "list", "domains": ["acme.com\nnot a website"]}))
        self.assertEqual(status, 400)
        self.assertIn("Not a website", json.loads(body)["error"])


if __name__ == "__main__":
    unittest.main()
