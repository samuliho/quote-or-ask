"""The runner with a stand-in for Claude Code, so that no test uses a model."""

import json
import sys

import pytest
from conftest import ROOT

from evals import run_claude_code as runner

FAKE = """#!{python}
import json, os, sys, pathlib
args = sys.argv[1:]
log = pathlib.Path({log!r})
seen = {{"args": args, "files": sorted(os.listdir(".")), "cwd": os.getcwd(),
        "shared": sorted(os.listdir("../parts")), "key": os.environ.get("ANTHROPIC_API_KEY")}}
with log.open("a") as f: f.write(json.dumps(seen) + "\\n")
if {fail!r}:
    print(json.dumps({{"is_error": True, "result": "usage limit reached"}})); sys.exit(1)
answer = {{"decision": "quote", "process": "sheet_metal", "unit_price_eur": 3.93, "reason": "",
          "values": [{{"field": "quantity", "value": 50}}], "questions": []}}
print(json.dumps({{"is_error": False, "structured_output": answer, "duration_ms": 2000,
                  "num_turns": 3, "total_cost_usd": 0.1, "modelUsage": {{}}}}))
"""


@pytest.fixture
def fake(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-key")

    def _run(*args, fail=False):
        script, log = tmp_path / "claude", tmp_path / "log.jsonl"
        script.write_text(FAKE.format(python=sys.executable, log=str(log), fail=fail))
        script.chmod(0o755)
        out = tmp_path / "runs.jsonl"
        code = runner.main([*args, "--claude", str(script), "--out", str(out)])
        calls = [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []
        return code, calls, out

    return _run


@pytest.mark.parametrize("system", ["mcp", "prompt"])
def test_the_answer_key_never_reaches_the_model(fake, system):
    code, calls, _ = fake("--cases", "023", "--system", system)
    assert code == 0
    [call] = calls
    extra = ["part.yaml", "pricing.md", "shop.yaml"] if system == "prompt" else []
    assert call["files"] == ["drawing.pdf", "email.txt", *extra]
    assert call["shared"] == ["part.dxf"]
    everything = json.dumps(call)
    assert "answer" not in " ".join(call["files"])
    assert "ristiin" not in everything and "023" not in call["cwd"]
    assert call["key"] is None  # the login is used, not a key that would be billed


def test_a_run_is_scored_and_not_repeated(fake, capsys):
    fake("--cases", "001", "034")
    text = capsys.readouterr().out
    assert "| Priced when it should not have | 1 of 1 |" in text
    assert "| Price within 5 % | 1 of 1 |" in text
    assert "034-powder-coat: decision quote" in text
    _, calls, out = fake("--cases", "001", "034")
    assert len(calls) == 2
    assert len(out.read_text().splitlines()) == 2


def test_it_stops_when_claude_code_keeps_failing(fake):
    code, calls, out = fake("--parallel", "1", fail=True)
    assert code == 1
    assert len(calls) == 3
    assert not out.exists()


def test_measured_parts_for_the_prompt_system_are_plain_data(tmp_path):
    for i, case in enumerate(sorted((ROOT / "evals/dev").iterdir())):
        folder = tmp_path / str(i)
        folder.mkdir()
        desk, prompt = runner.prepare(case, folder, "prompt")
        assert (
            "watertight" in (desk / "part.yaml").read_text()
            or "bends" in prompt + (desk / "part.yaml").read_text()
        )
