"""sqllineage runner (L3-L4) and metadata conversion."""
from __future__ import annotations

from . import catalog_tables, result

NAME = "sqllineage"
DIALECT_AWARE = True


def version() -> str:
    from importlib.metadata import version as v
    return v("sqllineage")


def metadata(cat: dict | None) -> dict[str, list[str]]:
    """DummyMetaDataProvider shape: {"schema.table": [columns]}."""
    return {f"{t['schema'] or 'dbo'}.{t['name']}": [c for c, _ in t["columns"]] for t in catalog_tables(cat)}


def lineage(sql: str, name: str, catalog: dict | None = None) -> dict:
    """Run sqllineage with dialect `name` and normalise its tables and column edges. Shared with the
    sqllineage_sqlparse runners, which pass sqllineage's sqlparse-based dialect, `non-validating`."""
    try:
        from sqllineage.config import SQLLineageConfig
        from sqllineage.core.metadata.dummy import DummyMetaDataProvider
        from sqllineage.runner import LineageRunner
        import warnings
        with warnings.catch_warnings(), SQLLineageConfig(DEFAULT_SCHEMA=(catalog or {}).get("default_schema", "")):
            warnings.simplefilter("ignore")
            r = LineageRunner(sql, dialect=name, metadata_provider=DummyMetaDataProvider(metadata(catalog)),
                              silent_mode=True)
            mid = {str(t) for t in r.intermediate_tables}
            tables = ([("read", str(t)) for t in r.source_tables] + [("write", str(t)) for t in r.target_tables]
                      + [(op, t) for t in mid for op in ("read", "write")])
            from sqllineage.core.models import Path, Table
            cols = set()
            for path in r.get_column_lineage(exclude_subquery_columns=True):
                # keep only columns owned by real tables/paths, so CTE and subquery hops collapse
                path = [n for n in path if isinstance(getattr(n, "parent", None), (Table, Path))]
                for a, b in zip(path, path[1:]):
                    cols.add((str(getattr(a, "parent", "")), a.raw_name, str(getattr(b, "parent", "")), b.raw_name))
    except Exception as e:
        return result(ok=False, error=f"{type(e).__name__}: {str(e)[:200]}")
    return result(tables=tables, columns=sorted(cols))


def run_sql(sql: str, dialect: dict | None = None, catalog: dict | None = None, **_) -> dict:
    name = (dialect or {}).get("parser_dialects", {}).get("sqllineage")
    if not name:
        return result(ok=False, error="no sqllineage dialect")
    return lineage(sql, name, catalog)
