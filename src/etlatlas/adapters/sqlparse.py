"""sqlparse runner (L0-L2). sqlparse has no dialects; the `profile` variant feeds the dialect's
extra_keywords to its process-global lexer and restores it afterwards."""
from __future__ import annotations

import contextlib

from . import result

NAME = "sqlparse"


def version() -> str:
    import sqlparse
    return sqlparse.__version__


@contextlib.contextmanager
def lexer_profile(dialect: dict | None):
    from sqlparse import tokens
    from sqlparse.lexer import Lexer
    extra = [k.upper() for k in (dialect or {}).get("lexical", {}).get("extra_keywords", []) if " " not in k]
    lex = Lexer.get_default_instance()
    if extra:
        lex.add_keywords({k: tokens.Keyword for k in extra})
    try:
        yield
    finally:
        if extra:
            lex.default_initialization()


def _classes(tok, lib=None) -> set[str]:
    if lib is None:
        import sqlparse as lib
    S, T = lib.sql, lib.tokens
    if isinstance(tok, S.Function):
        return {"function"}
    if isinstance(tok, S.Identifier):
        return {"identifier"}
    if tok.is_group:
        return set()
    tt = tok.ttype
    if tt in T.Keyword:
        return {"keyword"}
    if tt in T.Name:
        return {"identifier", "variable", "parameter"} if tok.value[:1] in "@$:?&" else {"identifier"}
    for cls, base in (("string", T.Literal.String), ("number", T.Literal.Number), ("comment", T.Comment),
                      ("operator", T.Operator)):
        if tt in base:
            return {cls}
    return set()


def run_sql(sql: str, dialect: dict | None = None, catalog: dict | None = None, profile: bool = False) -> dict:
    import sqlparse
    ctx = lexer_profile(dialect) if profile else contextlib.nullcontext()
    with ctx:
        return run_with(sqlparse, sql)


def run_with(lib, sql: str, **kw) -> dict:
    """Split, type and tokenise `sql` with sqlparse or an API-compatible fork; `kw` goes to split/parse."""
    try:
        stmts = [{"text": s, "type": lib.parse(s, **kw)[0].get_type() if s.strip() else None}
                 for s in lib.split(sql, **kw)]
        nodes: list[tuple[int, object]] = []
        off = 0
        for st in lib.parse(sql, **kw):
            def walk(t):
                nonlocal off
                start = off
                if t.is_group:
                    for x in t.tokens:
                        walk(x)
                else:
                    off += len(t.value)
                nodes.append((start, t))
            walk(st)
    except Exception as e:  # sqlparse raises SQLParseError on pathological input
        return result(ok=False, error=f"{type(e).__name__}: {e}")

    def tokens_at(offset: int, text: str) -> set[str]:
        found = set()
        for start, t in nodes:
            if start == offset and str(t) == text:
                found |= _classes(t, lib)
        return found
    return result(statements=stmts, tokens=tokens_at)
