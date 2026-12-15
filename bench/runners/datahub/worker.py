"""DataHub SQL lineage worker: units as JSON on stdin ([{key, sql, platform, catalog}]), {key: reply} on stdout.

Uses `create_lineage_sql_parsed_result` with an in-memory schema resolver (no DataHub server): empty, or holding
the case's catalog tables. DataHub parses one statement at a time, so the script is split with DataHub's own
`split_statements`.
"""
import contextlib
import json
import re
import sys


def name_of(urn):
    return re.match(r"urn:li:dataset:\(urn:li:dataPlatform:[^,]*,(.*),[A-Z]+\)$", urn).group(1)


def main():
    units = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    out = {}
    with contextlib.redirect_stdout(sys.stderr):
        from datahub.sql_parsing.schema_resolver import SchemaResolver
        from datahub.sql_parsing.split_statements import split_statements
        from datahub.sql_parsing.sqlglot_lineage import create_lineage_sql_parsed_result
        for u in units:
            try:
                platform = u["platform"]
                resolver = SchemaResolver(platform=platform, env="PROD")
                for t in u.get("catalog") or []:
                    n = ".".join(p for p in (t["schema"], t["name"]) if p).lower()
                    resolver.add_raw_schema_info(f"urn:li:dataset:(urn:li:dataPlatform:{platform},{n},PROD)",
                                                 {c: (ty or "UNKNOWN") for c, ty in t["columns"]})
                reads, writes, cols, errors = [], [], [], []
                for stmt in split_statements(u["sql"]):
                    if platform == "mssql" and stmt.strip().lower() == "go":  # batch separator, not a statement
                        continue
                    r = create_lineage_sql_parsed_result(stmt, default_db=None, default_schema=u.get("default_schema"),
                                                         platform=platform, platform_instance=None, env="PROD",
                                                         graph=None, schema_aware=True)
                    reads += [name_of(x) for x in r.in_tables]
                    writes += [name_of(x) for x in r.out_tables]
                    for c in r.column_lineage or []:
                        if c.downstream.table is None:  # a bare SELECT has no target table
                            continue
                        for up in c.upstreams:
                            cols.append([name_of(up.table), up.column, name_of(c.downstream.table), c.downstream.column])
                    for e in (r.debug_info.table_error, r.debug_info.column_error):
                        if e:
                            errors.append(f"{type(e).__name__}: {str(e)[:150]}")
                out[u["key"]] = {"reads": reads, "writes": writes, "columns": cols, "errors": errors}
            except BaseException as e:
                out[u["key"]] = {"fatal": f"{type(e).__name__}: {str(e)[:200]}"}
    sys.stdout.buffer.write(json.dumps(out).encode("utf-8"))


if __name__ == "__main__":
    main()
