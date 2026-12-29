# quote-or-ask

Prices a manufacturing request, or says exactly what is missing.

A misread quantity or thickness costs a shop more than one extra question to the customer. This
project is about that decision: **quote** when the sources agree, **ask** when something is missing
or contradictory, and **refer** to a person when the shop has no price for the job.

> **Status: early.** The pricing core, three processes, an MCP server and 40 evaluation cases work.
> On these cases Claude decided right in 39 of 40 with the tool and in 40 of 40 without it, so the
> cases are too easy to show what the tool is worth. See the [results](evals/results/README.md).

## Demo

**[quote-or-ask.samulihokkanen.fi](https://quote-or-ask.samulihokkanen.fi)** shows nine made-up
requests, and prices your own DXF, STL or 3MF file. Take a value out of a request and the price turns
into a question. The page uses no language model: the values in the messages were marked in advance.
To run it on your own computer: `uv run python -m demo.serve`.

## Try it

Needs [uv](https://docs.astral.sh/uv/).

```
uv sync
uv run quote-or-ask examples/bracket.yaml --shop shops/example.yaml
```

```
QUOTE  Laser cut and bent sheet metal
  Material                   56.52  0.71 kg per part, 75% of the sheet used
  Laser setup                20.00  10 min
  Laser cutting              20.68  826 mm, 5 pierces, 12.4 s per part
  Bending setup              23.33  20 min
  Bending                    29.17  2 bends, 30 s per part
  Handling                   13.89  20 s per part
  Cost                      163.59
  Price                     196.50  50 x 3.93 EUR
  Range                     176.83 to 215.78
```

`examples/conflict.yaml` is the same part, but the email says 4 mm, the drawing says 3 mm and nobody
gives a quantity. It gets questions instead of a price (`--language fi` for Finnish):

```
ASK  Laser cut and bent sheet metal
  - quantity is not stated
    How many pieces do you need?
  - thickness: email says 4, drawing says 3
    What is the sheet thickness in mm?
```

## How it works

1. A request is a list of **claims**: a field, a value and who said it. Claims from different sources
   are never merged silently.
2. A **process** measures the files. What it measures becomes a claim too, so a bend count in an
   email is compared with the bend lines in the DXF file.
3. **Rules** compare the claims. Missing, impossible or conflicting values stop the pricing. So does
   a requirement that the process has no price for, such as a coating.
4. **Plain code** calculates the cost from the shop's own rates. The same input always gives the
   same price, and every line shows what it is based on.

## Use it from an assistant (MCP)

The tool does not need access to a mailbox. An assistant that the company already uses reads one
request and passes on what it says. The server then measures the file and applies the rules.

```
uv sync --extra mcp
uv run quote-or-ask-mcp --shop shops/example.yaml --files path/to/parts
```

For Claude Desktop, add this to the MCP servers in its configuration file:

```json
{
  "mcpServers": {
    "quote-or-ask": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/quote-or-ask", "--extra", "mcp",
               "quote-or-ask-mcp", "--shop", "shops/example.yaml", "--files", "/path/to/parts"]
    }
  }
}
```

What the server does not leave to the assistant:

- Every value from an email must come with the customer's exact words. Words that are not in the
  email are rejected.
- The assistant may report what the email and the drawing say, but not settle a disagreement. Only a
  value marked as confirmed by the user does that. The server cannot see who typed it, so review the
  call before you approve it.
- Values from a drawing are not checked against the drawing yet.

The server runs locally over stdio. Microsoft 365 Copilot and Gemini Enterprise need a hosted server
with sign-in, which is not built.

`--files` is a folder of parts that the assistant may name instead of sending. A small DXF also fits
in the call itself. MCP's own [file transfer](https://blog.modelcontextprotocol.io/posts/exploring-file-uploads-and-downloads-in-mcp/)
is still a draft.

## Processes

| Process | Reads | Priced by |
| --- | --- | --- |
| `sheet_metal` | DXF flat pattern | cut length, pierces, bends, sheet area, setups |
| `fdm`, desktop filament printers such as Bambu Lab | STL, 3MF, sliced 3MF | plates, machine time, filament, failed prints |
| `powder_bed`, industrial MJF and SLS | STL, 3MF | share of a shared build chamber, powder, cooling |

If a request does not name a process, every process that reads the file answers. A process is one
class found through a Python entry point, so new ones can live in their own package:
[docs/adding-a-process.md](docs/adding-a-process.md).

## Evaluation

[evals/](evals/README.md) holds 40 made-up requests with an answer key: 20 that should get a price,
13 that should get a question and 7 that should go to a person. The measure that matters most is how
often a system gives a price when it should not. 20 more cases are planned as a held-out test.

## Known limits

- All rates in `shops/example.yaml` are invented. Nothing has been checked against a real shop's
  quotes.
- Bending time is hard to predict. Published models miss it by [about 44 %](https://arxiv.org/pdf/2605.12266),
  so the range for bending is wide on purpose.
- Print time for an unsliced model is an estimate from volume and surface. A file sliced in Bambu
  Studio is better, because the slicer's own time and weight are used. That reader is tested only with
  files built for the tests, not with a real export.
- Sheets are not nested. The share of a sheet that becomes parts is a fixed rate.
- Wall thickness, overhangs and tolerances of printed parts are not checked.
- One request holds one part.

## Development

```
uv sync --all-extras
uv run pytest && uv run mypy && uv run ruff check .
```

Expected prices in `tests/test_prices.py` are worked out by hand in comments next to each test.

Apache 2.0.
