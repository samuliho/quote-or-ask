from pathlib import Path

import pytest

from quote_or_ask.core import Claim, Outcome, Request, Source
from quote_or_ask.engine import evaluate
from quote_or_ask.shop import Shop, installed_processes, load_shop

ROOT = Path(__file__).parents[1]


@pytest.fixture
def shop() -> Shop:
    return load_shop(ROOT / "shops/example.yaml")


@pytest.fixture
def run(shop):
    """run("fdm", file, quantity=5, material="PLA") -> Outcome, every value from the email."""
    processes = {p.id: p for p in installed_processes()}

    def _run(process: str, file: Path, extra: tuple[Claim, ...] = (), **values) -> Outcome:
        claims = [Claim(field=k, value=v, source=Source.EMAIL) for k, v in values.items()]
        request = Request(claims=[*claims, *extra], files=[file])
        return evaluate(request, processes[process], shop)

    return _run


def codes(outcome: Outcome) -> set[str]:
    return {i.code for i in outcome.issues}
