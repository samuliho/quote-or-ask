"""Industrial polymer powder bed printing (MJF, SLS), priced by the share of a chamber used.

Parts from many orders share one build, so an order pays for the chamber volume it takes.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import Field

from ..core import CostLine, FieldSpec, Issue, Job, Measurement
from ..geometry.dxf import UnreadableFile
from ..geometry.mesh import Solid, is_mesh, measure_mesh, read_sliced
from ..shop import Strict
from .common import (
    UNIT_FIELD,
    fits,
    material_field,
    mesh_issues,
    one_file,
    refer,
    unit_mm,
    unreadable,
)


class Powder(Strict):
    aliases: list[str] = Field(default_factory=list)
    part_density: float = Field(gt=0)  # g/cm3 after printing
    bulk_density: float = Field(gt=0)  # g/cm3 as loose powder
    eur_per_kg: float = Field(gt=0)
    refresh: float = Field(gt=0, le=1)  # share of unfused powder replaced after a build


class PackingDensity(Strict):
    low: float = Field(gt=0, lt=1)
    expected: float = Field(gt=0, lt=1)
    high: float = Field(gt=0, lt=1)


class PowderBedConfig(Strict):
    machine: str
    build: tuple[float, float, float]  # mm
    packing: PackingDensity  # part volume / chamber volume
    gap: float  # mm of powder around a part
    print_hours: float  # one full chamber
    print_eur_per_hour: float
    cooling_hours: float
    cooling_eur_per_hour: float
    labour_minutes_per_build: float  # unpack, sieve and refill
    labour_eur_per_hour: float
    minimum_share: float = Field(gt=0, le=1)  # smallest slice of a build that is sold
    seconds_per_part: float  # blasting and inspection
    materials: dict[str, Powder]


class PowderBed:
    id = "powder_bed"
    name = "Industrial powder bed printing (MJF, SLS)"
    config_model = PowderBedConfig

    def accepts(self, files: list[Path]) -> bool:
        return any(is_mesh(f) for f in files)

    def fields(self, config: PowderBedConfig) -> list[FieldSpec]:
        return [
            material_field({k: m.aliases for k, m in config.materials.items()}),
            UNIT_FIELD,
        ]

    def measure(
        self, files: list[Path], values: dict[str, Any], config: PowderBedConfig
    ) -> Measurement:
        models = [f for f in files if is_mesh(f)]
        if issue := one_file(models, "model"):
            return Measurement(issues=[issue])
        try:
            if read_sliced(models[0]):
                reason = "the file is sliced for a filament printer"
                return Measurement(issues=[refer("sliced-file", reason)])
            solid = measure_mesh(models[0], unit_mm(values))
        except UnreadableFile as error:
            return Measurement(issues=[unreadable(error)])
        return Measurement(solid, issues=mesh_issues(solid, unit_mm(values)))

    def check(self, job: Job, config: PowderBedConfig) -> list[Issue]:
        issues = []
        if job.values["material"] not in config.materials:
            issues.append(refer("material", f"no {job.values['material']} powder in the machine"))
        solid: Solid = job.facts
        if not fits(solid.size, config.build):
            size = " x ".join(f"{v:.0f}" for v in solid.size)
            issues.append(refer("size", f"{size} mm does not fit {config.machine}"))
        return issues

    def chamber_share(self, job: Job, config: PowderBedConfig, packing: float) -> float:
        """Builds needed. A bulky, light part is limited by its outer size, not by its volume."""
        solid: Solid = job.facts
        x, y, z = (v + config.gap for v in solid.size)
        a, b, c = config.build
        by_volume = solid.volume / packing
        # Parts nest into each other, so an outer box counts at half its size.
        by_size = x * y * z / 2
        return max(config.minimum_share, job.quantity * max(by_volume, by_size) / (a * b * c))

    def cost(self, job: Job, config: PowderBedConfig) -> list[CostLine]:
        n = job.quantity
        solid: Solid = job.facts
        powder = config.materials[job.values["material"]]
        a, b, c = config.build
        chamber = a * b * c / 1000  # cm3
        fused = n * solid.volume / 1000  # cm3

        # Dense packing is the cheap end of the range and loose packing the expensive end.
        share = self.chamber_share(job, config, config.packing.expected)
        cheap = self.chamber_share(job, config, config.packing.high)
        dear = self.chamber_share(job, config, config.packing.low)

        def material(builds: float) -> float:
            loose = max(0.0, builds * chamber - fused) * powder.bulk_density * powder.refresh
            return (fused * powder.part_density + loose) / 1000 * powder.eur_per_kg

        def machine(builds: float) -> float:
            printing = config.print_hours * config.print_eur_per_hour
            cooling = config.cooling_hours * config.cooling_eur_per_hour
            return builds * (printing + cooling)

        def labour(builds: float) -> float:
            return builds * config.labour_minutes_per_build / 60 * config.labour_eur_per_hour

        basis = f"{share:.1%} of a build on {config.machine}"
        return [
            CostLine(
                "Powder",
                f"{solid.volume / 1000:.1f} cm3 per part, {powder.refresh:.0%} refresh",
                material(share),
                material(cheap),
                material(dear),
            ),
            CostLine("Printing and cooling", basis, machine(share), machine(cheap), machine(dear)),
            CostLine("Unpacking", basis, labour(share), labour(cheap), labour(dear)),
            CostLine.spread(
                "Finishing",
                f"{config.seconds_per_part:g} s per part",
                n * config.seconds_per_part / 3600 * config.labour_eur_per_hour,
            ),
        ]
