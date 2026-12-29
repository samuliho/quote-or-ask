"""Writes the demo's part files and the answers the page starts with.

uv run python -m demo.build            the page's data, from the part files in demo/files
uv run python -m demo.build --parts    draws the part files again first
"""

from __future__ import annotations

import json
import sys
from itertools import combinations
from pathlib import Path
from typing import Any

from .service import FILES, HERE, form, marked, price, requests, shape


def data() -> dict[str, Any]:
    """Every answer that switching off marked words can give, so that the page needs no server
    for them."""
    examples = []
    for example, request in requests().items():
        count = len(marked(example))
        answers = {}
        for size in range(count + 1):
            for off in combinations(range(count), size):
                key = ",".join(map(str, off))
                answers[key] = price({"example": example, "off": list(off)})
        file = next(FILES.glob(f"{example}.*"))
        examples.append(
            {
                "id": example,
                "process": request["process"],
                "sender": request["sender"],
                "subject": request["subject"],
                "email": request["email"],
                "drawing": request.get("drawing", []),
                "file": file.name,
                "shape": shape(file),
                "answers": answers,
            }
        )
    return {"form": form(), "examples": examples}


def write(path: Path) -> None:
    text = json.dumps(data(), ensure_ascii=False, separators=(",", ":"))
    path.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    if "--parts" in sys.argv:
        from .parts import PARTS

        FILES.mkdir(exist_ok=True)
        for name, (make, suffix) in PARTS.items():
            make(FILES / f"{name}{suffix}")
    write(HERE / "site/data.json")
