"""Run the local dashboard, discovery API, and weekday scheduler."""
import argparse
import gzip
import json
import os
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import adapters
import discovery
import reply_agent
import store


_static_cache = {}
DIST = discovery.ROOT / "web" / "dist"          # the built React app (npm run build in web/)
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml",
         ".json": "application/json", ".woff2": "font/woff2", ".woff": "font/woff", ".png": "image/png",
         ".ico": "image/x-icon", ".txt": "text/plain"}
TEXT = {".html", ".js", ".css", ".svg", ".json", ".txt"}


def dist_file(url_path):
    """Map a URL path to a file in web/dist, or None. Never leaves the dist folder."""
    relative = url_path.lstrip("/") or "index.html"
    path = (DIST / relative).resolve()
    if not path.is_relative_to(DIST.resolve()) or not path.is_file():
        return None
    return path


def static_file(path):
    """Return (etag, bytes, gzipped bytes), re-reading only when the file changes."""
    name = str(path)
    stat = path.stat()
    key = (stat.st_mtime_ns, stat.st_size)
    cached = _static_cache.get(name)
    if not cached or cached[0] != key:
        plain = path.read_bytes()
        etag = '"%x-%x"' % key
        cached = (key, etag, plain, gzip.compress(plain, 6))
        _static_cache[name] = cached
    return cached[1:]


_agent = []
_agent_lock = threading.Lock()


def agent():
    """One reply agent per server process. Gmail and Calendar are picked up when the server starts."""
    with _agent_lock:
        if not _agent:
            _agent.append(reply_agent.ReplyAgent())
        return _agent[0]


def poll_seconds():
    """How often to check Gmail. Demo Day replies arrive within seconds, so the default is 10 s."""
    try:
        return max(3, int(os.environ.get("GMAIL_POLL_SECONDS", "10")))
    except ValueError:
        return 10


def check_mail_if_due():
    """Check open conversations for new replies, at most once per interval across every server copy."""
    if adapters.mail_connected() and store.claim("mail-check", poll_seconds()):
        try:
            agent().poll()
        except Exception as error:   # a failed poll is retried next time; the agent logs tool failures itself
            print(f"Mail check failed: {error}", flush=True)


def poll_mail(stop, every=None):
    """On a laptop: check for replies in the background. (On Vercel the dashboard's refresh does it.)"""
    every = every or poll_seconds()
    while not stop.wait(every):
        check_mail_if_due()


class Handler(BaseHTTPRequestHandler):
    def send_body(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_static(self, path):
        """Serve a built file gzipped. Hashed /assets/ files are cached for good; the rest revalidate."""
        kind = TYPES.get(path.suffix, "application/octet-stream")
        caching = ("public, max-age=31536000, immutable" if path.parent.name == "assets" else "no-cache")
        etag, plain, packed = static_file(path)
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            return
        use_gzip = "gzip" in self.headers.get("Accept-Encoding", "") and path.suffix in TEXT
        body = packed if use_gzip else plain
        self.send_response(200)
        self.send_header("Content-Type", kind + ("; charset=utf-8" if path.suffix in TEXT else ""))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", caching)
        self.send_header("ETag", etag)
        self.send_header("Vary", "Accept-Encoding")
        if use_gzip:
            self.send_header("Content-Encoding", "gzip")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, data):
        self.send_body(status, json.dumps(data, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8")

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/api/discovery":
            try:
                params = parse_qs(url.query)
                run_id = int(params["run"][0]) if "run" in params else None
                self.send_json(200, discovery.snapshot(run_id))
            except ValueError:
                self.send_json(400, {"error": "Enter a valid run ID."})
            return
        if url.path == "/api/leads":
            self.send_json(200, {"leads": discovery.all_leads()})
            return
        if url.path == "/api/settings":
            data = discovery.settings()
            connected = adapters.status()
            data["providers"].update(gmail=connected["gmail"], calendar=connected["calendar"],
                                     mail=connected["mail"], mail_address=connected["mail_address"],
                                     crm=connected["crm"])
            data["recipient"] = reply_agent.recipient()
            self.send_json(200, data)
            return
        if url.path == "/api/live":                         # everything the Live page shows, polled every few seconds
            check_mail_if_due()                             # on Vercel this refresh is what notices new replies
            connected = adapters.status()
            self.send_json(200, {"workspace": store.get_workspace(), "threads": reply_agent.list_threads(),
                                 **reply_agent.live_summary(), "recipient": reply_agent.recipient(),
                                 "operator": os.environ.get("OPERATOR_NAME", "").strip(),
                                 "providers": {"mail": connected["mail"], "mail_address": connected["mail_address"],
                                               "calendar": connected["calendar"], "crm": connected["crm"]}})
            return
        if url.path == "/api/workspace":
            self.send_json(200, store.get_workspace())
            return
        if url.path == "/api/threads":
            self.send_json(200, {"threads": reply_agent.list_threads(), "providers": adapters.status(),
                                 "recipient": reply_agent.recipient(),
                                 "rules": {"meeting_minutes": 30, "hours": "10:00–18:00 IST", "days": "Monday–Friday",
                                           "gap_minutes": 30, "max_rounds": reply_agent.MAX_ROUNDS,
                                           "retries": reply_agent.RETRY_TABLE}})
            return
        if url.path == "/api/page":
            target = parse_qs(url.query).get("url", [""])[0]
            page = discovery.cached_page(target) if target.startswith(("http://", "https://")) else None
            if page:
                self.send_json(200, page)
            else:
                self.send_json(404, {"error": "That page is not in the 7-day scraper cache."})
            return
        if url.path.startswith("/api/"):
            self.send_json(404, {"error": "Page not found."})
            return
        path = dist_file(url.path)
        if path is None and "." not in url.path.rsplit("/", 1)[-1]:
            path = dist_file("/index.html")     # client-side routes like /review or /prospects/12
        if path is None:
            if not (DIST / "index.html").is_file():
                self.send_body(503, b"The dashboard is not built yet. Run: npm --prefix web install && "
                                    b"npm --prefix web run build", "text/plain; charset=utf-8")
            else:
                self.send_json(404, {"error": "Page not found."})
            return
        self.send_static(path)

    def read_json(self, limit=16384):
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= limit or self.headers.get_content_type() != "application/json":
            raise ValueError("Send a JSON request.")
        body = json.loads(self.rfile.read(length))
        if not isinstance(body, dict):
            raise ValueError("Send a JSON object.")
        return body

    def do_POST(self):
        path = urlsplit(self.path).path
        try:
            if path == "/api/discovery/run":
                body = self.read_json()
                if body.get("mode") not in ("live", "list"):
                    raise ValueError("Say which run to start: mode live or list.")   # runs spend credits
                self.send_json(202, {"run_id": discovery.start_run(body["mode"], domains=body.get("domains"))})
            elif path == "/api/leads/approve":
                self.send_json(200, {"lead": discovery.approve_fit(int(self.read_json().get("id", 0)))})
            elif path == "/api/workspace/import":
                ids = {int(i) for i in self.read_json().get("lead_ids", [])}
                leads = [lead for lead in discovery.all_leads() if lead["id"] in ids]   # never trust lead data from the page
                added = store.import_leads(leads)
                warning = ""
                try:
                    adapters.crm().sync_leads(leads)              # HubSpot: companies and contacts as leads
                except (adapters.TransientError, adapters.PermanentError) as error:
                    warning = f"Imported, but the CRM was not updated: {error}"
                self.send_json(200, {"added": added, "workspace": store.get_workspace(), "crm_warning": warning})
            elif path == "/api/workspace/decide":
                body = self.read_json(65536)
                kind, draft_id = store.decide(int(body.get("id", 0)), body.get("kind"), body.get("text", ""), body.get("reason", ""))
                thread = None
                if kind != "rejected":
                    thread_id = agent().send_outreach(draft_id)
                    thread = next((t for t in reply_agent.list_threads() if t["id"] == thread_id), None)
                self.send_json(200, {"kind": kind, "workspace": store.get_workspace(),
                                     "thread": thread and {"id": thread["id"], "status": thread["status"],
                                                           "provider": thread["provider"], "escalation": thread["escalation"]}})
            elif path == "/api/workspace/legacy":
                self.send_json(200, store.import_legacy(self.read_json(4 * 1024 * 1024)))
            elif path.startswith("/api/threads/") and path.endswith(("/reply", "/resume")):
                thread_id = int(path.split("/")[3])
                if path.endswith("/reply"):
                    text = str(self.read_json(65536).get("text", "")).strip()
                    if not text:
                        raise ValueError("Paste the reply text first.")
                    agent().receive_reply(thread_id, text)
                else:
                    agent().resume(thread_id)
                self.send_json(200, {"thread": next(t for t in reply_agent.list_threads() if t["id"] == thread_id)})
            elif path.startswith("/api/threads/") and path.endswith("/followup-draft"):
                # Gemini suggests a follow-up; nothing is sent until a person sends it below.
                self.send_json(200, {"draft": agent().draft_followup(int(path.split("/")[3]))})
            elif path.startswith("/api/threads/") and path.endswith("/followup"):
                thread_id = int(path.split("/")[3])
                agent().send_followup(thread_id, str(self.read_json(65536).get("text", "")))
                self.send_json(200, {"thread": next(t for t in reply_agent.list_threads() if t["id"] == thread_id)})
            elif path == "/api/agent/poll":
                self.send_json(200, {"handled": agent().poll()})
            else:
                self.send_json(404, {"error": "Page not found."})
        except store.ReviewError as error:
            self.send_json(400, {"error": str(error), "field": error.field})
        except (LookupError, StopIteration):
            self.send_json(404, {"error": "No such conversation."})
        except (ValueError, TypeError, json.JSONDecodeError) as error:
            self.send_json(400, {"error": str(error)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open-browser", action="store_true", help="Open the dashboard in your default browser")
    args = parser.parse_args()
    discovery.load_env()
    discovery.init_db()
    store.init()
    with discovery.connect() as db:
        db.execute("UPDATE runs SET status='interrupted',finished=? WHERE status='running'", (discovery.now(),))
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError:
        if not args.open_browser:
            raise
        # Pick an available port if the default is already in use.
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    stop = threading.Event()
    threading.Thread(target=discovery.scheduler, args=(stop,), daemon=True).start()
    threading.Thread(target=poll_mail, args=(stop,), daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/"
    print(f"Growth Workspace: {url}", flush=True)
    print("Keep this window open while using the dashboard. Press Ctrl+C to stop.", flush=True)
    if args.open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        server.server_close()


if __name__ == "__main__":
    main()
