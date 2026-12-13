#!/usr/bin/env python3
"""Serve the sample sites on localhost for the evals.

    python3 evals/serve.py clean 8701      # real 404s, security headers
    python3 evals/serve.py broken 8702     # real 404s, no headers
    python3 evals/serve.py spa 8703        # SPA fallback: every unknown path returns index.html (soft 404)
"""
import http.server
import os
import sys

SITE, PORT = sys.argv[1], int(sys.argv[2])
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sites", SITE)
ORIGIN = f"http://localhost:{PORT}"


class H(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)

    def log_message(self, *a):
        pass

    def send_head(self):
        path = self.translate_path(self.path)
        if SITE == "broken" and self.path == "/img/hero.png":  # a ~3.8 MB image, made on the fly so the repo stays small
            import io
            import struct
            import zlib
            w, h = 1400, 900
            raw = b"".join(b"\x00" + bytes((x * 7 + y * 3) % 256 for x in range(w * 3)) for y in range(h))
            chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
            data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 0)) + chunk(b"IEND", b"")
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            return io.BytesIO(data)
        if os.path.isdir(path):
            path = os.path.join(path, "index.html")
        if not os.path.exists(path):
            if SITE == "spa" and "." not in os.path.basename(self.path.split("?")[0]):
                path = os.path.join(ROOT, "index.html")
            else:
                self.send_error(404)
                return None
        data = open(path, "rb").read()
        if path.endswith((".html", ".txt", ".xml", ".js")):
            data = data.replace(b"{ORIGIN}", ORIGIN.encode())
        self.send_response(200)
        self.send_header("Content-Type", self.guess_type(path) + ("; charset=utf-8" if path.endswith((".html", ".js", ".txt")) else ""))
        self.send_header("Content-Length", str(len(data)))
        if SITE == "clean":
            for k, v in (("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'"), ("X-Content-Type-Options", "nosniff"),
                         ("Referrer-Policy", "strict-origin-when-cross-origin")):
                self.send_header(k, v)
        self.end_headers()
        import io
        return io.BytesIO(data)


http.server.ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
