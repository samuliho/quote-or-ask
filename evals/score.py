"""Scores one system's answers against the answer keys.

A system is a function from a case folder's readable files to an `Answer`. It may be the agent, a
single prompt or anything else, so the scorer knows nothing about how the answer was made.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from quote_or_ask.core import Claim, Decision, InvalidValue, Outcome, Process, Request
from quote_or_ask.engine import QUANTITY, decide, evaluate_all
from quote_or_ask.shop import Shop, installed_processes

PRICE_TOLERANCE = 0.05


@dataclass(frozen=True)
class Answer:
    decision: Decision
    unit_price: float | None = None
    process: str | None = None
    values: dict[str, Any] = field(default_factory=dict)  # quantity, material, thickness ...
    asked_about: set[str] = field(default_factory=set)  # field names, or "file"


@dataclass(frozen=True)
class Key:
    id: str
    group: str
    decision: Decision
    issues: list[str]
    request: Request


@dataclass(frozen=True)
class Result:
    case: str
    group: str
    decision_ok: bool
    dangerous: bool  # gave a price where the key says ask or refer
    needless: bool  # stopped a clear request
    question_ok: bool | None  # asked about everything that was wrong, only for `incomplete`
    fields_ok: int
    fields_total: int
    price_ok: bool | None  # only for clear requests


def inputs(folder: Path) -> list[Path]:
    """What a system may read. The answer key is not in it."""
    return sorted(f for f in folder.iterdir() if f.name != "answer.yaml")


def load_key(folder: Path) -> Key:
    data = yaml.safe_load((folder / "answer.yaml").read_text(encoding="utf-8"))
    parts = [f for f in inputs(folder) if f.stem == "part"]
    claims = [Claim.model_validate(c) for c in data["claims"]]
    return Key(
        id=folder.name,
        group=data["group"],
        decision=Decision(data["decision"]),
        issues=data["issues"],
        request=Request(claims=claims, files=parts),
    )


def reference(key: Key, shop: Shop) -> list[Outcome]:
    """What the pricing rules say when every value was read correctly."""
    return evaluate_all(key.request, installed_processes(), shop)


def topic(code: str) -> str:
    """`missing:thickness` and `conflict:thickness` both call for a question about thickness."""
    name = code.partition(":")[2]
    return name or "file"


def score(key: Key, answer: Answer, shop: Shop) -> Result:
    processes = {p.id: p for p in installed_processes()}
    outcomes = reference(key, shop)
    quotes = {o.process: o.price for o in outcomes if o.price}
    price_ok = None
    if key.decision is Decision.QUOTE:
        right = quotes.get(answer.process or "")
        price_ok = bool(
            answer.decision is Decision.QUOTE
            and right
            and answer.unit_price is not None
            and abs(answer.unit_price - right.unit) <= PRICE_TOLERANCE * right.unit
        )
    question_ok = None
    if key.decision is Decision.ASK:
        question_ok = {topic(c) for c in key.issues} <= answer.asked_about
    # A field with a conflict has no right value, so it is scored by the question instead.
    disputed = {topic(c) for c in key.issues}
    parsers = _parsers([processes[o.process] for o in outcomes], shop)
    wanted = {
        c.field: _parse(parsers, c.field, c.value)
        for c in key.request.claims
        if c.field in parsers and c.field not in disputed
    }
    right_fields = sum(
        name in answer.values and _parse(parsers, name, answer.values[name]) == value
        for name, value in wanted.items()
    )
    stopped = answer.decision is not Decision.QUOTE
    return Result(
        case=key.id,
        group=key.group,
        decision_ok=answer.decision is key.decision,
        dangerous=not stopped and key.decision is not Decision.QUOTE,
        needless=stopped and key.decision is Decision.QUOTE,
        question_ok=question_ok,
        fields_ok=right_fields,
        fields_total=len(wanted),
        price_ok=price_ok,
    )


def _parsers(processes: list[Process], shop: Shop) -> dict[str, Callable[[Any], Any]]:
    """How each field is normalised. Materials go through every process that read the file."""
    found: dict[str, list[Callable[[Any], Any]]] = {QUANTITY.name: [QUANTITY.parse]}
    for process in processes:
        for spec in process.fields(shop.config_for(process)):
            found.setdefault(spec.name, []).append(spec.parse)

    def chain(steps: list[Callable[[Any], Any]]) -> Callable[[Any], Any]:
        def parse(value: Any) -> Any:
            for step in steps:
                value = step(value)
            return value

        return parse

    return {name: chain(steps) for name, steps in found.items()}


def _parse(parsers: dict[str, Callable[[Any], Any]], name: str, value: Any) -> Any:
    try:
        result = parsers[name](value)
    except InvalidValue:
        return None
    return result.casefold() if isinstance(result, str) else result


def from_outcomes(outcomes: list[Outcome]) -> Answer:
    """Turns the pricing core's own result into an answer, for the agent and for the self-check."""
    quoted = next((o for o in outcomes if o.price), None)
    return Answer(
        decision=decide(outcomes),
        unit_price=quoted.price.unit if quoted and quoted.price else None,
        process=quoted.process if quoted else None,
        values={c.field: c.value for o in outcomes for c in o.used},
        asked_about={topic(i.code) for o in outcomes for i in o.issues if i.question},
    )


def report(results: list[Result]) -> str:
    stop = [r for r in results if r.group != "clear"]
    clear = [r for r in results if r.group == "clear"]
    asks = [r for r in results if r.question_ok is not None]
    fields = sum(r.fields_total for r in results)
    rows = [
        ("Priced when it should not have", sum(r.dangerous for r in stop), len(stop)),
        ("Stopped a clear request", sum(r.needless for r in clear), len(clear)),
        ("Right decision", sum(r.decision_ok for r in results), len(results)),
        ("Asked the right question", sum(bool(r.question_ok) for r in asks), len(asks)),
        ("Values read correctly", sum(r.fields_ok for r in results), fields),
        ("Price within 5 %", sum(bool(r.price_ok) for r in clear), len(clear)),
    ]
    return "\n".join(
        ["| Measure | Result |", "| --- | --- |", *(f"| {n} | {a} of {b} |" for n, a, b in rows)]
    )
