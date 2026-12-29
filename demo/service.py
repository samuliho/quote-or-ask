"""Prices one request for the demo page. The page and the tests call `price`."""

from __future__ import annotations

import base64
import binascii
import re
import tempfile
import zipfile
from functools import cache
from pathlib import Path
from typing import Any

import trimesh
import yaml

from quote_or_ask.core import Claim, IssueKind, Outcome, Process, Request, Source
from quote_or_ask.engine import QUANTITY, evaluate
from quote_or_ask.geometry.dxf import UnreadableFile, read_dxf
from quote_or_ask.geometry.mesh import UNIT_MM
from quote_or_ask.processes.common import UNITS, parse_unit
from quote_or_ask.processes.fdm import FilamentPrinting
from quote_or_ask.processes.powder_bed import PowderBed
from quote_or_ask.processes.sheet_metal import SheetMetal
from quote_or_ask.shop import Shop, load_shop

from .texts import FIELDS, LABELS, Text, basis, reason

HERE = Path(__file__).parent
FILES = HERE / "files"
PROCESSES: dict[str, Process] = {p.id: p for p in (SheetMetal(), FilamentPrinting(), PowderBed())}
MAX_FILE = 3_000_000  # bytes; the host takes 4.5 MB and base64 adds a third
MAX_UNPACKED = 60_000_000
MAX_FACES = 40_000  # drawn on the page; larger models are priced but not drawn
MAX_POINTS = 40_000
MARK = re.compile(r"\[([^\]]+)\]\((\w+)=([^)]+)\)")


class BadRequest(ValueError):
    """The message is shown to the visitor."""

    def __init__(self, fi: str, en: str) -> None:
        super().__init__(en)
        self.text: Text = {"fi": fi, "en": en}


@cache
def shop() -> Shop:
    return load_shop(HERE.parent / "shops/example.yaml")


@cache
def requests() -> dict[str, dict[str, Any]]:
    found = yaml.safe_load((HERE / "requests.yaml").read_text(encoding="utf-8"))
    return {r["id"]: r for r in found}


def file_of(example: str) -> Path:
    return next(FILES.glob(f"{example}.*"))


def marked(example: str, language: str = "en") -> list[Claim]:
    """The values in the message and the drawing. The page switches them off by their position."""
    request = requests()[example]
    claims = [
        Claim(field=field, value=value, source=Source.EMAIL, quote=words)
        for words, field, value in MARK.findall(request["email"][language])
    ]
    for row in request.get("drawing", []):
        claims.append(Claim(field=row["field"], value=row["value"], source=Source.DRAWING))
    return claims


def price(body: dict[str, Any]) -> dict[str, Any]:
    """Either {"example", "off"} or {"process", "name", "data", "values"}, both with "answers"."""
    answers = _values(body.get("answers"))
    said = [Claim(field=k, value=v, source=Source.PERSON) for k, v in answers.items()]
    if "example" in body:
        example = body["example"]
        if not isinstance(example, str) or example not in requests():
            raise BadRequest("Tuntematon esimerkki.", "Unknown example.")
        off = body.get("off") or []
        both = zip(marked(example, "fi"), marked(example, "en"), strict=True)
        kept = [pair for i, pair in enumerate(both) if i not in off]
        process = PROCESSES[requests()[example]["process"]]
        path = file_of(example)
        finnish = _run(process, [a for a, _ in kept] + said, path)
        english = _run(process, [b for _, b in kept] + said, path)
        # The two languages word a demand differently, so its reason comes from its own language.
        for a, b in zip(finnish["problems"], english["problems"], strict=True):
            a["reason"]["en"] = b["reason"]["en"]
        return finnish

    process_id = body.get("process")
    if not isinstance(process_id, str) or process_id not in PROCESSES:
        raise BadRequest("Valitse valmistustapa.", "Choose a process.")
    values = _values(body.get("values"))
    claims = [Claim(field=k, value=v, source=Source.EMAIL) for k, v in values.items()]
    with tempfile.TemporaryDirectory() as folder:
        path = _save(body.get("name"), body.get("data"), Path(folder))
        if not PROCESSES[process_id].accepts([path]):
            raise BadRequest(
                "Tämä valmistustapa ei lue tätä tiedostoa.", "This process does not read that file."
            )
        answer = _run(PROCESSES[process_id], [*claims, *said], path)
        if body.get("draw"):
            unit = answers.get("unit") or values.get("unit")
            answer["shape"] = shape(path, unit)
        return answer


def _values(raw: Any) -> dict[str, str]:
    if raw is None:
        return {}
    if not isinstance(raw, dict) or len(raw) > 10:
        raise BadRequest("Pyyntö on viallinen.", "The request is malformed.")
    return {str(k)[:20]: str(v).strip()[:200] for k, v in raw.items() if str(v).strip()}


def _save(name: Any, data: Any, folder: Path) -> Path:
    suffix = Path(str(name)).suffix.lower()
    if suffix not in {".dxf", ".stl", ".3mf"}:
        raise BadRequest("Lisää DXF-, STL- tai 3MF-tiedosto.", "Add a DXF, STL or 3MF file.")
    try:
        content = base64.b64decode(str(data or ""), validate=True)
    except (binascii.Error, ValueError):
        raise BadRequest(
            "Tiedosto vioittui matkalla.", "The file was damaged in transfer."
        ) from None
    if len(content) > MAX_FILE:
        raise BadRequest("Tiedosto on yli 3 Mt.", "The file is larger than 3 MB.")
    path = folder / f"part{suffix}"  # the visitor's name is never used as a path
    path.write_bytes(content)
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            if sum(i.file_size for i in archive.infolist()) > MAX_UNPACKED:
                raise BadRequest(
                    "Tiedosto on purettuna liian suuri.", "The unpacked file is too large."
                )
    return path


def _run(process: Process, claims: list[Claim], path: Path) -> dict[str, Any]:
    outcome = evaluate(Request(claims=claims, files=[path], process=process.id), process, shop())
    return {
        "decision": outcome.decision.value,
        "price": _price(outcome),
        "problems": [
            {
                "field": i.code.partition(":")[2] if i.kind is IssueKind.ASK else "",
                "asks": i.kind is IssueKind.ASK,
                "reason": reason(i),
                "question": i.question or None,
                "options": _options(i.reason) if i.code.startswith("conflict:") else None,
            }
            for i in outcome.issues
        ],
    }


def _options(conflict: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r"\w+ says (.+?)(?=, \w+ says |$)", conflict)))


def _price(outcome: Outcome) -> dict[str, Any] | None:
    if not outcome.price:
        return None
    p = outcome.price
    return {
        "quantity": p.quantity,
        "unit": p.unit,
        "total": p.total,
        "range": [p.total_low, p.total_high],
        "cost": p.cost,
        "markup": shop().markup,
        "minimum": shop().minimum_order if p.minimum_applied else None,
        "lines": [
            {"label": LABELS[x.label], "basis": basis(x.basis), "eur": round(x.expected, 2)}
            for x in outcome.lines
        ],
        "assumed": [
            {"label": FIELDS[c.field], "value": f"{c.value:g} %"}
            for c in outcome.used
            if c.source is Source.SHOP_DEFAULT and c.field == "infill"
        ],
    }


def form() -> dict[str, list[dict[str, Any]]]:
    """The fields each process needs, with the choices this shop offers."""
    fields: dict[str, list[dict[str, Any]]] = {}
    for process in PROCESSES.values():
        config = shop().config_for(process)
        fields[process.id] = []
        for spec in [QUANTITY, *process.fields(config)]:
            if spec.name == "bends":
                continue  # read from the file
            choices: list[str] | None = None
            if spec.name == "material":
                choices = list(config.materials)
            elif spec.name == "thickness":
                sizes = {t for m in config.materials.values() for t in m.cutting_speed}
                choices = [f"{t:g}" for t in sorted(sizes)]
            elif spec.name == "unit":
                choices = list(UNITS)
            fields[process.id].append(
                {"name": spec.name, "label": FIELDS[spec.name], "choices": choices}
            )
    return fields


def shape(path: Path, unit: str | None = None) -> dict[str, Any] | None:
    """What the page draws: a flat pattern, or a solid with its visible edges."""
    try:
        scale = UNITS[parse_unit(unit)] if unit else None
    except ValueError:
        scale = None
    try:
        return _flat(path, scale) if path.suffix.lower() == ".dxf" else _solid(path, scale)
    except Exception:  # a file that cannot be drawn still gets its answer
        return None


def _flat(path: Path, scale: float | None) -> dict[str, Any]:
    drawing = read_dxf(path, scale)
    points = [p for curve, _ in drawing.curves for p in curve]
    if len(points) > MAX_POINTS:
        raise UnreadableFile("too many points to draw")
    left, bottom = min(x for x, _ in points), min(y for _, y in points)

    def place(curve: list[tuple[float, float]]) -> list[list[float]]:
        return [[round(x - left, 2), round(y - bottom, 2)] for x, y in curve]

    return {
        "kind": "flat",
        "size": [
            round(max(x for x, _ in points) - left, 2),
            round(max(y for _, y in points) - bottom, 2),
        ],
        "curves": [place(c) for c, _ in drawing.curves],
        "closed": all(closed for _, closed in drawing.curves),
        "bends": [place(b) for b in drawing.bend_lines],
    }


def _solid(path: Path, scale: float | None) -> dict[str, Any]:
    mesh: Any = trimesh.load(path, force="mesh")
    if path.suffix.lower() == ".3mf":
        scale = UNIT_MM.get(str(mesh.units)) or scale
    mesh.apply_scale(scale or 1.0)
    size = [round(float(v), 2) for v in mesh.extents]
    if len(mesh.faces) > MAX_FACES:
        return {"kind": "solid", "size": size, "points": None}
    mesh.apply_translation(-mesh.bounds.mean(axis=0))
    sharp = mesh.face_adjacency_edges[mesh.face_adjacency_angles > 0.45]
    single = trimesh.grouping.group_rows(mesh.edges_sorted, require_count=1)
    return {
        "kind": "solid",
        "size": size,
        "points": [round(float(v), 2) for v in mesh.vertices.ravel()],
        "faces": mesh.faces.ravel().tolist(),
        "edges": sharp.ravel().tolist(),
        "open": mesh.edges_sorted[single].ravel().tolist(),
    }
