"""Expected prices are worked out by hand in the comments, not copied from the program."""

import json
import zipfile

import pytest
import trimesh
from conftest import ROOT, codes

BRACKET = ROOT / "examples/bracket.dxf"
BLOCK = ROOT / "examples/block.stl"


# Per part: 0.7065 kg / 0.75 x 1.20 = 1.1304
#           (825.66 mm at 5 m/min = 9.908 s, + 5 x 0.5 s) x 120/3600 = 0.4136
#           2 x 15 s x 70/3600 = 0.5833;  20 s x 50/3600 = 0.2778.  Sum 2.4051
# Setups:   10 min x 120/60 + 20 min x 70/60 = 43.333
@pytest.mark.parametrize(
    ("quantity", "unit"),
    [
        (5, 13.29),  # (2.4051 + 8.6667) x 1.2
        (50, 3.93),  # (2.4051 + 0.8667) x 1.2
        (500, 2.99),  # (2.4051 + 0.0867) x 1.2
    ],
)
def test_sheet_metal(run, quantity, unit):
    result = run("sheet_metal", BRACKET, quantity=quantity, material="teräs", thickness=3)
    assert result.price.unit == unit
    assert result.price.total == pytest.approx(unit * quantity)


# Block 60 x 40 x 20: 48000 mm3, 8800 mm2. Shell 8800 x 0.9 = 7920, infill 15 % of 40080 = 6012.
# Plastic with 10 % waste: 13932 x 1.1 = 15325.2 mm3. Plate holds 4 x 5 = 20.
# 20 pcs PETG: 15325.2 x 20 / 9 = 34056 s + 100 layers x 5 s = 34556 s = 9.599 h
#   filament 0.38926 kg x 22 / 0.95 = 9.0145;  printing 9.599 x 1.5 / 0.95 = 15.156
#   plate 6 min x 45/60 / 0.95 = 4.7368;       finishing 20 x 60 s x 45/3600 = 15
#   43.908 x 1.2 / 20 = 2.6345
def test_filament(run):
    result = run("fdm", BLOCK, quantity=20, material="PETG")
    assert result.price.unit == 2.63


def test_filament_opens_a_second_plate(run):
    def plates(quantity):
        lines = run("fdm", BLOCK, quantity=quantity, material="PETG").lines
        return next(x.expected for x in lines if x.label == "Plate changes")

    assert plates(21) == pytest.approx(2 * plates(20))


# Chamber 38 x 28.4 x 38 = 41009.6 cm3. 100 blocks = 4800 cm3 fused, at 10 % packing 48000 cm3.
#   builds 48000 / 41009.6 = 1.17046 (outer size: 65 x 45 x 25 / 2 = 36.6 cm3, less than 480)
#   powder (4800 x 1.01 + 43200 x 0.45 x 0.2) / 1000 x 60 = 524.16
#   machine 1.17046 x (11.5 x 45 + 30 x 3) = 711.05;  unpacking 1.17046 x 67.5 = 79.006
#   finishing 100 x 30 s x 45/3600 = 37.5
#   1351.72 x 1.2 / 100 = 16.22
def test_powder_bed(run):
    result = run("powder_bed", BLOCK, quantity=100, material="nylon")
    assert result.price.unit == 16.22


def test_powder_bed_charges_a_hollow_part_for_its_outer_size(run, tmp_path):
    box = trimesh.creation.box((100, 100, 100))
    hole = trimesh.creation.box((99, 99, 99))
    hole.invert()
    shell = trimesh.util.concatenate([box, hole])
    shell.export(tmp_path / "shell.stl")
    result = run("powder_bed", tmp_path / "shell.stl", quantity=10, material="PA12")
    # 10 x 105^3 / 2 / 41009600 = 14.1 % of a build. By volume it would be only 7.2 %.
    assert "14.1%" in next(x.basis for x in result.lines if x.label == "Unpacking")


def test_minimum_order_never_rounds_below_the_minimum(run, shop):
    result = run("fdm", BLOCK, quantity=7, material="PLA")
    assert result.price.minimum_applied
    assert result.price.total >= shop.minimum_order


def test_the_range_contains_the_price(run):
    for result in (
        run("sheet_metal", BRACKET, quantity=50, material="S235", thickness=3),
        run("fdm", BLOCK, quantity=50, material="PLA"),
        run("powder_bed", BLOCK, quantity=50, material="PA12"),
    ):
        assert result.price.total_low < result.price.total < result.price.total_high


def sliced(path, objects=4, material="PETG", infill="15%", plates=1):
    items = "".join(f'<object identify_id="{i}" skipped="false"/>' for i in range(objects))
    plate = (
        '<plate><metadata key="prediction" value="7200"/><metadata key="weight" value="80"/>'
        f'{items}<filament id="1" type="{material}" used_g="80"/></plate>'
    )
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Metadata/slice_info.config", f"<config>{plate * plates}</config>")
        if infill:
            settings = json.dumps({"sparse_infill_density": infill})
            z.writestr("Metadata/project_settings.config", settings)
    return path


# 8 pcs, 4 per plate: 0.16 kg x 22 / 0.95 = 3.7053;  4 h x 3.00 / 0.95 = 12.6316
#   2 plates x 4.5 / 0.95 = 9.4737;  finishing 8 x 0.75 = 6.  31.8105 x 1.2 / 8 = 4.7716
def test_the_slicer_result_is_used_when_the_file_has_one(run, tmp_path):
    result = run("fdm", sliced(tmp_path / "part.gcode.3mf"), quantity=8, material="PETG")
    assert result.price.unit == 4.77


def test_a_sliced_file_that_disagrees_with_the_email_is_not_priced(run, tmp_path):
    file = sliced(tmp_path / "part.gcode.3mf")
    assert codes(run("fdm", file, quantity=8, material="PLA")) == {"conflict:material"}
    result = run("fdm", file, quantity=8, material="PETG", infill="50 %")
    assert codes(result) == {"conflict:infill"}
    unknown = sliced(tmp_path / "old.gcode.3mf", infill=None)
    result = run("fdm", unknown, quantity=8, material="PETG", infill=50)
    assert codes(result) == {"sliced-infill"}


def test_several_sliced_plates_are_asked_about(run, tmp_path):
    file = sliced(tmp_path / "part.gcode.3mf", plates=2)
    assert codes(run("fdm", file, quantity=8, material="PETG")) == {"sliced-plates"}
