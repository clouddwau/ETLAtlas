"""sqllineage-sqlparser runner (L3-L4): sqllineage's `non-validating` analyzer on the clouddwau fork of sqlparse
(https://github.com/clouddwau/sqlparse), which imports as `sqlparser`.

It runs the sqllineage-sqlparse runner's code unchanged (see sqllineage_sqlparse), so the two scores differ only
by what the fork changes. The fork is not a dependency of ETLAtlas: install it as for the sqlparser runner.
"""
from __future__ import annotations

import sqlparser  # noqa: F401  ImportError here makes `etlatlas bench` skip the runner

from . import sqllineage_sqlparse as base

NAME = "sqllineage-sqlparser"


def version() -> str:
    return base.version("sqlparser")


def run_many(units: list[dict], **_) -> dict[str, dict]:
    return base.run_backend(units, "sqlparser")
