"""Upstream issue drafts: what each benchmarked parser gets wrong, written up for its own repository.

`etlatlas bench` writes per-unit results; this module turns the failures into drafts a human can file. Nothing is
ever filed from here: a draft carries a prefilled GitHub new-issue link and a Markdown body to copy, and the person
who files it records the issue in `bench/issues.yaml`. See docs/upstream-issues.md.

The pipeline: results -> findings (one per unit and kind) -> exclusions (not the tool's fault: see EXCLUSIONS) ->
groups (one root cause per runner and kind) -> drafts (title, body, link, tier, ledger state).
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from html import escape
from pathlib import Path
from urllib.parse import quote, urlencode

from .core import Case, cases, features, read_yaml, root, trust_status

SITE = "https://clouddwau.github.io/ETLAtlas"
KINDS = ("parse-error", "split", "table-missed", "table-extra", "column-missed", "column-extra")
MAX_URL = 7500           # longer prefilled links are not offered: copy the Markdown instead
MAX_REPRO_LINES = 60
READY = {"engine-verified", "reviewed"}
PER_MINUTE = 25          # duplicate-search requests per minute, at most

# The tool's own name for its dialect (the key in registry parser_dialects), per runner.
DIALECT_KEY = {"sqlglot": "sqlglot", "sqllineage": "sqllineage", "sqlfluff": "sqlfluff", "openlineage-sql": "openlineage-sql",
               "datahub": "datahub", "flowscope": "flowscope"}
NO_DIALECTS = {"sqlparse", "sqllineage-sqlparse", "sqllineage-sqlparser"}  # sqlparse has none; the analyzer is `non-validating`


# ---------------------------------------------------------------- data files

def upstreams_path() -> Path:
    return root() / "bench" / "upstreams.yaml"


def ledger_path() -> Path:
    return root() / "bench" / "issues.yaml"


def load_upstreams(path: Path | None = None) -> dict:
    p = path or upstreams_path()
    return read_yaml(p) if p.is_file() else {"version": 1, "styles": {}, "projects": {}, "runners": {}}


def plain(x):
    """YAML turns an unquoted 2026-12-15 into a date: the ledger holds ISO strings."""
    import datetime
    if isinstance(x, dict):
        return {k: plain(v) for k, v in x.items()}
    if isinstance(x, list):
        return [plain(v) for v in x]
    return x.isoformat() if isinstance(x, (datetime.date, datetime.datetime)) else x


def load_ledger(path: Path | None = None) -> dict:
    p = path or ledger_path()
    d = plain((read_yaml(p) if p.is_file() else None) or {})
    return d.get("signatures") or {}


def load_results(d: Path | None) -> list[dict]:
    if d is None or not d.is_dir():
        return []
    return sorted((json.loads(p.read_text(encoding="utf-8")) for p in d.glob("*.json")), key=lambda r: r.get("runner", ""))


# ---------------------------------------------------------------- findings

@dataclass
class Finding:
    runner: str
    kind: str
    key: str                         # unit key: case id, or case#fragment for an ETL case
    case: str
    missed: list[str] = field(default_factory=list)   # expected, not reported
    extra: list[str] = field(default_factory=list)    # reported, not expected
    message: str = ""                # parse errors

    @property
    def items(self) -> list[str]:
        return [self.message] if self.kind == "parse-error" else self.missed + self.extra


def unit_index() -> dict[str, dict]:
    from .bench import units
    return {u["key"]: u for c in cases() for u in units(c)}


def findings(result: dict, idx: dict[str, dict]) -> list[Finding]:
    """One finding per unit and kind. A unit that did not parse has only the parse error: the rest follows from it."""
    out, runner = [], result["runner"]
    for key, u in result.get("units", {}).items():
        if key not in idx:
            continue  # a result for a case this corpus no longer has
        case = idx[key]["case"].id
        if not u.get("ok", True):
            out.append(Finding(runner, "parse-error", key, case, message=u.get("error") or "(no message)"))
            continue
        if (s := u.get("split")) and (s.get("missed") or s.get("extra")):
            out.append(Finding(runner, "split", key, case, list(s.get("missed", [])), list(s.get("extra", []))))
        for layer in ("tables", "columns"):
            d = u.get(layer) or {}
            for which in ("missed", "extra"):
                if d.get(which):
                    out.append(Finding(runner, f"{layer[:-1]}-{which}", key, case, **{which: list(d[which])}))
    return out


# ---------------------------------------------------------------- exclusions

@dataclass(frozen=True)
class Exclusion:
    id: str
    runners: tuple
    kinds: tuple
    reason: str
    drop: object   # (Finding, unit dict) -> (missed, extra, message-dropped) items to remove; see _apply


def _edge(s: str) -> tuple:
    a, _, b = s.partition(" -> ")
    return tuple(a.rsplit(".", 1)) + tuple(b.rsplit(".", 1))


def _everything(f: Finding, unit: dict):
    return set(f.missed), set(f.extra), f.kind == "parse-error"


def _msg(rx: str):
    def drop(f, unit):
        return set(), set(), bool(re.search(rx, f.message))
    return drop


def _multi_write(f, unit):
    lin = unit.get("lineage") or {}
    multi = any(len(p.get("writes", [])) > 1 for p in lin.get("processes", []))
    return (set(f.missed), set(), False) if multi else (set(), set(), False)


def _renamed_targets(f, unit):
    """Missed and extra edges with the same source and target table that differ only in the target column."""
    miss, extra = {m: _edge(m) for m in f.missed}, {x: _edge(x) for x in f.extra}
    dm, dx = set(), set()
    for m, (ft, fc, tt, tc) in miss.items():
        for x, (ft2, fc2, tt2, tc2) in extra.items():
            if x not in dx and (ft, fc, tt) == (ft2, fc2, tt2) and tc != tc2:
                dm.add(m), dx.add(x)
                break
    return dm, dx, False


def _read_and_write(f, unit):
    """Extra `read t` and `write t` for the same t: the adapter reports sqllineage's intermediate tables both ways."""
    reads = {x[5:] for x in f.extra if x.startswith("read ")}
    writes = {x[6:] for x in f.extra if x.startswith("write ")}
    both = reads & writes
    return set(), {x for x in f.extra if x.split(" ", 1)[1] in both}, False


def _catalog_unseen(f, unit):
    return (set(f.missed), set(f.extra), False) if unit.get("catalog") else (set(), set(), False)


# Failures that are not the upstream tool's. Every rule says whose they are; docs/upstream-issues.md lists them.
EXCLUSIONS = (
    Exclusion("runner-failed", tuple(), ("parse-error",),
              "The runner's worker process died or gave no answer (message starts 'runner failed'): ours, not the tool's.",
              _msg(r"^runner failed")),
    Exclusion("no-dialect", tuple(), ("parse-error",),
              "The adapter had no parser dialect for the unit ('no <tool> dialect'): an unsupported dialect, not a parse failure.",
              _msg(r"^no \S+ dialect")),
    Exclusion("sqlglot-own-splitter", ("sqlglot",), ("split",),
              "sqlglot has no statement splitter. The adapter cuts its token stream at semicolons itself, so a wrong split is the adapter's.",
              _everything),
    Exclusion("sqlglot-adapter-lineage", ("sqlglot",), ("table-missed", "table-extra", "column-missed", "column-extra"),
              "sqlglot has no table or column lineage for scripts. The adapter finds targets, sources and the UPDATE, MERGE and "
              "INSERT ALL edges by walking the syntax tree; only sqlglot.lineage covers a SELECT. Its misses cannot be pinned on sqlglot.",
              _everything),
    Exclusion("openlineage-multiple-writes", ("openlineage-sql",), ("column-missed",),
              "When a statement writes several tables and the parser does not say which one a column goes to, the adapter drops the edge.",
              _multi_write),
    Exclusion("openlineage-select-list-names", ("openlineage-sql",), ("column-missed", "column-extra"),
              "openlineage-sql names an output column by its select-list name; an INSERT with a column list renames it. "
              "A missed and an extra edge that differ only in the target column are that renaming, which the adapter does not undo.",
              _renamed_targets),
    Exclusion("sqllineage-intermediate-tables", ("sqllineage", "sqllineage-sqlparse", "sqllineage-sqlparser"), ("table-extra",),
              "sqllineage lists intermediate tables apart from sources and targets; the adapter reports each as both read and write.",
              _read_and_write),
    Exclusion("datahub-select-only-columns", ("datahub",), ("parse-error",),
              "DataHub raises UnsupportedStatementTypeError on purpose for column lineage of statements that are not select-like "
              "(DDL, DECLARE, blocks). That is a stated limit of its lineage, not a malfunction.",
              _msg(r"Can only generate column-level lineage")),
    Exclusion("datahub-catalog-not-passed", ("datahub",), ("column-missed", "column-extra"),
              "The adapter builds a SchemaResolver from the case's catalog but never hands it to DataHub "
              "(create_lineage_sql_parsed_result makes its own, empty one), so column lineage that needs the schema, such as "
              "SELECT *, is not DataHub's to answer. Applies to cases that declare a catalog.",
              _catalog_unseen),
)


def _applies(ex: Exclusion, f: Finding) -> bool:
    if ex.runners and f.runner not in ex.runners:
        return False
    if f.kind.endswith("-both"):   # a unit's missed and extra items of one layer together, for rules that pair them
        return any(k.startswith(f.kind[:-4]) for k in ex.kinds)
    return f.kind in ex.kinds


def exclude(f: Finding, unit: dict, counts: Counter) -> Finding | None:
    """Apply EXCLUSIONS: drop items that are not the tool's fault; None when nothing is left."""
    for ex in EXCLUSIONS:
        if not _applies(ex, f):
            continue
        dm, dx, dmsg = ex.drop(f, unit)
        if not (dm or dx or dmsg):
            continue
        counts[ex.id] += 1
        f = Finding(f.runner, f.kind, f.key, f.case, [m for m in f.missed if m not in dm],
                    [x for x in f.extra if x not in dx], "" if dmsg else f.message)
        if (f.kind == "parse-error" and not f.message) or (f.kind != "parse-error" and not (f.missed or f.extra)):
            return None
    return f


def exclude_all(fs: list[Finding], idx: dict[str, dict], counts: Counter) -> list[Finding]:
    """Exclusions over a unit's findings. The missed and extra items of a table or column layer are judged together
    (some rules pair them) and then split again."""
    out, pairs = [], defaultdict(list)
    for f in fs:
        if f.kind.startswith(("table-", "column-")):
            pairs[(f.runner, f.key, f.kind.split("-")[0])].append(f)
        elif (x := exclude(f, idx[f.key], counts)):
            out.append(x)
    for (runner, key, layer), group_ in pairs.items():
        both = Finding(runner, f"{layer}-both", key, group_[0].case, [m for g in group_ for m in g.missed], [x for g in group_ for x in g.extra])
        if x := exclude(both, idx[key], counts):
            out += [Finding(runner, f"{layer}-{w}", key, x.case, **{w: getattr(x, w)}) for w in ("missed", "extra") if getattr(x, w)]
    return out


# ---------------------------------------------------------------- signatures

_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_POS = re.compile(r"(?i)\b(?:at\s+)?line:?\s*\d+(?:,?\s*(?:col(?:umn)?|position):?\s*\d+)?")
_QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"|`[^`]*`")
_DOTTED = re.compile(r"\b[A-Za-z_][\w$#]*(?:\.[\w$#]+)+\b")
_SNAKE = re.compile(r"\b[a-z]+(?:_[a-z0-9]+)+\b")
_GENERIC = re.compile(r"(?i)unparsable|unable to parse|syntax error|panicked")


def normalise_message(msg: str) -> str:
    """The root cause of a parser error, without where it happened: line and column, quoted text, identifiers and numbers go."""
    m = _ANSI.sub("", msg or "").strip()
    if m.startswith("unparsable:"):          # sqlfluff: source text, then its message
        return "Found unparsable section"
    m = m.split("\n")[0].split("; ")[0]
    m = re.sub(r"(?i)\bstatement:.*", "statement: _", m)
    m = _POS.sub("", m)
    m = _QUOTED.sub("'_'", m)
    m = _DOTTED.sub("_", m)
    m = _SNAKE.sub("_", m)
    m = re.sub(r"\d+", "N", m)
    m = re.sub(r"(Parse error\s*:?\s*)+", "Parse error: ", m)
    if len(m) > 40 and "(" in m:
        m = m.split("(")[0]
    m = re.sub(r"\s+", " ", m).strip(" .:;,")
    return m[:90].rsplit(" ", 1)[0] if len(m) > 90 else m


def is_generic(sig: str) -> bool:
    """A message that names no construct (just 'unparsable'): grouping by it would lump unrelated failures."""
    words = [w for w in re.findall(r"[A-Za-z]{3,}", sig) if not re.search(r"(Error|Exception)$", w)]
    return bool(_GENERIC.search(sig)) or len(words) < 3


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:48].strip("-")


def draft_id(runner: str, kind: str, sig: str) -> str:
    return f"{runner}:{kind}:{slug(sig.split(':', 1)[-1]) or 'x'}-{hashlib.sha1(sig.encode()).hexdigest()[:6]}"


def group(fs: list[Finding], idx: dict[str, dict]) -> dict[tuple, list[Finding]]:
    """{(runner, kind, signature): findings}. Signature: the normalised error message; for a generic message, and for
    every other kind, the feature tag the failing cases share (the one most specific to the failures: the largest
    share of the cases that have it fail), within a dialect; else the single case."""
    freq = Counter(f for c in cases() for f in c.features)
    out: dict[tuple, list[Finding]] = defaultdict(list)
    rest: dict[tuple, list[Finding]] = defaultdict(list)
    for f in fs:
        sig = normalise_message(f.message) if f.kind == "parse-error" else ""
        if sig and not is_generic(sig):
            out[(f.runner, f.kind, "msg:" + sig)].append(f)
        else:
            rest[(f.runner, f.kind, idx[f.key]["dialect_id"])].append(f)
    for (runner, kind, dialect), lst in rest.items():
        left = list(lst)
        while left:
            by_feature: dict[str, set[str]] = defaultdict(set)
            for f in left:
                for ft in idx[f.key]["case"].features:
                    by_feature[ft].add(f.case)
            shared = [(len(cs) / freq[ft], len(cs), ft) for ft, cs in by_feature.items() if len(cs) >= 2]
            if not shared:
                break
            _, _, best = max(shared, key=lambda t: (t[0], t[1], t[2]))
            take = [f for f in left if best in idx[f.key]["case"].features]
            out[(runner, kind, f"feature:{best}@{dialect}")] += take
            left = [f for f in left if f not in take]
        for f in left:
            out[(runner, kind, f"case:{f.key}")].append(f)
    return out


# ---------------------------------------------------------------- repro

def _lines(s: dict) -> tuple[int, int]:
    if "lines" in s:
        a, _, b = s["lines"].partition("-")
        return int(a), int(b or a)
    return int(s["start"].split(":")[0]), int(s["end"].split(":")[0])


def _words(name: str) -> str:
    return re.sub(r"^.*\.", "", name.strip('"`[]')).lower()


def hints(f: Finding) -> list[str]:
    """Table names and an error snippet that point at the failing statement."""
    out = []
    for it in f.missed + f.extra:
        if f.kind.startswith("column"):
            a, _, b = it.partition(" -> ")
            out += [a.rsplit(".", 1)[0], b.rsplit(".", 1)[0]]
        elif f.kind.startswith("table"):
            out.append(it.split(" ", 1)[-1])
    if f.kind == "parse-error" and (m := re.search(r"(?:statement|unparsable):\s*(.{10,60}?)(?:;|\n|$)", _ANSI.sub("", f.message))):
        out.append("sql:" + m.group(1))
    return [h for h in dict.fromkeys(out) if h][:6]


def pick_statements(unit: dict, f: Finding) -> str:
    """The statement(s) that show the failure: those naming a table in the finding, else the whole script."""
    sql, stmts = unit["sql"], unit.get("statements") or []
    if len(stmts) < 2:
        return sql.strip("\n")
    chosen = []
    for s in stmts:
        low = re.sub(r"\s+", " ", s["text"].lower())
        for h in hints(f):
            needle = re.sub(r"\s+", " ", h[4:].lower())[:25] if h.startswith("sql:") else _words(h)
            if needle and (needle in low if h.startswith("sql:") else re.search(rf"\b{re.escape(needle)}\b", low)):
                chosen.append(s)
                break
    if not chosen or len(chosen) == len(stmts):
        return sql.strip("\n")
    return "\n\n".join(s["text"].strip() for s in chosen)


def clip(text: str) -> tuple[str, bool]:
    lines = text.split("\n")
    return ("\n".join(lines[:MAX_REPRO_LINES]), True) if len(lines) > MAX_REPRO_LINES else (text, False)


def used_tables(unit: dict, sql: str) -> list[dict]:
    """Catalog tables the repro mentions, as adapters.catalog_tables gives them: by schema.name, or by an unqualified name."""
    from .adapters import catalog_tables
    text = re.sub(r'[\[\]"`]', "", sql).lower()
    out = []
    for t in catalog_tables(unit.get("catalog")):
        name = t["name"].lower()
        if (t["schema"] and re.search(rf"(?<![\w.]){re.escape(t['schema'].lower())}\.{re.escape(name)}\b", text)) or \
                re.search(rf"(?<![\w.]){re.escape(name)}\b", text):
            out.append(t)
    return out


def ddl(tables: list[dict]) -> str:
    """CREATE TABLE statements: the schema a tool needs to resolve columns."""
    return "\n".join(f"CREATE TABLE {'.'.join(x for x in (t['schema'], t['name']) if x)} ("
                     + ", ".join(f"{c} {ty}".strip() for c, ty in t["columns"]) + ");" for t in tables)


def tool_dialect(runner: str, unit: dict) -> str | None:
    if runner in NO_DIALECTS:
        return "non-validating" if runner.startswith("sqllineage") else None
    if runner == "sqlparser":
        return unit["dialect_id"]
    return ((unit.get("dialect") or {}).get("parser_dialects") or {}).get(DIALECT_KEY.get(runner, runner))


def snippet(runner: str, kind: str, dialect: str | None, schema: dict | None = None) -> list[str]:
    """At most ten lines that call the tool itself on repro.sql, not ETLAtlas."""
    d = repr(dialect)
    rd = 'open("repro.sql", encoding="utf-8").read()'
    if runner == "sqlglot":
        return ["import sqlglot", f"sql = {rd}", f"for stmt in sqlglot.parse(sql, read={d}):  # raises sqlglot.errors.ParseError", "    print(repr(stmt))"]
    if runner == "sqlfluff":
        what = ('print([s.raw for s in parsed.tree.recursive_crawl("statement", recurse_into=False)])' if kind == "split"
                else 'print([s.raw for s in parsed.tree.recursive_crawl("unparsable")])')
        return ["from sqlfluff.core import Linter", f"sql = {rd}", f"parsed = Linter(dialect={d}).parse_string(sql)",
                "print(parsed.violations)", what]
    if runner in ("sqlparse", "sqlparser"):
        mod = "sqlparse" if runner == "sqlparse" else "sqlparser"
        kw = "" if runner == "sqlparse" else f", dialect={d}"
        return [f"import {mod}", f"sql = {rd}", f"for s in {mod}.split(sql{kw}):", "    print(repr(s))"]
    if runner == "sqllineage":
        lines = ["from sqllineage.runner import LineageRunner"]
        arg = ""
        if schema:
            lines += ["from sqllineage.core.metadata.dummy import DummyMetaDataProvider",
                      f"provider = DummyMetaDataProvider({schema!r})"]
            arg = ", metadata_provider=provider"
        lines += [f"sql = {rd}", f"r = LineageRunner(sql, dialect={d}{arg})", "print(r.source_tables, r.target_tables)"]
        if kind.startswith("column"):
            lines += ["for path in r.get_column_lineage(exclude_subquery_columns=True):", "    print(path)"]
        return lines
    if runner == "sqllineage-sqlparse":
        return ["from sqllineage.runner import LineageRunner  # the sqlparse-based analyzer, deprecated upstream", f"sql = {rd}",
                f"r = LineageRunner(sql, dialect={d})", "print(r.source_tables, r.target_tables)",
                "for path in r.get_column_lineage(exclude_subquery_columns=True):", "    print(path)"]
    if runner == "sqllineage-sqlparser":
        return ["import importlib, pkgutil, sys, sqlparser  # clouddw-sqlparser answers to `import sqlparse`",
                'for m in pkgutil.walk_packages(sqlparser.__path__, "sqlparser."):',
                '    sys.modules["sqlparse" + m.name[len("sqlparser"):]] = importlib.import_module(m.name)',
                'sys.modules["sqlparse"] = sqlparser',
                "from sqllineage.runner import LineageRunner  # import after the aliasing", f"sql = {rd}",
                f"r = LineageRunner(sql, dialect={d})", "print(r.source_tables, r.target_tables)",
                "for path in r.get_column_lineage(exclude_subquery_columns=True):", "    print(path)"]
    if runner == "openlineage-sql":
        lines = ["import openlineage_sql as o", f"sql = {rd}", f"r = o.parse([sql], {d}, None)", "print(r.errors)",
                 "print(r.in_tables, r.out_tables)"]
        return lines + (["for c in r.column_lineage:", "    print(c)"] if kind.startswith("column") else [])
    if runner == "datahub":
        return ["from datahub.sql_parsing.split_statements import split_statements",
                "from datahub.sql_parsing.sqlglot_lineage import create_lineage_sql_parsed_result",
                f"sql = {rd}", "for stmt in split_statements(sql):",
                f"    r = create_lineage_sql_parsed_result(stmt, None, {d}, None, 'PROD', schema_aware=True)",
                "    print(r.in_tables, r.out_tables, r.debug_info.table_error, r.debug_info.column_error)",
                "    print(r.column_lineage)"]
    if runner == "flowscope":
        hook = ("export async function resolve(s, c, n) { try { return await n(s, c); } catch (e) { if (s.startsWith('.') && !s.endsWith('.js')) "
                "return n(s + '.js', c); throw e; } }\n"
                "export async function load(u, c, n) { return u.endsWith('.json') ? n(u, { ...c, importAttributes: { type: 'json' } }) : n(u, c); }")
        return ["// npm i @pondpilot/flowscope-core, then run as an ES module on Node 22. The hook only lets plain Node resolve the",
                "// package's extensionless imports (it is built for bundlers).",
                'import { register } from "node:module"; import { readFileSync } from "node:fs";',
                f"register('data:text/javascript,' + encodeURIComponent(`{hook}`));",
                'const fs = await import("@pondpilot/flowscope-core");',
                'const wasm = new URL("./node_modules/@pondpilot/flowscope-core/dist/wasm/flowscope_wasm_bg.wasm", import.meta.url);',
                "await fs.initWasm({ wasmUrl: { module_or_path: readFileSync(wasm) } });",
                f'const sql = readFileSync("repro.sql", "utf8");',
                f"const r = await fs.analyzeSql({{ sql, dialect: {json.dumps(dialect)}, options: {{ enableColumnLineage: true }} }});",
                "console.log(r.issues, r.statements.map(s => s.statementType), r.nodes.filter(n => n.type !== 'column').map(n => n.qualifiedName ?? n.label));"]
    return []


def lang(runner: str) -> str:
    return "js" if runner == "flowscope" else "python"


# ---------------------------------------------------------------- drafts

@dataclass
class Draft:
    id: str
    runner: str
    project: str
    kind: str
    signature: str
    title: str
    body: str
    tier: str                       # ready | needs a look
    version: str
    dialect: str
    cases: list[str]
    case_dialects: dict[str, str]
    trust: dict[str, str]
    representative: str
    repo: str | None
    url: str | None = None          # prefilled new-issue link; None = copy only
    link: str | None = None         # new-issue link without the body, when the body does not fit or the form cannot take it
    note: str = ""                  # why there is no prefilled link
    state: str = "draft"            # draft | filed | not-a-bug | fixed
    filed_url: str | None = None
    reason: str = ""
    fixed_in: str | None = None
    terms: list[str] = field(default_factory=list)
    unit_count: int = 0

    def as_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


def _version_num(v: str) -> tuple:
    m = re.match(r"\d+(?:\.\d+)*", v or "")
    return tuple(int(x) for x in m.group().split(".")) if m else ()


def newer(latest: str | None, current: str) -> bool:
    return bool(latest and _version_num(latest) > _version_num(current) > ())


def case_url(case_id: str) -> str:
    return f"{SITE}/cases/{case_id.replace('/', '.')}.html"


def evidence(c: Case) -> str:
    p = c.manifest.get("provenance", {})
    ts = trust_status(c)
    if ts == "engine-verified":
        v = next(v for v in p["verified"] if {"execute", "execute-seeded", "lineage-trace"} & set(v.get("checks", [])))
        raw = str(v.get("version", ""))
        ver = (re.search(r"\d+(?:\.\d+)+", raw) or re.search(r"\d+\w*", raw) or re.match(r"", raw)).group()
        return (f"The statements run on {v.get('engine', 'the engine')} {ver}".rstrip() + f" (checks: {', '.join(v.get('checks', []))}; "
                f"{v.get('date', '')}), so the expected result is what the database does.")
    if ts == "reviewed":
        return f"The expected result was reviewed by a maintainer ({p.get('reviewed_by')}) against the vendor's documentation."
    if ts == "ai-reviewed":
        return ("The expected result was checked against vendor documentation by an AI review and not yet by a person "
                "or on the engine, so please treat it as a claim to confirm.")
    return "The expected result has not been reviewed."


def describe(f: Finding, kind: str) -> tuple[str, str, str]:
    """(what is wrong in a few words, expected, actual) for a finding."""
    def bullets(x, n=6):
        return "\n".join(f"- `{i}`" for i in x[:n]) + (f"\n- ... and {len(x) - n} more" if len(x) > n else "")
    if kind == "parse-error":
        return ("fails to parse", "The statement(s) parse without an error.", f"The tool reports an error:\n\n```\n{_ANSI.sub('', f.message)[:300]}\n```")
    if kind == "split":
        return ("splits the script into the wrong statements",
                "These statements, each on its own:\n\n" + (bullets([re.sub(r'\s+', ' ', m)[:120] for m in f.missed]) or "- (none missing)"),
                "These were returned instead:\n\n" + (bullets([re.sub(r"\s+", " ", x)[:120] for x in f.extra]) or "- (nothing extra)"))
    what, noun = {"table-missed": ("misses tables", "tables"), "table-extra": ("reports tables that are not used", "tables"),
                  "column-missed": ("misses column lineage", "column edges (source -> target)"),
                  "column-extra": ("reports column edges that do not exist", "column edges (source -> target)")}[kind]
    if kind.endswith("missed"):
        return (what, f"The output includes these {noun}:\n\n{bullets(f.missed)}", "None of them is in the output.")
    return (what, f"None of these {noun} is in the output:\n\n{bullets(f.extra)}", "The output includes them.")


def heading(h: str, style: dict) -> str:
    return f"### {h}" if style.get("heading") == "h3" else f"**{h}**"


def render(style: dict, parts: dict[str, str]) -> str:
    out = []
    for sec in style.get("sections", []):
        body = "\n\n".join(parts[p] for p in sec["parts"] if parts.get(p))
        if body:
            out += [heading(sec["heading"], style), "", body, ""]
    return "\n".join(out).rstrip() + "\n"


def make_title(prefix: str, kind: str, dialect_name: str, rep: Case, sig: str, ncases: int) -> str:
    where = f"{dialect_name}: " if dialect_name else ""
    if kind == "parse-error" and sig.startswith("msg:") and ncases > 1:
        t = f"{where}parse error: {sig[4:]}"
    else:
        subject = rep.manifest.get("title", rep.id)
        if sig.startswith("feature:"):
            ft = sig[8:].split("@")[0]
            subject = features().get(ft, {}).get("title", ft)
        subject = re.sub(r"\s+", " ", subject).strip().rstrip(".")
        what = {"parse-error": "fails to parse", "split": "wrong statement split", "table-missed": "misses tables",
                "table-extra": "extra tables", "column-missed": "misses column lineage", "column-extra": "extra column lineage"}[kind]
        t = f"{where}{subject} {what}" if kind == "parse-error" else f"{where}{subject}: {what}"
    return prefix + (t if len(t) <= 100 else t[:97].rstrip() + "...")


def make_url(repo: str | None, tmpl: dict | None, title: str, body: str, parts: dict[str, str], style: dict) -> tuple[str | None, str | None, str]:
    """(prefilled link, link without a body, why not prefilled)."""
    if not repo:
        return None, None, "the upstream repository is not known: copy the Markdown and file it where the project takes bug reports"
    base = f"https://github.com/{repo}/issues/new"
    q: dict[str, str] = {}
    if tmpl:
        q["template"] = tmpl["file"]
    q["title"] = title
    plain = base + "?" + urlencode(q, quote_via=quote)
    if tmpl and tmpl.get("kind") == "form":
        fields = tmpl.get("fields") or {}
        if not fields:
            return None, plain, "this repository's issue form has no field ids, so only the title can be prefilled: paste the Markdown into its fields"
        for fid, roles in fields.items():
            q[fid] = "\n\n".join(parts[r] for r in roles if parts.get(r))
    else:
        q["body"] = body
    url = base + "?" + urlencode(q, quote_via=quote)
    if len(url) > MAX_URL:
        return None, plain, f"too long to prefill ({len(url)} characters): open the issue and paste the Markdown"
    return url, None, ""


def terms_for(sig: str, rep_feats: list[str]) -> list[str]:
    stop = {"error", "found", "expected", "unexpected", "token", "invalid", "parse", "syntax", "statement", "section",
            "unparsable", "exception", "with", "after", "from", "this", "that", "keyword", "required", "missing"}
    if sig.startswith("msg:"):
        words = re.findall(r"[A-Za-z]{4,}", re.sub(r"\b\w+(Error|Exception)\b", "", sig[4:]))
    else:
        words = re.findall(r"[a-z]{3,}", sig.split(":", 1)[1].split("@")[0].lower()) if sig.startswith("feature:") else []
        if not words:
            words = [w for ft in rep_feats[:1] for w in re.findall(r"[a-z]{3,}", ft)]
    return [w for w in dict.fromkeys(w.lower() for w in words) if w not in stop][:4]


def build_draft(runner: str, kind: str, sig: str, fs: list[Finding], idx: dict[str, dict], res: dict, up: dict) -> Draft:
    proj_key = up["runners"][runner]["project"]
    proj = up["projects"][proj_key]
    style = up["styles"].get(proj["style"]) or {"sections": []}
    csmap = {c.id: c for c in (idx[f.key]["case"] for f in fs)}
    tr = {cid: trust_status(c) for cid, c in csmap.items()}

    def rank(f):  # the most trusted case first, then the shortest script
        return (trust_status(idx[f.key]["case"]) not in READY, len(idx[f.key]["sql"]), f.key)
    rep = min(fs, key=rank)
    unit, repc = idx[rep.key], idx[rep.key]["case"]
    dname = (unit.get("dialect") or {}).get("name") or unit["dialect_id"] or ""
    did = unit["dialect_id"] or ""
    tdialect = tool_dialect(runner, unit)
    sql, clipped = clip(pick_statements(unit, rep))
    ver = res["version"]
    used = used_tables(unit, sql) if kind.startswith("column") else []
    schema_ddl = ddl(used)
    schema = {f"{t['schema'] or 'dbo'}.{t['name']}": [c for c, _ in t["columns"]] for t in used} if runner == "sqllineage" and used else None
    snip = snippet(runner, kind, tdialect, schema)
    what, exp, act = describe(rep, kind)
    ccount = len(csmap)
    others = [c for c in sorted(csmap) if c != repc.id]
    parts: dict[str, str] = {}
    scope = f" ({ccount} ETLAtlas cases fail this way)" if ccount > 1 else ""
    parts["summary"] = (f"{proj['name']} {ver} {what} for `{unit['dialect_id']}` input{scope}. The repro below is the smallest affected case, "
                        f"`{repc.id}`: {repc.manifest.get('title', '')}.")
    parts["sql"] = ("Save as `repro.sql`" + (" (shortened: the first %d lines of the case)" % MAX_REPRO_LINES if clipped else "") + ":\n\n```sql\n"
                    + sql + "\n```" + (f"\n\nSchema the tool is given (only needed to resolve columns):\n\n```sql\n{schema_ddl}\n```" if schema_ddl else ""))
    parts["repro"] = ("```" + lang(runner) + "\n" + "\n".join(snip) + "\n```") if snip else ""
    parts["expected"] = exp
    parts["actual"] = act
    parts["versions"] = f"- {proj['name']}: {ver}\n- Not yet checked against the latest `main`: please say if it already works there."
    parts["dialect"] = f"Dialect: `{tdialect}` (ETLAtlas dialect `{unit['dialect_id']}`: {dname})" if tdialect else f"Dialect: none ({proj['name']} has no dialects)"
    parts["config"] = "No configuration file: defaults, with the dialect passed in code."
    ref = repc.manifest.get("provenance", {}).get("reference")
    parts["docs"] = "SQL parser" if proj["style"] == "openlineage" else (ref or "")
    parts["affected"] = ("Also affected (" + str(len(others)) + " more):\n\n" + "\n".join(
        f"- [{o}]({case_url(o)}) ({csmap[o].dialect or csmap[o].tool}, {tr[o]})" for o in others[:15])
        + (f"\n- ... and {len(others) - 15} more" if len(others) > 15 else "")) if others else ""
    parts["evidence"] = evidence(repc) + (f" Reference: {ref}" if ref else "")
    parts["note"] = (f"Found by the [ETLAtlas benchmark]({SITE}/) ([case page]({case_url(repc.id)})), which scores SQL and ETL lineage parsers "
                     "against answers taken from the real engines and vendor documentation. This issue was drafted with AI assistance "
                     "and filed by a person. Please say if it is out of scope for the project.")
    body = render(style, parts)
    title = make_title(proj.get("title_prefix", ""), kind, did, repc, sig, ccount)
    url, link, note = make_url(proj.get("repo"), proj.get("template"), title, body, parts, style)
    return Draft(id=draft_id(runner, kind, sig), runner=runner, project=proj_key, kind=kind, signature=sig, title=title, body=body,
                 tier="ready" if all(t in READY for t in tr.values()) else "needs a look", version=ver, dialect=dname,
                 cases=sorted(csmap), case_dialects={k: v.dialect or v.tool or "" for k, v in csmap.items()}, trust=tr,
                 representative=repc.id, repo=proj.get("repo"), url=url, link=link, note=note,
                 terms=terms_for(sig, list(repc.features)), unit_count=len(fs))


@dataclass
class Report:
    drafts: list[Draft]
    excluded: Counter
    fixed: list[dict]
    skipped_runners: dict[str, str]
    unknown_runners: list[str]
    versions: dict[str, str]


def match_ledger(d: Draft, ledger: dict) -> dict | None:
    e = ledger.get(d.id)
    if e:
        return e
    for e in ledger.values():  # regrouped since it was filed: the same runner and kind with a case in common
        if e.get("runner") == d.runner and e.get("kind") == d.kind and set(e.get("cases", [])) & set(d.cases):
            return e
    return None


def make_report(results: list[dict], ledger: dict | None = None, up: dict | None = None, runners: list[str] | None = None,
                idx: dict[str, dict] | None = None) -> Report:
    up, ledger = up or load_upstreams(), ledger if ledger is not None else load_ledger()
    idx = idx if idx is not None else unit_index()
    counts: Counter = Counter()
    skipped, unknown, drafts, seen, versions = {}, [], [], [], {}
    all_findings: list[Finding] = []
    for res in results:
        r = res["runner"]
        if runners and r not in runners:
            continue
        m = up["runners"].get(r)
        if m is None:
            unknown.append(r)
            continue
        if "skip" in m:
            skipped[r] = m["skip"]
            continue
        versions[r] = res["version"]
        kept = exclude_all(findings(res, idx), idx, counts)
        all_findings += kept
        for (rn, kind, sig), fs in sorted(group(kept, idx).items()):
            drafts.append(build_draft(rn, kind, sig, fs, idx, res, up))
    for d in drafts:
        e = match_ledger(d, ledger)
        if e:
            d.state, d.filed_url, d.reason = e["state"], e.get("url"), e.get("reason", "")
    fixed = []
    live = {(f.runner, f.kind, f.case) for f in all_findings}
    have = {d.id for d in drafts}
    matched = {id(e) for d in drafts if (e := match_ledger(d, ledger))}
    for sid, e in sorted(ledger.items()):
        if e.get("state") != "filed" or sid in have or id(e) in matched or e.get("runner") not in versions:
            continue
        if any((e["runner"], e["kind"], c) in live for c in e.get("cases", [])):
            continue
        fixed.append({"id": sid, "runner": e["runner"], "kind": e["kind"], "url": e.get("url"), "fixed_in": versions[e["runner"]],
                      "filed_version": e.get("version"), "cases": e.get("cases", [])})
    return Report(drafts, counts, fixed, skipped, unknown, versions)


def by_project(drafts: list[Draft]) -> dict[str, list[Draft]]:
    """Visible drafts per project, most affected cases first; projects ordered by the cases they have affected."""
    out: dict[str, list[Draft]] = defaultdict(list)
    for d in drafts:
        if d.state != "not-a-bug":
            out[d.project].append(d)
    for lst in out.values():
        lst.sort(key=lambda d: (-len(d.cases), d.tier != "ready", d.id))
    return dict(sorted(out.items(), key=lambda kv: (-len({c for d in kv[1] for c in d.cases}), kv[0])))


# ---------------------------------------------------------------- upstream checks (network, optional)

def _get(url: str, token: str | None = None, timeout: int = 15):
    import urllib.request
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json" if "github" in url else "application/json",
                                               "User-Agent": "etlatlas-issues", **({"Authorization": f"Bearer {token}"} if token else {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310  fixed https hosts
        return json.loads(r.read().decode("utf-8"))


def latest_versions(up: dict, fetch=_get) -> dict[str, str]:
    """Latest release of each project's package: PyPI or npm. A lookup that fails is left out."""
    out = {}
    for key, p in up["projects"].items():
        pk = p.get("package")
        if not pk:
            continue
        try:
            if pk["registry"] == "pypi":
                out[key] = fetch(f"https://pypi.org/pypi/{pk['name']}/json")["info"]["version"]
            else:
                out[key] = fetch(f"https://registry.npmjs.org/{quote(pk['name'], safe='@')}/latest")["version"]
        except Exception:  # noqa: BLE001  offline, rate limited, renamed: not fatal
            continue
    return out


class Limiter:
    def __init__(self, per_minute: int = PER_MINUTE, clock=time.monotonic, sleep=time.sleep):
        self.gap, self.clock, self.sleep, self.last = 60.0 / per_minute, clock, sleep, None

    def wait(self):
        if self.last is not None and (d := self.gap - (self.clock() - self.last)) > 0:
            self.sleep(d)
        self.last = self.clock()


def find_duplicates(drafts: list[Draft], token: str | None, cache: dict | None = None, fetch=_get, limiter: Limiter | None = None) -> dict:
    """Search each draft's repository for issues that look like it. One request per draft, at most PER_MINUTE a minute,
    cached by query. Without a token nothing is searched. Returns {draft id: [{number, title, url, state, repo}]}."""
    cache = cache if cache is not None else {}
    out: dict[str, list] = {}
    if not token:
        return out
    limiter = limiter or Limiter()
    for d in drafts:
        if not d.repo or not d.terms or d.state in ("filed", "not-a-bug"):
            continue
        q = f"repo:{d.repo} is:issue " + " ".join(d.terms)
        if q not in cache:
            limiter.wait()
            try:
                data = fetch(f"https://api.github.com/search/issues?q={quote(q, safe="")}&per_page=3", token)
            except Exception as e:  # noqa: BLE001  403 or 429 means we are over a limit: stop, keep what we have
                code = getattr(e, "code", None)
                if code in (403, 429):
                    break
                continue
            cache[q] = [{"repo": d.repo, "number": i["number"], "title": i["title"], "url": i["html_url"], "state": i["state"]}
                        for i in data.get("items", [])]
        if cache[q]:
            out[d.id] = cache[q]
    return out


def check_upstream(report: Report, up: dict, token: str | None, path: Path | None = None, fetch=_get, limiter: Limiter | None = None) -> dict:
    """Latest releases and possible duplicates for every draft; written to `path` when given. Never raises."""
    old = {}
    if path and path.is_file():
        try:
            old = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            old = {}
    cache = old.get("queries", {})
    out = {"latest": latest_versions(up, fetch), "duplicates": find_duplicates(report.drafts, token, cache, fetch, limiter),
           "queries": cache, "searched": bool(token)}
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    return out


def load_checks(path: Path | None) -> dict:
    if path and path.is_file():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            return {}
    return {}


# ---------------------------------------------------------------- output

def tiers(drafts: list[Draft]) -> Counter:
    return Counter((d.project, d.tier) for d in drafts if d.state != "not-a-bug")


def to_markdown(rep: Report, up: dict, checks: dict | None = None) -> str:
    checks = checks or {}
    vis = by_project(rep.drafts)
    out = ["# Upstream issue drafts", "",
           "Generated by `etlatlas issues` from the bench results. Nothing here is filed: open each draft's link or copy its "
           "Markdown, and record what you did in `bench/issues.yaml`.", ""]
    out += ["| Project | Drafts | Ready | Needs a look | Cases affected |", "|---|---|---|---|---|"]
    for k, lst in vis.items():
        out.append(f"| {up['projects'][k]['name']} | {len(lst)} | {sum(d.tier == 'ready' for d in lst)} | "
                   f"{sum(d.tier != 'ready' for d in lst)} | {len({c for d in lst for c in d.cases})} |")
    if rep.excluded:
        out += ["", "Excluded as not the tool's fault: " + ", ".join(f"{k} ({v})" for k, v in sorted(rep.excluded.items())) + "."]
    for k, lst in vis.items():
        p = up["projects"][k]
        out += ["", f"## {p['name']}" + (f" ({p['label']})" if p.get("label") else "") + (f" - {p['repo']}" if p.get("repo") else " - no known repository")]
        latest = checks.get("latest", {}).get(k)
        for d in lst:
            out += ["", f"### {d.title}", "",
                    f"- Tier: **{d.tier}** · {d.kind} · {len(d.cases)} case(s) · {d.runner} {d.version} · id `{d.id}`"]
            if newer(latest, d.version):
                out.append(f"- Benchmarked on {d.version}; the latest release is {latest}: re-check before filing.")
            if d.state == "filed":
                out.append(f"- Filed: {d.filed_url}")
            elif d.url:
                out.append(f"- Open on GitHub: {d.url}")
            elif d.link:
                out.append(f"- Open a new issue (title only): {d.link}  ({d.note})")
            else:
                out.append(f"- Copy only: {d.note}")
            for x in checks.get("duplicates", {}).get(d.id, []):
                out.append(f"- Possible duplicate: {x['repo']}#{x['number']} {x['title']} ({x['url']})")
            out += ["", "````markdown", d.body.rstrip(), "````"]
    if rep.fixed:
        out += ["", "## Appear fixed", ""]
        out += [f"- {f['id']}: {f['url']} appears fixed in {f['runner']} {f['fixed_in']}" for f in rep.fixed]
    return "\n".join(out) + "\n"


def to_json(rep: Report, up: dict, checks: dict | None = None) -> str:
    checks = checks or {}
    return json.dumps({
        "drafts": [{**d.as_dict(), "duplicates": checks.get("duplicates", {}).get(d.id, []),
                    "latest": checks.get("latest", {}).get(d.project)} for d in rep.drafts],
        "excluded": dict(rep.excluded), "fixed": rep.fixed, "skipped_runners": rep.skipped_runners,
        "unknown_runners": rep.unknown_runners, "versions": rep.versions}, indent=1, ensure_ascii=False) + "\n"


# ---------------------------------------------------------------- Markdown to HTML (the drafts only)

def _inline(s: str) -> str:
    parts = re.split(r"(`[^`]+`)", s)
    out = []
    for i, p in enumerate(parts):
        if i % 2:
            out.append(f"<code>{escape(p[1:-1])}</code>")
            continue
        p = escape(p)
        p = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2" rel="noopener">\1</a>', p)
        p = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", p)
        out.append(re.sub(r"(?<![\"=>])(https?://[^\s<)]+)", r'<a href="\1" rel="noopener">\1</a>', p))
    return "".join(out)


def md_html(md: str) -> str:
    out, lines, i = [], md.split("\n"), 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("```"):
            j = i + 1
            while j < len(lines) and not lines[j].startswith("```"):
                j += 1
            out.append("<pre><code>" + escape("\n".join(lines[i + 1:j])) + "</code></pre>")
            i = j + 1
        elif ln.startswith("### ") or re.fullmatch(r"\*\*[^*]+\*\*", ln):
            out.append(f"<h4>{_inline(ln[4:] if ln.startswith('### ') else ln[2:-2])}</h4>")
            i += 1
        elif ln.startswith("- "):
            items = []
            while i < len(lines) and lines[i].startswith("- "):
                items.append(f"<li>{_inline(lines[i][2:])}</li>")
                i += 1
            out.append("<ul>" + "".join(items) + "</ul>")
        elif not ln.strip():
            i += 1
        else:
            buf = []
            while i < len(lines) and lines[i].strip() and not lines[i].startswith(("```", "### ", "- ")) \
                    and not re.fullmatch(r"\*\*[^*]+\*\*", lines[i]):
                buf.append(lines[i])
                i += 1
            out.append(f"<p>{_inline(' '.join(buf))}</p>")
    return "\n".join(out)
