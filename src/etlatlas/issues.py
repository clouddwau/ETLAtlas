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
from dataclasses import dataclass, field, replace
from html import escape
from pathlib import Path
from urllib.parse import quote, urlencode

from .core import Case, cases, features, read_yaml, root, trust_status

SITE = "https://clouddwau.github.io/ETLAtlas"
KINDS = ("parse-error", "split", "table-missed", "table-extra", "column-missed", "column-extra")
MAX_URL = 7500           # longer prefilled links are not offered: copy the Markdown instead
MAX_REPRO_LINES = 60
READY = {"engine-verified", "reviewed"}
TOP_PER_PROJECT = 10     # drafts shown per project: the most impactful; the rest are `lower priority`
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
    sql: str | None = None           # the repro: the smallest statement(s) that still fail, without client-side directives
    stmt_kind: str = ""              # kind of the failing statement (a split.yaml type), "" when it is the whole script
    construct: str = ""              # keywords around the error position, for parse errors
    token: str = ""                  # class of the token at the error position, when it is not a keyword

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
    Exclusion("sqlglot-lineage-call", ("sqlglot",), ("parse-error",),
              "An error that starts 'lineage ' was raised inside the adapter's call to sqlglot.lineage.lineage, whose column and scope "
              "arguments are the adapter's choice. Plain sqlglot.parse accepts the statement, so there is no repro to give.",
              _msg(r"^lineage \w+Error")),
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
        f = replace(f, missed=[m for m in f.missed if m not in dm], extra=[x for x in f.extra if x not in dx],
                    message="" if dmsg else f.message)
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


# ---------------------------------------------------------------- client-side directives

# Lines a database client or a loader tool reads, not the database: they are not SQL, so a parser that chokes on them
# is not buggy unless it says it handles them. Per-tool decisions, with the documentation each rests on, are in
# DIRECTIVE_DECISIONS; docs/upstream-issues.md lists them.
DIRECTIVES = {
    "go": "T-SQL batch separator `GO` (sqlcmd, SSMS)",
    "delimiter": "MySQL client command `DELIMITER`",
    "slash": "Oracle `/` buffer-execute line (SQL*Plus)",
    "sqlplus": "other SQL*Plus commands (`SET`, `SPOOL`, `PROMPT`, `WHENEVER`, ...)",
    "bteq": "BTEQ dot commands (`.LOGON`, `.IF`, `.IMPORT`, ...)",
    "fastload-multiload": "Teradata FastLoad and MultiLoad script commands (`LOGON`, `BEGIN LOADING`, `DEFINE`, `.LAYOUT`, ...)",
}
TSQL_FAMILY = {"tsql", "azure-sql", "synapse-dedicated", "synapse-serverless", "fabric-warehouse"}
_GO = re.compile(r"(?im)^[ \t]*GO(?:[ \t]+\d+)?[ \t]*;?[ \t]*$")
_DELIMITER = re.compile(r"(?im)^[ \t]*DELIMITER[ \t]+\S+[ \t]*$")
_SLASH = re.compile(r"(?m)^[ \t]*/[ \t]*$")
_SQLPLUS = re.compile(r"(?im)^[ \t]*(?:SET[ \t]+(?:SERVEROUTPUT|DEFINE|ECHO|FEEDBACK|VERIFY|PAGESIZE|LINESIZE|TERMOUT|HEADING|TIMING|SCAN"
                      r"|SQLBLANKLINES)\b|SPOOL\b|PROMPT\b|WHENEVER[ \t]+(?:SQLERROR|OSERROR)\b|ACCEPT\b|EXIT\b|CONNECT\b|@@?\S+)")


@dataclass(frozen=True)
class DirectiveDecision:
    runners: tuple
    supported: tuple      # directive classes the tool documents support for: its failures on them stay drafts
    doc: str              # where the decision comes from
    reason: str


DIRECTIVE_DECISIONS = (
    DirectiveDecision(("sqlglot",), (), "https://github.com/tobymao/sqlglot/blob/HEAD/README.md",
                      "The README and docs describe parsing SQL in a dialect, nothing about client scripts. The T-SQL tokenizer lists "
                      "GO as a command keyword (sqlglot/dialects/tsql.py) without documenting it as supported."),
    DirectiveDecision(("sqllineage", "sqllineage-sqlparse", "sqllineage-sqlparser"), (),
                      "https://github.com/reata/sqllineage/blob/HEAD/docs/behind_the_scene/how_sqllineage_work.rst",
                      "sqllineage documents lineage from SQL statements; it names no client directive. Its sqlparse-based analyzers "
                      "inherit sqlparse's GO splitting, which is sqlparse's documented feature, not a sqllineage one."),
    DirectiveDecision(("sqlfluff",), ("go", "delimiter", "slash", "bteq"), "https://github.com/sqlfluff/sqlfluff/blob/HEAD/CHANGELOG.md",
                      "SQLFluff parses these on purpose: GO batches for tsql (dialect_tsql.py BatchDelimiterGrammar, `T-SQL: allow leading GO`), "
                      "the Oracle `/` batch delimiter (dialect_oracle.py, `Oracle: Redesign slash as buffer executor`), MySQL DELIMITER "
                      "(`add lexer support for DELIMITER and SOURCE`) and BTEQ statements in the teradata dialect (BteqStatementSegment). "
                      "Only `WHENEVER` and `SET SCAN` of SQL*Plus are covered, and no FastLoad or MultiLoad commands."),
    DirectiveDecision(("sqlparse", "sqlparse-profile", "sqlparser"), (), "https://github.com/andialbrecht/sqlparse/blob/HEAD/CHANGELOG",
                      "These runners only split. Splitting is about statement boundaries, which is where such lines matter "
                      "(the changelog has `Improve splitting of Transact SQL when using GO keyword`), so their split findings are kept; "
                      "they report no parse errors and no lineage."),
    DirectiveDecision(("openlineage-sql",), (), "https://github.com/OpenLineage/OpenLineage/blob/HEAD/integration/sql/README.md",
                      "The README lists the supported dialects and says it extracts lineage from SQL statements; no client directive is mentioned."),
    DirectiveDecision(("datahub",), ("go",), "https://github.com/datahub-project/datahub/blob/HEAD/metadata-ingestion/src/datahub/sql_parsing/split_statements.py",
                      "DataHub's splitter drops GO lines on purpose (`GO is a client batch separator ... GO lines carry no lineage and are dropped`). "
                      "It documents nothing for DELIMITER, `/`, BTEQ or the loader scripts."),
    DirectiveDecision(("flowscope",), (), "https://github.com/pondpilot/flowscope/blob/HEAD/docs/dialect-coverage.md",
                      "FlowScope's dialect docs describe SQL syntax per dialect, with no client directive."),
)
SUPPORTS = {r: set(d.supported) for d in DIRECTIVE_DECISIONS for r in d.runners}
SPLIT_SCOPE = {"sqlparse", "sqlparse-profile", "sqlparser"}   # runners whose job is statement boundaries
NOT_SQL = "script_command"                                    # split.yaml type of a directive statement


def directive_classes(unit: dict) -> set[str]:
    """The client-side directive classes a unit's script contains."""
    sql, d, out = unit["sql"], unit["dialect_id"], set()
    if d in TSQL_FAMILY and _GO.search(sql):
        out.add("go")
    if d == "mysql" and _DELIMITER.search(sql):
        out.add("delimiter")
    if d == "oracle":
        if _SLASH.search(sql):
            out.add("slash")
        if _SQLPLUS.search(sql):
            out.add("sqlplus")
    if any(s.get("type") == NOT_SQL for s in unit.get("statements") or []):
        out.add("fastload-multiload" if "teradata-fastload-mload" in unit["case"].features else "bteq")
    return out


def clean_statements(unit: dict) -> list[dict]:
    """The unit's statements without directives (split.yaml lists GO, `/` and DELIMITER lines as no statement at all and
    types the Teradata commands `script_command`)."""
    return [s for s in unit.get("statements") or [] if s.get("type") != NOT_SQL]


def join_sql(stmts: list[dict]) -> str:
    """Statements as one script. Batch separators and the like no longer divide them, so each gets a `;` of its own."""
    texts = [s["text"].strip() for s in stmts]
    return "\n\n".join(t if t.endswith(";") or i == len(texts) - 1 else t + ";" for i, t in enumerate(texts))


def clean_sql(unit: dict) -> str:
    st = clean_statements(unit)
    return join_sql(st) if st else unit["sql"].strip("\n")


# ---------------------------------------------------------------- probes: the tool, run on the repro alone

def probes_path() -> Path:
    return root() / "bench" / "issue-probes.json"


def probe_key(runner: str, unit_key: str, sql: str) -> str:
    return f"{runner}|{unit_key}|{hashlib.sha1(sql.encode('utf-8')).hexdigest()[:10]}"


def load_probes(path: Path | None = None) -> dict:
    p = path or probes_path()
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("probes", {}) if p.is_file() else {}
    except ValueError:
        return {}


def save_probes(probes: dict, path: Path | None = None) -> Path:
    p = path or probes_path()
    rows = ",\n".join(f" {json.dumps(k)}: {json.dumps(v, ensure_ascii=False, separators=(',', ':'))}" for k, v in sorted(probes.items()))
    p.write_text('{"version": 1, "probes": {\n' + rows + "\n}}\n", encoding="utf-8")   # one probe a line: readable diffs
    return p


def run_probes(requests: list[tuple[str, str, str]], idx: dict[str, dict]) -> dict:
    """Run each tool directly on each (runner, unit key, sql) with the unit's catalog and dialect, and score the answer against
    the unit's expected lineage. {probe key: {version, ok, error, tables, columns}}. A runner that is not installed is skipped."""
    from .bench import RUNNERS, execute, score_unit
    by_runner: dict[str, dict[str, dict]] = defaultdict(dict)
    for runner, key, sql in requests:
        u = idx[key]
        pk = probe_key(runner, key, sql)
        by_runner[runner][pk] = {**{k: u[k] for k in ("case", "dialect_id", "dialect", "catalog", "lineage", "level")},
                                 "key": pk, "sql": sql, "statements": [], "lexical": []}
    out: dict = {}
    for runner, us in by_runner.items():
        try:
            mod, res, skipped = execute(runner, list(us.values()))
        except (ImportError, FileNotFoundError) as e:
            print(f"probe: skip {runner}: {e}")
            continue
        ver = mod.version()
        for pk, u in us.items():
            if pk in skipped or pk not in res:
                continue
            s = score_unit(u, res[pk], getattr(mod, "NAME", runner), RUNNERS[runner][2] & {"L3", "L4"})
            out[pk] = {"version": ver, "ok": s["ok"], "error": s.get("error"),
                       **{k: {w: s[k].get(w, []) for w in ("missed", "extra")} for k in ("tables", "columns") if k in s}}
    return out


def reproduces(f: Finding, p: dict) -> Finding | None:
    """The finding as the probe saw it, or None when the tool does not fail the same way on the repro alone."""
    if f.kind == "parse-error":
        return None if p.get("ok") else replace(f, message=p.get("error") or f.message)
    if not p.get("ok"):
        return None   # the repro does not even parse: a different problem
    layer, which = f.kind.split("-")
    seen = set((p.get(layer + "s") or {}).get(which, []))
    keep = [x for x in getattr(f, which) if x in seen]
    return replace(f, **{which: keep}) if keep else None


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


def dial(runner: str, unit: dict) -> str:
    """The tool's own dialect name (what a maintainer calls it), else ETLAtlas's."""
    return tool_dialect(runner, unit) or unit["dialect_id"] or ""


def _share(left: list[Finding], idx: dict[str, dict], freq: Counter, by_stmt: bool) -> tuple | None:
    """The feature tag (and statement kind, when by_stmt) that most of the failing cases share: the one most specific to the
    failures, i.e. the largest share of the cases that have it. None when no two cases share one."""
    by: dict = defaultdict(set)
    for f in left:
        for ft in idx[f.key]["case"].features:
            by[(ft, f.stmt_kind if by_stmt else None)].add(f.case)
    shared = [(len(cs) / freq[k[0]], len(cs), k) for k, cs in by.items() if len(cs) >= 2]
    return max(shared, key=lambda t: (t[0], t[1], t[2]))[2] if shared else None


def group(fs: list[Finding], idx: dict[str, dict]) -> dict[tuple, list[Finding]]:
    """{(runner, kind, signature): findings}, each one root cause in one dialect.

    A parse error with a specific message groups by the message. A generic one ("Invalid expression", "Expected: ...") groups
    by the failing statement kind and the construct at the error position, so each draft is one bug. Every other kind groups, in
    one dialect, by the feature tag the failing cases share; the single cases left over are merged across dialects when they
    share a feature tag and a statement kind; what remains is one draft per case."""
    freq = Counter(f for c in cases() for f in c.features)
    out: dict[tuple, list[Finding]] = defaultdict(list)
    rest: dict[tuple, list[Finding]] = defaultdict(list)
    for f in fs:
        dl = dial(f.runner, idx[f.key])
        if f.kind == "parse-error":
            norm = normalise_message(f.message)
            if generic_message(norm):
                cls = _CLASS.search(f.message)
                sig = f"at:{dl}:{f.stmt_kind}|{f.construct}|{'' if f.construct else f.token}|{cls.group(1) if cls else ''}|{norm}"
            else:
                sig = f"msg:{dl}:{norm}"
            out[(f.runner, f.kind, sig)].append(f)
        else:
            rest[(f.runner, f.kind, dl)].append(f)
    cross: dict[tuple, list[Finding]] = defaultdict(list)
    for (runner, kind, dl), lst in rest.items():
        left = list(lst)
        while (best := _share(left, idx, freq, False)):
            take = [f for f in left if best[0] in idx[f.key]["case"].features]
            out[(runner, kind, f"feature:{best[0]}@{dl}")] += take
            left = [f for f in left if f not in take]
        cross[(runner, kind)] += left
    for (runner, kind), left in cross.items():
        while (best := _share(left, idx, freq, True)):
            take = [f for f in left if best[0] in idx[f.key]["case"].features and f.stmt_kind == best[1]]
            out[(runner, kind, f"feature:{best[0]}/{(best[1] or 'script').lower().replace(' ', '-')}@*")] += take
            left = [f for f in left if f not in take]
        for f in left:
            out[(runner, kind, f"case:{f.key}")].append(f)
    return out


# ---------------------------------------------------------------- where it failed: statement kind and construct

_POSITION = re.compile(r"(?i)\bline:?\s*(\d+),?\s*(?:col(?:umn)?|position):?\s*(\d+)")
_QUOTED_SQL = re.compile(r"'(?:[^']|'')*'|\"[^\"]*\"|`[^`]*`|--[^\n]*|/\*.*?\*/", re.S)
_WORD = re.compile(r"[A-Za-z_]\w*")
_CLASS = re.compile(r"<class '[\w.]*?(\w+)'>")
# Words that name a clause or a construct, as opposed to a table, a column or glue like FROM and AS.
_KEYWORDS = frozenset("""
SELECT INSERT UPDATE DELETE MERGE INTO USING WITH WHERE GROUP HAVING ORDER JOIN LEFT RIGHT FULL INNER OUTER CROSS APPLY NATURAL UNION
INTERSECT EXCEPT MINUS VALUES SET OUTPUT RETURNING TOP LIMIT OFFSET FETCH OVER PARTITION WINDOW QUALIFY PIVOT UNPIVOT LATERAL UNNEST
FLATTEN OPENJSON OPENROWSET OPENQUERY OPENXML TABLESAMPLE SAMPLE CONNECT START PRIOR MATCHED WHEN CASE CREATE ALTER DROP TRUNCATE TABLE
VIEW MATERIALIZED EXTERNAL DATA SOURCE FORMAT FILE LOCATION COPY UNLOAD GRANT REVOKE EXEC EXECUTE DECLARE BEGIN IF WHILE FOR LOOP CURSOR
PROCEDURE FUNCTION PACKAGE BODY TRIGGER INDEX TEMPORARY TEMP DISTINCT CLUSTER DISTRIBUTE SORT STORED PARTITIONED REPLACE DUPLICATE KEY
CONFLICT DO NOTHING MODEL RECURSIVE ROWS RANGE BULK COMMIT ROLLBACK TRANSACTION USE REFRESH OPTIMIZE REPAIR CLONE RENAME STAGE SCHEMA
DATABASE SYNONYM CALL BLOCK ANALYZE VACUUM COMMENT TABLES FILES CREDENTIAL IDENTITY DISTRIBUTION TABLOCK HINT OPTION READ OF TO
""".split())
_NOISE = frozenset({"OF", "TO", "READ", "USE", "DO", "NOTHING", "IF", "FOR", "CASE", "WHEN", "OPTION"})


def _offset(text: str, line: int, col: int) -> int:
    lines = text.split("\n")
    return sum(len(x) + 1 for x in lines[:line - 1]) + col - 1


def statement_kind_name(stmt: dict | None, text: str = "") -> str:
    if stmt and stmt.get("type"):
        return stmt["type"].replace("_", " ").upper()
    return " ".join(w.upper() for w in _WORD.findall(text)[:2])


def locate(f: Finding, unit: dict) -> tuple[dict | None, int | None]:
    """(failing statement, offset of the error inside it) for a parse error, from what the message says. Positions are in the
    script for most tools and in the statement for DataHub, which parses statement by statement. Either may be None."""
    msg = _ANSI.sub("", f.message)
    stmts = unit.get("statements") or []
    flat = lambda t: re.sub(r"\s+", " ", t).strip().lower()   # noqa: E731
    named = re.search(r"(?:\bstatement:|\bSQL:\n)\s*(.{12,}?)(?:;\s*\w*(?:Error|Exception)\b|$)", msg, re.S)
    pos = _POSITION.search(msg)
    if named:
        head = flat(named.group(1))[:30]
        st = next((s for s in stmts if flat(s["text"]).startswith(head)), None)
        if st and pos and f.runner == "datahub":
            return st, _offset(st["text"], int(pos.group(1)), int(pos.group(2)))
        return st, None
    if not pos:
        return None, None
    line, col = int(pos.group(1)), int(pos.group(2))
    if f.runner == "datahub":   # relative to a statement we cannot tell: only when there is just one
        return (stmts[0], _offset(stmts[0]["text"], line, col)) if len(stmts) == 1 else (None, None)
    for s in stmts:
        a, b = _lines(s)
        if a <= line <= b:
            origin = _offset(unit["sql"], a, 1)
            at = _offset(unit["sql"], line, col) - origin
            return s, at if 0 <= at < len(s["text"]) + 2 else None
    return None, None


def construct_of(text: str, off: int | None, kind: str) -> tuple[str, str]:
    """(keywords up to the error, class of the token there when it is not a keyword), e.g. ('OUTPUT INTO', '')."""
    masked = _QUOTED_SQL.sub(lambda m: " " * len(m.group()), text)
    words = [(m.start(), m.end(), m.group().upper()) for m in _WORD.finditer(masked)]
    skip = set(kind.split()) | _NOISE
    kws = [(a, b, w) for a, b, w in words if w in _KEYWORDS and w not in skip]
    if off is None:
        return " ".join(dict.fromkeys(w for _, _, w in kws[:3])), ""
    path = list(dict.fromkeys(w for a, _, w in kws if a <= off))[-3:]
    ch = text[off:off + 1]
    at = next((w for a, b, w in words if a <= off < b), None)
    if at in _KEYWORDS:
        tok = ""
    elif (ch and ch in "'\"`") or (off < len(text) and _QUOTED_SQL.match(text, off)):
        tok = "string literal"
    elif at:
        tok = "identifier"
    elif ch.isdigit():
        tok = "number"
    else:
        tok = f"'{ch}'" if ch.strip() else ""
    return " ".join(path), tok


def generic_message(sig: str, msg: str = "") -> bool:
    """A message that does not say what construct failed ('Invalid expression', 'Expected: ...', 'unparsable'): grouping by it
    alone would lump unrelated failures."""
    return is_generic(sig) or bool(re.search(
        r"(?i)invalid expression|unexpected token|\bexpect(?:ed|ing)\b|required keyword|unsupported syntax for statement|"
        r"no attribute|SQLLineageException", sig))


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


def pick(unit: dict, f: Finding, pool: list[dict]) -> list[dict]:
    """The statements (from `pool`) that show a lineage failure: those naming a table in the finding; none when that is all
    of them or none."""
    if len(pool) < 2:
        return []
    chosen = []
    for s in pool:
        low = re.sub(r"\s+", " ", s["text"].lower())
        for h in hints(f):
            needle = re.sub(r"\s+", " ", h[4:].lower())[:25] if h.startswith("sql:") else _words(h)
            if needle and (needle in low if h.startswith("sql:") else re.search(rf"\b{re.escape(needle)}\b", low)):
                chosen.append(s)
                break
    return [] if not chosen or len(chosen) == len(pool) else chosen


def candidates(f: Finding, unit: dict, dirs: set[str]) -> list[tuple[str, dict | None]]:
    """What to run the tool on, smallest first: [(sql, the statement it is, or None for a whole script)]. With directives the
    tool does not support, they are left out of every candidate."""
    out: list[tuple[str, dict | None]] = []
    if f.kind == "parse-error":
        st = locate(f, unit)[0]
        if st and st.get("type") != NOT_SQL:
            out.append((st["text"].strip(), st))
    else:
        chosen = pick(unit, f, clean_statements(unit) if dirs else unit.get("statements") or [])
        if chosen:
            out.append((join_sql(chosen) if dirs else "\n\n".join(s["text"].strip() for s in chosen), chosen[0]))
    out.append((clean_sql(unit) if dirs else unit["sql"].strip("\n"), None))
    seen: set[str] = set()
    return [c for c in out if not (c[0] in seen or seen.add(c[0]))]


def _msg_offset(sql: str, message: str) -> int | None:
    m = _POSITION.search(_ANSI.sub("", message))
    off = _offset(sql, int(m.group(1)), int(m.group(2))) if m else None
    return off if off is not None and 0 <= off < len(sql) + 2 else None


def shrinks(f: Finding, sql: str, unit: dict, dirs: set[str]) -> list[tuple[str, dict]]:
    """A script that fails to parse, narrowed to single statements to try: the one the error position falls in, else each
    statement, smallest first."""
    pool = [s for s in (clean_statements(unit) if dirs else unit.get("statements") or []) if s["text"].strip() and s["text"].strip() != sql]
    if len(pool) < 1 or len(pool) > 12:
        return []
    rest = sorted(((s["text"].strip(), s) for s in pool), key=lambda t: len(t[0]))
    off = _msg_offset(sql, f.message) if f.runner != "datahub" else None
    if off is not None:   # the located one first; some tools count lines from the statement, not the script, so try the rest too
        for s in pool:
            i = sql.find(s["text"].strip())
            if 0 <= i <= off <= i + len(s["text"].strip()):
                return [(s["text"].strip(), s)] + [t for t in rest if t[0] != s["text"].strip()]
    return rest


NO_TERMINATOR = "statements without a `;` between them"
BOUNDARY = "statement boundary"


def boundary_pair(f: Finding, sql: str, unit: dict, dirs: set[str]) -> tuple[str, str] | None:
    """When every statement parses alone but the script does not: the two statements around the error position, as they stand
    in the script, and which kind of boundary it is."""
    off = _msg_offset(sql, f.message)
    pool = [s for s in (clean_statements(unit) if dirs else unit.get("statements") or []) if s["text"].strip()]
    if off is None:
        return None
    spans = [(sql.find(s["text"].strip()), s["text"].strip()) for s in pool]
    spans = [(i, i + len(t)) for i, t in spans if i >= 0]
    for n, (a, b) in enumerate(spans):
        if a <= off <= b and n > 0:
            before = sql[:a].rstrip()
            return sql[spans[n - 1][0]:b], (NO_TERMINATOR if not before.endswith(";") else BOUNDARY)
    return None


def _annotate(f: Finding, unit: dict, sql: str, st: dict | None, probed: bool, boundary: str = "") -> Finding:
    """Set the repro and, for a parse error, where it failed: statement kind, construct, token class."""
    if boundary:
        return replace(f, sql=sql, stmt_kind=boundary, construct="", token="")
    if f.kind != "parse-error":
        return replace(f, sql=sql, stmt_kind=statement_kind_name(st) if st else "")
    off = _msg_offset(sql, f.message) if probed else (locate(f, unit)[1] if st else None)
    if st is None and probed and off is not None and f.runner != "datahub":   # a whole script: which statement is it in?
        for s in unit.get("statements") or []:
            i = sql.find(s["text"].strip())
            if s.get("type") != NOT_SQL and 0 <= i <= off <= i + len(s["text"].strip()):
                st, sql_stmt, off = s, s["text"].strip(), off - i
                construct, tok = construct_of(sql_stmt, off, statement_kind_name(st))
                return replace(f, sql=sql, stmt_kind=statement_kind_name(st), construct=construct, token=tok)
    kind = statement_kind_name(st) if st else ""
    construct, tok = construct_of(sql, off, kind or statement_kind_name(None, sql))
    return replace(f, sql=sql, stmt_kind=kind, construct=construct, token=tok)


def refine(f: Finding, unit: dict, probes: dict, version: str, counts: Counter, need: list | None) -> Finding | None:
    """Turn a finding into one a maintainer can act on: drop what client-side directives caused, and give it a repro, the
    smallest statement(s) that still fail when the tool is run on them alone.

    A probe (the tool run directly on the repro, see run_probes) decides. Without directives a missing probe is not fatal: the
    benchmark already saw the failure. With directives the tool does not support a failure counts only if a probe shows it
    survives their removal, so a missing probe drops the finding (`client-directives-unverified`)."""
    dirs = directive_classes(unit) - SUPPORTS.get(f.runner, set())
    if f.kind == "split":
        if dirs and f.runner not in SPLIT_SCOPE:
            counts["client-directives"] += 1
            return None
        return replace(f, sql=unit["sql"].strip("\n"))
    missing = False

    def probe(sql: str) -> Finding | None | bool:
        """The finding as the tool shows it on `sql`; None: it does not fail there; False: not probed (yet)."""
        p = probes.get(probe_key(f.runner, f.key, sql))
        if p and p.get("version") == version:
            return reproduces(f, p)
        if need is not None:
            need.append((f.runner, f.key, sql))
        return False
    cands = candidates(f, unit, dirs)
    for sql, st in cands:
        r = probe(sql)
        if r is False:
            missing = True
            if not dirs:
                return _annotate(f, unit, sql, st, False)   # not probed, but the benchmark saw it fail
            continue
        if r is None:
            continue
        if st is None and r.kind == "parse-error":          # a whole script: narrow it to the statement that fails
            tried = True
            for sub, sst in shrinks(r, sql, unit, dirs):
                r2 = probe(sub)
                if r2:
                    return _annotate(r2, unit, sub, sst, True)
                tried = tried and r2 is None
            if tried and (pair := boundary_pair(r, sql, unit, dirs)):   # every statement parses alone: the boundary is the bug
                r3 = probe(pair[0])
                if r3:
                    return _annotate(r3, unit, pair[0], None, True, pair[1])
        return _annotate(r, unit, sql, st, True)
    if dirs:
        counts["client-directives-unverified" if missing else "client-directives"] += 1
        return None
    return _annotate(f, unit, cands[-1][0], None, False)   # every probe said no, though the benchmark saw it fail: the script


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
    priority: str = "top"           # top: among the project's TOP_PER_PROJECT most impactful drafts; lower: the rest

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


def sig_dialect(sig: str) -> str | None:
    """The tool dialect a signature is for; '' for a group across dialects; None for a single case (the rep's own)."""
    if sig.startswith(("msg:", "at:")):
        return sig.split(":", 2)[1]
    if sig.startswith("feature:"):
        d = sig.rsplit("@", 1)[-1]
        return "" if d == "*" else d
    return None


def make_title(prefix: str, kind: str, dl: str, rep: Case, sig: str, subject_ft: str | None = None) -> str:
    """Names the construct, never the raw error text: `tsql: DELETE ... OUTPUT ... INTO fails to parse`."""
    where = f"{dl}: " if dl else ""
    what = {"parse-error": "fails to parse", "split": "wrong statement split", "table-missed": "misses tables",
            "table-extra": "extra tables", "column-missed": "misses column lineage", "column-extra": "extra column lineage"}[kind]
    subject = rep.manifest.get("title", rep.id)
    if sig.startswith("feature:"):
        ft = sig[8:].split("@")[0].split("/")[0]
        subject = features().get(ft, {}).get("title", ft)
    elif subject_ft:
        subject = features().get(subject_ft, {}).get("title", subject_ft)
    if sig.startswith("at:"):
        stmt, construct = (sig.split(":", 2)[2].split("|") + ["", ""])[:2]
        if stmt == NO_TERMINATOR:
            t = f"{where}{stmt} fail to parse"
            return prefix + (t if len(t) <= 100 else t[:97].rstrip() + "...")
        if stmt:
            t = f"{where}{stmt} … " + " … ".join(construct.split()) + f" {what}" if construct else f"{where}{stmt} {what}"
            return prefix + (t if len(t) <= 100 else t[:97].rstrip() + "...")
    subject = re.sub(r"\s+", " ", subject).strip().rstrip(".")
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

    def rank(f):  # the most trusted case first, then the shortest repro
        return (trust_status(idx[f.key]["case"]) not in READY, len(f.sql or idx[f.key]["sql"]), f.key)
    rep = min(fs, key=rank)
    unit, repc = idx[rep.key], idx[rep.key]["case"]
    dname = (unit.get("dialect") or {}).get("name") or unit["dialect_id"] or ""
    did = unit["dialect_id"] or ""
    tdialect = tool_dialect(runner, unit)
    sql, clipped = clip(rep.sql or unit["sql"].strip("\n"))
    dirs = directive_classes(unit) - SUPPORTS.get(runner, set())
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
    parts["summary"] = (f"{proj['name']} {ver} {what} for `{unit['dialect_id']}` input{scope}. The repro below comes from the representative "
                        f"case, `{repc.id}` ({trust_status(repc)}): {repc.manifest.get('title', '')}.")
    left_out = (" Client-side lines the tool does not claim to handle (" + ", ".join(DIRECTIVES[d].split(" (")[0] for d in sorted(dirs))
                + ") are left out: the statements are run on their own.") if dirs and kind != "split" else ""
    parts["sql"] = ("Save as `repro.sql`" + (" (shortened: the first %d lines of the case)" % MAX_REPRO_LINES if clipped else "") + "." + left_out
                    + "\n\n```sql\n"
                    + sql + "\n```" + (f"\n\nSchema the tool is given (only needed to resolve columns):\n\n```sql\n{schema_ddl}\n```" if schema_ddl else ""))
    parts["repro"] = ("```" + lang(runner) + "\n" + "\n".join(snip) + "\n```") if snip else ""
    parts["expected"] = exp
    parts["actual"] = act
    parts["versions"] = f"- {proj['name']}: {ver}\n- Not yet checked against the latest `main`: please say if it already works there."
    parts["dialect"] = f"Dialect: `{tdialect}` (ETLAtlas dialect `{unit['dialect_id']}`: {dname})" if tdialect else f"Dialect: none ({proj['name']} has no dialects)"
    parts["config"] = "No configuration file: defaults, with the dialect passed in code."
    ref = repc.manifest.get("provenance", {}).get("reference")
    parts["docs"] = "SQL parser" if proj["style"] == "openlineage" else (ref or "")
    parts["affected"] = ("Also affected (" + str(len(others)) + " more; the label is how each case's expected result was checked):\n\n" + "\n".join(
        f"- [{o}]({case_url(o)}) ({csmap[o].dialect or csmap[o].tool}, {tr[o]})" for o in others[:15])
        + (f"\n- ... and {len(others) - 15} more" if len(others) > 15 else "")) if others else ""
    parts["evidence"] = evidence(repc) + (f" Reference: {ref}" if ref else "")
    parts["note"] = (f"Found by the [ETLAtlas benchmark]({SITE}/) ([case page]({case_url(repc.id)})), which scores SQL and ETL lineage parsers "
                     "against answers taken from the real engines and vendor documentation. This issue was drafted with AI assistance "
                     "and filed by a person. Please say if it is out of scope for the project.")
    body = render(style, parts)
    dl = sig_dialect(sig)
    dl = dial(runner, unit) if dl is None else dl
    ft = _share(fs, idx, Counter(f for c in cases() for f in c.features), False) if sig.startswith("msg:") and ccount > 1 else None
    title = make_title(proj.get("title_prefix", ""), kind, dl, repc, sig, ft[0] if ft else None)
    url, link, note = make_url(proj.get("repo"), proj.get("template"), title, body, parts, style)
    return Draft(id=draft_id(runner, kind, sig), runner=runner, project=proj_key, kind=kind, signature=sig, title=title, body=body,
                 tier="ready" if tr[repc.id] in READY else "needs a look", version=ver, dialect=dname,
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
                idx: dict[str, dict] | None = None, probes: dict | None = None, need: list | None = None) -> Report:
    """`probes`: what the tools did on each repro alone (load_probes); without them, a failure that may come from a client-side
    directive is not drafted. `need` collects the (runner, unit key, sql) that a probe is missing for."""
    up, ledger = up or load_upstreams(), ledger if ledger is not None else load_ledger()
    idx = idx if idx is not None else unit_index()
    probes = probes or {}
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
        kept = [g for f in exclude_all(findings(res, idx), idx, counts)
                if (g := refine(f, idx[f.key], probes, res["version"], counts, need)) is not None]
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
    by_project(drafts)   # sets each draft's priority
    return Report(drafts, counts, fixed, skipped, unknown, versions)


def by_project(drafts: list[Draft]) -> dict[str, list[Draft]]:
    """Visible drafts per project: ready first, then most affected cases. The first TOP_PER_PROJECT are `top` priority, the rest
    `lower`. Projects are ordered by the cases they have affected."""
    out: dict[str, list[Draft]] = defaultdict(list)
    for d in drafts:
        if d.state != "not-a-bug":
            out[d.project].append(d)
    for lst in out.values():
        lst.sort(key=lambda d: (d.tier != "ready", -len(d.cases), d.id))
        for i, d in enumerate(lst):
            d.priority = "top" if i < TOP_PER_PROJECT else "lower"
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


def to_markdown(rep: Report, up: dict, checks: dict | None = None, show_all: bool = False) -> str:
    checks = checks or {}
    vis = by_project(rep.drafts)
    out = ["# Upstream issue drafts", "",
           "Generated by `etlatlas issues` from the bench results. Nothing here is filed: open each draft's link or copy its "
           "Markdown, and record what you did in `bench/issues.yaml`.", ""]
    out += ["| Project | Drafts | Shown | Ready | Needs a look | Cases affected |", "|---|---|---|---|---|---|"]
    for k, lst in vis.items():
        out.append(f"| {up['projects'][k]['name']} | {len(lst)} | {len(lst) if show_all else min(len(lst), TOP_PER_PROJECT)} | "
                   f"{sum(d.tier == 'ready' for d in lst)} | {sum(d.tier != 'ready' for d in lst)} | {len({c for d in lst for c in d.cases})} |")
    out += ["", f"Each project shows its {TOP_PER_PROJECT} most impactful drafts (ready first, then by cases affected); "
            "`etlatlas issues --all` lists the rest, marked lower priority."]
    if rep.excluded:
        out += ["", "Excluded as not the tool's fault: " + ", ".join(f"{k} ({v})" for k, v in sorted(rep.excluded.items())) + "."]
    for k, lst in vis.items():
        p = up["projects"][k]
        out += ["", f"## {p['name']}" + (f" ({p['label']})" if p.get("label") else "") + (f" - {p['repo']}" if p.get("repo") else " - no known repository")]
        latest = checks.get("latest", {}).get(k)
        for d in lst if show_all else lst[:TOP_PER_PROJECT]:
            out += ["", f"### {d.title}", "",
                    f"- Tier: **{d.tier}** · {d.kind} · {len(d.cases)} case(s) · {d.runner} {d.version} · id `{d.id}`"
                    + (" · lower priority" if d.priority == "lower" else "")]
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
        if len(lst) > TOP_PER_PROJECT and not show_all:
            out += ["", f"{len(lst) - TOP_PER_PROJECT} more drafts for {p['name']} are lower priority: `etlatlas issues --all`."]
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
