"""openlineage-sql worker: units as JSON on stdin ([{key, sql, dialect, default_schema}]), {key: reply} on stdout."""
import json
import sys


def meta(t):
    return t.qualified_name if t is not None else None


def main():
    import openlineage_sql as o
    out = {}
    for u in json.loads(sys.stdin.buffer.read().decode("utf-8")):
        try:
            r = o.parse([u["sql"]], u["dialect"], u.get("default_schema"))
            out[u["key"]] = {
                "errors": [str(getattr(e, "message", e)) for e in r.errors],
                "reads": [meta(t) for t in r.in_tables], "writes": [meta(t) for t in r.out_tables],
                "columns": [{"to": c.descendant.name, "to_table": meta(c.descendant.origin),
                             "from": [[meta(f.origin), f.name] for f in c.lineage]} for c in r.column_lineage]}
        except BaseException as e:  # the Rust parser can panic; PanicException is not an Exception
            out[u["key"]] = {"fatal": f"{type(e).__name__}: {str(e)[:200]}"}
    sys.stdout.buffer.write(json.dumps(out).encode("utf-8"))


if __name__ == "__main__":
    main()
