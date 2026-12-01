"""sqlparser runner (L1-L2): the clouddwau fork of sqlparse (https://github.com/clouddwau/sqlparse).

It reads ETLAtlas dialect profiles itself, so the runner passes the dialect id. A dialect the fork's
bundled profiles do not know yet is passed as this registry's profile dict instead.

Not a dependency of ETLAtlas: install it into the environment to enable the runner, e.g.
`uv pip install "clouddw-sqlparser @ git+https://github.com/clouddwau/sqlparse@main"`.
"""
from __future__ import annotations

import sqlparser  # ImportError here makes `etlatlas bench` skip the runner

from .sqlparse import run_with

NAME = "sqlparser"
TYPE_TOOL = "sqlparse"  # same statement type names as sqlparse


def version() -> str:
    return f"{sqlparser.__version__} (profiles {sqlparser.dialects.profiles_version()})"


def _dialect(d: dict | None):
    if not d:
        return None
    if d.get("id") in sqlparser.dialects.available():
        return d["id"]
    return {"lexical": d.get("lexical", {})}


def run_sql(sql: str, dialect: dict | None = None, catalog: dict | None = None) -> dict:
    return run_with(sqlparser, sql, dialect=_dialect(dialect))
