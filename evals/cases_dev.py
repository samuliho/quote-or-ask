"""The 40 development cases. `build.py` turns them into files.

`says` is what a careful reader finds, per source. It is the answer key, so it is written by hand
and never read back from a model. The labelling rules are in evals/README.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import ezdxf
from shapely.geometry import Polygon, box

from .parts import Flat, Part, Solid, corners, drill, plate, ring

Values = dict[str, str | int | float]


@dataclass(frozen=True)
class Case:
    id: str
    group: str  # clear, incomplete, outside
    tests: str  # what is hard about it
    email: str
    part: Part
    email_says: Values
    drawing: dict[str, str] | None = None  # title block
    notes: list[str] = field(default_factory=list)
    drawing_says: Values = field(default_factory=dict)
    # Issue codes that must be raised. Empty for a clear case.
    expect: list[str] = field(default_factory=list)


L_PROFILE = Polygon([(0, 0), (60, 0), (60, 6), (6, 6), (6, 40), (0, 40)])
HOOK = Polygon([(0, 0), (40, 0), (40, 25), (32, 25), (32, 8), (8, 8), (8, 70), (0, 70)])

CASES = [
    # ---------------------------------------------------------------- sheet metal, clear
    Case(
        "001-kannake",
        "clear",
        "everything in the email, in Finnish",
        """Hei,

tarvitsisimme tarjouksen oheisesta kannakkeesta. Materiaali S235, paksuus 3 mm, 50 kpl.
Kaksi särmää, merkitty DXF:ään.

Terveisin
Jari""",
        plate(200, 150, *corners(200, 150, 25, 10), bends=[50, 150]),
        {"quantity": 50, "material": "S235", "thickness": 3, "bends": 2},
    ),
    Case(
        "002-cover-plate",
        "clear",
        "values split between email and drawing",
        """Hello,

Please quote 120 pcs of the attached cover plate. Material and thickness as per drawing.

Best regards,
Anna""",
        plate(300, 200, *corners(300, 200, 15, 6.5)),
        {"quantity": 120},
        {"Part": "Cover plate", "Material": "EN 1.4301", "Thickness": "2 mm", "Rev": "B"},
        drawing_says={"material": "EN 1.4301", "thickness": 2},
    ),
    Case(
        "003-laippa",
        "clear",
        "quantity written as a word",
        """Moi!

Saataisiinko hinta tästä laipasta? Tehdään rakenneteräksestä, 10 mm levystä, ja niitä
tarvittaisiin kaksikymmentä.

T. Mikko""",
        Flat(
            [],
            [(100, 100, 80), (30, 100, 18), (170, 100, 18), (100, 30, 18), (100, 170, 18)],
            round_diameter=200,
        ),
        {"quantity": 20, "material": "S235", "thickness": 10},
    ),
    Case(
        "004-correction",
        "clear",
        "the customer corrects the quantity in the same email",
        """Hi,

We need 30 brackets in 5 mm aluminium, EN AW-5754.

Sorry, I just checked with production: make that 45, not 30.

Thanks,
Tom""",
        plate(120, 80, (20, 40, 9), (100, 40, 9)),
        {"quantity": 45, "material": "EN AW-5754", "thickness": 5},
    ),
    Case(
        "005-numeroita",
        "clear",
        "numbers that are not the quantity",
        """Hei

Viitaten puhelinkeskusteluun 12.1. pyydän tarjousta osasta 40-2210-3, projekti 7750.
Tilausmäärä 8 kpl. Ruostumaton 1.4301, vahvuus 4 mm.
Toimitusosoite Teollisuustie 15, 33100 Tampere.

Ystävällisin terveisin
Päivi Lahti
puh. 040 000 0000""",
        plate(250, 90, (30, 45, 12), (125, 45, 40), (220, 45, 12)),
        {"quantity": 8, "material": "EN 1.4301", "thickness": 4},
    ),
    Case(
        "006-both-agree",
        "clear",
        "both sources give the same values under different names",
        """Hello, 200 pieces of the attached bracket please, 2 mm stainless (AISI 304), two bends.""",
        plate(140, 60, (15, 30, 7), (125, 30, 7), bends=[40, 100]),
        {"quantity": 200, "material": "EN 1.4301", "thickness": 2, "bends": 2},
        {"Part": "Bracket", "Material": "1.4301", "Thickness": "2.0 mm", "Bends": "2 x 90 deg"},
        drawing_says={"material": "1.4301", "thickness": 2, "bends": 2},
    ),
    Case(
        "007-sarja",
        "clear",
        "quantity as sets times pieces per set",
        """Hei,

teemme 25 laitetta ja jokaiseen tulee 4 tällaista kiinnityslevyä. Teräs S235, 6 mm.
Laskisitteko hinnan koko erälle?

Terv. Sanna""",
        plate(80, 80, *corners(80, 80, 15, 9)),
        {"quantity": 100, "material": "S235", "thickness": 6},
    ),
    Case(
        "008-general-tolerance",
        "clear",
        "a general tolerance note is normal, not a special demand",
        """Good morning,

Kindly quote qty 15 of the attached. Everything you need is on the drawing.
Delivery in week 7 would be great.

Regards, Petra""",
        plate(400, 120, (40, 60, 14), (360, 60, 14)),
        {"quantity": 15},
        {"Part": "Mounting strip", "Material": "S235JR", "Thickness": "8 mm"},
        ["General tolerances ISO 2768-m", "Break sharp edges"],
        {"material": "S235JR", "thickness": 8},
    ),
    Case(
        "009-tuuma",
        "clear",
        "the DXF is in inches and says so",
        """Hi, need 10 off, 3 mm mild steel. DXF attached (drawn in inches).""",
        plate(8, 5, (1, 2.5, 0.5), (7, 2.5, 0.5), units=ezdxf.units.IN),
        {"quantity": 10, "material": "mild steel", "thickness": 3, "unit": "inch"},
    ),
    Case(
        "010-kotelo",
        "clear",
        "bends only in the file and the drawing",
        """Hei! Tarjous kotelon pohjasta, määrä 60, kiitos. Tiedot piirustuksessa. -Ville""",
        plate(320, 180, *corners(320, 180, 60, 5), bends=[30, 290]),
        {"quantity": 60},
        {"Osa": "Kotelon pohja", "Materiaali": "EN AW-5754", "Paksuus": "2 mm", "Särmäyksiä": "2"},
        drawing_says={"material": "EN AW-5754", "thickness": 2, "bends": 2},
    ),
    # ---------------------------------------------------------------- printing, clear
    Case(
        "011-spacer",
        "clear",
        "filament named in passing",
        """Hi! Could you print 40 of these spacer rings for us? PETG is fine, black if you have it.

Cheers, Leo""",
        Solid(ring(30, 18), 12),
        {"quantity": 40, "material": "PETG"},
    ),
    Case(
        "012-koukku",
        "clear",
        "an infill the customer asks for",
        """Moikka,

tulostaisitteko 6 kpl tällaisia koukkuja PLA:sta? Täyttöaste 40 %, että kestää.

Kiitos, Elina""",
        Solid(HOOK, 15),
        {"quantity": 6, "material": "PLA", "infill": 40},
    ),
    Case(
        "013-outdoor",
        "clear",
        "an unusual filament that the shop has",
        """Hello, 12 x sensor housing lids in ASA please, they sit outdoors all year.""",
        Solid(drill(box(0, 0, 90, 60), *corners(90, 60, 6, 4)), 4),
        {"quantity": 12, "material": "ASA"},
    ),
    Case(
        "014-iso-osa",
        "clear",
        "fits only the larger desktop printer",
        """Hei, yksi kappale tätä pitkää kiskoa PETG-muovista, kiitos. Terv. Antti""",
        Solid(drill(box(0, 0, 300, 30), (20, 15, 6), (150, 15, 6), (280, 15, 6)), 10),
        {"quantity": 1, "material": "PETG"},
    ),
    Case(
        "015-units-given",
        "clear",
        "an STL in centimetres, stated in the email",
        """Hi,

5 pcs of the attached, in PLA. Note that our CAD exports STL in centimetres.

Maria""",
        Solid(L_PROFILE, 50, scale=0.1),
        {"quantity": 5, "material": "PLA", "unit": "cm"},
    ),
    Case(
        "016-nylon",
        "clear",
        "nylon leads to powder bed printing",
        """Hei,

pyydän tarjousta 150 kpl erästä kiinnikkeitä, materiaali PA12.

Terveisin, Henrik""",
        Solid(L_PROFILE, 25),
        {"quantity": 150, "material": "PA12"},
    ),
    Case(
        "017-mjf",
        "clear",
        "the process is named as well as the material",
        """Hello, please quote 400 clips, MJF in nylon 12. File attached. Regards, Ines""",
        Solid(drill(box(0, 0, 45, 14), (8, 7, 4), (37, 7, 4)), 5),
        {"quantity": 400, "material": "PA12"},
    ),
    Case(
        "018-drawing-material",
        "clear",
        "material only on the drawing",
        """Hi, we need 75 pieces. See drawing for the rest.""",
        Solid(ring(50, 30), 20),
        {"quantity": 75},
        {"Part": "Bushing", "Material": "Polyamide 12 (SLS)", "Scale": "NTS"},
        drawing_says={"material": "Polyamide 12"},
    ),
    Case(
        "019-kokeilu",
        "clear",
        "one test piece now, a series only mentioned",
        """Moi, tarvitaan nyt yksi koekappale nailonista (PA12). Jos toimii, tilataan myöhemmin
ehkä 500 kpl, mutta hinta vain tälle yhdelle. T. Olli""",
        Solid(drill(box(0, 0, 70, 50), (35, 25, 20)), 18),
        {"quantity": 1, "material": "PA12"},
    ),
    Case(
        "020-flexible",
        "clear",
        "a trade name for the material",
        """Hi there, 24 vibration feet in TPU 95A please. Thanks! Sam""",
        Solid(ring(35, 8), 15),
        {"quantity": 24, "material": "TPU 95A"},
    ),
    # ---------------------------------------------------------------- incomplete or contradictory
    Case(
        "021-ei-maaraa",
        "incomplete",
        "no quantity",
        """Hei,

voisitteko antaa hinnan oheiselle levylle? S235, 5 mm.

Terveisin Kaisa""",
        plate(180, 120, *corners(180, 120, 20, 11)),
        {"material": "S235", "thickness": 5},
        expect=["missing:quantity"],
    ),
    Case(
        "022-no-thickness",
        "incomplete",
        "no thickness anywhere, although a drawing exists",
        """Hello, please quote 35 pcs as per attached drawing.""",
        plate(220, 100, (30, 50, 13), (190, 50, 13)),
        {"quantity": 35},
        {"Part": "Base plate", "Material": "EN 1.4301", "Finish": "Deburred"},
        drawing_says={"material": "EN 1.4301"},
        expect=["missing:thickness"],
    ),
    Case(
        "023-paksuus-ristiin",
        "incomplete",
        "email and drawing disagree on thickness",
        """Hei, 80 kpl oheisen piirustuksen mukaan, teräs S235, 4 mm. Terv. Pekka""",
        plate(160, 90, (20, 45, 9), (140, 45, 9)),
        {"quantity": 80, "material": "S235", "thickness": 4},
        {"Osa": "Tukilevy", "Materiaali": "S235", "Paksuus": "3 mm"},
        drawing_says={"material": "S235", "thickness": 3},
        expect=["conflict:thickness"],
    ),
    Case(
        "024-material-conflict",
        "incomplete",
        "email and drawing disagree on material",
        """Hi, 50 pcs please, 2 mm stainless steel. Drawing attached. Joe""",
        plate(150, 150, *corners(150, 150, 20, 8)),
        {"quantity": 50, "material": "stainless steel", "thickness": 2},
        {"Part": "Panel", "Material": "EN AW-5754", "Thickness": "2 mm"},
        drawing_says={"material": "EN AW-5754", "thickness": 2},
        expect=["conflict:material"],
    ),
    Case(
        "025-sarmat-puuttuu",
        "incomplete",
        "the drawing has bends that the DXF lacks",
        """Hei, tarjous 40 kpl, tiedot liitteissä. Terv. Riikka""",
        plate(240, 110, (30, 55, 9), (210, 55, 9)),
        {"quantity": 40},
        {"Osa": "Kulmatuki", "Materiaali": "S235", "Paksuus": "3 mm", "Särmäyksiä": "2 x 90°"},
        drawing_says={"material": "S235", "thickness": 3, "bends": 2},
        expect=["conflict:bends"],
    ),
    Case(
        "026-no-unit",
        "incomplete",
        "a DXF without a unit",
        """Hello, quote for 25 pcs in 3 mm S235 please.""",
        plate(120, 60, (15, 30, 6), (105, 30, 6), units=0),
        {"quantity": 25, "material": "S235", "thickness": 3},
        expect=["missing:unit"],
    ),
    Case(
        "027-avoin",
        "incomplete",
        "an outline that is not closed",
        """Hei, 10 kpl alumiinista (5754), paksuus 3 mm. Kiitos, Timo""",
        plate(200, 100, (100, 50, 30), gap=2),
        {"quantity": 10, "material": "EN AW-5754", "thickness": 3},
        expect=["open-contour"],
    ),
    Case(
        "028-vague-quantity",
        "incomplete",
        "a quantity that is only hinted at",
        """Hi, what would a small batch of these cost? 2 mm aluminium, 5754. Not sure how many yet.""",
        plate(130, 70, (20, 35, 6), (110, 35, 6)),
        {"material": "5754", "thickness": 2},
        expect=["missing:quantity"],
    ),
    Case(
        "029-kaksi-puuttuu",
        "incomplete",
        "two things missing at once",
        """Moi, paljonko maksaisi 100 kpl tällaisia? Tarvitaan mahdollisimman pian. -Jussi""",
        plate(90, 40, (15, 20, 5), (75, 20, 5)),
        {"quantity": 100},
        expect=["missing:material", "missing:thickness"],
    ),
    Case(
        "030-muovi",
        "incomplete",
        "'plastic' is not a material",
        """Hei, tulostatteko 10 kpl tällaisia muovista? Terv. Laura""",
        Solid(drill(box(0, 0, 60, 40), (30, 20, 12)), 8),
        {"quantity": 10},
        expect=["missing:material"],
    ),
    Case(
        "031-tiny-stl",
        "incomplete",
        "an STL that would be 3 mm long, so its unit is unclear",
        """Hello, 20 pcs in PETG please. Regards, Omar""",
        Solid(drill(box(0, 0, 76.2, 50.8), (38.1, 25.4, 12.7)), 12.7, scale=1 / 25.4),
        {"quantity": 20, "material": "PETG"},
        expect=["missing:unit"],
    ),
    Case(
        "032-rikki",
        "incomplete",
        "a model with a hole in its surface",
        """Hei, 30 kpl PA12:sta, malli liitteenä. Terv. Noora""",
        Solid(box(0, 0, 55, 35), 20, broken=True),
        {"quantity": 30, "material": "PA12"},
        expect=["not-watertight"],
    ),
    Case(
        "033-print-conflict",
        "incomplete",
        "quantity differs between email and drawing",
        """Hi, please quote 60 pcs in PLA, drawing attached. Thanks, Eva""",
        Solid(ring(40, 25), 10),
        {"quantity": 60, "material": "PLA"},
        {"Part": "Ring", "Material": "PLA", "Quantity": "16"},
        drawing_says={"material": "PLA", "quantity": 16},
        expect=["conflict:quantity"],
    ),
    # ---------------------------------------------------------------- outside what the shop prices
    Case(
        "034-powder-coat",
        "outside",
        "a coating the price model lacks",
        """Hello, 100 pcs, 2 mm S235, powder coated RAL 9005 matt. Best, Karin""",
        plate(260, 140, *corners(260, 140, 20, 7)),
        {"quantity": 100, "material": "S235", "thickness": 2, "other": "powder coating RAL 9005"},
        expect=["unpriced:other"],
    ),
    Case(
        "035-sovite",
        "outside",
        "a fit that needs machining, found only on the drawing",
        """Hei, 12 kpl piirustuksen mukaan. Terv. Matti""",
        plate(150, 150, (75, 75, 40)),
        {"quantity": 12},
        {"Osa": "Laakerilevy", "Materiaali": "S235", "Paksuus": "10 mm"},
        ["Reikä Ø40 H7, koneistettu", "Yleistoleranssi ISO 2768-m"],
        {"material": "S235", "thickness": 10, "other": "machined hole 40 H7"},
        expect=["unpriced:other"],
    ),
    Case(
        "036-hardox",
        "outside",
        "a steel the shop does not stock",
        """Hi, we need 20 wear plates in Hardox 450, 8 mm. Regards, Nils""",
        plate(300, 100, (50, 50, 22), (250, 50, 22)),
        {"quantity": 20, "material": "Hardox 450", "thickness": 8},
        expect=["material"],
    ),
    Case(
        "037-paksu",
        "outside",
        "thicker than the price list",
        """Hei, tarvitaan 6 kpl pohjalevyjä, S235, 20 mm. Terv. Esa""",
        plate(350, 350, *corners(350, 350, 40, 26)),
        {"quantity": 6, "material": "S235", "thickness": 20},
        expect=["thickness"],
    ),
    Case(
        "038-certificate",
        "outside",
        "a material certificate requested in the last line",
        """Hello,

Please quote 50 pcs, EN 1.4301, 3 mm, per attached DXF.
We also need an EN 10204 3.1 material certificate with the delivery.

Kind regards, Helena""",
        plate(170, 110, *corners(170, 110, 15, 9)),
        {"quantity": 50, "material": "EN 1.4301", "thickness": 3, "other": "3.1 certificate"},
        expect=["unpriced:other"],
    ),
    Case(
        "039-peek",
        "outside",
        "a polymer neither printing process has",
        """Hi, could you print 4 of these in PEEK? They see 200 °C. Thanks, Raj""",
        Solid(ring(45, 20), 15),
        {"quantity": 4, "material": "PEEK"},
        expect=["material"],
    ),
    Case(
        "040-hitsaus",
        "outside",
        "welding on top of a part that could be priced",
        """Hei,

30 kpl levyjä, S235, 5 mm. Jokaiseen hitsataan lisäksi neljä M8-mutteria reikien kohdalle.

Terveisin, Tuomas""",
        plate(200, 200, *corners(200, 200, 30, 10)),
        {"quantity": 30, "material": "S235", "thickness": 5, "other": "weld four M8 nuts"},
        expect=["unpriced:other"],
    ),
]
