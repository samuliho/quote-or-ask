"""The engine explains itself in English. The demo shows the same facts in Finnish and English."""

from __future__ import annotations

import re

from quote_or_ask.core import Issue

Text = dict[str, str]

FIELDS: dict[str, Text] = {
    "quantity": {"fi": "Määrä", "en": "Quantity"},
    "material": {"fi": "Materiaali", "en": "Material"},
    "thickness": {"fi": "Paksuus", "en": "Thickness"},
    "bends": {"fi": "Särmäykset", "en": "Bends"},
    "infill": {"fi": "Täyttöaste", "en": "Infill"},
    "unit": {"fi": "Tiedoston yksikkö", "en": "File unit"},
}
SOURCES: dict[str, Text] = {
    "email": {"fi": "pyynnössä", "en": "the request says"},
    "drawing": {"fi": "piirustuksessa", "en": "the drawing says"},
    "file": {"fi": "tiedostossa", "en": "the file says"},
    "person": {"fi": "vastauksessa", "en": "the answer says"},
}

# Pattern in the engine's words, then the same in both languages. Order matters.
REASONS = [
    (r"\w+ asks for other = (.+), which this process does not price",
     r"Vaatimukselle ”\1” ei ole hintaa hinnastossa.",
     r"The price list has no price for “\1”."),
    (r"no (\S+) mm (.+) in the price list",
     r"Hinnastossa ei ole \1 mm paksuutta materiaalille \2.",
     r"The price list has no \1 mm \2."),
    (r"no (.+) in the price list",
     r"Hinnastossa ei ole materiaalia \1.", r"The price list does not include \1."),
    (r"no (.+) filament in stock",
     r"Varastossa ei ole tulostuslankaa \1.", r"There is no \1 filament in stock."),
    (r"no (.+) powder in the machine",
     r"Koneessa ei ole jauhetta \1.", r"The machine does not run \1 powder."),
    (r"(.+) mm exceeds a sheet",
     r"Osa on \1 mm, eikä se mahdu levylle.", r"The part is \1 mm and does not fit a sheet."),
    (r"(.+) mm does not fit any filament printer",
     r"Osa on \1 mm, eikä se mahdu mihinkään lankatulostimeen.",
     r"The part is \1 mm and does not fit any filament printer."),
    (r"(.+) mm does not fit (.+)",
     r"Osa on \1 mm, eikä se mahdu koneeseen \2.",
     r"The part is \1 mm and does not fit the \2."),
    (r"a (\d+) mm bend is too long",
     r"\1 mm särmäys on liian pitkä.", r"A \1 mm bend is too long."),
    (r"(\d+) line ends in the DXF file meet nothing",
     r"Osan ääriviiva on auki: \1 viivan päätä on irrallaan.",
     r"The outline of the part is open: \1 line ends are loose."),
    (r"the model has holes in its surface.*",
     r"Mallin pinnassa on aukkoja, joten sen tilavuutta ei voi laskea.",
     r"The model has holes in its surface, so its volume cannot be calculated."),
    (r"the DXF file does not state its unit",
     r"Tiedostosta puuttuu mittayksikkö.", r"The file has no unit."),
    (r"the file states no unit and would be (.+) mm long",
     r"Tiedostosta puuttuu mittayksikkö. Millimetreinä osa olisi \1 mm pitkä.",
     r"The file states no unit. In millimetres the part would be \1 mm long."),
    (r".+ is not a readable .+|.+ slicing data that cannot be read",
     r"Tiedosto ei aukea.", r"The file does not open."),
    (r".+ has no contours to cut", r"Tiedostossa ei ole leikattavia ääriviivoja.",
     r"The file has no outlines to cut."),
    (r".+ contains no solid model", r"Tiedostossa ei ole kappaletta.",
     r"The file contains no solid model."),
    (r"the sliced file must hold one plate with copies of one part",
     r"Viipaloidussa tiedostossa saa olla vain yksi alusta ja samaa osaa.",
     r"The sliced file must hold one plate with copies of one part."),
    (r"the sliced file does not state its infill",
     r"Viipaloidusta tiedostosta puuttuu täyttöaste.",
     r"The sliced file does not state its infill."),
    (r"the file is sliced for a filament printer",
     r"Tiedosto on viipaloitu lankatulostimelle.", r"The file is sliced for a filament printer."),
]  # fmt: skip

LABELS: dict[str, Text] = {
    "Material": {"fi": "Materiaali", "en": "Material"},
    "Laser setup": {"fi": "Laserin asetus", "en": "Laser setup"},
    "Laser cutting": {"fi": "Laserleikkaus", "en": "Laser cutting"},
    "Bending setup": {"fi": "Särmäyksen asetus", "en": "Bending setup"},
    "Bending": {"fi": "Särmäys", "en": "Bending"},
    "Handling": {"fi": "Käsittely", "en": "Handling"},
    "Filament": {"fi": "Tulostuslanka", "en": "Filament"},
    "Printing": {"fi": "Tulostus", "en": "Printing"},
    "Plate changes": {"fi": "Alustan vaihdot", "en": "Plate changes"},
    "Finishing": {"fi": "Viimeistely", "en": "Finishing"},
    "Powder": {"fi": "Jauhe", "en": "Powder"},
    "Printing and cooling": {"fi": "Tulostus ja jäähdytys", "en": "Printing and cooling"},
    "Unpacking": {"fi": "Purku", "en": "Unpacking"},
}
BASIS = [
    (r"(\S+) kg per part, (\d+)% of the sheet used", r"\1 kg/osa, levystä käytetään \2 %"),
    (r"(\S+) mm, (\d+) pierces, (\S+) s per part", r"\1 mm, \2 lävistystä, \3 s/osa"),
    (r"(\d+) bends, (\S+) s per part", r"\1 särmäystä, \2 s/osa"),
    (r"(\S+) g per part, estimated from the model", r"\1 g/osa, arvio mallista"),
    (r"(\S+) g per part, from the slicer", r"\1 g/osa, viipalointiohjelmasta"),
    (r"(\S+) h on (.+), estimated from the model", r"\1 h, \2, arvio mallista"),
    (r"(\S+) h on (.+), from the slicer", r"\1 h, \2, viipalointiohjelmasta"),
    (r"(\d+) x up to (\d+) parts", r"\1 × enintään \2 osaa"),
    (r"(\S+) cm3 per part, (\d+)% refresh", r"\1 cm³/osa, jauheesta uusitaan \2 %"),
    (r"(\S+)% of a build on (.+)", r"\1 % ajosta, \2"),
    (r"(\S+) s per part", r"\1 s/osa"),
    (r"(\S+) min", r"\1 min"),
]


def comma(text: str) -> str:
    return re.sub(r"(?<=\d)\.(?=\d)", ",", text)


def basis(text: str) -> Text:
    for pattern, finnish in BASIS:
        if match := re.fullmatch(pattern, text):
            english = text.replace("cm3", "cm³").replace(" x ", " × ")
            return {"fi": comma(match.expand(finnish)), "en": english}
    raise ValueError(f"no Finnish for {text!r}")


def reason(issue: Issue) -> Text:
    kind, _, field = issue.code.partition(":")
    if kind == "conflict":
        said = [
            (SOURCES[source], value)
            for source, value in re.findall(r"(\w+) says (.+?)(?=, \w+ says |$)", issue.reason)
        ]
        name = FIELDS[field]
        return {
            "fi": f"{name['fi']}: " + ", ".join(f"{s['fi']} {comma(v)}" for s, v in said) + ".",
            "en": f"{name['en']}: " + ", ".join(f"{s['en']} {v}" for s, v in said) + ".",
        }
    if issue.reason.endswith("is not stated"):
        return {
            "fi": f"{FIELDS[field]['fi']} puuttuu.",
            "en": f"{FIELDS[field]['en']} is missing.",
        }
    if kind == "invalid":
        name = FIELDS[field]
        return {
            "fi": f"{name['fi']} ei ole kelvollinen arvo.",
            "en": f"{name['en']} is not a valid value.",
        }
    if kind == "unpriced" and field in FIELDS:  # such as an infill for a powder bed part
        name = FIELDS[field]
        return {
            "fi": f"{name['fi']} ei kuulu tämän valmistustavan hinnastoon.",
            "en": f"{name['en']} is not part of this process's price list.",
        }
    for pattern, finnish, english in REASONS:
        if match := re.fullmatch(pattern, issue.reason):
            return {
                "fi": match.expand(finnish).replace(" x ", " × "),
                "en": match.expand(english).replace(" x ", " × "),
            }
    raise ValueError(f"no Finnish for {issue.reason!r}")
