"""Run parsers over the corpus and score them layer by layer."""
from __future__ import annotations

import importlib
import json
from collections import defaultdict
from pathlib import Path

from .core import corpus_hash, dialects, in_checkout, root, span_text
from .score import Counts, score_columns, score_split, score_tables

RUNNERS = {  # name -> (adapter module, kwargs, layers)
    "sqlparse": ("sqlparse", {}, {"L1", "L2"}),
    "sqlparse-profile": ("sqlparse", {"profile": True}, {"L1", "L2"}),
    "sqlparser": ("sqlparser", {}, {"L1", "L2"}),
    "sqllineage": ("sqllineage", {}, {"L3", "L4"}),
    "sqllineage-sqlparse": ("sqllineage_sqlparse", {}, {"L3", "L4"}),
    "sqllineage-sqlparser": ("sqllineage_sqlparser", {}, {"L3", "L4"}),
    "flowscope": ("flowscope", {}, {"L1", "L3", "L4"}),
    "sqlglot": ("sqlglot", {}, {"L1", "L2", "L3", "L4"}),
    "sqlfluff": ("sqlfluff", {}, {"L1", "L2"}),
    "openlineage-sql": ("openlineage_sql", {}, {"L3", "L4"}),
    "datahub": ("datahub", {}, {"L3", "L4"}),
}


def units(c) -> list[dict]:
    if c.kind == "sql":
        lin = c.load("lineage") if c.level != "none" else None
        return [{"key": c.id, "case": c, "sql": c.sql(), "dialect_id": c.dialect, "dialect": dialects().get(c.dialect),
                 "catalog": c.load("catalog"), "statements": c.statements(), "lineage": lin, "level": c.level,
                 "lexical": (c.load("lexical") or {}).get("checks", [])}]
    out = []
    for f in c.fragments():
        if f.get("text") and f.get("split") and f.get("dialect"):
            out.append({"key": f"{c.id}#{f['id']}", "case": c, "sql": f["text"], "dialect_id": f["dialect"],
                        "dialect": dialects().get(f["dialect"]), "catalog": None, "lineage": None, "level": "none",
                        "lexical": [], "statements": [{**s, "text": span_text(f["text"], s)} for s in f["split"]["statements"]]})
    return out


def _offset(text: str, at: str) -> int:
    ln, col = map(int, at.split(":"))
    lines = text.split("\n")
    return sum(len(x) + 1 for x in lines[:ln - 1]) + col - 1


SCORED = ("split", "tables", "columns")


class Agg:
    """Sums unit scores into both views. The layer keys (`split`, ...) cover only units the tool returned that layer
    for; `with_failed` adds the expected items of failed units with no output as missed, and is the headline."""

    def __init__(self):
        self.no_output, self.lost = 0, dict.fromkeys(SCORED, 0)
        self.n = self.ok = self.type_ok = self.type_n = self.lex_ok = self.lex_n = 0
        self.split, self.tables, self.columns = Counts(), Counts(), Counts()

    def add(self, s: dict):
        self.n += 1
        self.ok += s["ok"]
        self.no_output += bool(s.get("no_output"))
        for k, n in s.get("no_output", {}).items():
            self.lost[k] += n
        for k in SCORED:
            if k in s:
                getattr(self, k).add(Counts(**{x: s[k][x] for x in ("tp", "fp", "fn")}))
        if "types" in s:
            self.type_ok, self.type_n = self.type_ok + s["types"][0], self.type_n + s["types"][1]
        if "lexical" in s:
            self.lex_ok, self.lex_n = self.lex_ok + s["lexical"][0], self.lex_n + s["lexical"][1]

    def as_dict(self) -> dict:
        d = {"units": self.n, "parse_ok": self.ok, "failed": self.n - self.ok, "no_output": self.no_output}
        full = {}
        for k in SCORED:
            c = getattr(self, k)
            if c.tp + c.fp + c.fn:
                d[k] = c.as_dict()
            if c.tp + c.fp + c.fn + self.lost[k]:
                full[k] = Counts(c.tp, c.fp, c.fn + self.lost[k]).as_dict()
        d["with_failed"] = full
        if self.type_n:
            d["type_accuracy"] = round(self.type_ok / self.type_n, 3)
        if self.lex_n:
            d["lexical_accuracy"] = round(self.lex_ok / self.lex_n, 3)
        return d


MAX_DETAIL = 20  # misses and extras kept per layer and unit, for the site's case pages


def _detail(c, fmt) -> dict:
    d = c.as_dict()
    for k in ("missed", "extra"):
        if items := getattr(c, k):
            d[k] = [fmt(x) for x in items[:MAX_DETAIL]]
    return d


def _stmt(text: str) -> str:
    t = " ".join(text.split())
    return t if len(t) <= 120 else t[:117] + "..."


def _edge(e) -> str:
    return f"{e[0]}.{e[1]} -> {e[2]}.{e[3]}"


def headline(d: dict) -> dict:
    """The layer scores to show for totals or a dialect: failed units counted as missed (results written before
    that view existed have only the scored-units figures)."""
    return d.get("with_failed", d)


def _no_output(u: dict, r: dict, layers: set[str]) -> dict:
    """{layer: expected items} for each layer a failed unit returned nothing for. A unit that failed but returned
    partial output is scored on that output instead, and a layer left out by a unit that parsed is not reported."""
    out = {}
    if r["ok"]:
        return out
    if "L1" in layers and u["statements"] and r["statements"] is None:
        out["split"] = len(u["statements"])
    if "L3" in layers and u["lineage"] and r["tables"] is None:
        out["tables"] = score_tables(u["lineage"], []).fn
    if "L4" in layers and u["lineage"] and u["level"] == "column" and r["columns"] is None:
        out["columns"] = score_columns(u["lineage"], []).fn  # required edges only
    return out


def score_unit(u: dict, r: dict, tool: str, layers: set[str]) -> dict:
    s: dict = {"ok": bool(r["ok"])}
    if r.get("error"):
        s["error"] = r["error"]
    if "L1" in layers and u["statements"] and r["statements"] is not None:
        lex = (u["dialect"] or {}).get("lexical", {})
        c, ok, total = score_split(u["statements"], r["statements"], tool, lex.get("batch_separator"),
                                   lex.get("delimiter_command"))
        s["split"], s["types"] = _detail(c, _stmt), [ok, total]
    if "L2" in layers and u["lexical"] and r["tokens"]:
        hits = sum(chk["class"] in r["tokens"](_offset(u["sql"], chk["at"]), chk["text"]) for chk in u["lexical"])
        s["lexical"] = [hits, len(u["lexical"])]
    if "L3" in layers and u["lineage"] and r["tables"] is not None:
        s["tables"] = _detail(score_tables(u["lineage"], r["tables"]), lambda t: f"{t[0]} {t[1]}")
    if "L4" in layers and u["lineage"] and u["level"] == "column" and r["columns"] is not None:
        s["columns"] = _detail(score_columns(u["lineage"], r["columns"]), _edge)
    if lost := _no_output(u, r, layers):
        s["no_output"] = lost
    return s


def execute(name: str, us: list[dict]):
    """Run one runner over units; returns (adapter module, {key: result}, keys skipped for want of a dialect)."""
    modname, kw, _ = RUNNERS[name]
    mod = importlib.import_module(f".adapters.{modname}", __package__)
    skipped = []
    if getattr(mod, "DIALECT_AWARE", False):  # no parser dialect for this tool: not a parse failure
        skipped = [u["key"] for u in us if not (u["dialect"] or {}).get("parser_dialects", {}).get(mod.NAME)]
        us = [u for u in us if u["key"] not in skipped]
    if hasattr(mod, "run_many"):
        res = mod.run_many(us, **kw)
    else:
        res = {u["key"]: mod.run_sql(u["sql"], u["dialect"], u["catalog"], **kw) for u in us}
    return mod, res, skipped


def run_runner(name: str, cases) -> dict:
    layers = RUNNERS[name][2]
    us = [u for c in cases for u in units(c)]
    mod, res, skipped = execute(name, us)
    us = [u for u in us if u["key"] not in skipped]
    total, by_dialect, per = Agg(), defaultdict(Agg), {}
    for u in us:
        tool = "canonical" if getattr(mod, "CANONICAL_TYPES", False) else getattr(mod, "TYPE_TOOL", mod.NAME)
        s = score_unit(u, res[u["key"]], tool, layers)
        per[u["key"]] = s
        total.add(s)
        by_dialect[u["dialect_id"]].add(s)
    from . import __version__
    return {"runner": name, "version": mod.version(), "etlatlas": __version__, "corpus_sha256": corpus_hash(),
            "layers": sorted(layers), "totals": {**total.as_dict(), "skipped": len(skipped)}, "skipped": skipped,
            "by_dialect": {k: v.as_dict() for k, v in sorted(by_dialect.items())}, "units": per}


def _f(d: dict, k: str) -> str:
    return f"{d[k]['f1']:.2f} ({d[k]['precision']:.2f}/{d[k]['recall']:.2f})" if k in d else "–"


def _pair(d: dict, k: str) -> str:
    """F1/recall in both views: failed units as missed, then scored units only."""
    return " | ".join(f"{x[k]['f1']:.3f}/{x[k]['recall']:.3f}" if k in x else "–" for x in (headline(d), d))


FAILED_VIEW = ("Failed units count as missed: when a tool fails on a unit and returns nothing, everything expected "
               "there counts as missed.")
SCORED_VIEW = "Scored units only: units where the tool failed and returned nothing are left out."
VIEW_NOTES = ("A failed unit with partial output is scored on that output in both views. Units skipped because the "
              "tool has no parser for the dialect count in neither view.")


def scoreboard(results: list[dict]) -> str:
    out = ["# Scoreboard", "", "Generated by `etlatlas bench`; do not edit. F1 (precision/recall). "
           "L1 = statement split, L2 = token checks, L3 = tables, L4 = columns. ETL cases contribute their SQL "
           "fragments at L1 only.", "",
           f"Headline figures. {FAILED_VIEW} The [other view](#both-views) is below.", "",
           "| Runner | Version | Units | Parsed | Failed | Skipped | L1 split | L1 type acc. | L2 tokens | L3 tables | L4 columns |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        t, h = r["totals"], headline(r["totals"])
        out.append(f"| {r['runner']} | {r['version']} | {t['units']} | {t['parse_ok']} | {t['failed']} | {t['skipped']} | "
                   f"{_f(h, 'split')} | "
                   f"{t.get('type_accuracy', '–')} | {t.get('lexical_accuracy', '–')} | {_f(h, 'tables')} | {_f(h, 'columns')} |")
    out += ["", "Units = units the tool was run on (skipped ones are not included). Failed = the tool reported an error. "
            "Skipped = the tool has no parser for the dialect.",
            "", "## Both views", "", "F1/recall.", "", f"- {FAILED_VIEW}", f"- {SCORED_VIEW}", "", VIEW_NOTES, "",
            "| Runner | Failed | of which no output | Skipped | L1 failed as missed | L1 scored only | "
            "L3 failed as missed | L3 scored only | L4 failed as missed | L4 scored only |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        t = r["totals"]
        out.append(f"| {r['runner']} | {t['failed']} | {t['no_output']} | {t['skipped']} | "
                   + " | ".join(_pair(t, k) for k in SCORED) + " |")
    ds = sorted({d for r in results for d in r["by_dialect"]})
    out += ["", "## By dialect", "", "Main metric per runner: column F1, else table F1, else split F1 (tools without lineage). "
            "Failed units count as missed.", "",
            "| Dialect | " + " | ".join(r["runner"] for r in results) + " |", "|---|" + "---|" * len(results)]
    for d in ds:
        cells = []
        for r in results:
            x = headline(r["by_dialect"].get(d, {}))
            key = next((k for k in ("columns", "tables", "split") if k in x), None)
            cells.append(f"{x[key]['f1']:.2f}" if key else "–")
        out.append(f"| `{d}` | " + " | ".join(cells) + " |")
    fails = [(r["runner"], k, u["error"]) for r in results for k, u in r["units"].items() if u.get("error")]
    if fails:
        out += ["", "## Parse failures", "", "| Runner | Case | Error |", "|---|---|---|"]
        out += [f"| {a} | `{b}` | {c.replace('|', '/').replace(chr(10), ' ')[:120]} |" for a, b, c in fails]
    return "\n".join(out) + "\n"


def run(names, cases, out: Path, write_docs: bool = True) -> int:
    out.mkdir(parents=True, exist_ok=True)
    results = []
    for name in names or list(RUNNERS):
        try:
            r = run_runner(name, cases)
        except (ImportError, FileNotFoundError) as e:
            print(f"skip {name}: {e}")
            continue
        (out / f"{name}.json").write_text(json.dumps(r, indent=1) + "\n", encoding="utf-8")
        results.append(r)
        print(name, r["version"], json.dumps(r["totals"]))
    if write_docs and results:  # docs/ in a checkout; next to the results when installed from a wheel
        dest = root() / "docs" / "scoreboard.md" if in_checkout() else out / "scoreboard.md"
        dest.write_text(scoreboard(results), encoding="utf-8")
    return 0
