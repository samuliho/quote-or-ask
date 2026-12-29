"""Models the parts of the demo requests. Run by demo/build.py, not by the site."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import ezdxf
import trimesh
from shapely.affinity import rotate, translate
from shapely.geometry import LineString, Point, Polygon, box
from trimesh.creation import extrude_polygon, revolve


def _sheet(path: Path, draw: Any) -> None:
    doc = ezdxf.new(units=ezdxf.units.MM)
    doc.layers.add("CUT")
    doc.layers.add("BEND", color=1)
    draw(doc.modelspace())
    doc.saveas(path)


CUT = {"layer": "CUT"}
BEND = {"layer": "BEND"}


def _slot(msp: Any, x: float, y: float, length: float, width: float, upright: bool = False) -> None:
    """A slot with round ends, centred on x, y. Bulge 1 makes a half circle."""
    a, r = (length - width) / 2, width / 2
    points = [(-a, -r, 0), (a, -r, 1), (a, r, 0), (-a, r, 1)]
    if upright:
        points = [(-py, px, b) for px, py, b in points]
    placed = [(x + px, y + py, b) for px, py, b in points]
    msp.add_lwpolyline(placed, format="xyb", close=True, dxfattribs=CUT)


def _rounded(msp: Any, w: float, h: float, r: float) -> None:
    b = math.tan(math.pi / 8)
    points = [
        (r, 0, 0), (w - r, 0, b), (w, r, 0), (w, h - r, b),
        (w - r, h, 0), (r, h, b), (0, h - r, 0), (0, r, b),
    ]  # fmt: skip
    msp.add_lwpolyline(points, format="xyb", close=True, dxfattribs=CUT)


def bracket(path: Path) -> None:
    """A U-shaped motor bracket: two flanges fold up from the middle."""

    def draw(msp: Any) -> None:
        outline = [
            (0, 22), (14, 8), (62, 8), (62, 0), (178, 0), (178, 8), (226, 8), (240, 22),
            (240, 118), (226, 132), (178, 132), (178, 140), (62, 140), (62, 132), (14, 132),
            (0, 118),
        ]  # fmt: skip
        msp.add_lwpolyline(outline, close=True, dxfattribs=CUT)
        msp.add_circle((120, 70), 24, dxfattribs=CUT)
        for i in range(4):
            angle = math.radians(45 + 90 * i)
            centre = (120 + 34 * math.cos(angle), 70 + 34 * math.sin(angle))
            msp.add_circle(centre, 3.3, dxfattribs=CUT)
        for x in (28, 212):
            _slot(msp, x, 40, 30, 9, upright=True)
            _slot(msp, x, 100, 30, 9, upright=True)
        for x in (56, 184):
            msp.add_line((x, 8), (x, 132), dxfattribs=BEND)

    _sheet(path, draw)


def vent_cover(path: Path) -> None:
    def draw(msp: Any) -> None:
        _rounded(msp, 320, 200, 12)
        for x in (16, 304):
            for y in (16, 184):
                msp.add_circle((x, y), 3.5, dxfattribs=CUT)
        for i in range(9):
            for x in (100, 220):
                _slot(msp, x, 44 + 14 * i, 92, 6)

    _sheet(path, draw)


def flange(path: Path) -> None:
    def draw(msp: Any) -> None:
        msp.add_circle((110, 110), 110, dxfattribs=CUT)
        msp.add_circle((110, 110), 57, dxfattribs=CUT)
        for i in range(8):
            angle = math.radians(22.5 + 45 * i)
            centre = (110 + 90 * math.cos(angle), 110 + 90 * math.sin(angle))
            msp.add_circle(centre, 9, dxfattribs=CUT)

    _sheet(path, draw)


def _round_box(w: float, d: float, r: float) -> Polygon:
    return box(r, r, w - r, d - r).buffer(r, 8)


def _up(mesh: Any, z: float) -> Any:
    mesh.apply_translation((0, 0, z))
    return mesh


def _export(mesh: Any, path: Path) -> None:
    assert mesh.is_watertight, path.name
    x, y, z = mesh.bounds[0]
    mesh.apply_translation((-x, -y, -z))
    mesh.export(path)


def sensor_lid(path: Path) -> None:
    """Printed with the closed side down, so the inside faces up."""
    outer = _round_box(92, 64, 9)
    body = extrude_polygon(outer, 16)
    inside = _up(extrude_polygon(outer.buffer(-2.4), 20), 2.4)
    posts = [
        extrude_polygon(Point(x, y).buffer(5, 8), 16) for x in (10.5, 81.5) for y in (10.5, 53.5)
    ]
    posts = [trimesh.boolean.intersection([p, body]) for p in posts]
    screws = [
        _up(extrude_polygon(Point(x, y).buffer(1.6, 6), 20), 5)
        for x in (10.5, 81.5)
        for y in (10.5, 53.5)
    ]
    vents = [
        _up(extrude_polygon(LineString([(32, y), (60, y)]).buffer(1.5, 4), 10), -2)
        for y in (22, 28.7, 35.3, 42)
    ]
    shell = trimesh.boolean.difference([body, inside])
    whole = trimesh.boolean.union([shell, *posts])
    _export(trimesh.boolean.difference([whole, *screws, *vents]), path)


def cable_clip(path: Path) -> None:
    base = box(0, 0, 46, 4.5)
    loops = [Point(x, 14).buffer(10, 20).difference(Point(x, 14).buffer(7, 20)) for x in (12, 34)]
    mouths = [
        rotate(box(x - 4.5, 14, x + 4.5, 30), a, origin=(x, 14)) for x, a in ((12, 18), (34, -18))
    ]
    profile = base
    for loop, mouth in zip(loops, mouths, strict=True):
        profile = profile.union(loop.difference(mouth))
    for x in (12, 34):
        profile = profile.union(box(x - 4, 3, x + 4, 7.5))
        profile = profile.difference(Point(x, 14).buffer(7, 20))
    body = extrude_polygon(profile, 14)
    _export(body, path)


def funnel(path: Path) -> None:
    inner = [(9, 0), (9, 16), (31, 44), (31, 58)]
    outer = [(35, 58), (35, 54), (33, 54), (33, 43.3), (11, 15.3), (11, 0)]
    _export(revolve([*inner, *outer, inner[0]], sections=56), path)


def pipe_clamp(path: Path) -> None:
    ring = Point(0, 0).buffer(24, 32)
    ears = box(-40, -5, 40, 5).buffer(2, 6)
    profile = ring.union(ears).difference(Point(0, 0).buffer(18, 32))
    profile = profile.intersection(box(-60, 0.6, 60, 60))
    body = extrude_polygon(profile, 22)
    holes = []
    for x in (-33, 33):
        hole = trimesh.creation.cylinder(radius=2.8, height=40, sections=24)
        hole.apply_transform(trimesh.transformations.rotation_matrix(math.pi / 2, (1, 0, 0)))
        hole.apply_translation((x, 0, 11))
        holes.append(hole)
    _export(trimesh.boolean.difference([body, *holes]), path)


def impeller(path: Path) -> None:
    """The customer's export lost some faces, so its volume is unknown."""
    disc = extrude_polygon(Point(0, 0).buffer(42, 32), 3)
    hub = extrude_polygon(Point(0, 0).buffer(10, 20), 24)
    arc = LineString(
        [
            ((9 + 31 * t) * math.cos(1.15 * t), (9 + 31 * t) * math.sin(1.15 * t))
            for t in (i / 12 for i in range(13))
        ]
    )
    blade = arc.buffer(1.1, 4)
    blades = [extrude_polygon(rotate(blade, 45 * i, origin=(0, 0)), 19) for i in range(8)]
    bore = _up(extrude_polygon(Point(0, 0).buffer(4, 16), 40), -5)
    whole = trimesh.boolean.union([disc, hub, *blades])
    mesh = trimesh.boolean.difference([whole, bore])
    _export(mesh, path)
    centres, normals = mesh.triangles_center, mesh.face_normals
    # Two blades are left without their top faces.
    angle = (centres @ [[1, 0], [0, 1], [0, 0]]) @ [1, 1j]
    lost = (normals[:, 2] > 0.9) & (centres[:, 2] > 18) & (centres[:, 2] < 20)
    mesh_centre = complex(*(mesh.bounds.mean(axis=0)[:2]))
    turn = [math.degrees(math.atan2((a - mesh_centre).imag, (a - mesh_centre).real)) for a in angle]
    keep = [not (gone and -75 < t < 15) for gone, t in zip(lost, turn, strict=True)]
    mesh.update_faces(keep)
    assert not mesh.is_watertight
    mesh.export(path)


def air_duct(path: Path) -> None:
    """460 mm long, which is more than the chamber takes."""
    tube = _round_box(110, 70, 14)
    wide = translate(_round_box(140, 100, 10), -15, -15)
    walls = extrude_polygon(tube, 460)
    ends = [_up(extrude_polygon(wide, 6), z) for z in (0, 454)]
    ribs = [_up(extrude_polygon(tube.buffer(5), 4), z) for z in (152, 304)]
    solid = trimesh.boolean.union([walls, *ends, *ribs])
    core = _up(extrude_polygon(tube.buffer(-3), 480), -10)
    bolts = [
        _up(extrude_polygon(Point(x, y).buffer(3.5, 8), 480), -10)
        for x in (-6, 116)
        for y in (-6, 76)
    ]
    mesh = trimesh.boolean.difference([solid, core, *bolts])
    mesh.apply_transform(trimesh.transformations.rotation_matrix(math.pi / 2, (0, 1, 0)))
    _export(mesh, path)


PARTS = {
    "bracket": (bracket, ".dxf"),
    "vent-cover": (vent_cover, ".dxf"),
    "flange": (flange, ".dxf"),
    "sensor-lid": (sensor_lid, ".stl"),
    "cable-clip": (cable_clip, ".stl"),
    "funnel": (funnel, ".stl"),
    "pipe-clamp": (pipe_clamp, ".stl"),
    "impeller": (impeller, ".stl"),
    "air-duct": (air_duct, ".stl"),
}
