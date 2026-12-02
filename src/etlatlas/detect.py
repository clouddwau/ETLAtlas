"""Find registry features in SQL text using each feature's `detect` rule.

Rules are Python regexes, matched case-insensitively and per line (re.M) against the SQL with comments blanked
out; string literals are kept, so features used inside dynamic SQL are found too. A rule for a dialect-specific
feature applies to every dialect in the same family (e.g. a tsql feature also applies to azure-sql).
"""
from __future__ import annotations

import re
from functools import cache

from .core import _COMMENT, dialects, features

FLAGS = re.I | re.M


def blank_comments(sql: str) -> str:
    """Comments replaced by spaces, so offsets and line numbers stay the same."""
    return _COMMENT.sub(lambda m: re.sub(r"[^\n]", " ", m.group()), sql or "")


def family(dialect_id: str | None) -> str | None:
    """The root of a dialect's `extends` chain."""
    ds, d, seen = dialects(), dialect_id, set()
    while d in ds and ds[d].get("extends") and d not in seen:
        seen.add(d)
        d = ds[d]["extends"]
    return d


@cache
def rules() -> dict[str, re.Pattern]:
    return {i: re.compile(f["detect"], FLAGS) for i, f in features().items() if f.get("detect")}


def applies(fid: str, dialect_id: str | None) -> bool:
    ds = features()[fid].get("dialects") or []
    return not ds or dialect_id is None or family(dialect_id) in {family(d) for d in ds}


def detect(sql: str, dialect_id: str | None = None, any_dialect: bool = False) -> dict[str, list[int]]:
    """{feature id: match offsets} for every feature whose rule matches and that applies to the dialect."""
    text = blank_comments(sql)
    out = {}
    for fid, rx in rules().items():
        if any_dialect or applies(fid, dialect_id):
            hits = [m.start() for m in rx.finditer(text)]
            if hits:
                out[fid] = hits
    return out


def line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1
