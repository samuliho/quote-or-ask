"""An MCP server, so that an assistant a company already uses can ask for a price.

The server never sees a mailbox. The assistant reads one request with the access it already has and
passes on what the request says. The server checks that, measures the file and applies the rules.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import tempfile
import zipfile
from pathlib import Path
from typing import Annotated, Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

from .core import Claim, Outcome, Process, Request, Source
from .engine import QUANTITY, decide, evaluate_all
from .shop import Shop, installed_processes, load_shop

MAX_FILE = 5_000_000  # bytes, sent in the call
MAX_SHARED = 50_000_000  # bytes, read from the shared folder
MAX_UNPACKED = 100_000_000
SUFFIXES = {".dxf", ".stl", ".3mf"}

INSTRUCTIONS = """\
Prices one manufacturing request for this shop, or says what to ask the customer.

Call list_processes once to see which values matter. Then call price_request with every value the
customer states, each with the exact words it came from. When the email and the drawing disagree,
pass both statements. Do not choose between them, and do not fill in a value nobody stated.
Pass any demand that has no field, such as a coating or a certificate, as the field "other".

If the decision is "ask", offer the questions to the user as a draft reply. If it is "refer", say
why. Never estimate a price yourself.
"""


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Statement(Strict):
    """One value that the customer gave."""

    field: str = Field(description="A field from list_processes, or 'other' for any other demand")
    value: str | int | float
    source: Literal["email", "drawing"]
    quote: str = Field(min_length=1, description="The customer's exact words, copied unchanged")


class Confirmation(Strict):
    """A value that settles a disagreement."""

    field: str
    value: str | int | float


class PartFile(Strict):
    """Give only the name for a file in the shop's shared folder. Otherwise include the content."""

    name: str = Field(description="File name with its ending: .dxf, .stl or .3mf")
    text: str | None = Field(default=None, description="The content of a text file, such as DXF")
    base64: str | None = Field(default=None, description="The content of a binary file")


class FieldInfo(Strict):
    name: str
    question: str
    default: str | None


class ProcessInfo(Strict):
    id: str
    name: str
    fields: list[FieldInfo]


class Problem(Strict):
    reason: str
    question_en: str | None
    question_fi: str | None


class Offer(Strict):
    process: str
    quantity: int
    unit_price_eur: float
    total_eur: float
    range_eur: tuple[float, float]
    assumptions: list[str]
    cost_lines: list[str]


class Reply(Strict):
    decision: Literal["quote", "ask", "refer"]
    offers: list[Offer]
    problems: list[Problem]


def build_server(shop: Shop, shared: Path | None = None) -> MCPServer[Any]:
    """`shared` is a folder whose files may be named instead of sent. Copying a large model through
    a chat is slow and can damage it, so this is the better way when both sides see the folder."""
    server: MCPServer[Any] = MCPServer(name="quote-or-ask", instructions=INSTRUCTIONS)
    processes = [p for p in installed_processes() if p.id in shop.processes]
    read_only = ToolAnnotations(read_only_hint=True, open_world_hint=False)

    @server.tool(annotations=read_only)
    def list_processes() -> list[ProcessInfo]:
        """What this shop can price and which values each process needs."""
        return [_describe(p, shop) for p in processes]

    @server.tool(annotations=read_only)
    def price_request(
        email_text: Annotated[str, Field(description="The text of this one request, unchanged")],
        statements: list[Statement],
        file: PartFile,
        process: Annotated[
            str | None, Field(description="A process id, only if the customer names the process")
        ] = None,
        confirmed_by_user: Annotated[
            list[Confirmation] | None,
            Field(description="Only values the user typed in this chat to settle a disagreement"),
        ] = None,
    ) -> Reply:
        """Prices the request, or returns the questions that must be answered first."""
        if process is not None and process not in {p.id for p in processes}:
            raise ToolError(f"Unknown process {process!r}. Use an id from list_processes.")
        _check_quotes(email_text, statements)
        claims = [Claim(**s.model_dump()) for s in statements]
        claims += [Claim(**c.model_dump(), source=Source.PERSON) for c in confirmed_by_user or []]
        with tempfile.TemporaryDirectory() as folder:
            path = _shared(file, shared) or _save(file, Path(folder))
            request = Request(claims=claims, files=[path], process=process)
            return _reply(evaluate_all(request, processes, shop))

    return server


def _describe(process: Process, shop: Shop) -> ProcessInfo:
    specs = [QUANTITY, *process.fields(shop.config_for(process))]
    return ProcessInfo(
        id=process.id,
        name=process.name,
        fields=[
            FieldInfo(
                name=s.name,
                question=s.question["en"],
                default=None if s.default is None else str(s.default),
            )
            for s in specs
        ],
    )


def _check_quotes(email_text: str, statements: list[Statement]) -> None:
    """A value from the email must rest on words that are in the email."""
    text = _plain(email_text)
    for s in statements:
        if s.source == "email" and _plain(s.quote) not in text:
            raise ToolError(
                f"{s.field}: the words {s.quote!r} are not in email_text. Copy the customer's "
                "exact words, or leave the statement out if the customer did not say it."
            )


def _plain(text: str) -> str:
    return " ".join(text.split()).casefold()


def _shared(file: PartFile, folder: Path | None) -> Path | None:
    if folder is None or file.text is not None or file.base64 is not None:
        return None
    files = {
        f.name: f
        for f in folder.iterdir()
        if f.suffix.lower() in SUFFIXES and f.is_file() and not f.is_symlink()
    }
    if file.name not in files:
        names = ", ".join(sorted(files)[:50]) or "none"
        raise ToolError(f"{file.name!r} is not in the shared folder. Files there: {names}.")
    path = files[file.name]
    if path.stat().st_size > MAX_SHARED:
        raise ToolError(f"The file is larger than {MAX_SHARED // 1_000_000} MB.")
    _check_archive(path)
    return path


def _save(file: PartFile, folder: Path) -> Path:
    suffix = Path(file.name).suffix.lower()
    if suffix not in SUFFIXES:
        raise ToolError(f"Cannot read {file.name!r}. Send a .dxf, .stl or .3mf file.")
    if (file.text is None) == (file.base64 is None):
        raise ToolError("Give the file's content in either text or base64.")
    if file.text is not None:
        data = file.text.encode("utf-8")
    else:
        try:
            data = base64.b64decode(file.base64 or "", validate=True)
        except (binascii.Error, ValueError):
            raise ToolError("The base64 content is damaged.") from None
    if len(data) > MAX_FILE:
        raise ToolError(f"The file is larger than {MAX_FILE // 1_000_000} MB.")
    path = folder / f"part{suffix}"  # the sender's name is never used as a path
    path.write_bytes(data)
    _check_archive(path)
    return path


def _check_archive(path: Path) -> None:
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            if sum(i.file_size for i in archive.infolist()) > MAX_UNPACKED:
                raise ToolError("The 3MF file unpacks to more than this server accepts.")


def _reply(outcomes: list[Outcome]) -> Reply:
    decision = decide(outcomes)
    offers = [
        Offer(
            process=o.process,
            quantity=o.price.quantity,
            unit_price_eur=o.price.unit,
            total_eur=o.price.total,
            range_eur=(o.price.total_low, o.price.total_high),
            assumptions=[
                f"{c.field} = {c.value}"
                for c in o.used
                if c.source is Source.SHOP_DEFAULT and c.field != "unit"
            ],
            cost_lines=[f"{x.label}: {x.expected:.2f} EUR ({x.basis})" for x in o.lines],
        )
        for o in outcomes
        if o.price
    ]
    problems: dict[str, Problem] = {}
    if not offers:
        for o in outcomes:
            if o.decision is not decision:
                continue  # another process cannot make the part, but this one can still be asked
            for i in o.issues:
                problems.setdefault(
                    i.reason,
                    Problem(
                        reason=i.reason,
                        question_en=i.question.get("en"),
                        question_fi=i.question.get("fi"),
                    ),
                )
    if not outcomes:
        problems["none"] = Problem(
            reason="no process in this shop reads this file", question_en=None, question_fi=None
        )
    return Reply(decision=decision.value, offers=offers, problems=list(problems.values()))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="quote-or-ask-mcp", description=__doc__)
    parser.add_argument("--shop", type=Path, required=True)
    parser.add_argument("--files", type=Path, help="folder of parts that may be named, not sent")
    args = parser.parse_args(argv)
    if args.files and not args.files.is_dir():
        parser.error(f"no such folder: {args.files}")
    build_server(load_shop(args.shop), args.files).run("stdio")


if __name__ == "__main__":
    main()
