"""A stand-in for PyPI and npm so tests are repeatable and offline.

Every name exists (old, many releases) except the planted fakes; a few planted names are brand new.
GET /pypi/<name>/json  and  GET /npm/<name>
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

MISSING = {"react-supabase-auth-helpers-pro", "fastapi-jwt-simplified-auth", "flask-stripe-payments-pro", "langchain-chroma-utils"}
NEW = {"axois": 20}
DEPRECATED = {}
LOG = []


def _norm(n):
    import re
    return re.sub(r"[-_.]+", "-", n.lower())


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        path = unquote(self.path)
        LOG.append(path)
        if path.startswith("/pypi/"):
            name = path[len("/pypi/"):].rsplit("/json", 1)[0]
            eco = "pypi"
        elif path.startswith("/npm/"):
            name = path[len("/npm/"):]
            eco = "npm"
        else:
            self.send_response(404)
            self.end_headers()
            return
        n = _norm(name) if eco == "pypi" else name
        if n in MISSING or name in MISSING:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b'{"message":"Not Found"}')
            return
        age = NEW.get(n, 3000)
        created = (datetime.now(timezone.utc) - timedelta(days=age)).isoformat().replace("+00:00", "Z")
        versions = 2 if n in NEW else 40
        if eco == "pypi":
            body = {"info": {"name": name, "summary": "x"}, "urls": [{"yanked": False}],
                    "releases": {f"1.{i}.0": [{"upload_time_iso_8601": created}] for i in range(versions)}}
        else:
            body = {"name": name, "dist-tags": {"latest": "1.0.0"}, "time": {"created": created},
                    "versions": {f"1.{i}.0": {} for i in range(versions - 1)} | {"1.0.0": {"deprecated": DEPRECATED.get(name)} if name in DEPRECATED else {}}}
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)


def start():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"
