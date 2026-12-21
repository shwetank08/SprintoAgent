"""Run the local dashboard, discovery API, and weekday scheduler."""
import argparse
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import discovery


class Handler(BaseHTTPRequestHandler):
    def send_body(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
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
                 "/fx.js": ("fx.js", "text/javascript")}
        if url.path in files:
            name, kind = files[url.path]
            self.send_body(200, (discovery.ROOT / name).read_bytes(), kind + "; charset=utf-8")
        else:
            self.send_json(404, {"error": "Page not found."})

    def do_POST(self):
        if urlsplit(self.path).path != "/api/discovery/run":
            self.send_json(404, {"error": "Page not found."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 4096 or self.headers.get_content_type() != "application/json":
                raise ValueError("Send a JSON request with a mode.")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError("Send a JSON object.")
            run_id = discovery.start_run(body.get("mode", "demo"))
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
        has_runs = db.execute("SELECT 1 FROM runs LIMIT 1").fetchone()
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError:
        if not args.open_browser:
            raise
        # Pick an available port if the default is already in use.
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    if not has_runs:
        discovery.start_run("demo", "sample")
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
