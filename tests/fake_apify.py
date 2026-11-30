"""A small fake of the Apify API for the Actions' unit tests.

FakeApify.results maps an Actor id ("username~name") to a function(input) -> list of items.
Only the token "good" is accepted.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer


class _Handler(BaseHTTPRequestHandler):
    server_version = "fake-apify"

    def log_message(self, *a):
        pass

    def _send(self, code, body):
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        fake = self.server.fake
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"null")
        actor = self.path.split("/acts/")[1].split("/")[0] if "/acts/" in self.path else ""
        fake.calls.append({"actor": actor, "input": body, "auth": self.headers.get("Authorization")})
        if self.headers.get("Authorization") != "Bearer good":
            return self._send(401, {"error": {"message": "invalid token"}})
        if actor not in fake.results:
            return self._send(404, {"error": {"message": "actor not found"}})
        rid = f"run{len(fake.calls)}"
        fake.runs[rid] = {"items": fake.results[actor](body), "polls": 0}
        self._send(201, {"data": {"id": rid, "status": "RUNNING", "defaultDatasetId": "ds-" + rid}})

    def do_GET(self):
        fake = self.server.fake
        if self.path.startswith("/actor-runs/"):
            rid = self.path.split("/actor-runs/")[1].split("?")[0]
            r = fake.runs[rid]
            r["polls"] += 1
            st = "SUCCEEDED" if r["polls"] >= 2 else "RUNNING"
            return self._send(200, {"data": {"id": rid, "status": st, "defaultDatasetId": "ds-" + rid}})
        if self.path.startswith("/datasets/ds-"):
            rid = self.path.split("/datasets/ds-")[1].split("/")[0]
            return self._send(200, fake.runs[rid]["items"] if "offset=0" in self.path else [])
        self._send(404, {})


class FakeApify:
    def __init__(self):
        self.results, self.calls, self.runs = {}, [], {}
        self.srv = HTTPServer(("127.0.0.1", 0), _Handler)
        self.srv.fake = self
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_port}"

    def close(self):
        self.srv.shutdown()
