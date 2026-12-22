"""Score a tool's normalised output against a case's expectations."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .core import norm_sql, type_labels

_Q = re.compile(r'[\[\]"`]')


def norm_label(s) -> str:
    """Type labels compare case-insensitively with whitespace collapsed: sqlparse keeps the source's
    spacing inside a multi-word keyword, e.g. "CREATE OR\\n  REPLACE"."""
    return " ".join(str(s).split()).upper()


@dataclass
class Counts:
    tp: int = 0
    fp: int = 0
    fn: int = 0
    missed: list = field(default_factory=list, repr=False)  # expected items not found (required ones only)
    extra: list = field(default_factory=list, repr=False)   # reported items that match nothing expected

    def add(self, o: "Counts"):
        self.tp, self.fp, self.fn = self.tp + o.tp, self.fp + o.fp, self.fn + o.fn

    precision = property(lambda s: s.tp / (s.tp + s.fp) if s.tp + s.fp else 1.0)
    recall = property(lambda s: s.tp / (s.tp + s.fn) if s.tp + s.fn else 1.0)

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0

    def as_dict(self) -> dict:
        return {"tp": self.tp, "fp": self.fp, "fn": self.fn, "precision": round(self.precision, 3),
                "recall": round(self.recall, 3), "f1": round(self.f1, 3)}


def norm_name(s) -> str:
    return _Q.sub("", str(s)).strip().lower()


def name_match(actual, expected) -> bool:
    """Suffix match on dotted parts, so dbo.t matches lakehouse.dbo.t (tools differ in qualification)."""
    if "/" in str(expected):  # file paths: the tool may report a full URL
        return norm_name(actual).rstrip("/").endswith(norm_name(expected).rstrip("/"))
    a = [x for x in norm_name(actual).split(".") if x and x != "<default>"]
    e = [x for x in norm_name(expected).split(".") if x]
    n = min(len(a), len(e))
    return n > 0 and a[-n:] == e[-n:]


def _greedy(exp: list, act: list, eq, weight=lambda e: 1) -> Counts:
    act, c = list(act), Counts()
    for e in exp:
        j = next((i for i, a in enumerate(act) if eq(a, e)), None)
        if j is None:
            c.fn += weight(e)
            if weight(e):
                c.missed.append(e)
        else:
            act.pop(j)
            c.tp += weight(e)
    c.fp, c.extra = len(act), act
    return c


def drop_delimiters(stmts: list[dict], command: str | None) -> list[dict]:
    """`stmts` without the client's delimiter commands (`DELIMITER //`) and the delimiters they set, for a dialect
    with that `command` (its `delimiter_command`). Neither is SQL, so no expectation lists them. A tool may report
    the delimiter on its own or leave it at the end of a statement, as with ';': both are accepted."""
    if not command:
        return stmts
    out, delim = [], None
    for s in stmts:
        text = norm_sql(s["text"])  # DELIMITER ; is now the bare command
        if m := re.fullmatch(rf"{re.escape(command)}(?: (\S+))?", text, re.I):
            delim = (m[1] or "").strip("'\"`") or None
            continue
        if delim and text.endswith(delim):
            text = text[:-len(delim)].strip()
            if not text:
                continue
            raw = s["text"].rstrip()
            s = {**s, "text": raw[:-len(delim)].rstrip() if raw.endswith(delim) else text}
        out.append(s)
    return out


def score_split(expected: list[dict], actual: list[dict], tool: str, batch_separator: str | None = None,
                delimiter_command: str | None = None):
    """Returns (split Counts, type_correct, type_total)."""
    sep = (batch_separator or "").upper()
    actual = drop_delimiters(actual, delimiter_command)
    act = [a for a in actual if norm_sql(a["text"]) and norm_sql(a["text"]).upper() != sep]
    pool: dict[str, list[int]] = {}
    for i, a in enumerate(act):
        pool.setdefault(norm_sql(a["text"]), []).append(i)
    c, ok, total = Counts(), 0, 0
    for s in expected:
        hit = pool.get(norm_sql(s["text"]))
        if not hit:
            c.fn += 1
            c.missed.append(s["text"])
            continue
        i = hit.pop(0)
        c.tp += 1
        # "canonical": the adapter reports ETLAtlas statement type ids itself; otherwise any mapped label counts
        want = [s["type"]] if tool == "canonical" else type_labels(s["type"], tool)
        if want and act[i].get("type") is not None:
            total += 1
            ok += norm_label(act[i]["type"]) in {norm_label(w) for w in want}
    c.extra = [act[i]["text"] for v in pool.values() for i in v]
    c.fp = len(c.extra)
    return c, ok, total


def _dname(d) -> str:
    return d if isinstance(d, str) else d["name"]


def _dkind(d) -> str:
    return "table" if isinstance(d, str) else d.get("kind", "table")


def expected_tables(lin: dict) -> list[tuple[str, str]]:
    ds, out = lin["datasets"], set()
    for p in lin["processes"]:
        for op, keys in (("read", p.get("reads", [])), ("write", p.get("writes", []))):
            out |= {(op, _dname(ds[k])) for k in keys if _dkind(ds[k]) != "cte"}
    return sorted(out)


def expected_edges(lin: dict) -> list[tuple]:
    ds, out = lin["datasets"], []
    for p in lin["processes"]:
        for e in p.get("columns", []):
            req = e.get("required", not e.get("transform", "direct/").startswith("indirect"))
            tk, tc = e["to"].split(".", 1)
            for f in e["from"]:
                fk, fc = f.split(".", 1)
                out.append((_dname(ds[fk]), fc, _dname(ds[tk]), tc, req))
    return out


def score_tables(lin: dict, actual: list[tuple[str, str]]) -> Counts:
    return _greedy(expected_tables(lin), sorted(set(actual)),
                   lambda a, e: a[0] == e[0] and name_match(a[1], e[1]))


def score_columns(lin: dict, actual: list[tuple]) -> Counts:
    exp = sorted(set(expected_edges(lin)), key=lambda e: not e[4])  # required first

    def eq(a, e):
        return (name_match(a[0], e[0]) and name_match(a[2], e[2])
                and a[1].lower() == e[1].lower() and a[3].lower() == e[3].lower())
    return _greedy(exp, sorted(set(actual)), eq, weight=lambda e: int(e[4]))
