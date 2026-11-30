"""sqlglot adapter: statement split, tokens, statement types, table and column lineage.

sqlglot splits on semicolons only, so each chunk is parsed on its own: one bad statement does not hide the
lineage of the others. Statement types are mapped here to ETLAtlas type ids (CANONICAL_TYPES).
"""
from __future__ import annotations

from . import result

NAME = "sqlglot"
DIALECT_AWARE = True
CANONICAL_TYPES = True

STRINGS = {"STRING", "NATIONAL_STRING", "RAW_STRING", "HEREDOC_STRING", "BIT_STRING", "HEX_STRING",
           "BYTE_STRING", "UNICODE_STRING"}
NAMES = {"VAR", "IDENTIFIER", "DOT", "HASH", "PARAMETER", "SESSION_PARAMETER"}


def version() -> str:
    import sqlglot
    return sqlglot.__version__


def _schema(cat: dict | None) -> dict:
    out: dict = {}
    for t in (cat or {}).get("tables", []):
        *path, name = t["name"].split(".")
        d = out
        for p in path:
            d = d.setdefault(p, {})
        d[name] = {c.split()[0]: "UNKNOWN" for c in t["columns"]}
    return out


def _tname(t) -> str:
    return ".".join(p for p in (t.catalog, t.db, t.name) if p)


def _chunks(tokens) -> list[list]:
    out, cur = [], []
    for tok in tokens:
        if tok.token_type.name == "SEMICOLON":
            if cur:
                out.append(cur)
            cur = []
        else:
            cur.append(tok)
    return out + ([cur] if cur else [])


def _type(e) -> str:
    from sqlglot import exp
    if isinstance(e, exp.Create):
        kind = (e.args.get("kind") or "").upper()
        query = isinstance(e.expression, exp.Query)
        props = e.args.get("properties")
        external = bool(props and props.find(exp.ExternalProperty))
        if kind == "TABLE":
            return {(True, True): "create_external_table_as_select", (True, False): "create_external_table",
                    (False, True): "create_table_as_select", (False, False): "create_table"}[(external, query)]
        if kind == "VIEW":
            return "create_materialized_view" if props and props.find(exp.MaterializedProperty) else "create_view"
        return {"SCHEMA": "create_schema", "PROCEDURE": "create_procedure", "FUNCTION": "create_function",
                "STAGE": "create_stage", "FILE FORMAT": "create_file_format"}.get(kind, "unknown")
    if isinstance(e, exp.Select) and e.args.get("into"):
        return "select_into"
    if isinstance(e, exp.Query):
        return "select"
    if isinstance(e, exp.Drop):
        return {"TABLE": "drop_table", "VIEW": "drop_view"}.get((e.args.get("kind") or "").upper(), "unknown")
    if isinstance(e, exp.Alter):
        return "rename_table" if e.find(exp.AlterRename) else "alter_table"
    if isinstance(e, exp.Command):
        word = str(e.this).upper()
        return {"RENAME": "rename_table", "UNLOAD": "unload", "EXEC": "execute", "EXECUTE": "execute",
                "TRUNCATE": "truncate_table", "COPY": "copy_into"}.get(word, "unknown")
    for cls, tid in (("Insert", "insert"), ("MultitableInserts", "insert"), ("Update", "update"), ("Delete", "delete"), ("Merge", "merge"),
                     ("Copy", "copy_into"), ("TruncateTable", "truncate_table"), ("Declare", "declare"),
                     ("Set", "set_variable"), ("Use", "use"), ("Transaction", "transaction"),
                     ("Commit", "transaction"), ("Rollback", "transaction"), ("ExecuteSql", "execute_dynamic"),
                     ("IfBlock", "if"), ("Block", "anonymous_block")):
        if type(e).__name__ == cls:
            return tid
    return "unknown"


def _target(e):
    """The table a statement writes, as an exp.Table, or None."""
    from sqlglot import exp
    if isinstance(e, exp.Select):
        into = e.args.get("into")
        return into.find(exp.Table) if into else None
    if isinstance(e, (exp.Insert, exp.Create, exp.Merge, exp.Update, exp.Delete, exp.Copy, exp.TruncateTable)):
        t = e.this.find(exp.Table) if e.this is not None else None
        if t is None and isinstance(e, exp.TruncateTable) and e.expressions:
            t = e.expressions[0]
        return t
    return None


def _aliases(e) -> dict:
    from sqlglot import exp
    return {t.alias: t for t in e.find_all(exp.Table) if t.alias}


def _leaves(node):
    from sqlglot import exp
    if not node.downstream:
        if isinstance(node.source, exp.Table):
            yield _tname(node.source), node.name.split(".")[-1].strip('"`[]')
        return
    for d in node.downstream:
        yield from _leaves(d)


def _query_edges(q, target: str, cols: list[str] | None, schema, dialect) -> set:
    from sqlglot.lineage import lineage
    from sqlglot.optimizer.qualify import qualify
    try:
        q = qualify(q.copy(), schema=schema, dialect=dialect, validate_qualify_columns=False,
                    identify=False, quote_identifiers=False)
    except Exception:
        q = q.copy()
    edges = set()
    for i, sel in enumerate(q.selects):
        out = cols[i] if cols and i < len(cols) else sel.alias_or_name
        try:
            node = lineage(sel.alias_or_name, q, schema=schema, dialect=dialect)
        except Exception:
            continue
        edges |= {(src, col, target, out) for src, col in _leaves(node)}
    return edges


def _value_edges(value, sources: dict, target: str, out: str, schema, dialect, default=None) -> set:
    """Edges for one assignment (UPDATE SET, MERGE): column refs resolved through table aliases or a subquery."""
    from sqlglot import exp
    from sqlglot.lineage import lineage
    edges = set()
    for c in value.find_all(exp.Column):
        src = sources.get(c.table) if c.table else default
        if isinstance(src, exp.Table):
            edges.add((_tname(src), c.name, target, out))
        elif isinstance(src, exp.Subquery):
            try:
                node = lineage(c.name, src.this, schema=schema, dialect=dialect)
            except Exception:
                continue
            edges |= {(t, col, target, out) for t, col in _leaves(node)}
    return edges


def _multi_insert(e, schema, dialect) -> tuple[list, set]:
    """Oracle INSERT ALL / FIRST: one source query, several INTO targets."""
    from sqlglot import exp
    src = e.args["source"]
    ctes = {c.alias for c in src.find_all(exp.CTE)}
    tables = [("read", _tname(t)) for t in src.find_all(exp.Table) if t.name and _tname(t) not in ctes]
    cols: set = set()
    for ci in e.expressions:
        ins = ci.this
        t = ins.this.find(exp.Table)
        n = _tname(t)
        tables.append(("write", n))
        names = [c.name for c in ins.this.expressions] if isinstance(ins.this, exp.Schema) else []
        if isinstance(ins.expression, exp.Values):
            for out, v in zip(names, ins.expression.expressions[0].expressions):
                cols |= _value_edges(v, {}, n, out, schema, dialect, default=exp.Subquery(this=src))
        else:
            cols |= _query_edges(src, n, names or None, schema, dialect)
    return tables, cols


def _lineage(e, schema, dialect) -> tuple[list, set]:
    from sqlglot import exp
    if isinstance(e, exp.MultitableInserts):
        return _multi_insert(e, schema, dialect)
    tgt = _target(e)
    aliases = _aliases(e)
    if tgt is not None and not tgt.db and tgt.name in aliases:  # UPDATE d ... FROM x AS d
        tgt = aliases[tgt.name]
    tname = _tname(tgt) if tgt is not None else None
    if isinstance(e, exp.Create) and (e.args.get("kind") or "").upper() not in ("TABLE", "VIEW"):
        tname = None  # stages, schemas, procedures: objects, not data
    ctes = {c.alias for c in e.find_all(exp.CTE)}
    tables = []
    for t in e.find_all(exp.Table):
        n = _tname(t)
        alias_ref = not t.db and t.name in aliases and t is not aliases[t.name]  # e.g. the d in UPDATE d
        if t is tgt or not t.name or n in ctes or alias_ref:
            continue
        tables.append(("read", n))
    if isinstance(e, exp.Copy):
        tables += [("read", f.name if isinstance(f, exp.Literal) else f.sql()) for f in e.args.get("files") or []]
    if tname:
        tables.append(("write", tname))
    cols: set = set()
    if tname is None:
        return tables, cols
    if isinstance(e, (exp.Insert, exp.Create)) and isinstance(e.expression, exp.Query):
        names = [c.name for c in e.this.expressions] if isinstance(e.this, exp.Schema) else None
        q = e.expression.unnest() if isinstance(e.expression, exp.Subquery) else e.expression  # Teradata AS (...)
        cols = _query_edges(q, tname, names, schema, dialect)
    elif isinstance(e, exp.Select) and e.args.get("into"):
        q = e.copy()
        q.set("into", None)
        cols = _query_edges(q, tname, None, schema, dialect)
    elif isinstance(e, exp.Update):
        srcs = {**{t.name: t for t in e.find_all(exp.Table)}, **aliases}
        for asg in e.expressions:
            cols |= _value_edges(asg.expression, srcs, tname, asg.this.name, schema, dialect)
    elif isinstance(e, exp.Merge):
        using = e.args.get("using")
        srcs = {using.alias_or_name: using}
        for w in (e.args.get("whens") or exp.Whens()).expressions:
            then = w.args.get("then")
            pairs = []
            if isinstance(then, exp.Update):
                pairs = [(asg.this.name, asg.expression) for asg in then.expressions]
            elif isinstance(then, exp.Insert) and then.this is not None and then.expression is not None:
                pairs = list(zip([c.name for c in then.this.expressions], then.expression.expressions))
            for out, v in pairs:
                cols |= _value_edges(v, srcs, tname, out, schema, dialect, default=using)
    return tables, cols


def _classes(sql: str, toks: list, keywords: set) -> set[str]:
    names = [t.token_type.name for t in toks]
    if len(toks) == 1:
        n, txt = names[0], toks[0].text.upper()
        if n in STRINGS:
            return {"string"}
        if n == "NUMBER":
            return {"number"}
        if n in ("VAR", "IDENTIFIER"):
            return {"identifier"}
        if txt in keywords or toks[0].token_type in keywords:
            return {"keyword"}
        return set()
    if all(n in NAMES for n in names):
        return {"identifier", "variable", "parameter"} if names[0] in ("PARAMETER", "SESSION_PARAMETER") else {"identifier"}
    return set()


def run_sql(sql: str, dialect: dict | None = None, catalog: dict | None = None, **_) -> dict:
    name = (dialect or {}).get("parser_dialects", {}).get("sqlglot")
    if not name:
        return result(ok=False, error="no sqlglot dialect")
    import logging

    from sqlglot.dialects.dialect import Dialect
    from sqlglot.schema import MappingSchema
    logging.getLogger("sqlglot").setLevel(logging.ERROR)
    d = Dialect.get_or_raise(name)
    try:
        tokens = d.tokenize(sql)
    except Exception as e:
        return result(ok=False, error=f"tokenize: {type(e).__name__}: {str(e)[:200]}")
    try:
        schema = MappingSchema(_schema(catalog), dialect=name, normalize=True)
    except Exception:
        schema = MappingSchema({}, dialect=name)
    stmts, tables, cols, errors = [], [], set(), []
    for chunk in _chunks(tokens):
        text = sql[chunk[0].start:chunk[-1].end + 1]
        try:
            e = d.parse(text)[0]
        except Exception as ex:
            errors.append(f"{type(ex).__name__}: {str(ex).splitlines()[0][:160]}")
            stmts.append({"text": text, "type": "unknown", "error": errors[-1]})
            continue
        stmts.append({"text": text, "type": _type(e) if e is not None else "unknown", "node": type(e).__name__})
        if e is None:
            continue
        try:
            t, c = _lineage(e, schema, name)
            tables += t
            cols |= c
        except Exception as ex:
            errors.append(f"lineage {type(ex).__name__}: {str(ex)[:160]}")
    kw = set(d.tokenizer_class.KEYWORDS) | set(d.tokenizer_class.KEYWORDS.values())

    def tokens_at(offset: int, text: str) -> set[str]:
        end = offset + len(text) - 1
        run = [t for t in tokens if offset <= t.start and t.end <= end]
        if not run or run[0].start != offset or run[-1].end != end:
            return set()
        return _classes(sql, run, kw)
    return result(ok=not errors, error="; ".join(errors) or None, statements=stmts, tokens=tokens_at,
                  tables=sorted(set(tables)), columns=sorted(cols))
