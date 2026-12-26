import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from collector import DEFAULT, Github, fixture, metrics, repositories, summarize

HERE = Path(__file__).resolve().parent
mode = os.getenv("MODE", "demo")
if mode not in ("demo", "live"):
    raise SystemExit("MODE must be demo or live")
names = repositories(DEFAULT if mode == "demo" else os.getenv("REPOSITORIES", DEFAULT))
scenario = Path(os.getenv("SCENARIO_FILE", HERE.parent / "demo/scenario"))
token_file = Path(os.getenv("TOKEN_FILE", HERE.parent / ".secrets/github_token"))
client = Github(token_file.read_text().strip() if mode == "live" else "")
if mode == "live" and not client.token:
    raise SystemExit("Live mode requires a GitHub Actions read token")
period = 5 if mode == "demo" else max(60, min(180, int(os.getenv("POLL_SECONDS", "120"))))
snapshot = dict(mode=mode, remaining=-1, repos={})
alerts = []


def poll():
    global snapshot
    while True:
        items = {}
        for repo in names:
            old = snapshot["repos"].get(repo, {})
            errors = old.get("errors", 0)
            try:
                rows = fixture(repo, scenario.read_text().strip()) if mode == "demo" else client.read(repo)
                items[repo] = dict(rows=rows, stats=summarize(rows), up=1, last=int(time.time()), errors=errors)
            except Exception as error:
                print("Collection failed", repo, type(error).__name__, getattr(error, "code", ""), flush=True)
                items[repo] = dict(rows=[], stats={}, up=0, last=old.get("last", 0), errors=errors+1)
        snapshot = dict(mode=mode, remaining=client.remaining, repos=items)
        time.sleep(period)


class Handler(BaseHTTPRequestHandler):
    def respond(self, content, mime):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content.encode())

    def do_GET(self):
        if self.path == "/metrics":
            self.respond("\n".join(metrics(snapshot))+"\n", "text/plain; version=0.0.4; charset=utf-8")
        elif self.path == "/api":
            self.respond(json.dumps(dict(snapshot, alerts=alerts[:])), "application/json")
        elif self.path == "/":
            self.respond((HERE / "index.html").read_text(), "text/html; charset=utf-8")
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path != "/alerts":
            return self.send_error(404)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 262144:
                return self.send_error(413)
            for alert in json.loads(self.rfile.read(size))["alerts"]:
                labels = alert["labels"]
                alerts.insert(0, dict(at=int(time.time()), status=str(alert["status"])[:16],
                                      name=str(labels["alertname"])[:80], repo=str(labels.get("repo", "stack"))[:100]))
                del alerts[30:]
        except (ValueError, KeyError, TypeError, AttributeError):
            return self.send_error(400)
        self.respond("ok", "text/plain")

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    threading.Thread(target=poll, daemon=True).start()
    ThreadingHTTPServer((os.getenv("BIND", "127.0.0.1"), int(os.getenv("PORT", "9108"))), Handler).serve_forever()
