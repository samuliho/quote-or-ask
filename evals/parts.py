"""Draws the parts of the evaluation set: a DXF or a model, and a PDF drawing of the same part."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import ezdxf
import trimesh
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen.canvas import Canvas
from shapely.geometry import Point, Polygon, box
from shapely.geometry.base import BaseGeometry

MM = ezdxf.units.MM


@dataclass(frozen=True)
class Flat:
    """A flat pattern. `bends` are x positions of bend lines across the whole height."""

    outline: list[tuple[float, float]]
    holes: list[tuple[float, float, float]] = field(default_factory=list)  # x, y, diameter
    bends: list[float] = field(default_factory=list)
    round_diameter: float = 0  # a disc instead of the outline
    units: int = MM
    gap: float = 0  # leaves the outline open by this much
    suffix = ".dxf"

    def shape(self) -> BaseGeometry:
        r = self.round_diameter / 2
        shape = Point(r, r).buffer(r, 64) if r else Polygon(self.outline)
        for x, y, d in self.holes:
            shape = shape.difference(Point(x, y).buffer(d / 2, 32))
        return shape

    def save(self, path: Path) -> None:
        doc = ezdxf.new(units=self.units)
        doc.layers.add("CUT")
        doc.layers.add("BEND", color=1)
        msp = doc.modelspace()
        cut = {"layer": "CUT"}
        if self.round_diameter:
            r = self.round_diameter / 2
            msp.add_circle((r, r), r, dxfattribs=cut)
        elif self.gap:
            x, y = self.outline[0]
            points = [*self.outline, (x, y + self.gap)]
            msp.add_lwpolyline(points, dxfattribs=cut)
        else:
            msp.add_lwpolyline(self.outline, close=True, dxfattribs=cut)
        for x, y, d in self.holes:
            msp.add_circle((x, y), d / 2, dxfattribs=cut)
        height = max(y for _, y in self.outline) if self.outline else self.round_diameter
        for x in self.bends:
            msp.add_line((x, 0), (x, height), dxfattribs={"layer": "BEND"})
        doc.saveas(path)

    def views(self) -> list[tuple[str, BaseGeometry, list[float]]]:
        return [("FLAT PATTERN", self.shape(), self.bends)]


@dataclass(frozen=True)
class Solid:
    """A profile pulled up to a height. `scale` writes the file in another unit."""

    profile: BaseGeometry
    height: float
    scale: float = 1.0
    broken: bool = False  # leaves a hole in the surface
    suffix = ".stl"

    def save(self, path: Path) -> None:
        mesh = trimesh.creation.extrude_polygon(self.profile, self.height)
        if self.broken:
            mesh.update_faces([i > 1 for i in range(len(mesh.faces))])
        mesh.apply_scale(self.scale)
        mesh.export(path)

    def views(self) -> list[tuple[str, BaseGeometry, list[float]]]:
        x0, _, x1, _ = self.profile.bounds
        return [("TOP", self.profile, []), ("FRONT", box(x0, 0, x1, self.height), [])]


Part = Flat | Solid


def plate(w: float, h: float, *holes: tuple[float, float, float], **kw: object) -> Flat:
    return Flat([(0, 0), (w, 0), (w, h), (0, h)], list(holes), **kw)  # type: ignore[arg-type]


def corners(w: float, h: float, inset: float, d: float) -> list[tuple[float, float, float]]:
    return [(x, y, d) for x in (inset, w - inset) for y in (inset, h - inset)]


def drill(shape: BaseGeometry, *holes: tuple[float, float, float]) -> BaseGeometry:
    for x, y, d in holes:
        shape = shape.difference(Point(x, y).buffer(d / 2, 24))
    return shape


def ring(outer: float, inner: float) -> BaseGeometry:
    r = outer / 2
    return Point(r, r).buffer(r, 32).difference(Point(r, r).buffer(inner / 2, 32))


def draw(path: Path, part: Part, title: dict[str, str], notes: list[str]) -> None:
    """A plain A4 drawing: the views with overall sizes, a title block and notes."""
    width, height = landscape(A4)
    pdf = Canvas(str(path), pagesize=(width, height), invariant=1)
    pdf.rect(20, 20, width - 40, height - 40)
    views = part.views()
    room = (width - 80) / len(views)
    for i, (name, shape, bends) in enumerate(views):
        x0, y0, x1, y1 = shape.bounds
        scale = min((room - 90) / (x1 - x0), (height - 260) / (y1 - y0))
        left, bottom = 40 + i * room + 45, 190.0
        place = _placer(scale, left, bottom, x0, y0)
        polygons = getattr(shape, "geoms", [shape])
        for polygon in polygons:
            for loop in (polygon.exterior, *polygon.interiors):
                line = pdf.beginPath()
                points = [place(x, y) for x, y in loop.coords]
                line.moveTo(*points[0])
                for point in points[1:]:
                    line.lineTo(*point)
                pdf.drawPath(line)
        pdf.setDash(6, 3)
        for x in bends:
            pdf.line(*place(x, y0), *place(x, y1))
        pdf.setDash()
        pdf.setFont("Helvetica", 10)
        right, top = place(x1, y1)
        pdf.line(left, bottom - 14, right, bottom - 14)
        pdf.drawCentredString((left + right) / 2, bottom - 27, f"{x1 - x0:g}")
        pdf.line(left - 14, bottom, left - 14, top)
        pdf.saveState()
        pdf.translate(left - 19, (bottom + top) / 2)
        pdf.rotate(90)
        pdf.drawCentredString(0, 0, f"{y1 - y0:g}")
        pdf.restoreState()
        pdf.drawString(left, bottom - 45, name)
    pdf.setFont("Helvetica", 10)
    for i, note in enumerate(notes):
        pdf.drawString(40, 120 - i * 14, note)
    x = width - 320
    pdf.rect(x, 20, 300, 18 * len(title))
    for i, (key, value) in enumerate(reversed(title.items())):
        y = 20 + 18 * i
        pdf.line(x, y, x + 300, y)
        pdf.drawString(x + 6, y + 5, key.upper())
        pdf.drawString(x + 100, y + 5, value)
    pdf.line(x + 94, 20, x + 94, 20 + 18 * len(title))
    pdf.save()


def _placer(
    scale: float, left: float, bottom: float, x0: float, y0: float
) -> Callable[[float, float], tuple[float, float]]:
    return lambda x, y: (left + (x - x0) * scale, bottom + (y - y0) * scale)


__all__ = ["Flat", "Part", "Solid", "corners", "draw", "drill", "plate", "ring"]
