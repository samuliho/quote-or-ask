"""The demo page's data and its server call."""

import base64
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest
import yaml
from conftest import ROOT

from api.price import handler
from demo.build import data
from demo.service import BadRequest, basis, file_of, marked, price, reason, requests
from quote_or_ask.core import Issue, IssueKind

DEV = ROOT / "evals/dev"


def own(path, process, **values):
    content = base64.b64encode(path.read_bytes()).decode()
    return {"process": process, "name": path.name, "data": content, "values": values}


def test_the_page_holds_the_answers_that_the_engine_gives_now():
    """Fails when a rate, a request or the engine changes: run python -m demo.build."""
    saved = json.loads((ROOT / "demo/site/data.json").read_text(encoding="utf-8"))
    assert saved == json.loads(json.dumps(data()))


def test_each_process_shows_a_price_a_question_and_a_hand_over():
    found = {}
    for name, request in requests().items():
        decision = price({"example": name})["decision"]
        found.setdefault(request["process"], []).append(decision)
    assert set(found) == {"sheet_metal", "fdm", "powder_bed"}
    assert all(sorted(v) == ["ask", "quote", "refer"] for v in found.values())


def test_both_languages_of_a_message_state_the_same_values():
    for name in requests():
        finnish, english = marked(name, "fi"), marked(name, "en")
        assert [c.field for c in finnish] == [c.field for c in english]
        for a, b in zip(finnish, english, strict=True):
            assert a.field == "other" or a.value == b.value


def test_taking_the_thickness_out_turns_the_price_into_a_question():
    fields = [c.field for c in marked("bracket")]
    answer = price({"example": "bracket", "off": [fields.index("thickness")]})
    assert answer["decision"] == "ask"
    assert [p["field"] for p in answer["problems"]] == ["thickness"]
    answered = price(
        {"example": "bracket", "off": [fields.index("thickness")], "answers": {"thickness": "3"}}
    )
    assert answered["price"] == price({"example": "bracket"})["price"]


def test_an_answer_settles_the_disagreement():
    assert price({"example": "vent-cover"})["problems"][0]["options"] == ["2", "3"]
    assert price({"example": "vent-cover", "answers": {"thickness": "3"}})["decision"] == "quote"


def test_the_shown_lines_add_up():
    for name in requests():
        p = price({"example": name})["price"]
        if p and not p["minimum"]:
            total = sum(x["eur"] for x in p["lines"]) * (1 + p["markup"])
            assert total == pytest.approx(p["total"], abs=0.005 * p["quantity"] + 0.05)


@pytest.mark.parametrize("case", sorted(DEV.iterdir()), ids=lambda c: c.name[:3])
def test_every_evaluation_case_can_be_shown(case):
    """The demo must have Finnish and English for every reason and cost line, and agree."""
    key = yaml.safe_load((case / "answer.yaml").read_text(encoding="utf-8"))
    part = next(case.glob("part.*"))
    # The page has one value per field, so a disagreement cannot be entered there.
    values = {c["field"]: c["value"] for c in key["claims"]}
    able = ["sheet_metal"] if part.suffix == ".dxf" else ["fdm", "powder_bed"]
    answers = [price({**own(part, p, **values), "draw": True}) for p in able]
    assert all(a["shape"] for a in answers)
    if not any(str(i).startswith("conflict") for i in key.get("issues", [])):
        found = {a["decision"] for a in answers}
        assert next(d for d in ("quote", "ask", "refer") if d in found) == key["decision"]


def test_every_reason_of_the_checks_has_both_languages():
    reasons = [
        "3000 x 1600 mm exceeds a sheet",
        "300 x 300 x 400 mm does not fit any filament printer",
        "a 3100 mm bend is too long",
        "the file states no unit and would be 3 mm long",
        "part.dxf is not a readable DXF file",
        "part.stl contains no solid model",
        "the sliced file does not state its infill",
        "no 7 mm S235 in the price list",
    ]
    for text in reasons:
        said = reason(Issue(IssueKind.REFER, "x", text))
        assert said["fi"] and said["en"] and said["fi"] != said["en"]
    assert basis("825 mm, 5 pierces, 10.7 s per part")["fi"] == "825 mm, 5 lävistystä, 10,7 s/osa"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"example": "../secret"},
        {"example": ["bracket"]},
        {"process": "sheet_metal", "name": "a.exe", "data": ""},
        {"process": "sheet_metal", "name": "a.dxf", "data": "%%%"},
        {"process": "fdm", "name": "a.dxf", "data": "AAAA"},
        {"process": "sheet_metal", "name": "a.dxf", "data": "A" * 4_000_004},
        {"example": "bracket", "answers": ["x"]},
    ],
)
def test_bad_requests_are_refused(body):
    with pytest.raises(BadRequest):
        price(body)


def test_a_file_that_is_not_a_drawing_gets_a_question():
    body = {"process": "sheet_metal", "name": "a.dxf", "data": base64.b64encode(b"hello").decode()}
    answer = price({**body, "draw": True})
    assert answer["decision"] == "ask"
    assert answer["shape"] is None


def test_the_server_call():
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def post(content):
        url = f"http://127.0.0.1:{server.server_port}/api/price"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, content)) as reply:
                return reply.status, json.load(reply)
        except urllib.error.HTTPError as error:
            return error.code, json.load(error)

    body = own(file_of("flange"), "sheet_metal", quantity=12, material="S235", thickness=8)
    status, answer = post(json.dumps(body).encode())
    assert (status, answer["decision"]) == (200, "quote")
    with urllib.request.urlopen(
        f"http://127.0.0.1:{server.server_port}/api/price?example=bracket"
    ) as r:
        assert json.load(r)["decision"] == "quote"
    assert post(b"not json")[0] == 400
    assert post(b"[1]")[0] == 400
    server.shutdown()
