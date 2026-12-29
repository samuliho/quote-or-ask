"""quote-or-ask REQUEST.yaml --shop SHOP.yaml"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

import yaml
from pydantic import ValidationError

from .core import Outcome, Process, Request
from .engine import evaluate_all
from .shop import installed_processes, load_shop


def load_request(path: Path) -> Request:
    request = Request.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    request.files = [path.parent / f for f in request.files]
    for file in request.files:
        if not file.is_file():
            raise FileNotFoundError(f"no such file: {file}")
    return request


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="quote-or-ask", description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("--shop", type=Path, required=True)
    parser.add_argument("--language", choices=["en", "fi"], default="en")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    processes = installed_processes()
    try:
        request = load_request(args.request)
        outcomes = evaluate_all(request, processes, load_shop(args.shop))
    except (OSError, yaml.YAMLError, ValidationError) as error:
        print(f"quote-or-ask: {error}", file=sys.stderr)
        return 2
    if args.json:
        data = [{**asdict(o), "used": [c.model_dump() for c in o.used]} for o in outcomes]
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return 0
    if not outcomes:
        print("REFER  No process in this shop reads these files.")
        return 0
    names: dict[str, Process] = {p.id: p for p in processes}
    print("\n\n".join(render(o, names[o.process].name, args.language) for o in outcomes))
    return 0


def render(outcome: Outcome, name: str, language: str) -> str:
    rows = [f"{outcome.decision.upper()}  {name}"]
    for issue in outcome.issues:
        rows.append(f"  - {issue.reason}")
        if issue.question:
            rows.append(f"    {issue.question[language]}")
    if price := outcome.price:
        rows += [f"  {x.label:<22}{x.expected:>10.2f}  {x.basis}" for x in outcome.lines]
        rows.append(f"  {'Cost':<22}{price.cost:>10.2f}")
        rows.append(f"  {'Price':<22}{price.total:>10.2f}  {price.quantity} x {price.unit:.2f} EUR")
        rows.append(f"  {'Range':<22}{price.total_low:>10.2f} to {price.total_high:.2f}")
        if price.minimum_applied:
            rows.append("  The minimum order price applies.")
        for claim in outcome.used:
            if claim.source == "shop default" and claim.field != "unit":
                rows.append(f"  Assumed: {claim.field} = {claim.value}")
    return "\n".join(rows)


if __name__ == "__main__":
    raise SystemExit(main())
