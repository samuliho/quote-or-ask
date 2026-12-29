"""Runs the demo on this computer: uv run python -m demo.serve"""

from __future__ import annotations

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from api.price import handler

from .service import HERE


class Local(handler, SimpleHTTPRequestHandler):
    def do_GET(self) -> None:
        side = handler if self.path.startswith("/api/") else SimpleHTTPRequestHandler
        side.do_GET(self)

    def log_message(self, format: str, *args: Any) -> None:
        pass


if __name__ == "__main__":
    print("http://localhost:8000")
    ThreadingHTTPServer(
        ("127.0.0.1", 8000), partial(Local, directory=HERE / "site")
    ).serve_forever()
