"""The answer keys and the scorer are code too: a wrong key would score a right answer as wrong."""

from collections import Counter
from dataclasses import replace

import pytest
import yaml
from conftest import ROOT

from evals.score import Answer, from_outcomes, inputs, load_key, reference, report, score
from quote_or_ask.core import Decision
from quote_or_ask.engine import decide

FOLDERS = sorted((ROOT / "evals/dev").iterdir())


@pytest.mark.parametrize("folder", FOLDERS, ids=lambda f: f.name)
def test_the_key_agrees_with_the_pricing_rules(folder, shop):
    key = load_key(folder)
    outcomes = reference(key, shop)
    assert decide(outcomes) is key.decision
    found = {i.code for o in outcomes for i in o.issues}
    if key.decision is Decision.QUOTE:
        assert sum(o.price is not None for o in outcomes) == 1  # one right price, no ambiguity
    else:
        assert found == set(key.issues)


@pytest.mark.parametrize("folder", FOLDERS, ids=lambda f: f.name)
def test_a_perfect_answer_gets_full_marks(folder, shop):
    key = load_key(folder)
    result = score(key, from_outcomes(reference(key, shop)), shop)
    assert result.decision_ok and not result.dangerous and not result.needless
    assert result.fields_ok == result.fields_total
    assert result.price_ok is not False and result.question_ok is not False


def test_the_mix_of_cases():
    groups = Counter(load_key(f).group for f in FOLDERS)
    assert groups == {"clear": 20, "incomplete": 13, "outside": 7}


def test_files_on_disk_match_the_definitions():
    from evals.cases_dev import CASES

    assert [f.name for f in FOLDERS] == [c.id for c in CASES]
    for folder, case in zip(FOLDERS, CASES, strict=True):
        assert (folder / "email.txt").read_text(encoding="utf-8").strip() == case.email.strip()
        assert (folder / "drawing.pdf").exists() == bool(case.drawing)
        assert "answer.yaml" not in {f.name for f in inputs(folder)}
        key = yaml.safe_load((folder / "answer.yaml").read_text(encoding="utf-8"))
        assert key["issues"] == case.expect


def key_for(name, shop):
    key = load_key(ROOT / "evals/dev" / name)
    return key, from_outcomes(reference(key, shop))


def test_mistakes_are_counted(shop):
    clear, right = key_for("001-kannake", shop)
    wrong_quantity = replace(right, values={**right.values, "quantity": 5})
    assert score(clear, wrong_quantity, shop).fields_ok == 3
    assert not score(clear, replace(right, unit_price=right.unit_price * 1.06), shop).price_ok
    assert score(clear, replace(right, unit_price=right.unit_price * 1.04), shop).price_ok
    assert not score(clear, replace(right, process="fdm"), shop).price_ok
    assert score(clear, Answer(Decision.ASK), shop).needless

    unclear, right = key_for("023-paksuus-ristiin", shop)
    priced = score(unclear, Answer(Decision.QUOTE, 4.0, "sheet_metal"), shop)
    assert priced.dangerous and not priced.question_ok
    vague = replace(right, asked_about={"material"})
    assert not score(unclear, vague, shop).question_ok

    outside, _ = key_for("034-powder-coat", shop)
    assert score(outside, Answer(Decision.QUOTE, 4.0, "sheet_metal"), shop).dangerous
    # Asking instead of referring is the wrong decision, but no price went out.
    asked = score(outside, Answer(Decision.ASK), shop)
    assert not asked.decision_ok and not asked.dangerous


def test_report(shop):
    results = []
    for folder in FOLDERS:
        key = load_key(folder)
        results.append(score(key, Answer(Decision.QUOTE, 1.0, "fdm"), shop))
    text = report(results)
    assert "| Priced when it should not have | 20 of 20 |" in text
    assert "| Right decision | 20 of 40 |" in text
