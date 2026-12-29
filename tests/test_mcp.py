"""Talks to the server the way an assistant does: a separate process and the MCP protocol."""

import asyncio
import base64
import sys

import pytest
import yaml
from conftest import ROOT
from mcp import Client, StdioServerParameters

from evals.score import load_key, reference
from quote_or_ask.mcp_server import build_server

SHOP = ROOT / "shops/example.yaml"
DEV = ROOT / "evals/dev"
EMAIL = "Hei, 50 kpl oheista kannaketta, S235, paksuus 3 mm. Jari"


def packed(path):
    if path.suffix == ".dxf":
        return {"name": path.name, "text": path.read_text(encoding="utf-8")}
    return {"name": path.name, "base64": base64.b64encode(path.read_bytes()).decode()}


def said(field, value, quote, source="email"):
    return {"field": field, "value": value, "source": source, "quote": quote}


def order(**change):
    return {
        "email_text": EMAIL,
        "statements": [
            said("quantity", 50, "50 kpl"),
            said("material", "S235", "S235"),
            said("thickness", 3, "paksuus  3 MM"),  # spacing and case do not matter
        ],
        "file": packed(ROOT / "examples/bracket.dxf"),
        **change,
    }


@pytest.fixture
def call(shop):
    """Calls the server in this process, which is quicker than starting one per test."""

    def _call(tool, arguments, shared=None):
        async def go():
            async with Client(build_server(shop, shared)) as client:
                return await client.call_tool(tool, arguments)

        return asyncio.run(go())

    return _call


def test_every_development_case_over_a_real_connection(shop):
    async def go():
        command = StdioServerParameters(
            command=sys.executable, args=["-m", "quote_or_ask.mcp_server", "--shop", str(SHOP)]
        )
        async with Client(command) as client:
            tools = {t.name for t in (await client.list_tools()).tools}
            assert tools == {"list_processes", "price_request"}
            for folder in sorted(DEV.iterdir()):
                key = load_key(folder)
                email = (folder / "email.txt").read_text(encoding="utf-8")
                answer = yaml.safe_load((folder / "answer.yaml").read_text(encoding="utf-8"))
                result = await client.call_tool(
                    "price_request",
                    {
                        "email_text": email,
                        "statements": [{**c, "quote": email} for c in answer["claims"]],
                        "file": packed(next(folder.glob("part.*"))),
                    },
                )
                assert not result.is_error, (folder.name, result.content)
                reply = result.structured_content
                assert reply["decision"] == key.decision, folder.name
                prices = [o.price.unit for o in reference(key, shop) if o.price]
                assert [o["unit_price_eur"] for o in reply["offers"]] == prices, folder.name
                assert bool(reply["problems"]) == (not prices), folder.name

    asyncio.run(go())


def test_words_that_are_not_in_the_email_are_rejected(call):
    invented = [*order()["statements"][:2], said("thickness", 4, "4 mm")]
    result = call("price_request", order(statements=invented))
    assert result.is_error
    assert "4 mm" in result.content[0].text


def test_a_disagreement_is_settled_only_by_the_user(call):
    both = [*order()["statements"], said("thickness", 4, "t=4", source="drawing")]
    assert call("price_request", order(statements=both)).structured_content["decision"] == "ask"
    settled = order(statements=both, confirmed_by_user=[{"field": "thickness", "value": 4}])
    assert call("price_request", settled).structured_content["decision"] == "quote"


@pytest.mark.parametrize("source", ["person", "file", "shop default"])
def test_an_assistant_cannot_claim_another_source(call, source):
    statements = [said("quantity", 50, "50 kpl", source=source)]
    assert call("price_request", order(statements=statements)).is_error


@pytest.mark.parametrize(
    "file",
    [
        {"name": "part.exe", "text": "x"},
        {"name": "part.dxf"},
        {"name": "part.dxf", "text": "x", "base64": "eA=="},
        {"name": "part.stl", "base64": "not base64!"},
        {"name": "part.dxf", "text": "x" * 5_000_001},
    ],
    ids=["type", "empty", "both", "damaged", "large"],
)
def test_unusable_files_are_explained(call, file):
    result = call("price_request", order(file=file))
    assert result.is_error
    assert "Unexpected" not in result.content[0].text


def test_a_path_in_the_file_name_is_harmless(call):
    file = {**packed(ROOT / "examples/bracket.dxf"), "name": "../../../tmp/evil.dxf"}
    assert call("price_request", order(file=file)).structured_content["decision"] == "quote"


def test_a_shared_folder_file_is_named_instead_of_sent(call, tmp_path):
    (tmp_path / "in").mkdir()
    shared = tmp_path / "in"
    (shared / "bracket.dxf").write_bytes((ROOT / "examples/bracket.dxf").read_bytes())
    (tmp_path / "secret.dxf").write_text("x")
    (shared / "link.dxf").symlink_to(tmp_path / "secret.dxf")

    result = call("price_request", order(file={"name": "bracket.dxf"}), shared)
    assert result.structured_content["decision"] == "quote"
    for name in ("../secret.dxf", str(tmp_path / "secret.dxf"), "link.dxf", "other.dxf"):
        result = call("price_request", order(file={"name": name}), shared)
        assert result.is_error
        assert "Files there: bracket.dxf." in result.content[0].text


def test_unknown_process(call):
    assert call("price_request", order(process="casting")).is_error


def test_processes_are_described(call):
    result = call("list_processes", {}).structured_content["result"]
    assert {p["id"] for p in result} == {"sheet_metal", "fdm", "powder_bed"}
    assert all(p["fields"][0]["name"] == "quantity" for p in result)
