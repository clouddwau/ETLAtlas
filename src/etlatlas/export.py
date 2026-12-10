"""Export cases in the shape each consumer expects."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import __version__
from .adapters import catalog_tables
from .adapters.sqllineage import metadata as sqllineage_metadata
from .core import corpus_hash, dialects, features, statement_types, tools, type_labels
from .score import expected_edges, expected_tables


def _w(p: Path, data):
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _tables(c):
    lin = c.load("lineage")
    if not lin:
        return [], [], []
    t = expected_tables(lin)
    r, w = {n for op, n in t if op == "read"}, {n for op, n in t if op == "write"}
    return sorted(r - w), sorted(w - r), sorted(r & w)


def _edges(c):
    lin = c.load("lineage")
    return [{"from": f"{a}.{b}", "to": f"{x}.{y}", "required": req} for a, b, x, y, req in expected_edges(lin)] if lin else []


def _sqlparse_types(type_id: str) -> dict:
    """`type` is the primary get_type() label, as before; `accepted_types` lists every label that is correct."""
    labels = type_labels(type_id, "sqlparse")
    return {"type": labels[0] if labels else None, "accepted_types": labels}


def to_sqlparse(c, d: Path):
    shutil.copy(c.input_path, d / "input.sql")
    lex = dialects()[c.dialect].get("lexical", {})
    _w(d / "expected.json", {
        "statements": [{"text": s["text"], **_sqlparse_types(s["type"])} for s in c.statements()],
        "batch_separator": lex.get("batch_separator"), "extra_keywords": lex.get("extra_keywords", []),
        "lexical": (c.load("lexical") or {}).get("checks", [])})


def to_sqllineage(c, d: Path):
    shutil.copy(c.input_path, d / "input.sql")
    cat = c.load("catalog")
    _w(d / "metadata.json", sqllineage_metadata(cat))
    src, tgt, mid = _tables(c)
    _w(d / "expected.json", {"dialect": dialects()[c.dialect]["parser_dialects"].get("sqllineage"),
                             "default_schema": (cat or {}).get("default_schema"), "source_tables": src,
                             "target_tables": tgt, "intermediate_tables": mid, "column_lineage": _edges(c)})


def flowscope_schema(cat: dict | None) -> dict:
    cs = {"insensitive": "dialect", "sensitive": "exact", "upper": "upper", "lower": "lower"}
    tabs = catalog_tables(cat)
    out = {"tables": [{k: v for k, v in {"catalog": t["catalog"], "schema": t["schema"], "name": t["name"],
                                          "columns": [{k2: v2 for k2, v2 in {"name": n, "dataType": ty}.items() if v2}
                                                      for n, ty in t["columns"]]}.items() if v} for t in tabs]}
    for k, v in (("defaultCatalog", (cat or {}).get("default_catalog")), ("defaultSchema", (cat or {}).get("default_schema")),
                 ("caseSensitivity", cs.get((cat or {}).get("case_sensitivity", ""), None))):
        if v:
            out[k] = v
    return out


def ddl(cat: dict | None) -> str:
    out = []
    for t in catalog_tables(cat):
        name = ".".join(x for x in (t["schema"], t["name"]) if x)
        cols = ",\n".join(f"  {n} {ty or 'varchar'}" for n, ty in t["columns"]) or "  _placeholder int"
        out.append(f"CREATE TABLE {name} (\n{cols}\n);")
    return "\n\n".join(out) + "\n"


def to_flowscope(c, d: Path):
    shutil.copy(c.input_path, d / "input.sql")
    cat = c.load("catalog")
    if cat:
        _w(d / "schema.json", flowscope_schema(cat))
        (d / "schema.sql").write_text(ddl(cat), encoding="utf-8")
    src, tgt, mid = _tables(c)
    _w(d / "expected.json", {"dialect": dialects()[c.dialect]["parser_dialects"].get("flowscope"),
                             "statements": [{"statementIndex": i, "type": s["type"]} for i, s in enumerate(c.statements())],
                             "tables": {"read": sorted(set(src) | set(mid)), "write": sorted(set(tgt) | set(mid))},
                             "columnEdges": _edges(c)})


def case_record(c) -> dict:
    rec = {"id": c.id, "manifest": c.manifest}
    for k in ("catalog", "split", "lexical", "lineage", "embedded", "bindings"):
        if (v := c.load(k)) is not None:
            rec[k] = v
    if c.kind == "sql":
        rec["input"] = c.sql()
    else:
        rec["input_files"] = {p.relative_to(c.dir).as_posix(): p.read_text(encoding="utf-8")
                              for p in sorted(c.input_path.rglob("*")) if p.is_file()}
        rec["fragments"] = [{k: v for k, v in f.items() if k in ("id", "role", "dialect", "text", "split", "process")}
                            for f in c.fragments()]
    return rec


def bundle(cases, out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    p = out / f"etlatlas-corpus-{__version__}.json"
    _w(p, {"version": __version__, "schema_version": "v1", "corpus_sha256": corpus_hash(),
           "registry": {"dialects": dialects(), "tools": tools(),
                        "features": {k: {x: y for x, y in v.items() if x != "_file"} for k, v in features().items()},
                        "statement_types": statement_types()},
           "cases": [case_record(c) for c in cases]})
    return p


def profiles(out: Path) -> Path:
    """Dialect lexical profiles (extends resolved) and statement types: the registry slice a splitter or
    tokenizer needs, small enough for a parser to vendor a pinned copy. `lexical` follows dialect.schema.json."""
    out.mkdir(parents=True, exist_ok=True)
    p = out / f"etlatlas-profiles-{__version__}.json"
    keep = ("name", "extends", "status", "parser_dialects", "lexical")
    _w(p, {"version": __version__, "schema_version": "v1", "corpus_sha256": corpus_hash(),
           "dialects": {i: {k: d[k] for k in keep if k in d} for i, d in sorted(dialects().items())},
           "statement_types": {i: {k: t[k] for k in ("category", "maps") if k in t}
                               for i, t in statement_types().items()}})
    return p


TARGETS = {"sqlparse": to_sqlparse, "sqllineage": to_sqllineage, "flowscope": to_flowscope}


def export(cases, target: str, out: Path) -> int:
    if target == "bundle":
        bundle(cases, out)
        return len(cases)
    if target == "openlineage":
        from .openlineage import to_openlineage
        fn = to_openlineage
    else:
        fn = TARGETS[target]
    n = 0
    for c in cases:
        if target in TARGETS and c.kind != "sql":
            continue
        d = out / c.id
        d.mkdir(parents=True, exist_ok=True)
        fn(c, d)
        n += 1
    return n
