"""Survey an unlabelled SQL corpus against ETLAtlas.

Reports which registry features the SQL uses and whether ETLAtlas has cases for them, which statements get no
ETLAtlas statement type or fail to parse, which files no parser can parse, and where parsers disagree. Without
`show_sql` the report holds file paths, line numbers, keywords, counts and ids only: no SQL text, table names or
parser messages, so it can be shared even when the SQL cannot.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from functools import cache
from pathlib import Path

from .core import cases, dialects, features
from .detect import blank_comments, detect, line_of
from .score import drop_delimiters

DEFAULT_RUNNERS = ("sqlparse", "sqlglot", "sqllineage", "flowscope")
SPLITTERS = {"sqlparse", "sqlparse-profile", "sqlglot", "flowscope"}  # report statements
LINEAGE = {"sqllineage", "sqllineage-sqlparse", "sqllineage-sqlparser", "flowscope", "sqlglot"}  # report tables
WHERE_MAX = 5


def _files(path: Path, pattern: str) -> list[Path]:
    return [path] if path.is_file() else sorted(p for p in path.rglob(pattern) if p.is_file())


# statement starters, on top of sqlglot's tokenizer keywords (which lack e.g. DECLARE, EXEC and IF)
STARTERS = {"SELECT", "INSERT", "UPDATE", "DELETE", "MERGE", "CREATE", "ALTER", "DROP", "TRUNCATE", "WITH",
            "DECLARE", "SET", "EXEC", "EXECUTE", "BEGIN", "END", "IF", "ELSE", "USE", "COMMIT", "ROLLBACK",
            "RAISERROR", "THROW", "PRINT", "DBCC", "BACKUP", "RESTORE", "GRANT", "REVOKE", "DENY", "WAITFOR", "GO",
            "CALL", "LOCK", "COLLECT", "SEL", "INS", "UPD", "DEL", "CT", "CV", "BT", "ET", "UNLOAD", "COPY", "PUT",
            "GET", "LIST", "REMOVE", "VACUUM", "ANALYZE", "OPTIMIZE", "MSCK", "REFRESH", "RENAME", "BULK", "OPEN",
            "CLOSE", "FETCH", "DEALLOCATE", "RETURN", "BREAK", "CONTINUE", "GOTO", "LOOP", "WHILE", "FOR", "EXIT"}


@cache
def _keywords() -> frozenset:
    try:
        from sqlglot.tokens import Tokenizer
        kws = {k for k in Tokenizer.KEYWORDS if k.isalpha()}
    except ImportError:
        kws = set()
    return frozenset(kws | STARTERS)


def _lead(text: str) -> str:
    """The statement's first keyword, or <name> when it starts with anything else (e.g. a bare procedure call),
    so that no identifier from the SQL appears in the report."""
    m = re.match(r"\s*([A-Za-z_]\w*)", blank_comments(text))
    if not m:
        return "?"
    w = m.group(1).upper()
    return w if w in _keywords() else "<name>"


@cache
def corpus_coverage() -> Counter:
    """How many ETLAtlas cases exercise each feature: tagged with it, or matched by its detect rule."""
    n: Counter = Counter()
    for c in cases():
        found = set(c.features)
        if c.kind == "sql":
            found |= set(detect(c.sql(), c.dialect))
        n.update(found)
    return n


def _err(e: str | None, show_sql: bool) -> str | None:
    """Parser messages often quote the SQL: keep only the error type and position unless show_sql."""
    if not e or show_sql:
        return e
    kind = re.split(r"[:(]", e, maxsplit=1)[0].strip()[:40]
    pos = re.search(r"Line:? \d+, Col:? \d+", e)
    return f"{kind} ({pos.group()})" if pos else kind


def _snippet(text: str) -> str:
    return re.sub(r"\s+", " ", blank_comments(text)).strip()[:80]


def _real(stmts: list[dict], lex: dict) -> list[dict]:
    """Statements other than bare batch separators (GO, /) and delimiter commands (DELIMITER //)."""
    seps = {x.upper() for x in (lex.get("batch_separator"), "GO", "/") if x}
    return [s for s in drop_delimiters(stmts, lex.get("delimiter_command"))
            if re.sub(r"[\s;]+", "", s.get("text", "")).upper() not in seps]


def survey(path: Path, dialect_id: str, runners=None, show_sql: bool = False, pattern: str = "*.sql") -> dict:
    from .bench import RUNNERS, execute
    d = dialects()[dialect_id]
    lex = d.get("lexical") or {}
    files = _files(path, pattern)
    base = path if path.is_dir() else path.parent
    texts = {f.relative_to(base).as_posix(): f.read_text(encoding="utf-8-sig", errors="replace") for f in files}
    covered = corpus_coverage()

    feats: dict = defaultdict(lambda: {"files": 0, "uses": 0, "where": []})
    for k, t in texts.items():
        for fid, offs in detect(t, dialect_id).items():
            e = feats[fid]
            e["files"] += 1
            e["uses"] += len(offs)
            if len(e["where"]) < WHERE_MAX:
                e["where"].append(f"{k}:{line_of(t, offs[0])}")

    us = [{"key": k, "sql": t, "dialect_id": dialect_id, "dialect": d, "catalog": None} for k, t in texts.items()]
    ran, unavailable = {}, {}
    for name in DEFAULT_RUNNERS if runners is None else runners:
        if name not in RUNNERS:
            unavailable[name] = "unknown runner"
            continue
        try:
            mod, res, skipped = execute(name, us)
            ran[name] = {"version": mod.version(), "results": res, "skipped": set(skipped)}
        except Exception as e:  # not installed, Node missing, ...
            unavailable[name] = f"{type(e).__name__}: {str(e)[:120]}"
    no_dialect = sorted(n for n, r in ran.items() if us and len(r["skipped"]) == len(us))

    types: Counter = Counter()
    unrecognised: dict = defaultdict(list)
    unparsed_stmts: dict = defaultdict(list)
    detail, unparsed_files, disputed = [], [], []
    for k, t in texts.items():
        row: dict = {"file": k, "runners": {}}
        for name, r in ran.items():
            if k in r["skipped"]:
                continue
            x = r["results"][k]
            info = {"ok": bool(x.get("ok")), "error": _err(x.get("error"), show_sql)}
            if name in SPLITTERS and x.get("statements") is not None:
                info["statements"] = len(_real(x["statements"], lex))
            if name in LINEAGE and x.get("tables") is not None:
                info["tables"] = sorted({n.lower() for _, n in x["tables"]})
            row["runners"][name] = info
        g = ran.get("sqlglot", {}).get("results", {}).get(k) if "sqlglot" in ran else None
        if g and g.get("statements") is not None:
            pos = 0
            for s in _real(g["statements"], lex):
                at = t.find(s["text"], pos)
                pos = at + len(s["text"]) if at >= 0 else pos
                hit = {"where": f"{k}:{line_of(t, max(at, 0))}", "node": s.get("node")}
                if show_sql:
                    hit["sql"] = _snippet(s["text"])
                types[s["type"]] += 1
                if s.get("error"):
                    unparsed_stmts[_lead(s["text"])].append({**hit, "error": _err(s["error"], show_sql)})
                elif s["type"] == "unknown":
                    unrecognised[_lead(s["text"])].append(hit)
        rs = row["runners"]
        if rs and not any(i["ok"] for i in rs.values()):
            unparsed_files.append({"file": k, "errors": {n: i["error"] for n, i in rs.items()}})
        counts = {n: i["statements"] for n, i in rs.items() if i["ok"] and "statements" in i}
        tabs = {n: set(i["tables"]) for n, i in rs.items() if i["ok"] and "tables" in i}
        dis: dict = {}
        if len(set(counts.values())) > 1:
            dis["statements"] = counts
        if len({frozenset(v) for v in tabs.values()}) > 1:
            union = set().union(*tabs.values())
            dis["tables"] = {"union": len(union), "found": {n: len(v) for n, v in tabs.items()}}
            if show_sql:
                dis["tables"]["missed"] = {n: sorted(union - v) for n, v in tabs.items() if union - v}
        if dis:
            disputed.append({"file": k, **dis})
        if not show_sql:
            for i in rs.values():
                i.pop("tables", None)
        detail.append(row)

    fs = features()
    used = {fid: {"title": fs[fid]["title"], "cases": covered[fid], **v} for fid, v in sorted(feats.items())}
    return {
        "path": str(path), "dialect": dialect_id, "files": len(files), "show_sql": show_sql,
        "runners": {n: r["version"] for n, r in ran.items()}, "unavailable": unavailable, "no_dialect": no_dialect,
        "statements": sum(types.values()) if "sqlglot" in ran else None,
        "statement_types": dict(types.most_common()),
        "features": used,
        "uncovered": [f for f, v in used.items() if not v["cases"]],
        "rules": sum(1 for f in fs.values() if f["kind"] == "sql" and f.get("detect")),
        "no_rule": sorted(i for i, f in fs.items() if f["kind"] == "sql" and not f.get("detect")),
        "unrecognised": dict(sorted(unrecognised.items(), key=lambda x: -len(x[1]))),
        "unparsed_statements": dict(sorted(unparsed_stmts.items(), key=lambda x: -len(x[1]))),
        "unparsed_files": unparsed_files,
        "disputed": disputed,
        "detail": detail,
    }


def gaps(r: dict) -> int:
    """How many things ETLAtlas or the parsers do not understand; 0 means the corpus is fully understood."""
    return (len(r["uncovered"]) + sum(map(len, r["unrecognised"].values()))
            + sum(map(len, r["unparsed_statements"].values())) + len(r["unparsed_files"]))


def _where(hits: list) -> str:
    return ", ".join(f"`{h['where'] if isinstance(h, dict) else h}`" for h in hits[:WHERE_MAX]) + (
        f" (+{len(hits) - WHERE_MAX})" if len(hits) > WHERE_MAX else "")


def markdown(r: dict) -> str:
    out = ["# ETLAtlas survey", "",
           f"`{r['path']}`, dialect `{r['dialect']}`, {r['files']} file(s). Runners: "
           + (", ".join(f"{n} {v}" for n, v in r["runners"].items()) or "none") + "."]
    for n, why in r["unavailable"].items():
        out.append(f"Not run: {n} ({why}).")
    for n in r["no_dialect"]:
        out.append(f"{n} has no parser for `{r['dialect']}`, so it reported nothing.")
    if not r["show_sql"]:
        out.append("SQL text, table names and parser messages are left out; run with `--show-sql` to include them.")
    nf = sum(map(len, r["unrecognised"].values()))
    nu = sum(map(len, r["unparsed_statements"].values()))
    out += ["", "| Check | Result |", "|---|---|",
            f"| Statements (as split by sqlglot) | {r['statements'] if r['statements'] is not None else 'sqlglot not run'} |",
            f"| Registry features found | {len(r['features'])} (of {r['rules']} with a detect rule) |",
            f"| Features with no ETLAtlas case | {len(r['uncovered'])} |",
            f"| Statements with no ETLAtlas statement type | {nf} |",
            f"| Statements sqlglot could not parse | {nu} |",
            f"| Files no parser could parse | {len(r['unparsed_files'])} |",
            f"| Files where parsers disagree | {len(r['disputed'])} |"]
    if r["uncovered"]:
        out += ["", "## Features with no ETLAtlas case", "",
                "Your SQL uses these, but no ETLAtlas case uses them (by tag or by detect rule), so the scoreboard "
                "says nothing about how parsers handle them. Each is a candidate for a new case.", "",
                "| Feature | Title | Files | First seen |", "|---|---|---|---|"]
        out += [f"| `{f}` | {r['features'][f]['title']} | {r['features'][f]['files']} | {_where(r['features'][f]['where'][:1])} |"
                for f in r["uncovered"]]
    if r["unrecognised"]:
        out += ["", "## Statements with no ETLAtlas statement type", "",
                "sqlglot parsed these without error but they have no ETLAtlas statement type. `Command` means sqlglot "
                "only read the statement as opaque text; any other node is a gap in the type mapping or the registry.", "",
                "| Starts with | Count | Read by sqlglot as | Where |", "|---|---|---|---|"]
        out += [f"| `{k}` | {len(v)} | " + ", ".join(sorted({f"`{h['node']}`" for h in v if h.get("node")})) + f" | {_where(v)} |"
                for k, v in r["unrecognised"].items()]
    if r["unparsed_statements"]:
        out += ["", "## Statements sqlglot could not parse", "", "| Starts with | Count | Where | First error |",
                "|---|---|---|---|"]
        out += [f"| `{k}` | {len(v)} | {_where(v)} | {v[0]['error']} |" for k, v in r["unparsed_statements"].items()]
    if r["unparsed_files"]:
        out += ["", "## Files no parser could parse", "", "| File | Errors |", "|---|---|"]
        out += [f"| `{x['file']}` | " + "; ".join(f"{n}: {e}" for n, e in x["errors"].items()) + " |"
                for x in r["unparsed_files"]]
    if r["disputed"]:
        out += ["", "## Files where parsers disagree", "",
                "Statement counts or table sets differ between parsers that parsed the file without error.", "",
                "| File | Statements | Tables found (of all found) |", "|---|---|---|"]
        for x in r["disputed"]:
            st = ", ".join(f"{n} {c}" for n, c in x.get("statements", {}).items()) or "agree"
            tb = x.get("tables")
            tt = ", ".join(f"{n} {c}" for n, c in tb["found"].items()) + f" (of {tb['union']})" if tb else "agree"
            out.append(f"| `{x['file']}` | {st} | {tt} |")
    if r["features"]:
        out += ["", "## Features found", "", "| Feature | Title | Files | Uses | ETLAtlas cases |", "|---|---|---|---|---|"]
        out += [f"| `{f}` | {v['title']} | {v['files']} | {v['uses']} | {v['cases']} |" for f, v in r["features"].items()]
    if r["statement_types"]:
        out += ["", "## Statement types", "", "| Type | Count |", "|---|---|"]
        out += [f"| `{k}` | {v} |" for k, v in r["statement_types"].items()]
    out += ["", "Features without a detect rule are not looked for: " + ", ".join(f"`{x}`" for x in r["no_rule"]) + "."]
    return "\n".join(out) + "\n"
