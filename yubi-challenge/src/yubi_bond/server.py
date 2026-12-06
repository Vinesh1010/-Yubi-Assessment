"""Zero-dependency HTTP server: static UI + JSON API."""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import api
from .errors import BondError

STATIC = Path(__file__).parent / "static"


class Handler(BaseHTTPRequestHandler):
    server_version = "YubiBond/1.0"

    def _send(self, code: int, payload: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def _json(self, code: int, obj):
        self._send(code, json.dumps(obj, separators=(",", ":")).encode(), "application/json")

    def do_GET(self):
        u = urlparse(self.path)
        try:
            if u.path in ("/", "/index.html"):
                return self._send(200, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
            if u.path == "/api/health":
                return self._json(200, {"ok": True})
            if u.path == "/api/sample":
                return self._json(200, api.sample_request())
            if u.path == "/api/evaluate":
                return self._json(200, api.evaluate_request())
            if u.path == "/api/benchmark":
                n = int(parse_qs(u.query).get("n", ["3000"])[0])
                return self._json(200, api.benchmark_request(n))
            self._json(404, {"error": "not found"})
        except BondError as e:
            self._json(400, {"error": str(e)})
        except Exception as e:  # pragma: no cover
            self._json(500, {"error": f"internal error: {e}"})

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            if n > 1_000_000:
                return self._json(413, {"error": "payload too large"})
            body = json.loads(self.rfile.read(n) or b"{}")
            if self.path == "/api/price":
                return self._json(200, api.price_request(body))
            self._json(404, {"error": "not found"})
        except json.JSONDecodeError:
            self._json(400, {"error": "invalid JSON"})
        except BondError as e:
            self._json(400, {"error": str(e)})
        except Exception as e:  # pragma: no cover
            self._json(500, {"error": f"internal error: {e}"})

    def log_message(self, *a):  # quiet
        pass


def serve(host: str = "0.0.0.0", port: int = 8000):
    srv = ThreadingHTTPServer((host, port), Handler)
    print(f"Yubi Bond Engine UI -> http://localhost:{port}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
