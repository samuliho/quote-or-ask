"""Measures a flat pattern in a DXF file: cut length, contours, bend lines and blank size."""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any

import ezdxf
from ezdxf import path as dxf_path

BEND_LAYER = re.compile(r"bend|biege|taiv|taitto|s[äa]rm", re.IGNORECASE)
SKIP_LAYER = re.compile(r"^defpoints$|dim|text|mitat|teksti|note|frame|title", re.IGNORECASE)
DRAWN = {"LINE", "ARC", "CIRCLE", "ELLIPSE", "LWPOLYLINE", "POLYLINE", "SPLINE"}
TO_MM = {1: 25.4, 4: 1.0, 5: 10.0, 6: 1000.0}  # $INSUNITS codes
JOIN_MM = 0.05  # ends closer than this are the same corner
CHORD_MM = 0.01


class UnreadableFile(ValueError):
    pass


@dataclass(frozen=True)
class FlatPattern:
    width: float
    height: float
    cut_length: float
    contours: int
    bends: int
    longest_bend: float
    open_ends: int
    duplicates: int
    units_known: bool


Point = tuple[float, float]


@dataclass(frozen=True)
class Drawing:
    curves: list[tuple[list[Point], bool]]  # points in mm, and whether the curve is closed
    bend_lines: list[list[Point]]
    duplicates: int
    units_known: bool


def read_dxf(path: Path, unit_mm: float | None = None) -> Drawing:
    """`unit_mm` is used only when the file does not state its own unit."""
    try:
        doc = ezdxf.readfile(path)
    except (OSError, UnicodeDecodeError, ezdxf.DXFError) as error:
        raise UnreadableFile(f"{path.name} is not a readable DXF file") from error

    stated = TO_MM.get(int(doc.header.get("$INSUNITS", 0)))
    scale = stated or unit_mm or 1.0

    curves: list[tuple[list[Point], bool]] = []
    seen: Counter[tuple[Any, ...]] = Counter()
    bend_lines: list[list[Point]] = []
    for entity in _flatten(doc.modelspace()):
        layer = str(entity.dxf.layer)
        if entity.dxftype() not in DRAWN:
            continue
        is_bend = bool(BEND_LAYER.search(layer))
        if not is_bend and SKIP_LAYER.search(layer):
            continue
        drawn = dxf_path.make_path(entity)
        points = [(p.x * scale, p.y * scale) for p in drawn.flattening(CHORD_MM / scale)]
        if len(points) < 2 or _length(points) < JOIN_MM:
            continue
        if is_bend:
            bend_lines.append(points)
            continue
        key = _key(points)
        seen[key] += 1
        if seen[key] == 1:
            curves.append((points, _near(points[0], points[-1])))
    if not curves:
        raise UnreadableFile(f"{path.name} has no contours to cut")

    return Drawing(
        curves=curves,
        bend_lines=bend_lines,
        duplicates=sum(n - 1 for n in seen.values()),
        units_known=stated is not None,
    )


def measure_dxf(path: Path, unit_mm: float | None = None) -> FlatPattern:
    drawing = read_dxf(path, unit_mm)
    contours, open_ends = _join(drawing.curves)
    xs = [x for points, _ in drawing.curves for x, _ in points]
    ys = [y for points, _ in drawing.curves for _, y in points]
    return FlatPattern(
        width=max(xs) - min(xs),
        height=max(ys) - min(ys),
        cut_length=sum(_length(points) for points, _ in drawing.curves),
        contours=contours,
        bends=_count_bends(drawing.bend_lines),
        longest_bend=max((_length(b) for b in drawing.bend_lines), default=0.0),
        open_ends=open_ends,
        duplicates=drawing.duplicates,
        units_known=drawing.units_known,
    )


def _flatten(entities: Any) -> Any:
    for entity in entities:
        if entity.dxftype() == "INSERT":
            yield from _flatten(entity.virtual_entities())
        else:
            yield entity


def _length(points: list[Point]) -> float:
    return sum(math.dist(a, b) for a, b in pairwise(points))


def _near(a: Point, b: Point) -> bool:
    return math.dist(a, b) <= JOIN_MM


def _key(points: list[Point]) -> tuple[Any, ...]:
    """The same curve drawn twice gives the same key, whichever way it was drawn."""
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    box = tuple(round(v, 1) for v in (min(xs), min(ys), max(xs), max(ys)))
    ends = tuple(sorted((round(x, 1), round(y, 1)) for x, y in (points[0], points[-1])))
    closed = _near(points[0], points[-1])
    return (box, () if closed else ends, round(_length(points), 1))


def _join(curves: list[tuple[list[Point], bool]]) -> tuple[int, int]:
    """Counts separate contours (one pierce each) and ends that meet nothing."""
    contours = sum(closed for _, closed in curves)
    loose = [points for points, closed in curves if not closed]
    parent = list(range(len(loose)))

    def root(i: int) -> int:
        while parent[i] != i:
            i = parent[i]
        return i

    grid: dict[tuple[int, int], list[tuple[int, Point]]] = defaultdict(list)
    ends = [(i, p) for i, points in enumerate(loose) for p in (points[0], points[-1])]
    for i, p in ends:
        grid[_cell(p)].append((i, p))
    open_ends = 0
    for i, p in ends:
        cx, cy = _cell(p)
        near = [
            j
            for dx in (-1, 0, 1)
            for dy in (-1, 0, 1)
            for j, q in grid.get((cx + dx, cy + dy), [])
            if j != i and _near(p, q)
        ]
        open_ends += not near
        for j in near:
            parent[root(j)] = root(i)
    return contours + len({root(i) for i in range(len(loose))}), open_ends


def _cell(p: Point) -> tuple[int, int]:
    return math.floor(p[0] / JOIN_MM), math.floor(p[1] / JOIN_MM)


def _count_bends(lines: list[list[Point]]) -> int:
    """Bend lines on one straight line are formed in one stroke, so they count as one bend."""
    strokes: set[tuple[int, int]] = set()
    for points in lines:
        (x1, y1), (x2, y2) = points[0], points[-1]
        angle = math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180
        turn = round(angle) % 180
        rad = math.radians(turn)
        offset = -x1 * math.sin(rad) + y1 * math.cos(rad)
        strokes.add((turn, round(offset)))
    return len(strokes)
