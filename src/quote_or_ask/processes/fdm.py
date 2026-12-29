"""Filament printing on desktop machines, priced per plate.

A file sliced in Bambu Studio carries the slicer's own time and weight, and those are used. For a
plain model the time is estimated from its volume and surface, and the price range is wider.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import Field

from ..core import (
    Claim,
    CostLine,
    FieldSpec,
    InvalidValue,
    Issue,
    Job,
    Measurement,
    Source,
    positive,
)
from ..geometry.dxf import UnreadableFile
from ..geometry.mesh import SlicedPlate, Solid, is_mesh, measure_mesh, read_sliced
from ..shop import Strict
from .common import (
    UNIT_FIELD,
    ask,
    material_field,
    mesh_issues,
    one_file,
    refer,
    unit_mm,
    unreadable,
)


class Filament(Strict):
    aliases: list[str] = Field(default_factory=list)
    density: float = Field(gt=0)  # g/cm3
    eur_per_kg: float = Field(gt=0)
    flow: float = Field(gt=0)  # mm3/s, average over a whole print


class Printer(Strict):
    build: tuple[float, float, float]  # mm
    eur_per_hour: float


class FilamentConfig(Strict):
    printers: dict[str, Printer]
    materials: dict[str, Filament]
    default_infill: float = Field(ge=0, le=100)  # percent
    wall: float  # mm of solid shell
    layer: float  # mm
    seconds_per_layer: float  # travel and cooling that volume does not explain
    gap: float  # mm between parts on a plate
    material_waste: float = Field(ge=0)  # supports, purging and brims, as a share of the part
    failure_rate: float = Field(ge=0, lt=1)
    minutes_per_plate: float  # start, clear and check one plate
    seconds_per_part: float  # remove supports and inspect
    labour_eur_per_hour: float
    estimate_spread: float = Field(ge=0, lt=1)
    sliced_spread: float = Field(ge=0, lt=1)


@dataclass(frozen=True)
class Plan:
    printer: str
    per_plate: int
    plates: int
    hours: float
    grams: float
    spread: float
    basis: str


def percent(value: Any) -> float:
    number = str(value).replace("%", "").strip()
    result = 0.0 if number in {"0", "0.0"} else positive(number)
    if result > 100:
        raise InvalidValue(f"{value!r} is above 100 %")
    return result


class FilamentPrinting:
    id = "fdm"
    name = "Filament printing, desktop machines"
    config_model = FilamentConfig

    def accepts(self, files: list[Path]) -> bool:
        return any(is_mesh(f) for f in files)

    def fields(self, config: FilamentConfig) -> list[FieldSpec]:
        return [
            material_field({k: m.aliases for k, m in config.materials.items()}),
            FieldSpec(
                "infill",
                percent,
                {"en": "Which infill percentage?", "fi": "Mikä täyttöaste prosentteina?"},
                default=config.default_infill,
            ),
            UNIT_FIELD,
        ]

    def measure(
        self, files: list[Path], values: dict[str, Any], config: FilamentConfig
    ) -> Measurement:
        models = [f for f in files if is_mesh(f)]
        if issue := one_file(models, "model"):
            return Measurement(issues=[issue])
        try:
            if plates := read_sliced(models[0]):
                return self._sliced(plates, values, config)
            solid = measure_mesh(models[0], unit_mm(values))
        except UnreadableFile as error:
            return Measurement(issues=[unreadable(error)])
        return Measurement(solid, issues=mesh_issues(solid, unit_mm(values)))

    def _sliced(
        self, plates: list[SlicedPlate], values: dict[str, Any], config: FilamentConfig
    ) -> Measurement:
        plate = plates[0]
        if len(plates) > 1 or not plate.objects or plate.grams <= 0:
            issue = ask(
                "sliced-plates",
                "the sliced file must hold one plate with copies of one part",
                "Could you send the file with one plate that holds only this part?",
                "Voisitteko lähettää tiedoston, jossa on yksi alusta ja vain tätä osaa?",
            )
            return Measurement(issues=[issue])
        claims = [Claim(field="material", value=plate.material, source=Source.FILE)]
        issues: list[Issue] = []
        if plate.infill is not None:
            claims.append(Claim(field="infill", value=plate.infill, source=Source.FILE))
        elif values.get("infill") != config.default_infill:
            # The slicer's time cannot be corrected for an infill the file does not mention.
            issues.append(refer("sliced-infill", "the sliced file does not state its infill"))
        return Measurement(plate, claims, issues)

    def check(self, job: Job, config: FilamentConfig) -> list[Issue]:
        issues = []
        if job.values["material"] not in config.materials:
            issues.append(refer("material", f"no {job.values['material']} filament in stock"))
        if isinstance(job.facts, Solid) and not self._machines(job.facts, config):
            size = " x ".join(f"{v:.0f}" for v in job.facts.size)
            issues.append(refer("size", f"{size} mm does not fit any filament printer"))
        return issues

    def _machines(self, solid: Solid, config: FilamentConfig) -> dict[str, int]:
        """Parts per plate for each printer the part fits, standing as the file has it."""
        x, y, z = solid.size
        found = {}
        for name, printer in config.printers.items():
            bx, by, bz = printer.build
            count = max(_grid(bx, by, x, y, config.gap), _grid(bx, by, y, x, config.gap))
            if count and z <= bz:
                found[name] = count
        return found

    def plan(self, job: Job, config: FilamentConfig) -> Plan:
        filament = config.materials[job.values["material"]]
        n = job.quantity
        if isinstance(job.facts, SlicedPlate):
            plate = job.facts
            # The file does not say which of the shop's printers will run it: use the dearest.
            name = max(config.printers, key=lambda p: config.printers[p].eur_per_hour)
            return Plan(
                printer=name,
                per_plate=plate.objects,
                plates=math.ceil(n / plate.objects),
                hours=n * plate.seconds / plate.objects / 3600,
                grams=n * plate.grams / plate.objects,
                spread=config.sliced_spread,
                basis="from the slicer",
            )
        solid: Solid = job.facts
        shell = min(solid.volume, solid.area * config.wall)
        plastic = shell + (solid.volume - shell) * job.values["infill"] / 100
        plastic *= 1 + config.material_waste
        layers = solid.size[2] / config.layer
        plans = []
        for name, per_plate in self._machines(solid, config).items():
            plates = math.ceil(n / per_plate)
            seconds = n * plastic / filament.flow + plates * layers * config.seconds_per_layer
            plans.append(
                Plan(
                    printer=name,
                    per_plate=per_plate,
                    plates=plates,
                    hours=seconds / 3600,
                    grams=n * plastic / 1000 * filament.density,
                    spread=config.estimate_spread,
                    basis="estimated from the model",
                )
            )
        return min(plans, key=lambda p: self._run_cost(p, config))

    def _run_cost(self, plan: Plan, config: FilamentConfig) -> float:
        return (
            plan.hours * config.printers[plan.printer].eur_per_hour
            + plan.plates * config.minutes_per_plate / 60 * config.labour_eur_per_hour
        )

    def cost(self, job: Job, config: FilamentConfig) -> list[CostLine]:
        plan = self.plan(job, config)
        n = job.quantity
        filament = config.materials[job.values["material"]]
        retry = 1 / (1 - config.failure_rate)
        labour = config.labour_eur_per_hour
        return [
            CostLine.spread(
                "Filament",
                f"{plan.grams / n:.1f} g per part, {plan.basis}",
                plan.grams / 1000 * filament.eur_per_kg * retry,
                plan.spread,
            ),
            CostLine.spread(
                "Printing",
                f"{plan.hours:.1f} h on {plan.printer}, {plan.basis}",
                plan.hours * config.printers[plan.printer].eur_per_hour * retry,
                plan.spread,
            ),
            CostLine.spread(
                "Plate changes",
                f"{plan.plates} x up to {plan.per_plate} parts",
                plan.plates * config.minutes_per_plate / 60 * labour * retry,
            ),
            CostLine.spread(
                "Finishing",
                f"{config.seconds_per_part:g} s per part",
                n * config.seconds_per_part / 3600 * labour,
            ),
        ]


def _grid(bx: float, by: float, x: float, y: float, gap: float) -> int:
    return math.floor((bx + gap) / (x + gap)) * math.floor((by + gap) / (y + gap))
