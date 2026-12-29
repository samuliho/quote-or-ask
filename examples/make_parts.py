"""Draws the example parts, so that every file in this folder has a known origin."""

from pathlib import Path

import ezdxf
import trimesh

HERE = Path(__file__).parent


def bracket(path: Path) -> None:
    """A 200 x 150 mm blank with four 10 mm holes and two bend lines."""
    doc = ezdxf.new(units=ezdxf.units.MM)
    doc.layers.add("CUT")
    doc.layers.add("BEND")
    msp = doc.modelspace()
    corners = [(0, 0), (200, 0), (200, 150), (0, 150)]
    msp.add_lwpolyline(corners, close=True, dxfattribs={"layer": "CUT"})
    for x in (20, 180):
        for y in (30, 120):
            msp.add_circle((x, y), 5, dxfattribs={"layer": "CUT"})
    for x in (50, 150):
        msp.add_line((x, 0), (x, 150), dxfattribs={"layer": "BEND"})
    doc.saveas(path)


def block(path: Path) -> None:
    """A 60 x 40 x 20 mm solid block, easy to check by hand."""
    trimesh.creation.box(extents=(60, 40, 20)).export(path)


if __name__ == "__main__":
    bracket(HERE / "bracket.dxf")
    block(HERE / "block.stl")
