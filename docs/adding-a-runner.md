# Adding a runner

A runner connects one parser to `etlatlas bench`. It runs the parser on each case's SQL and returns the result in
one shape that ETLAtlas then scores. The parser needs no changes, and nothing in ETLAtlas is specific to it apart
from its adapter module.

You need:

1. An adapter module in [`src/etlatlas/adapters/`](../src/etlatlas/adapters).
2. One line in `RUNNERS` in [`src/etlatlas/bench.py`](../src/etlatlas/bench.py).
3. The parser's dialect names in [`registry/dialects/`](../registry/dialects), if it has dialects.
4. Optionally, the parser's statement type labels in
   [`registry/statement-types.yaml`](../registry/statement-types.yaml).
5. A test, and the parser added as an optional dependency.

## 1. The adapter module

An adapter is a Python module with these names:

| Name | Required | What it is |
|---|---|---|
| `NAME` | yes | The tool's name. It is the key used in `parser_dialects` and in statement type `maps`. |
| `version()` | yes | The parser's version string. The scoreboard shows it. |
| `run_sql(sql, dialect, catalog, **kw)` | one of these two | Runs one unit and returns a result. |
| `run_many(units, **kw)` | one of these two | Runs all units at once and returns `{unit key: result}`. Use it when start-up is slow or the parser runs in another process. |
| `DIALECT_AWARE` | no | If `True`, units whose dialect has no `parser_dialects.<NAME>` entry are skipped instead of counted as parse failures. |
| `CANONICAL_TYPES` | no | If `True`, your adapter reports ETLAtlas statement type ids (`insert`, `create_view`, ...) itself. |
| `TYPE_TOOL` | no | Use another tool's labels from `statement-types.yaml` (for a fork that shares them). |

`run_sql` gets:
- `sql`, the script text.
- `dialect`, the resolved registry entry (`dialect["parser_dialects"][NAME]` is your parser's name for it, and
  `dialect["lexical"]` is its lexical profile).
- `catalog`, the case's tables and columns, or `None`. `adapters.catalog_tables(catalog)` gives
  `[{catalog, schema, name, kind, columns: [(name, type)]}]` with defaults applied.

A unit for `run_many` is a dict with `key`, `sql`, `dialect_id`, `dialect`, `catalog`, `statements` (expected),
`lineage` (expected), `level` and `lexical`. Use only `key`, `sql`, `dialect` and `catalog`: the expected parts
are there for scoring, and a runner that reads them is not a fair runner.

Both functions return results built with `adapters.result(...)`:

```python
{"ok": bool, "error": str | None,
 "statements": [{"text": ..., "type": ...}] | None,   # L1: statements in order, with your type label
 "tokens": callable(offset, text) -> set[str] | None,  # L2: token classes your parser gives that span
 "tables": [("read" | "write", "schema.table")] | None,            # L3
 "columns": [(from_table, from_col, to_table, to_col)] | None}     # L4
```

Leave a layer as `None` if your parser does not report it. The runner is then not scored on that layer, rather
than scored zero. Set `ok=False` with a short `error` when the parser fails. Return what it did produce anyway:
one bad statement should not hide the lineage of the others.

How failures score:
- **Failed with no output** (`ok=False` and the layer is `None`): everything expected there counts as missed in the
  headline figures. The scoreboard's second view, "scored units only", leaves the unit out.
- **Failed with partial output**: scored on what was returned, in both views.
- **Skipped** (`DIALECT_AWARE` and no `parser_dialects` entry): counted separately, and in neither view.

This applies to L1 split, L3 and L4. Statement type accuracy covers only matched statements, and L2 only units with
tokens. In `bench/results/*.json`, `totals` and each `by_dialect` entry hold the scored-units figures under `split`,
`tables` and `columns`, and the headline figures under `with_failed`. A unit's `no_output` lists the expected items
it lost per layer.

A minimal adapter:

```python
"""mytool runner (L1, L3)."""
from . import result

NAME = "mytool"
DIALECT_AWARE = True


def version() -> str:
    import mytool
    return mytool.__version__


def run_sql(sql, dialect=None, catalog=None, **_):
    import mytool
    try:
        parsed = mytool.parse(sql, dialect=dialect["parser_dialects"][NAME])
    except Exception as e:
        return result(ok=False, error=f"{type(e).__name__}: {str(e)[:200]}")
    return result(statements=[{"text": s.text, "type": s.kind} for s in parsed.statements],
                  tables=[("read", t) for t in parsed.sources] + [("write", t) for t in parsed.targets])
```

[`adapters/sqlglot.py`](../src/etlatlas/adapters/sqlglot.py) is a complete example covering all four layers.

**Heavy or conflicting dependencies.** If the parser needs a package version that clashes with another runner's,
or patches a library on import, run it in a subprocess. [`adapters/flowscope.py`](../src/etlatlas/adapters/flowscope.py)
calls a Node.js script. [`adapters/sqllineage_sqlparse.py`](../src/etlatlas/adapters/sqllineage_sqlparse.py) runs
`python -m` on itself with the units as JSON on stdin.

[`adapters/sqlfluff.py`](../src/etlatlas/adapters/sqlfluff.py), `openlineage_sql.py` and `datahub.py` run a
worker script from `bench/runners/<name>/` through [`adapters/_worker.py`](../src/etlatlas/adapters/_worker.py): the
worker imports only the parser, so it can run in another environment (`ETLATLAS_<RUNNER>_PYTHON`, e.g.
`ETLATLAS_DATAHUB_PYTHON`) when the parser's pins clash with the other runners'.

**Not installed.** If the parser is missing, raise `ImportError` (for example with a top-level import) or
`FileNotFoundError`. `etlatlas bench` then skips the runner instead of failing.

## 2. Register it

Add a line to `RUNNERS` in `bench.py`: the runner name, the adapter module, keyword arguments for it, and the
layers to score.

```python
"mytool": ("mytool", {}, {"L1", "L3"}),
```

Then add the parser as an extra in `pyproject.toml` (or `bench`'s dependencies), and to the `--runner` help text
in `cli.py`.

## 3. Dialect names

Each [`registry/dialects/*.yaml`](../registry/dialects) entry maps tool names to that tool's dialect name in
`parser_dialects`. Add your `NAME` to the entries your parser supports, and leave it out (or `null`) where it has
no equivalent dialect. Dialects that `extend` another one inherit its names.

## 4. Statement types

L1 also checks each statement's type. If your parser labels statements in its own words, add `maps.<NAME>` to the
types in `statement-types.yaml`. The value is a label or a list of labels, and any of them counts as correct. If
your adapter maps to ETLAtlas type ids itself, set `CANONICAL_TYPES = True` instead.

## 5. Check it

```sh
uv run etlatlas bench --runner mytool --out out/bench sql/tsql      # one dialect, results to out/bench
uv run etlatlas bench --runner mytool                               # everything; rewrites docs/scoreboard.md
```

Add a unit test that runs the adapter on a small script (see `tests/`), and skip it when the parser is not installed.

## Rules

Read the tool neutrality rules in [CONTRIBUTING.md](../CONTRIBUTING.md) before you start:
- A runner PR must not change corpus expectations. CI checks this.
- `bench/results/` and `docs/scoreboard.md` are generated: run `etlatlas bench`, don't edit them by hand.
- If your parser disagrees with an expected result and you think the corpus is wrong, open a
  [wrong expectation](https://github.com/clouddwau/ETLAtlas/issues/new?template=wrong-expectation.yml) issue with
  evidence from the vendor's documentation or a run on the real engine.
