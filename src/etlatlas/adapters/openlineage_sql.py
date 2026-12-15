"""openlineage-sql runner (L3 tables, L4 columns): the Rust parser behind OpenLineage's SQL extraction, run in a
subprocess (`openlineage-sql` on PyPI).

It reports tables read and written and, for column lineage, each output column of a query with the columns it
comes from. The output column is the query's select-list name, so an INSERT with an explicit column list is
reported under the select-list names, as the parser gives them. When a statement writes several tables and the
parser does not say which one a column goes to, the edge is dropped. It has no schema input and no dialect for
Oracle or Teradata: those dialects are skipped, and it silently treats an unknown dialect name as the generic
dialect, so `parser_dialects.openlineage-sql` only names dialects the package accepts.
"""
from __future__ import annotations

from . import _worker, result

NAME = "openlineage-sql"
DIALECT_AWARE = True


def version() -> str:
    return _worker.version(NAME, "openlineage-sql")


def normalise(r: dict) -> dict:
    if "fatal" in r:
        return result(ok=False, error=r["fatal"])
    writes = r["writes"]
    cols = set()
    for c in r["columns"]:
        to = c["to_table"] or (writes[0] if len(writes) == 1 else None)
        if to is None:
            continue
        cols |= {(t, col, to, c["to"]) for t, col in c["from"] if t}
    return result(ok=not r["errors"], error="; ".join(r["errors"])[:200] or None,
                  tables=[("read", t) for t in r["reads"]] + [("write", t) for t in writes], columns=sorted(cols))


def run_many(units: list[dict], **_) -> dict[str, dict]:
    payload = [{"key": u["key"], "sql": u["sql"], "dialect": u["dialect"]["parser_dialects"][NAME],
                "default_schema": (u["catalog"] or {}).get("default_schema")} for u in units]
    out = _worker.call(NAME, "openlineage_sql", payload)
    if isinstance(out, str):
        return {u["key"]: result(ok=False, error=f"runner failed: {out[-200:]}") for u in units}
    return {u["key"]: normalise(out[u["key"]]) for u in units}
