"""Adapters: convert ETLAtlas data to each tool's input shape and run the tool.

Every runner returns a normalised result:
  {"ok": bool, "error": str|None,
   "statements": [{"text", "type"}] | None,          # L1
   "tokens": callable(offset, text) -> set[str] | None, # L2 (classes found at that position)
   "tables": [("read"|"write", name)] | None,         # L3
   "columns": [(from_table, from_col, to_table, to_col)] | None}  # L4
"""
from __future__ import annotations


def catalog_tables(cat: dict | None) -> list[dict]:
    """[{catalog, schema, name, kind, columns: [(name, type)]}] with defaults applied."""
    if not cat:
        return []
    out = []
    for t in cat.get("tables", []):
        parts = t["name"].split(".")
        name, schema, catalog = parts[-1], (parts[-2] if len(parts) > 1 else cat.get("default_schema")), \
            (parts[-3] if len(parts) > 2 else cat.get("default_catalog"))
        cols = []
        for c in t.get("columns", []):
            if isinstance(c, str):
                n, _, ty = c.partition(" ")
                cols.append((n, ty.strip() or None))
            else:
                cols.append((c["name"], c.get("type")))
        out.append({"catalog": catalog, "schema": schema, "name": name, "kind": t.get("kind", "table"), "columns": cols})
    return out


def result(**kw) -> dict:
    return {"ok": True, "error": None, "statements": None, "tokens": None, "tables": None, "columns": None, **kw}
