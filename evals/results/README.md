# Results

## 2026-12-29, development cases, with and without the tool

Claude Code 2.1.358, `claude-opus-5-6`, medium effort, one run per case. With the tool the assistant
used the MCP server (commit `0c89b0a`). Without it the assistant got the measured part, the rates and
the [pricing method](../pricing-method.md) as files and did the arithmetic itself (commit `1f165c0`).

| Measure | With the tool | Without |
| --- | --- | --- |
| Priced when it should not have | 0 of 20 | 0 of 20 |
| Stopped a clear request | 0 of 20 | 0 of 20 |
| Right decision | 39 of 40 | 40 of 40 |
| Asked the right question | 13 of 13 | 13 of 13 |
| Values read correctly | 102 of 102 | 102 of 102 |
| Price within 5 % | 20 of 20 | 20 of 20 |
| Time per case | 9 s | 9 s |
| API list price per case | $0.045 | $0.064 |

**On these cases the tool did not make the assistant more accurate.** Without it, all 20 prices were
the same to the cent, and the assistant's written reasons show the intermediate sums. The tool cut
the list price by 30 %.

Both systems relied on this project's code to measure the part file, and on a written pricing method.
The comparison does not show what an assistant does with only an email and a DXF file. It also does
not measure whether the same request gets the same price every time.

**Do not read these numbers as accuracy on real requests.** A language model wrote the cases and
their answer keys, and the emails are tidier than real ones. Both systems are close to the maximum,
so the set is too easy to tell them apart. Each case ran once, and one case of difference can be
chance. The held-out cases, with emails written by a person, are not made yet.

### The wrong decision, with the tool

`022-no-thickness`: the drawing has no thickness and says "Deburred". The assistant asked for the
thickness, which is right, but referred the request to a colleague because the shop has no price for
deburring. The answer key treats deburring as normal work.

### What it shows about the tool

The shop has no way to say which demands its base price covers, so the assistant has to guess. In
`008-general-tolerance` the server first answered "refer" because of "Break sharp edges" and a
general tolerance. The assistant decided that these were standard notes and priced the part without
them. The same kind of note stopped `022`. The shop's price file should list the work that is
included.
