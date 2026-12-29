# Adding a process

A process is a class with five methods. The core handles missing and conflicting values, markup,
rounding and the minimum order.

| Method | Answers |
| --- | --- |
| `accepts(files)` | Can this process read any of these files? |
| `fields(config)` | Which values are needed, and what to ask when one is missing? |
| `measure(files, values, config)` | What do the files say? Returns facts, claims and problems. |
| `check(job, config)` | Can this shop make the part? Return a `refer` issue when it cannot. |
| `cost(job, config)` | What does the whole order cost, line by line? |

It also has an `id`, a `name` and a `config_model`: a Pydantic model of the rates it needs from the
shop file. Base it on `quote_or_ask.shop.Strict`, so that a misspelled rate is an error.

`tests/test_plugin.py` holds a complete process in about 25 lines.

Register the class in your own package's `pyproject.toml`:

```toml
[project.entry-points."quote_or_ask.processes"]
engraving = "my_package:Engraving"
```

Then add an `engraving:` section under `processes:` in the shop file.

## Rules to keep

- `cost` returns euros for the whole order, before markup. Put a setup in once, not per part.
- Turn anything measured that a customer could also state into a claim. The core then catches
  disagreements.
- Give a field a `default` only when a wrong guess is cheap. The quote lists defaults as assumptions.
- Never guess inside `cost`. If a value may be unknown, ask in `measure` or refer in `check`.
