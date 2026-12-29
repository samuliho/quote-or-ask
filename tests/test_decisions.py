"""When the program must not give a price."""

from itertools import pairwise

import ezdxf
import pytest
import trimesh
from conftest import ROOT, codes

from quote_or_ask.core import Claim, Decision, Source

BRACKET = ROOT / "examples/bracket.dxf"
BLOCK = ROOT / "examples/block.stl"
GOOD = {"quantity": 50, "material": "S235", "thickness": 3}


@pytest.mark.parametrize("missing", ["quantity", "material", "thickness"])
def test_a_missing_value_is_asked_for(run, missing):
    result = run("sheet_metal", BRACKET, **{k: v for k, v in GOOD.items() if k != missing})
    assert result.decision is Decision.ASK
    assert result.price is None
    assert codes(result) == {f"missing:{missing}"}
    assert result.issues[0].question["fi"]


@pytest.mark.parametrize("quantity", [0, -5, 2.5, "a few", "nan", "inf"])
def test_an_impossible_quantity_is_asked_about(run, quantity):
    result = run("sheet_metal", BRACKET, **{**GOOD, "quantity": quantity})
    assert codes(result) == {"invalid:quantity"}


def test_sources_that_disagree_are_not_priced(run):
    drawing = Claim(field="thickness", value=4, source=Source.DRAWING)
    result = run("sheet_metal", BRACKET, (drawing,), **GOOD)
    assert codes(result) == {"conflict:thickness"}


def test_two_names_for_one_material_agree(run):
    drawing = Claim(field="material", value="1.0038", source=Source.DRAWING)
    result = run("sheet_metal", BRACKET, (drawing,), **GOOD)
    assert result.decision is Decision.QUOTE


def test_a_person_at_the_shop_settles_a_disagreement(run):
    extra = (
        Claim(field="thickness", value=4, source=Source.DRAWING),
        Claim(field="thickness", value=4, source=Source.PERSON),
    )
    result = run("sheet_metal", BRACKET, extra, **GOOD)
    assert result.decision is Decision.QUOTE
    assert [c.value for c in result.used if c.field == "thickness"] == [4]


def test_a_bend_count_that_differs_from_the_file_is_not_priced(run):
    assert codes(run("sheet_metal", BRACKET, bends=3, **GOOD)) == {"conflict:bends"}


def test_a_requirement_without_a_price_goes_to_a_person(run):
    result = run("sheet_metal", BRACKET, coating="RAL 9005", **GOOD)
    assert result.decision is Decision.REFER
    assert codes(result) == {"unpriced:coating"}


@pytest.mark.parametrize(
    ("change", "code"),
    [({"material": "titanium"}, "material"), ({"thickness": 7}, "thickness")],
)
def test_what_the_shop_does_not_sell_goes_to_a_person(run, change, code):
    result = run("sheet_metal", BRACKET, **{**GOOD, **change})
    assert result.decision is Decision.REFER
    assert codes(result) == {code}


def dxf(path, units=ezdxf.units.MM, size=100.0, gap=False):
    doc = ezdxf.new(units=units)
    corners = [(0, 0), (size, 0), (size, size), (0, size), (0, 1 if gap else 0)]
    for a, b in pairwise(corners):
        doc.modelspace().add_line(a, b)
    doc.saveas(path)
    return path


def test_dxf_without_a_unit(run, tmp_path):
    file = dxf(tmp_path / "part.dxf", units=0)
    assert codes(run("sheet_metal", file, **GOOD)) == {"missing:unit"}
    assert run("sheet_metal", file, unit="mm", **GOOD).decision is Decision.QUOTE


def test_dxf_in_inches_is_converted(run, tmp_path):
    inches = dxf(tmp_path / "in.dxf", units=ezdxf.units.IN, size=4)
    metric = dxf(tmp_path / "mm.dxf", size=101.6)
    assert (
        run("sheet_metal", inches, **GOOD).price.unit
        == run("sheet_metal", metric, **GOOD).price.unit
    )


def test_open_contour(run, tmp_path):
    file = dxf(tmp_path / "part.dxf", gap=True)
    assert codes(run("sheet_metal", file, **GOOD)) == {"open-contour"}


def test_a_line_drawn_twice_is_cut_once(run, tmp_path):
    file = dxf(tmp_path / "part.dxf")
    once = run("sheet_metal", file, **GOOD).price
    doc = ezdxf.readfile(file)
    doc.modelspace().add_line((100, 0), (0, 0))
    doc.saveas(file)
    assert run("sheet_metal", file, **GOOD).price == once


def test_part_larger_than_the_sheet(run, tmp_path):
    file = dxf(tmp_path / "part.dxf", size=2000)
    assert codes(run("sheet_metal", file, **GOOD)) == {"size"}


@pytest.mark.parametrize(
    ("process", "name"), [("sheet_metal", "x.dxf"), ("fdm", "x.stl"), ("powder_bed", "x.3mf")]
)
def test_broken_file(run, tmp_path, process, name):
    (tmp_path / name).write_bytes(b"\x00\xffnot a model")
    values = {"quantity": 1, "material": "PLA"}
    if process == "sheet_metal":
        values |= {"thickness": 3, "bends": 0}
    assert codes(run(process, tmp_path / name, **values)) == {"unreadable-file"}


@pytest.mark.parametrize(("process", "material"), [("fdm", "PLA"), ("powder_bed", "PA12")])
def test_model_problems(run, tmp_path, process, material):
    order = {"quantity": 2, "material": material}
    mesh = trimesh.creation.box((60, 40, 20))
    mesh.update_faces([i > 0 for i in range(len(mesh.faces))])
    mesh.export(tmp_path / "open.stl")
    assert codes(run(process, tmp_path / "open.stl", **order)) == {"not-watertight"}

    trimesh.creation.box((2.4, 1.6, 0.8)).export(tmp_path / "inch.stl")
    assert codes(run(process, tmp_path / "inch.stl", **order)) == {"missing:unit"}
    assert run(process, tmp_path / "inch.stl", unit="inch", **order).decision is Decision.QUOTE

    trimesh.creation.box((400, 400, 20)).export(tmp_path / "big.stl")
    assert codes(run(process, tmp_path / "big.stl", **order)) == {"size"}


def test_a_large_part_moves_to_the_larger_printer(run, tmp_path):
    trimesh.creation.box((300, 40, 20)).export(tmp_path / "long.stl")
    result = run("fdm", tmp_path / "long.stl", quantity=1, material="PLA")
    assert "H2D" in next(x.basis for x in result.lines if x.label == "Printing")


def test_3mf_states_its_own_unit(run, tmp_path):
    mesh = trimesh.creation.box((60, 40, 20))
    mesh.units = "mm"
    mesh.export(tmp_path / "block.3mf")
    order = {"quantity": 20, "material": "PETG"}
    assert run("fdm", tmp_path / "block.3mf", **order).price == run("fdm", BLOCK, **order).price
