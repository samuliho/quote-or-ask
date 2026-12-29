"""Decides whether to quote, ask or refer. Rules only: no model output reaches a price unchecked."""

from __future__ import annotations

import math
from typing import Any

from .core import (
    Claim,
    CostLine,
    Decision,
    FieldSpec,
    InvalidValue,
    Issue,
    IssueKind,
    Job,
    Outcome,
    Price,
    Process,
    Request,
    Source,
    whole,
)
from .shop import Shop

QUANTITY = FieldSpec(
    "quantity",
    whole,
    {"en": "How many pieces do you need?", "fi": "Montako kappaletta tarvitsette?"},
)


def evaluate(request: Request, process: Process, shop: Shop) -> Outcome:
    config = shop.config_for(process)
    specs = [QUANTITY, *process.fields(config)]

    # Measuring may need a value first, such as the unit of a file that does not state one.
    values, _, _ = _resolve(specs, request.claims)
    measured = process.measure(request.files, values, config)

    values, used, issues = _resolve(specs, [*request.claims, *measured.claims])
    issues += measured.issues
    issues += _unknown_fields(specs, request.claims)
    if issues:
        return _stop(process, issues, used)

    job = Job(quantity=values["quantity"], values=values, facts=measured.facts)
    if issues := process.check(job, config):
        return _stop(process, issues, used)

    lines = process.cost(job, config)
    return Outcome(
        process=process.id,
        decision=Decision.QUOTE,
        used=used,
        lines=lines,
        price=_price(lines, job.quantity, shop),
    )


def evaluate_all(request: Request, processes: list[Process], shop: Shop) -> list[Outcome]:
    """One outcome per process that can read the files, or only for the one that was asked for."""
    chosen = [
        p
        for p in processes
        if p.id in shop.processes and (request.process in (None, p.id)) and p.accepts(request.files)
    ]
    return [evaluate(request, p, shop) for p in chosen]


def decide(outcomes: list[Outcome]) -> Decision:
    """One decision for the request: a price from any process will do, then a question."""
    found = {o.decision for o in outcomes}
    for decision in (Decision.QUOTE, Decision.ASK):
        if decision in found:
            return decision
    return Decision.REFER


def _resolve(
    specs: list[FieldSpec], claims: list[Claim]
) -> tuple[dict[str, Any], list[Claim], list[Issue]]:
    values: dict[str, Any] = {}
    used: list[Claim] = []
    issues: list[Issue] = []
    for spec in specs:
        found: list[tuple[Any, Claim]] = []
        invalid = False
        for claim in (c for c in claims if c.field == spec.name):
            try:
                found.append((spec.parse(claim.value), claim))
            except InvalidValue as error:
                invalid = True
                reason = f"{spec.name}: {claim.source} says {error}"
                issues.append(Issue(IssueKind.ASK, f"invalid:{spec.name}", reason, spec.question))
        if invalid:
            continue
        # A person at the shop has looked at the disagreement, so their word settles it.
        found = [f for f in found if f[1].source is Source.PERSON] or found
        if not found:
            if spec.default is None:
                reason = f"{spec.name} is not stated"
                issues.append(Issue(IssueKind.ASK, f"missing:{spec.name}", reason, spec.question))
            else:
                values[spec.name] = spec.default
                used.append(Claim(field=spec.name, value=spec.default, source=Source.SHOP_DEFAULT))
            continue
        first = found[0][0]
        if any(not _same(first, value) for value, _ in found[1:]):
            said = ", ".join(f"{c.source} says {c.value}" for _, c in found)
            reason = f"{spec.name}: {said}"
            issues.append(Issue(IssueKind.ASK, f"conflict:{spec.name}", reason, spec.question))
            continue
        values[spec.name] = first
        used += [claim for _, claim in found]
    return values, used, issues


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, float) or isinstance(b, float):
        return math.isclose(a, b, rel_tol=1e-6)
    return bool(a == b)


def _unknown_fields(specs: list[FieldSpec], claims: list[Claim]) -> list[Issue]:
    """A requirement the price model cannot use must reach a person, not disappear."""
    known = {s.name for s in specs}
    return [
        Issue(
            IssueKind.REFER,
            f"unpriced:{c.field}",
            f"{c.source} asks for {c.field} = {c.value}, which this process does not price",
        )
        for c in claims
        if c.field not in known
    ]


def _stop(process: Process, issues: list[Issue], used: list[Claim]) -> Outcome:
    refer = any(i.kind is IssueKind.REFER for i in issues)
    decision = Decision.REFER if refer else Decision.ASK
    return Outcome(process.id, decision, issues, used)


def _price(lines: list[CostLine], quantity: int, shop: Shop) -> Price:
    factor = 1 + shop.markup
    cost = sum(line.expected for line in lines)
    # The unit price is rounded first, so that quantity x unit price equals the total.
    unit = round(cost * factor / quantity, 2)
    minimum = unit * quantity < shop.minimum_order
    if minimum:
        unit = math.ceil(round(shop.minimum_order / quantity * 100, 6)) / 100
    return Price(
        quantity=quantity,
        unit=unit,
        total=round(unit * quantity, 2),
        total_low=round(max(sum(x.low for x in lines) * factor, shop.minimum_order), 2),
        total_high=round(max(sum(x.high for x in lines) * factor, shop.minimum_order), 2),
        cost=round(cost, 2),
        minimum_applied=minimum,
    )
