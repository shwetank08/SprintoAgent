"""Run the local dashboard, discovery API, and weekday scheduler."""
import argparse
import gzip
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import discovery


_static_cache = {}


def static_file(name):
    """Return (etag, bytes, gzipped bytes), re-reading only when the file changes."""
    path = discovery.ROOT / name
    stat = path.stat()
    key = (stat.st_mtime_ns, stat.st_size)
    cached = _static_cache.get(name)
    if not cached or cached[0] != key:
        plain = path.read_bytes()
        etag = '"%x-%x"' % key
        cached = (key, etag, plain, gzip.compress(plain, 6))
        _static_cache[name] = cached
    return cached[1:]


class Handler(BaseHTTPRequestHandler):
    def send_body(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_static(self, name, kind):
        """Serve a dashboard file gzipped, revalidated by ETag instead of re-downloaded."""
        etag, plain, packed = static_file(name)
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            return
        use_gzip = "gzip" in self.headers.get("Accept-Encoding", "")
        body = packed if use_gzip else plain
        self.send_response(200)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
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
        files = {"/": ("index.html", "text/html"), "/index.html": ("index.html", "text/html"),
                 "/styles.css": ("styles.css", "text/css"), "/app.js": ("app.js", "text/javascript"),
                 "/fx.js": ("fx.js", "text/javascript"), "/motion.js": ("motion.js", "text/javascript"),
                 "/vendor/gsap.min.js": ("vendor/gsap.min.js", "text/javascript")}
        if url.path in files:
            self.send_static(*files[url.path])
        else:
            self.send_json(404, {"error": "Page not found."})

    def do_POST(self):
        if urlsplit(self.path).path != "/api/discovery/run":
            self.send_json(404, {"error": "Page not found."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 16384 or self.headers.get_content_type() != "application/json":
                raise ValueError("Send a JSON request with a mode.")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError("Send a JSON object.")
            if body.get("mode") not in ("live", "list"):
                raise ValueError("Say which run to start: mode live or list.")   # runs spend credits
            run_id = discovery.start_run(body["mode"], domains=body.get("domains"))
            self.send_json(202, {"run_id": run_id})
        except (ValueError, json.JSONDecodeError) as error:
            self.send_json(400, {"error": str(error)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open-browser", action="store_true", help="Open the dashboard in your default browser")
    args = parser.parse_args()
    discovery.load_env()
    discovery.init_db()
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
