"""Measures printable models: STL and 3MF meshes, and files already sliced by Bambu Studio."""

from __future__ import annotations

import json
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import trimesh
from lxml import etree

from .dxf import UnreadableFile

SLICE_INFO = "Metadata/slice_info.config"
PRINT_SETTINGS = "Metadata/project_settings.config"
UNIT_MM = {"millimeter": 1.0, "centimeter": 10.0, "meter": 1000.0, "inch": 25.4, "micron": 0.001}


@dataclass(frozen=True)
class Solid:
    size: tuple[float, float, float]  # mm, as the file is oriented
    volume: float  # mm3
    area: float  # mm2
    watertight: bool
    units_known: bool


@dataclass(frozen=True)
class SlicedPlate:
    seconds: float
    grams: float
    objects: int
    material: str
    infill: str | None  # as the slicer writes it, such as "15%"


def is_mesh(path: Path) -> bool:
    return path.suffix.lower() in {".stl", ".3mf"}


def measure_mesh(path: Path, unit_mm: float | None = None) -> Solid:
    """`unit_mm` is used for STL, which never states its unit."""
    try:
        mesh: Any = trimesh.load(path, force="mesh")
        empty = len(mesh.faces) == 0
    except Exception as error:  # trimesh raises many types for a broken file
        raise UnreadableFile(f"{path.name} is not a readable model") from error
    if empty:
        raise UnreadableFile(f"{path.name} contains no solid model")
    stated = UNIT_MM.get(str(mesh.units)) if path.suffix.lower() == ".3mf" else None
    scale = stated or unit_mm or 1.0
    x, y, z = (float(v) * scale for v in mesh.extents)
    return Solid(
        size=(x, y, z),
        volume=abs(float(mesh.volume)) * scale**3,
        area=float(mesh.area) * scale**2,
        watertight=bool(mesh.is_watertight),
        units_known=stated is not None,
    )


def read_sliced(path: Path) -> list[SlicedPlate]:
    """The slicer's own time and weight. Empty when the file has not been sliced."""
    if path.suffix.lower() != ".3mf" or not zipfile.is_zipfile(path):
        return []
    with zipfile.ZipFile(path) as archive:
        if SLICE_INFO not in archive.namelist():
            return []
        data = archive.read(SLICE_INFO)
        infill = _infill(archive)
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    try:
        plates = etree.fromstring(data, parser).findall("plate")
        return [_plate(p, infill) for p in plates if _meta(p, "prediction")]
    except (etree.XMLSyntaxError, ValueError) as error:
        raise UnreadableFile(f"{path.name} has slicing data that cannot be read") from error


def _infill(archive: zipfile.ZipFile) -> str | None:
    if PRINT_SETTINGS not in archive.namelist():
        return None
    try:
        value = json.loads(archive.read(PRINT_SETTINGS)).get("sparse_infill_density")
    except (ValueError, AttributeError):
        return None
    return str(value) if value else None


def _plate(plate: Any, infill: str | None) -> SlicedPlate:
    materials = {f.get("type", "") for f in plate.findall("filament")}
    return SlicedPlate(
        seconds=float(_meta(plate, "prediction")),
        grams=float(_meta(plate, "weight") or 0),
        objects=sum(o.get("skipped") != "true" for o in plate.findall("object")),
        material=" + ".join(sorted(materials)),
        infill=infill,
    )


def _meta(plate: Any, key: str) -> str:
    for item in plate.findall("metadata"):
        if item.get("key") == key:
            return str(item.get("value", ""))
    return ""
