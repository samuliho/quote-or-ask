"""The vocabulary every process shares. Nothing here knows about lasers or printers."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field


class Source(StrEnum):
    EMAIL = "email"
    DRAWING = "drawing"
    FILE = "file"  # measured from geometry, never read by a model
    PERSON = "person"
    SHOP_DEFAULT = "shop default"


class Claim(BaseModel):
    """One source saying one thing. Two sources may disagree, so claims are never merged early."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    field: str
    value: str | int | float
    source: Source
    quote: str = ""  # the words it was read from


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claims: list[Claim] = Field(default_factory=list)
    files: list[Path] = Field(default_factory=list)
    process: str | None = None


class InvalidValue(ValueError):
    """A claimed value that cannot be what the customer meant, such as a quantity of 0."""


@dataclass(frozen=True)
class FieldSpec:
    """A value a process needs, and the question to send when nobody gave it."""

    name: str
    parse: Callable[[Any], Any]
    question: dict[str, str]  # language code -> question
    default: Any = None  # None: must be asked


class IssueKind(StrEnum):
    ASK = "ask"  # the customer can resolve it
    REFER = "refer"  # this shop's price model does not cover it


@dataclass(frozen=True)
class Issue:
    kind: IssueKind
    code: str
    reason: str
    question: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class CostLine:
    """Cost for the whole order, in euros, with the range the estimate is good for."""

    label: str
    basis: str
    expected: float
    low: float
    high: float

    @classmethod
    def spread(cls, label: str, basis: str, cost: float, spread: float = 0.0) -> CostLine:
        return cls(label, basis, cost, cost * (1 - spread), cost * (1 + spread))


@dataclass
class Measurement:
    """What code read from the files. `claims` are compared with what the customer wrote."""

    facts: Any = None
    claims: list[Claim] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)


@dataclass(frozen=True)
class Job:
    quantity: int
    values: dict[str, Any]
    facts: Any


class Process(Protocol):
    """What a manufacturing process must provide to be priced. See docs/adding-a-process.md."""

    id: str
    name: str
    config_model: type[BaseModel]

    def accepts(self, files: list[Path]) -> bool: ...

    def fields(self, config: Any) -> list[FieldSpec]: ...

    def measure(self, files: list[Path], values: dict[str, Any], config: Any) -> Measurement: ...

    def check(self, job: Job, config: Any) -> list[Issue]: ...

    def cost(self, job: Job, config: Any) -> list[CostLine]: ...


class Decision(StrEnum):
    QUOTE = "quote"
    ASK = "ask"
    REFER = "refer"


@dataclass(frozen=True)
class Price:
    quantity: int
    unit: float
    total: float
    total_low: float
    total_high: float
    cost: float
    minimum_applied: bool


@dataclass(frozen=True)
class Outcome:
    """The result for one process. `price` is set only when the decision is QUOTE."""

    process: str
    decision: Decision
    issues: list[Issue] = field(default_factory=list)
    used: list[Claim] = field(default_factory=list)
    lines: list[CostLine] = field(default_factory=list)
    price: Price | None = None


def positive(value: Any) -> float:
    try:
        number = float(str(value).strip().replace(",", "."))
    except ValueError:
        raise InvalidValue(f"{value!r} is not a number") from None
    if not 0 < number < float("inf"):
        raise InvalidValue(f"{value!r} is not above zero")
    return number


def whole(value: Any, minimum: int = 1) -> int:
    try:
        number = float(str(value).strip())
    except ValueError:
        raise InvalidValue(f"{value!r} is not a number") from None
    if not number.is_integer() or number < minimum:
        raise InvalidValue(f"{value!r} is not a whole number of at least {minimum}")
    return int(number)


def one_of(aliases: dict[str, list[str]]) -> Callable[[Any], str]:
    """Maps the names customers use to the shop's own. An unknown name passes through unchanged,
    so that the process can refer it instead of asking the customer to repeat it."""
    lookup = {name.casefold(): key for key, names in aliases.items() for name in [key, *names]}

    def parse(value: Any) -> str:
        text = " ".join(str(value).split())
        return lookup.get(text.casefold(), text)

    return parse
