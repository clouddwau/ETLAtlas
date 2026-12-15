"""DataHub SQL lineage runner (L3 tables, L4 columns): `create_lineage_sql_parsed_result` from `acryl-datahub`
(its sqlglot-based parser), run in a subprocess.

No DataHub server is involved: the schema resolver is in memory and holds only the case's catalog tables (empty
for cases without one), so `SELECT *` is expanded where the case declares the columns. DataHub parses one
statement at a time; the worker splits the script with DataHub's own splitter and merges the results. DataHub
pins its own sqlglot, so install it into a separate environment and point `ETLATLAS_DATAHUB_PYTHON` at that
interpreter when it clashes with the sqlglot runner's version. The `parser_dialects.datahub` value is DataHub's
platform name; a dialect with no platform is skipped.
"""
from __future__ import annotations

from . import _worker, catalog_tables, result

NAME = "datahub"
DIALECT_AWARE = True


def version() -> str:
    return _worker.version(NAME, "acryl-datahub")


def normalise(r: dict) -> dict:
    if "fatal" in r:
        return result(ok=False, error=r["fatal"])
    return result(ok=not r["errors"], error="; ".join(dict.fromkeys(r["errors"]))[:200] or None,
                  tables=[("read", t) for t in r["reads"]] + [("write", t) for t in r["writes"]],
                  columns=sorted({tuple(c) for c in r["columns"]}))


def run_many(units: list[dict], **_) -> dict[str, dict]:
    payload = [{"key": u["key"], "sql": u["sql"], "platform": u["dialect"]["parser_dialects"][NAME],
                "default_schema": (u["catalog"] or {}).get("default_schema"),
                "catalog": catalog_tables(u["catalog"])} for u in units]
    out = _worker.call(NAME, "datahub.sql_parsing.sqlglot_lineage", payload)
    if isinstance(out, str):
        return {u["key"]: result(ok=False, error=f"runner failed: {out[-200:]}") for u in units}
    return {u["key"]: normalise(out[u["key"]]) for u in units}
