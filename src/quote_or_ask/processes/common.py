"""Questions and unit handling that more than one process needs."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..core import FieldSpec, InvalidValue, Issue, IssueKind, one_of
from ..geometry.mesh import Solid

UNITS = {"mm": 1.0, "cm": 10.0, "inch": 25.4}
_unit_name = one_of(
    {"mm": ["millimeter", "millimetre", "milli"], "cm": [], "inch": ["in", "tuuma"]}
)
UNIT_QUESTION = {
    "en": "Which unit is the file drawn in: mm, cm or inch?",
    "fi": "Missä yksikössä tiedosto on piirretty: mm, cm vai tuuma?",
}


def parse_unit(value: Any) -> str:
    name = _unit_name(value)
    if name not in UNITS:
        raise InvalidValue(f"{value!r} is not mm, cm or inch")
    return name


# The default "file" means: trust the file. The process asks when the file cannot be trusted.
UNIT_FIELD = FieldSpec("unit", lambda v: v if v == "file" else parse_unit(v), UNIT_QUESTION, "file")


def unit_mm(values: dict[str, Any]) -> float | None:
    return UNITS.get(values.get("unit", "file"))


def ask(code: str, reason: str, en: str, fi: str) -> Issue:
    return Issue(IssueKind.ASK, code, reason, {"en": en, "fi": fi})


def refer(code: str, reason: str) -> Issue:
    return Issue(IssueKind.REFER, code, reason)


def one_file(files: list[Path], kind: str) -> Issue | None:
    if len(files) == 1:
        return None
    return refer("several-files", f"{len(files)} {kind} files: price each part as its own request")


def unreadable(error: Exception) -> Issue:
    return ask(
        "unreadable-file",
        str(error),
        "We could not read the file. Could you export it again?",
        "Emme saaneet tiedostoa auki. Voisitteko viedä sen uudelleen?",
    )


def mesh_issues(solid: Solid, unit: float | None) -> list[Issue]:
    issues = []
    if not solid.watertight:
        issues.append(
            ask(
                "not-watertight",
                "the model has holes in its surface, so its volume is unknown",
                "The model's surface is not closed. Could you send a repaired STL or 3MF file?",
                "Mallin pinta on avoin. Voisitteko lähettää korjatun STL- tai 3MF-mallin?",
            )
        )
    # STL has no unit. A part under 5 mm or over 1 m is usually centimetres, inches or metres.
    if not solid.units_known and unit is None and not 5 <= max(solid.size) <= 1000:
        issues.append(
            Issue(
                IssueKind.ASK,
                "missing:unit",
                f"the file states no unit and would be {max(solid.size):.3g} mm long",
                UNIT_QUESTION,
            )
        )
    return issues


def material_field(aliases: dict[str, list[str]]) -> FieldSpec:
    names = ", ".join(aliases)
    return FieldSpec(
        "material",
        one_of(aliases),
        {
            "en": f"Which material do you need? We offer {names}.",
            "fi": f"Mikä materiaali? Tarjoamme: {names}.",
        },
    )


def fits(size: tuple[float, ...], build: tuple[float, float, float]) -> bool:
    return all(a <= b for a, b in zip(sorted(size), sorted(build), strict=True))
