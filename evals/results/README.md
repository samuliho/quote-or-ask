# Results

## 2026-12-29, development cases, with the MCP server

Claude Code 2.1.358, `claude-opus-5-6`, medium effort, one run per case, commit `0c11789`.

| Measure | Result |
| --- | --- |
| Priced when it should not have | 0 of 20 |
| Stopped a clear request | 0 of 20 |
| Right decision | 39 of 40 |
| Asked the right question | 13 of 13 |
| Values read correctly | 102 of 102 |
| Price within 5 % | 20 of 20 |

A case took 9 s and cost $0.045 on average at API list price.

**Do not read this as accuracy on real requests.** A language model wrote these cases and their
answer keys, and the emails are tidier than real ones. Each case ran once, so the variation between
runs is unknown. The held-out cases, with emails written by a person, are not made yet.

### The wrong decision

`022-no-thickness`: the drawing has no thickness and says "Deburred". The assistant asked for the
thickness, which is right, but referred the request to a colleague because the shop has no price for
deburring. The answer key treats deburring as normal work.

### What it shows about the tool

The shop has no way to say which demands its base price covers, so the assistant has to guess. In
`008-general-tolerance` the server first answered "refer" because of "Break sharp edges" and a
general tolerance. The assistant decided that these were standard notes and priced the part without
them. The same kind of note stopped `022`. The shop's price file should list the work that is
included.
