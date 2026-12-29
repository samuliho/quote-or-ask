"""The demo page's only server call, as a Vercel function. Nothing is stored or logged."""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from demo.service import BadRequest, price  # noqa: E402

MAX_BODY = 4_400_000


class handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        """/api/price?example=bracket answers one sample request, to check that the server works."""
        example = parse_qs(urlsplit(self.path).query).get("example", [""])[0]
        try:
            self._send(200, price({"example": example}))
        except BadRequest as error:
            self._send(400, {"error": error.text})

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= MAX_BODY:
            self._send(413, {"error": {"fi": "Tiedosto on liian suuri.", "en": "Too large."}})
            return
        try:
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError
            self._send(200, price(body))
        except BadRequest as error:
            self._send(400, {"error": error.text})
        except (ValueError, RecursionError):
            self._send(400, {"error": {"fi": "Pyyntö on viallinen.", "en": "Malformed request."}})

    def _send(self, status: int, content: dict[str, Any]) -> None:
        data = json.dumps(content, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
