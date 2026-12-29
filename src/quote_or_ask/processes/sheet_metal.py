"""Laser cut and bent sheet metal, priced from a flat pattern in DXF."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import Field

from ..core import Claim, CostLine, FieldSpec, Issue, Job, Measurement, Source, positive, whole
from ..geometry.dxf import FlatPattern, UnreadableFile, measure_dxf
from ..shop import Strict
from .common import (
    UNIT_FIELD,
    UNIT_QUESTION,
    ask,
    material_field,
    one_file,
    refer,
    unit_mm,
    unreadable,
)


class Metal(Strict):
    aliases: list[str] = Field(default_factory=list)
    density: float = Field(gt=0)  # kg/dm3
    eur_per_kg: float = Field(gt=0)
    cutting_speed: dict[float, float]  # thickness mm -> m/min


class Laser(Strict):
    eur_per_hour: float
    setup_minutes: float
    pierce_seconds: float
    sheet: tuple[float, float]  # mm
    spread: float = Field(ge=0, lt=1)


class PressBrake(Strict):
    eur_per_hour: float
    setup_minutes: float
    seconds_per_bend: float
    max_length: float  # mm
    spread: float = Field(ge=0, lt=1)


class Handling(Strict):
    eur_per_hour: float
    seconds_per_part: float


class SheetMetalConfig(Strict):
    sheet_utilisation: float = Field(gt=0, le=1)
    laser: Laser
    press_brake: PressBrake
    handling: Handling
    materials: dict[str, Metal]


class SheetMetal:
    id = "sheet_metal"
    name = "Laser cut and bent sheet metal"
    config_model = SheetMetalConfig

    def accepts(self, files: list[Path]) -> bool:
        return any(f.suffix.lower() == ".dxf" for f in files)

    def fields(self, config: SheetMetalConfig) -> list[FieldSpec]:
        return [
            material_field({k: m.aliases for k, m in config.materials.items()}),
            FieldSpec(
                "thickness",
                positive,
                {"en": "What is the sheet thickness in mm?", "fi": "Mikä on levyn paksuus (mm)?"},
            ),
            # The file always claims a number, so this is asked only when a drawing disagrees.
            FieldSpec(
                "bends",
                lambda v: whole(v, minimum=0),
                {
                    "en": "How many bends does the part have? Please mark them in the DXF file.",
                    "fi": "Montako särmäystä osassa on? Merkitkää ne DXF-tiedostoon.",
                },
            ),
            UNIT_FIELD,
        ]

    def measure(
        self, files: list[Path], values: dict[str, Any], config: SheetMetalConfig
    ) -> Measurement:
        drawings = [f for f in files if f.suffix.lower() == ".dxf"]
        if issue := one_file(drawings, "DXF"):
            return Measurement(issues=[issue])
        try:
            flat = measure_dxf(drawings[0], unit_mm(values))
        except UnreadableFile as error:
            return Measurement(issues=[unreadable(error)])
        issues: list[Issue] = []
        if not flat.units_known and unit_mm(values) is None:
            issues.append(
                ask("missing:unit", "the DXF file does not state its unit", **UNIT_QUESTION)
            )
        if flat.open_ends:
            issues.append(
                ask(
                    "open-contour",
                    f"{flat.open_ends} line ends in the DXF file meet nothing",
                    "Some outlines in the DXF file are not closed. Could you send a corrected one?",
                    "DXF-tiedostossa on avoimia ääriviivoja. Voisitteko lähettää korjatun?",
                )
            )
        claims = [Claim(field="bends", value=flat.bends, source=Source.FILE)]
        return Measurement(flat, claims, issues)

    def check(self, job: Job, config: SheetMetalConfig) -> list[Issue]:
        flat: FlatPattern = job.facts
        material, thickness = job.values["material"], job.values["thickness"]
        if material not in config.materials:
            return [refer("material", f"no {material} in the price list")]
        issues = []
        if thickness not in config.materials[material].cutting_speed:
            issues.append(refer("thickness", f"no {thickness:g} mm {material} in the price list"))
        if any(
            a > b
            for a, b in zip(
                sorted((flat.width, flat.height)), sorted(config.laser.sheet), strict=True
            )
        ):
            issues.append(refer("size", f"{flat.width:.0f} x {flat.height:.0f} mm exceeds a sheet"))
        if flat.longest_bend > config.press_brake.max_length:
            issues.append(refer("bend-length", f"a {flat.longest_bend:.0f} mm bend is too long"))
        return issues

    def cost(self, job: Job, config: SheetMetalConfig) -> list[CostLine]:
        flat: FlatPattern = job.facts
        n = job.quantity
        thickness: float = job.values["thickness"]
        bends: int = job.values["bends"]
        metal = config.materials[job.values["material"]]
        laser, brake, handling = config.laser, config.press_brake, config.handling

        kg = flat.width * flat.height * thickness * metal.density / 1e6
        bought = kg / config.sheet_utilisation
        speed = metal.cutting_speed[thickness]
        cutting = flat.cut_length / 1000 / speed * 60 + flat.contours * laser.pierce_seconds
        bending = bends * brake.seconds_per_bend

        lines = [
            CostLine.spread(
                "Material",
                f"{kg:.2f} kg per part, {config.sheet_utilisation:.0%} of the sheet used",
                n * bought * metal.eur_per_kg,
            ),
            CostLine.spread(
                "Laser setup",
                f"{laser.setup_minutes:g} min",
                laser.setup_minutes / 60 * laser.eur_per_hour,
            ),
            CostLine.spread(
                "Laser cutting",
                f"{flat.cut_length:.0f} mm, {flat.contours} pierces, {cutting:.1f} s per part",
                n * cutting / 3600 * laser.eur_per_hour,
                laser.spread,
            ),
        ]
        if bends:
            lines += [
                CostLine.spread(
                    "Bending setup",
                    f"{brake.setup_minutes:g} min",
                    brake.setup_minutes / 60 * brake.eur_per_hour,
                ),
                CostLine.spread(
                    "Bending",
                    f"{bends} bends, {bending:g} s per part",
                    n * bending / 3600 * brake.eur_per_hour,
                    brake.spread,
                ),
            ]
        lines.append(
            CostLine.spread(
                "Handling",
                f"{handling.seconds_per_part:g} s per part",
                n * handling.seconds_per_part / 3600 * handling.eur_per_hour,
            )
        )
        return lines
