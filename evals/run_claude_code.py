"""Runs the cases through Claude Code and scores the answers.

    uv run --all-extras python -m evals.run_claude_code --cases 001 023 034

It uses the Claude Code login of the person who runs it. Results are appended to a file after every
case, so a run that stops can be continued with the same command.

Two systems can be compared:
  mcp     the assistant reads the request and calls this project's MCP server
  prompt  the same assistant gets the rates, the pricing method and the measured part, but no tool
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from threading import Event, Lock
from typing import Any

import yaml

from quote_or_ask.core import Decision
from quote_or_ask.geometry.dxf import measure_dxf
from quote_or_ask.geometry.mesh import measure_mesh
from quote_or_ask.shop import Shop, load_shop

from .score import Answer, Result, inputs, load_key, report, score

ROOT = Path(__file__).parents[1]
SHOP = ROOT / "shops/example.yaml"
DEV = ROOT / "evals/dev"
METHOD = ROOT / "evals/pricing-method.md"
SERVER = "quote-or-ask"

FIELDS = ["quantity", "material", "thickness", "bends", "infill", "unit", "file", "other"]
ANSWER: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["decision", "process", "unit_price_eur", "values", "questions", "reason"],
    "properties": {
        "decision": {"enum": ["quote", "ask", "refer"]},
        "process": {"enum": ["sheet_metal", "fdm", "powder_bed", None]},
        "unit_price_eur": {"type": ["number", "null"]},
        "values": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["field", "value"],
                "properties": {"field": {"enum": FIELDS}, "value": {"type": ["string", "number"]}},
            },
        },
        "questions": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["about", "question"],
                "properties": {"about": {"enum": FIELDS}, "question": {"type": "string"}},
            },
        },
        "reason": {"type": "string"},
    },
}

ROLE = "You handle incoming requests for quotation in the office of a small manufacturing shop."
TASK = """\
A customer has sent the request in this folder: {files}.

Decide one of three things: "quote" with a unit price in euros without VAT, "ask" when the customer
must answer something first, or "refer" when a colleague has to look at it because the shop has no
price for it. A wrong price costs the shop more than a question.

{how}

In your answer, list the values the customer stated, with thickness in mm, and the questions you
would send. Use "file" for a problem with the part file itself."""
HOW = {
    "mcp": (
        "The part file {part} is in the shop's shared folder. Use the quote-or-ask tools for the "
        "decision and the price."
    ),
    "prompt": (
        "part.yaml holds what was measured from the part file {part}, shop.yaml the shop's rates "
        "and pricing.md how the shop prices a part. Work out the price from them."
    ),
}


def prepare(case: Path, folder: Path, system: str) -> tuple[Path, str]:
    """Copies only what the system may read, under names that do not give the answer away."""
    desk, shared = folder / "request", folder / "parts"
    desk.mkdir()
    shared.mkdir()
    part = next(f for f in inputs(case) if f.stem == "part")
    for file in inputs(case):
        shutil.copy(file, shared if file == part else desk)
    if system == "prompt":
        measured = measure_dxf(part) if part.suffix == ".dxf" else measure_mesh(part)
        facts = json.loads(json.dumps(asdict(measured)))
        (desk / "part.yaml").write_text(yaml.safe_dump(facts), encoding="utf-8")
        shutil.copy(SHOP, desk / "shop.yaml")
        shutil.copy(METHOD, desk / "pricing.md")
    files = ", ".join(sorted(f.name for f in desk.iterdir()))
    how = HOW[system].format(part=part.name)
    return desk, TASK.format(files=files, how=how)


def command(claude: str, prompt: str, shared: Path, args: argparse.Namespace) -> list[str]:
    server = {
        "command": sys.executable,
        "args": ["-m", "quote_or_ask.mcp_server", "--shop", str(SHOP), "--files", str(shared)],
    }
    servers = {SERVER: server} if args.system == "mcp" else {}
    allowed = ["Read", *([f"mcp__{SERVER}"] if servers else [])]
    # fmt: off
    return [
        claude, "-p", prompt,
        "--model", args.model, "--effort", args.effort,
        "--system-prompt", ROLE,
        "--output-format", "json", "--json-schema", json.dumps(ANSWER),
        "--restricted", "--strict-mcp-config", "--mcp-config", json.dumps({"mcpServers": servers}),
        "--tools", "Read", "--allowed-tools", ",".join(allowed),
        "--permission-prompts", "none", "--no-session-persistence",
    ]
    # fmt: on


class RunFailed(RuntimeError):
    """Claude Code gave no usable answer, for example because a usage limit was reached."""


def ask_claude(case: Path, args: argparse.Namespace) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="rfq-") as name:
        folder = Path(name).resolve()
        desk, prompt = prepare(case, folder, args.system)
        # An API key in the environment would be billed instead of the login.
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY" or args.api_key}
        try:
            done = subprocess.run(
                command(args.claude, prompt, folder / "parts", args),
                cwd=desk,
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=args.timeout,
            )
        except subprocess.TimeoutExpired:
            raise RunFailed(f"no answer in {args.timeout} s") from None
    try:
        reply: dict[str, Any] = json.loads(done.stdout)
    except ValueError:
        raise RunFailed((done.stderr or done.stdout).strip()[-500:]) from None
    if reply.get("is_error") or not isinstance(reply.get("structured_output"), dict):
        raise RunFailed(str(reply.get("result") or reply.get("subtype"))[:500])
    return reply


def to_answer(data: dict[str, Any]) -> Answer:
    return Answer(
        decision=Decision(data["decision"]),
        unit_price=data["unit_price_eur"],
        process=data["process"],
        values={v["field"]: v["value"] for v in data["values"]},
        asked_about={q["about"] for q in data["questions"]},
    )


def record(
    case: Path, attempt: int, reply: dict[str, Any], shop: Shop, setup: str
) -> dict[str, Any]:
    result = score(load_key(case), to_answer(reply["structured_output"]), shop)
    return {
        "setup": setup,
        "attempt": attempt,
        "result": asdict(result),
        "answer": reply["structured_output"],
        "seconds": round(reply.get("duration_ms", 0) / 1000, 1),
        "turns": reply.get("num_turns"),
        "list_price_usd": reply.get("total_cost_usd"),
        "usage": reply.get("modelUsage"),
    }


def read_rows(path: Path, setup: str) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return [r for r in rows if r["setup"] == setup]


def summary(rows: list[dict[str, Any]]) -> str:
    results = [Result(**r["result"]) for r in rows]
    wrong = [
        f"- {r.case}: decision {row['answer']['decision']}, "
        f"values {r.fields_ok} of {r.fields_total}, price {r.price_ok}, question {r.question_ok}"
        for r, row in zip(results, rows, strict=True)
        if not r.decision_ok
        or r.fields_ok < r.fields_total
        or r.price_ok is False
        or r.question_ok is False
    ]
    dollars = sum(r["list_price_usd"] or 0 for r in rows)
    seconds = sum(r["seconds"] for r in rows)
    return "\n".join(
        [
            report(results),
            "",
            f"{len(rows)} runs, {seconds / len(rows):.0f} s and ${dollars / len(rows):.3f} each "
            f"at API list price, ${dollars:.2f} in all.",
            *(["", "Not fully right:", *wrong] if wrong else []),
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0] if __doc__ else "")
    parser.add_argument("--cases", nargs="*", default=[], help="numbers, such as 001; default all")
    parser.add_argument("--system", choices=["mcp", "prompt"], default="mcp")
    parser.add_argument("--model", default="claude-opus-5-6")
    parser.add_argument("--effort", default="medium")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--parallel", type=int, default=3)
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--claude", default="claude", help="the Claude Code command")
    parser.add_argument("--api-key", action="store_true", help="use ANTHROPIC_API_KEY if set")
    parser.add_argument("--out", type=Path, default=ROOT / "evals/results/runs.jsonl")
    args = parser.parse_args(argv)

    cases = [c for c in sorted(DEV.iterdir()) if not args.cases or c.name[:3] in args.cases]
    if not cases:
        parser.error("no such case")
    setup = f"{args.system} {args.model} {args.effort}"
    done = {(r["result"]["case"], r["attempt"]) for r in read_rows(args.out, setup)}
    todo = [(c, n) for n in range(1, args.repeat + 1) for c in cases if (c.name, n) not in done]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    shop, lock, stop = load_shop(SHOP), Lock(), Event()
    failures: list[str] = []

    def one(job: tuple[Path, int]) -> None:
        case, attempt = job
        if stop.is_set():
            return
        try:
            row = record(case, attempt, ask_claude(case, args), shop, setup)
        except RunFailed as error:
            with lock:
                failures.append(f"{case.name}: {error}")
                print(f"FAILED {case.name}: {error}", file=sys.stderr, flush=True)
            if len(failures) >= 3:  # most likely a usage limit or a login problem
                stop.set()
            return
        with lock:
            with args.out.open("a", encoding="utf-8") as file:
                file.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(f"{case.name}: {row['answer']['decision']}, {row['seconds']} s", flush=True)

    with ThreadPoolExecutor(args.parallel) as pool:
        list(pool.map(one, todo))
    wanted = {c.name for c in cases}
    rows = [r for r in read_rows(args.out, setup) if r["result"]["case"] in wanted]
    if rows:
        print(f"\n{setup}\n\n{summary(rows)}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
