"""A process written outside this package works without touching the core."""

import json

import pytest
from conftest import ROOT
from pydantic import ValidationError

from quote_or_ask.cli import main
from quote_or_ask.core import Claim, CostLine, Decision, Measurement, Request, Source
from quote_or_ask.engine import evaluate_all
from quote_or_ask.shop import Shop, Strict, installed_processes


class EngravingConfig(Strict):
    eur_per_plate: float


class Engraving:
    id = "engraving"
    name = "Engraved plates"
    config_model = EngravingConfig

    def accepts(self, files):
        return True

    def fields(self, config):
        return []

    def measure(self, files, values, config):
        return Measurement()

    def check(self, job, config):
        return []

    def cost(self, job, config):
        return [CostLine.spread("Engraving", "", job.quantity * config.eur_per_plate)]


def test_an_outside_process_is_priced():
    shop = Shop(
        name="x", markup=0.5, minimum_order=0, processes={"engraving": {"eur_per_plate": 4}}
    )
    request = Request(claims=[Claim(field="quantity", value=3, source=Source.EMAIL)])
    [result] = evaluate_all(request, [Engraving(), *installed_processes()], shop)
    assert result.decision is Decision.QUOTE
    assert result.price.total == 18


def test_every_shipped_process_is_registered_and_configured(shop):
    ids = {p.id for p in installed_processes()}
    assert ids == {"sheet_metal", "fdm", "powder_bed"} == set(shop.processes)


def test_a_misspelled_rate_is_an_error(shop):
    shop.processes["sheet_metal"]["laser"]["eur_per_huor"] = 1
    process = next(p for p in installed_processes() if p.id == "sheet_metal")
    with pytest.raises(ValidationError, match="eur_per_huor"):
        shop.config_for(process)


def test_a_model_is_offered_to_both_printing_processes(shop, capsys):
    args = [str(ROOT / "examples/block.yaml"), "--shop", str(ROOT / "shops/example.yaml")]
    assert main([*args, "--json"]) == 0
    found = {o["process"]: o["decision"] for o in json.loads(capsys.readouterr().out)}
    assert found == {"fdm": "quote", "powder_bed": "refer"}
