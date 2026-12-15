"""`etlatlas verify`: check corpus cases against real engines in local Docker and record the evidence.

An engine is ground truth, a parser is not. Each case is run statement by statement on the engine and the
result is written to `provenance.verified` in case.yaml (only with --write, only for the checks that passed).

Checks (the `checks` values of a `verified` entry):
  parse            the engine's parser accepts every statement, without name resolution
  compile          the engine plans every statement against the case's catalog tables, without running it
  execute          every statement runs, in split.yaml order, against empty catalog tables
  execute-seeded   the same after inserting one plausible row per table
  lineage-trace    seed every source column with a distinct marker, run the case, and check that each
                   direct/identity (and direct/transformation) column edge of expected.yaml delivers
                   the source marker to the target column. Other edges are skipped and counted.

Docker is only needed by the Engine classes; everything above them (batching, seeding, the trace check, the
YAML write) is plain functions so it can be tested without a container.
"""
from __future__ import annotations

import datetime
import re
import secrets
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__
from .adapters import catalog_tables
from .core import Case, TRUST_CHECKS, cases
from .export import ddl

MODES = ("parse", "compile", "execute", "execute-seeded", "lineage-trace")
MARKER_BASE = 11  # first marker number; every marker is a distinct number so a tinyint column can hold it


# ---------------------------------------------------------------------------------------------------------
# Batching: split.yaml statements -> the units an engine runs (a T-SQL batch ends at GO, already split)


@dataclass
class Unit:
    """One thing sent to the engine: a batch of statements that share a `batch` number in split.yaml, or a single
    statement when split.yaml gives no batch numbers."""
    index: int
    text: str
    statements: list[int]  # indexes into split.yaml `statements`


def units_of(case: Case, one_batch_without_numbers: bool = False) -> list[Unit]:
    """one_batch_without_numbers: statements without a `batch` number share the previous statement's batch. That is the
    T-SQL rule (a batch ends only at GO, and variables live for the batch); other engines run statement by statement."""
    out: list[Unit] = []
    last_batch = object()
    for i, s in enumerate(case.statements()):
        b = s.get("batch")
        if out and ((b is not None and b == last_batch) or (b is None and one_batch_without_numbers)):
            out[-1].text += "\n" + s["text"]
            out[-1].statements.append(i)
        else:
            out.append(Unit(len(out), s["text"], [i]))
        last_batch = b
    return out


def unit_of_statement(units: list[Unit], statement: int) -> int | None:
    return next((u.index for u in units if statement in u.statements), None)


# ---------------------------------------------------------------------------------------------------------
# Catalog tables, types and seed values


def norm_table(name: str, default_schema: str | None) -> str:
    n = name.strip().strip("[]`\"").lower()
    return n if "." in n or not default_schema or n.startswith("#") else f"{default_schema.lower()}.{n}"


def type_kind(t: str | None) -> str:
    """int, num, bool, date, ts, str, json (json, jsonb) or other (variant, array<...> ...)."""
    t = (t or "").strip().lower()
    base = re.split(r"[\s(<]", t, maxsplit=1)[0]
    if base in {"int", "integer", "bigint", "smallint", "tinyint", "number"}:
        return "int"
    if base in {"decimal", "numeric", "float", "real", "double", "money", "smallmoney"}:
        return "num"
    if base in {"bit", "boolean", "bool"}:
        return "bool"
    if base == "date":
        return "date"
    if base in {"datetime", "datetime2", "smalldatetime", "timestamp", "timestamptz", "timestamp_ntz", "datetimeoffset"}:
        return "ts"
    if base in {"varchar", "nvarchar", "char", "nchar", "string", "text"}:
        return "str"
    if base in {"json", "jsonb"}:
        return "json"
    return "other"


def type_length(t: str | None) -> int | None:
    m = re.search(r"\(\s*(\d+)\s*\)", t or "")
    return int(m.group(1)) if m else None


@dataclass(frozen=True)
class Marker:
    kind: str  # int | num | str | date | ts
    n: int

    @property
    def token(self) -> str:
        """The text that identifies the marker in a value read back from the engine."""
        if self.kind in ("int", "num"):
            return str(self.n)
        if self.kind == "str":
            return f"m{self.n}"
        return (datetime.date(2001, 1, 1) + datetime.timedelta(days=self.n)).isoformat()

    def literal(self, engine: "Engine") -> str:
        return engine.literal(self)


def marker_for(typ: str | None, n: int) -> Marker | None:
    """A distinct marker for a column of this type, or None when the type cannot hold one (bit, variant, char(1))."""
    k = type_kind(typ)
    if k in ("int", "num", "date", "ts"):
        return Marker(k, n)
    if k == "str":
        ln = type_length(typ)
        return Marker("str", n) if ln is None or ln >= len(f"m{n}") else None
    return None


PLAUSIBLE_BY_COLUMN = {"payload": "json", "status": "shipped", "region": "NA"}
JSON_SEED = '{"items":[{"sku":"A1","qty":2}]}'
FILTER_COLUMNS = frozenset({"status", "region"})  # statements often filter on these, so a marker would drop the row


def plausible_marker_value(name: str, typ: str | None) -> tuple[str, str] | None:
    """(kind, text) for a plausible seed value of a column, or None to leave it NULL."""
    k = type_kind(typ)
    if k == "json":
        return ("str", JSON_SEED)
    if name.lower() in PLAUSIBLE_BY_COLUMN and k == "str":
        v = PLAUSIBLE_BY_COLUMN[name.lower()]
        return ("str", JSON_SEED if v == "json" else v)
    return {"int": ("int", "1"), "num": ("num", "1"), "bool": ("int", "1"), "date": ("date", "2024-01-15"),
            "ts": ("ts", "2024-01-15"), "str": ("str", "x")}.get(k)


def _tname(t: dict) -> str:
    return f"{t['schema']}.{t['name']}".lower() if t["schema"] else t["name"].lower()


def is_key_column(name: str) -> bool:
    return name.lower().endswith(("_id", "_key"))


def marker_table(cat: dict | None, align_keys: bool = False, plain: frozenset[str] = frozenset()) -> dict[tuple[str, str], Marker]:
    """{(table, column): Marker}: every column gets a distinct marker. With align_keys, columns named *_id or *_key
    share one marker per name and type kind, so joins on them find a match. Columns named in `plain` and `payload`
    (JSON text) get no marker: they are seeded with a plausible value and their edges cannot be traced."""
    out, n, shared = {}, MARKER_BASE, {}
    for t in catalog_tables(cat):
        for name, typ in t["columns"]:
            if name.lower() == "payload" or name.lower() in plain:
                continue
            k = (name.lower(), type_kind(typ))
            if align_keys and is_key_column(name) and k in shared:
                out[(_tname(t), name.lower())] = shared[k]
                continue
            m = marker_for(typ, n)
            n += 1
            if m:
                out[(_tname(t), name.lower())] = m
                if align_keys and is_key_column(name):
                    shared[k] = m
    return out


def seed_rows(cat: dict | None, markers: dict[tuple[str, str], Marker] | None = None,
              skip_tables: frozenset[str] = frozenset()) -> dict[str, dict[str, tuple[str, str]]]:
    """{table: {column: (kind, text)}}: one row per catalog table. With `markers` each column holds its marker's
    token; otherwise a plausible value. Columns that cannot hold a value are left out (NULL). skip_tables get no row."""
    out: dict[str, dict[str, tuple[str, str]]] = {}
    for t in catalog_tables(cat):
        tn = _tname(t)
        if tn in skip_tables:
            continue
        row = {}
        for name, typ in t["columns"]:
            if markers is not None and (m := markers.get((tn, name.lower()))):
                row[name] = (m.kind, m.token)
            elif (markers is None or name.lower() in PLAUSIBLE_BY_COLUMN or type_kind(typ) in ("bool", "json")) and (v := plausible_marker_value(name, typ)):
                row[name] = v
        out[tn] = row
    return out


# ---------------------------------------------------------------------------------------------------------
# lineage-trace: which edges are checked, and how a value read back is judged


@dataclass
class Edge:
    process: str
    statement: int | None
    src: list[tuple[str, str]]  # (table, column)
    tgt: tuple[str, str]
    transform: str

    @property
    def label(self) -> str:
        return f"{self.process}: {', '.join(f'{t}.{c}' for t, c in self.src)} -> {self.tgt[0]}.{self.tgt[1]}"


def trace_edges(case: Case, default_schema: str | None) -> tuple[list[Edge], dict[str, int]]:
    """The checkable edges (direct/identity and direct/transformation) and counts of what was skipped."""
    lin = case.load("lineage") or {}
    ds = {k: (v if isinstance(v, str) else v.get("name", "")) for k, v in (lin.get("datasets") or {}).items()}
    edges, skipped = [], {"non-direct": 0, "aggregation": 0}
    for p in lin.get("processes") or []:
        for col in p.get("columns") or []:
            tr = col.get("transform", "")
            if tr in ("direct/identity", "direct/transformation"):
                try:
                    (ta, tc), srcs = col["to"].split(".", 1), [s.split(".", 1) for s in col["from"]]
                    edges.append(Edge(p.get("id", ""), p.get("statement"),
                                      [(norm_table(ds[a], default_schema), c.lower()) for a, c in srcs],
                                      (norm_table(ds[ta], default_schema), tc.lower()), tr))
                except (KeyError, ValueError):
                    skipped["non-direct"] += 1
            elif tr == "direct/aggregation":
                skipped["aggregation"] += 1
            else:
                skipped["non-direct"] += 1
    return edges, skipped


def value_matches(marker: Marker, value: str, identity: bool) -> bool:
    """identity: the whole value is the marker. transformation: the marker's token appears in the value."""
    v = value.strip()
    if marker.kind in ("int", "num"):
        if identity:
            try:
                return float(v) == float(marker.n)
            except ValueError:
                return False
        return re.search(rf"(?<!\d){marker.n}(?!\d)", v) is not None
    tok = marker.token.lower()
    return v.lower() == tok if identity and marker.kind == "str" else tok in v.lower()


def judge_edge(edge: Edge, markers: dict[tuple[str, str], Marker], values: list[str] | None) -> tuple[str, str]:
    """('ok'|'fail'|'untraceable', why). values are the target column's rows read after the edge's statement. The
    target's own seeded value, if it had one, is not a result of the statement and is ignored."""
    ms = [markers.get(s) for s in edge.src]
    if not all(ms):
        return "untraceable", "a source column is not in the catalog or cannot hold a marker"
    if values is None:
        return "untraceable", "the target could not be read after its statement"
    own = markers.get(edge.tgt)
    values = [v for v in values if v != "<NULL>" and not (own and value_matches(own, v, True))]
    if not values:
        return "untraceable", "no non-NULL row reached the target (the seed rows did not satisfy the statement's filters or joins)"
    ident = edge.transform == "direct/identity"
    if any(all(value_matches(m, v, ident) for m in ms) for v in values):
        return "ok", ""
    if not ident:
        return "untraceable", "a transformed value no longer contains the marker"
    return "fail", f"expected {' and '.join(m.token for m in ms)} in {edge.tgt[0]}.{edge.tgt[1]}, got {values[:3]}"


# ---------------------------------------------------------------------------------------------------------
# Results


@dataclass
class ModeResult:
    mode: str
    ok: bool
    errors: list[str] = field(default_factory=list)
    skipped: bool = False  # the engine cannot do this check
    note: str = ""


@dataclass
class CaseReport:
    case_id: str
    results: dict[str, ModeResult] = field(default_factory=dict)

    @property
    def passed(self) -> list[str]:
        """Checks that passed. lineage-trace does not count when the case did not run to the end on the engine: its
        edges would vouch for statements the engine never executed."""
        ran = all(self.results[m].ok for m in ("execute", "execute-seeded") if m in self.results)
        return [m for m in MODES if m in self.results and self.results[m].ok and not self.results[m].skipped
                and (ran or m != "lineage-trace")]

    @property
    def failed(self) -> list[str]:
        return [m for m in MODES if m in self.results and not self.results[m].ok and not self.results[m].skipped]


# ---------------------------------------------------------------------------------------------------------
# Engines


def docker_command() -> list[str]:
    """The command that runs the Docker CLI: `ETLATLAS_DOCKER` if set (e.g. `wsl -d Ubuntu -- docker` to use the
    Docker engine inside a WSL distro instead of Docker Desktop), else `docker`."""
    import os
    import shlex
    return shlex.split(os.environ.get("ETLATLAS_DOCKER") or "docker", posix=True)


def _wsl_path(a: str) -> str:
    """C:\\x\\y -> /mnt/c/x/y for an existing Windows path handed to a Docker CLI inside WSL."""
    m = re.match(r"^([A-Za-z]):[\\/](.*)$", a)
    if not m or not Path(a).exists():
        return a
    return f"/mnt/{m.group(1).lower()}/" + m.group(2).replace("\\", "/")


def sh(args: list[str], input: str | None = None, env: dict | None = None, check: bool = True, timeout: int = 900):
    import os
    if args and args[0] == "docker":
        prefix = docker_command()
        if Path(prefix[0]).name.lower() in ("wsl", "wsl.exe"):
            # host paths must be WSL paths, and env vars only cross into WSL when WSLENV names them
            args = prefix + [_wsl_path(a) for a in args[1:]]
            if env:
                names = [x for x in os.environ.get("WSLENV", "").split(":") if x]
                env = {**env, "WSLENV": ":".join(names + [k for k in env if k not in names])}
        else:
            args = prefix + args[1:]
    p = subprocess.run(args, input=None if input is None else input.replace("\r\n", "\n").encode("utf-8"),
                       capture_output=True, env={**os.environ, **(env or {})}, timeout=timeout)
    out = p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")
    if check and p.returncode:
        raise RuntimeError(f"{' '.join(args[:4])} failed ({p.returncode}): {out[-800:]}")
    return out


class Engine:
    id = ""
    one_batch = False  # statements without a batch number form one batch (T-SQL)
    name = ""  # `engine` of a verified entry
    image = ""
    dialects: tuple[str, ...] = ()
    modes: tuple[str, ...] = MODES
    container = ""

    def __init__(self):
        self.password = "Etl!" + secrets.token_hex(8) + "aA1"  # throwaway: the container is local and removed after
        self.container = f"etlatlas-verify-{self.id}"

    # -- container lifecycle
    def docker_run_args(self) -> list[str]:
        raise NotImplementedError

    def start(self, reuse: bool = False):
        if reuse and "true" in sh(["docker", "inspect", "-f", "{{.State.Running}}", self.container], check=False):
            return  # a container left by --keep: its own environment holds the password
        sh(["docker", "rm", "-f", self.container], check=False)
        sh(["docker", "run", "-d", "--name", self.container, *self.docker_run_args()], env={"ETLATLAS_PW": self.password})
        self.wait_ready()

    def stop(self):
        sh(["docker", "rm", "-f", self.container], check=False)

    def wait_ready(self, timeout: int = 300):
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                if self.ping():
                    return
            except Exception:
                pass
            time.sleep(3)
        raise RuntimeError(f"{self.name} container did not become ready in {timeout}s")

    def ping(self) -> bool:
        raise NotImplementedError

    def version(self) -> str:
        raise NotImplementedError

    # -- what to run
    def supports(self, case: Case) -> bool:
        return case.kind == "sql" and case.dialect in self.dialects

    def literal(self, m: Marker) -> str:
        raise NotImplementedError

    def compilable(self, case: Case) -> bool:
        """False when `compile` would check none of the case's statements."""
        return True

    def map_type(self, typ: str | None) -> str:
        return typ or "varchar(100)"

    def run_script(self, case: Case, cat: dict | None, units: list[Unit], mode: str, seed: dict | None,
                   probes: list["Probe"]) -> tuple[list[str], dict[int, list[str] | None]]:
        """Run setup + units on the engine. Returns (errors in case statements, {probe index: values or None})."""
        raise NotImplementedError

    # -- shared helpers
    def mapped_catalog(self, cat: dict | None) -> dict | None:
        if not cat:
            return cat
        return {"default_schema": cat.get("default_schema"), "tables": [
            {"name": f"{t['schema']}.{t['name']}" if t["schema"] else t["name"],
             "columns": [{"name": n, "type": self.map_type(ty)} for n, ty in t["columns"]]}
            for t in catalog_tables(cat)]}

    def create_statements(self, cat: dict | None) -> list[str]:
        """CREATE TABLE statements for the catalog, built with export.ddl()."""
        mc = self.mapped_catalog(cat)
        return [s.strip() for s in ddl(mc).split("\n\n") if s.strip()] if mc else []

    def insert_statements(self, cat: dict | None, seed: dict[str, dict[str, tuple[str, str]]]) -> list[str]:
        out = []
        for t in catalog_tables(cat):
            tn = f"{t['schema']}.{t['name']}" if t["schema"] else t["name"]
            row = seed.get(tn.lower(), {})
            if not row:
                continue
            cols = [c for c, _ in t["columns"] if c in row]
            types = dict(t["columns"])
            out.append(f"INSERT INTO {tn} ({', '.join(cols)}) VALUES ({', '.join(self.value_literal(types[c], *row[c]) for c in cols)})")
        return out

    def value_literal(self, typ: str | None, kind: str, text: str) -> str:
        """The seed value as a literal for a column of this (catalog) type; engines with a strict boolean override it."""
        return self.literal_text(kind, text)

    def literal_text(self, kind: str, text: str) -> str:
        if kind in ("int", "num"):
            return text
        if kind == "date":
            return self.date_literal(text)
        if kind == "ts":
            return self.ts_literal(text)
        return "'" + text.replace("'", "''") + "'"

    def date_literal(self, text: str) -> str:
        return f"DATE '{text}'"

    def ts_literal(self, text: str) -> str:
        return f"TIMESTAMP '{text} 10:00:00'"

    # -- the check
    def check(self, case: Case, mode: str) -> ModeResult:
        if mode not in self.modes:
            return ModeResult(mode, True, skipped=True, note=f"{self.name} has no {mode} check")
        cat = case.load("catalog")
        units = units_of(case, self.one_batch)
        if not units:
            return ModeResult(mode, True, skipped=True, note="the case has no split statements to run")
        if mode == "compile" and not self.compilable(case):
            return ModeResult(mode, True, skipped=True, note=f"{self.name} cannot plan any of this case's statements")
        if mode != "lineage-trace":
            seed = seed_rows(cat) if mode == "execute-seeded" else None
            errors, _ = self.run_script(case, cat, units, mode, seed, [])
            return ModeResult(mode, not errors, errors)
        ds = (cat or {}).get("default_schema")
        edges, skipped = trace_edges(case, ds)
        if not edges:
            return ModeResult(mode, True, skipped=True, note=f"no direct edges to trace ({skipped})")
        probes = []
        for i, e in enumerate(edges):
            u = unit_of_statement(units, e.statement if e.statement is not None else 0)
            probes.append(Probe(i, u if u is not None else 0, e.tgt[0], e.tgt[1]))
        # tables the statements only write get no seed row, so what the target holds afterwards came from the statement
        srcs = {t for e in edges for t, _ in e.src}
        tgts = {e.tgt[0] for e in edges}
        skip = frozenset(tgts - srcs - {t for t, _ in _read_tables(case, ds)})
        verdicts: dict[int, tuple[str, str]] = {}
        relaxed = 0
        for align, plain in ((False, frozenset()), (True, frozenset()), (True, FILTER_COLUMNS)):
            # a failure is retried with aligned keys too: a constant UNION branch fills the target even when the join matched nothing
            todo = [i for i in range(len(edges)) if verdicts.get(i, ("untraceable",))[0] != "ok"]
            if not todo:
                break
            markers = marker_table(cat, align, plain)
            seed = seed_rows(cat, markers, skip)
            # statement errors here only mean the seed rows did not suit the SQL: execute-seeded covers running it
            _, values = self.run_script(case, cat, units, mode, seed, [probes[i] for i in todo])
            for i in todo:
                v = judge_edge(edges[i], markers, values.get(i))
                if v[0] == "ok" and (align or plain):
                    relaxed += 1
                if verdicts.get(i, ("", ""))[0] != "fail" or v[0] != "untraceable":
                    verdicts[i] = v
        fails = [f"{edges[i].label}: {why}" for i, (v, why) in sorted(verdicts.items()) if v == "fail"]
        n_ok = sum(1 for v, _ in verdicts.values() if v == "ok")
        n_un = sum(1 for v, _ in verdicts.values() if v == "untraceable")
        note = (f"{n_ok} direct column edges traced" + (f" ({relaxed} with *_id/*_key columns seeded alike and status/region plausibly, so joins and filters match)"
                if relaxed else "") + f", {n_un} untraceable, {sum(skipped.values())} not direct/identity or direct/transformation skipped")
        if n_ok == 0 and not fails:
            return ModeResult(mode, True, skipped=True, note=f"no edge could be traced ({note})")
        return ModeResult(mode, not fails, fails, note=note)

    def verify_case(self, case: Case, modes: tuple[str, ...]) -> CaseReport:
        rep = CaseReport(case.id)
        for m in modes:
            try:
                rep.results[m] = self.check(case, m)
            except Exception as e:  # engine or harness trouble is a finding, not a crash of the whole run
                rep.results[m] = ModeResult(m, False, [f"harness error: {e}"])
        return rep


def _read_tables(case: Case, default_schema: str | None) -> list[tuple[str, None]]:
    lin = case.load("lineage") or {}
    ds = {k: (v if isinstance(v, str) else v.get("name", "")) for k, v in (lin.get("datasets") or {}).items()}
    return [(norm_table(ds[r], default_schema), None) for p in lin.get("processes") or [] for r in p.get("reads") or []
            if r in ds]


@dataclass
class Probe:
    index: int
    unit: int  # read after this unit has run
    table: str
    column: str


PROBE_RE = re.compile(r"^@@probe (\d+)\|(.*)$")


def parse_marked(out: str, error_re: re.Pattern, text_after: bool, unit_marker: str = "@@unit ",
                 probe_marker: str = "@@probe-start ") -> tuple[list[str], dict[int, list[str] | None]]:
    """Read engine output: lines `@@unit i` / `@@probe-start k` say where an error belongs; `@@probe k|v` carry values.
    Errors that follow a probe-start only mean that probe could not be read."""
    errors: list[str] = []
    values: dict[int, list[str] | None] = {}
    where: tuple[str, int] | None = None
    lines = out.splitlines()
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith(unit_marker) or s.startswith(probe_marker):
            kind, rest = ("unit", s[len(unit_marker):]) if s.startswith(unit_marker) else ("probe", s[len(probe_marker):])
            if rest.strip().isdigit():
                where = (kind, int(rest))
                if kind == "probe":
                    values.setdefault(int(rest), [])
                continue
        if (m := PROBE_RE.match(s)):
            values.setdefault(int(m.group(1)), [])
            if values[int(m.group(1))] is not None:
                values[int(m.group(1))].append(m.group(2))  # type: ignore[union-attr]
            continue
        if error_re.search(line) and not line.lstrip().startswith(("SELECT", "INSERT", "--")):
            detail = lines[i + 1].strip() if text_after and i + 1 < len(lines) else ""
            msg = (line.strip() + (" " + detail if detail else "")).strip()
            if where and where[0] == "probe":
                values[where[1]] = None
            else:
                errors.append(f"unit {where[1] if where else '?'}: {msg}")
    return errors, values


class SqlServer(Engine):
    id = "sqlserver"
    one_batch = True
    name = "SQL Server"
    image = "mcr.microsoft.com/mssql/server:2022-latest"
    dialects = ("tsql", "azure-sql")
    DB = "etlatlas_chk"
    TYPES = re.compile(r"^(int|bigint|smallint|tinyint|bit|date|datetime2?|datetimeoffset|time|n?varchar|n?char|decimal|"
                       r"numeric|float|real|money|uniqueidentifier|varbinary|sysname)\b", re.I)
    ERR = re.compile(r"^Msg \d+, Level (?!0\b)\d+")

    def docker_run_args(self):
        return ["-e", "ACCEPT_EULA=Y", "-e", "MSSQL_PID=Developer", "-e", "MSSQL_SA_PASSWORD=" + self.password, self.image]

    def sqlcmd(self, script: str, db: str = "master") -> str:
        cmd = ('SQLCMDPASSWORD="$MSSQL_SA_PASSWORD" /opt/mssql-tools18/bin/sqlcmd -S localhost -U sa -C -I -e -f 65001 '
               f"-W -w 4000 -d {db}")
        return sh(["docker", "exec", "-i", self.container, "bash", "-c", cmd], input=script, check=False)

    def ping(self):
        return "1" in self.sqlcmd("SELECT 1\nGO\n").split()

    def version(self):
        out = self.sqlcmd("SET NOCOUNT ON\nSELECT 'v|' + CAST(SERVERPROPERTY('ProductVersion') AS varchar(40)) + '|' + "
                          "CAST(SERVERPROPERTY('ProductLevel') AS varchar(20)) + '-' + "
                          "ISNULL(CAST(SERVERPROPERTY('ProductUpdateLevel') AS varchar(20)),'') + '|' + "
                          "CAST(SERVERPROPERTY('Edition') AS varchar(60))\nGO\n")
        m = re.search(r"^v\|([^|]*)\|([^|]*)\|(.*)$", out, re.M)
        if not m:
            raise RuntimeError("could not read the SQL Server version: " + out[-300:])
        ver, lvl, ed = m.groups()
        return f"{ver} ({lvl.strip('-')}, {ed.strip()})"

    def literal(self, m):
        return self.literal_text(m.kind, m.token)

    def date_literal(self, text):
        return f"'{text}'"

    def ts_literal(self, text):
        return f"'{text}T10:00:00'"

    def map_type(self, typ):
        t = (typ or "").strip()
        if t.lower() == "timestamp":
            return "datetime2"
        if t.lower() == "timestamptz":
            return "datetimeoffset"
        return t if self.TYPES.match(t) else "nvarchar(max)"


    def run_script(self, case, cat, units, mode, seed, probes):
        pre = {"parse": "SET PARSEONLY ON", "compile": "SET NOEXEC ON"}.get(mode, "SET NOCOUNT ON")
        post = {"parse": "SET PARSEONLY OFF", "compile": "SET NOEXEC OFF"}.get(mode, "SET NOCOUNT OFF")
        setup = [f"IF DB_ID('{self.DB}') IS NOT NULL BEGIN ALTER DATABASE {self.DB} SET SINGLE_USER WITH ROLLBACK IMMEDIATE; "
                 f"DROP DATABASE {self.DB}; END", "GO", f"CREATE DATABASE {self.DB}", "GO"]
        out = self.sqlcmd("\n".join(setup) + "\n")
        if (errs := [ln for ln in out.splitlines() if self.ERR.match(ln)]):
            return [f"setup: {errs[0]}"], {}
        if mode != "parse" and cat:
            setup = [f"USE {self.DB}", "GO"]
            mc = self.mapped_catalog(cat)
            for sc in sorted({t["name"].split(".")[-2] for t in mc["tables"] if "." in t["name"]} - {"dbo"}):
                setup += [f"CREATE SCHEMA [{sc}]", "GO"]
            for st in self.create_statements(cat):
                setup += [st, "GO"]
            for st in self.insert_statements(cat, seed or {}):
                setup += [st, "GO"]
            out = self.sqlcmd("\n".join(setup) + "\n")
            if (errs := [ln for ln in out.splitlines() if self.ERR.match(ln)]):
                return [f"setup: {errs[0]}"], {}
        script = [pre, "GO"]
        by_unit: dict[int, list[Probe]] = {}
        for p in probes:
            by_unit.setdefault(p.unit, []).append(p)
        for u in units:
            script += [f"-- @@unit {u.index}", u.text, "GO"]
            for p in by_unit.get(u.index, []):
                script += [f"-- @@probe-start {p.index}",
                           f"SELECT N'@@probe {p.index}|' + ISNULL(CONVERT(nvarchar(4000), [{p.column}], 126), N'<NULL>') "
                           f"FROM {p.table}", "GO"]
        script += [post, "GO"]
        raw = self.sqlcmd("\n".join(script) + "\n", self.DB if mode != "parse" else "master")
        return parse_marked(raw, self.ERR, True, unit_marker="-- @@unit ", probe_marker="-- @@probe-start ")


class Oracle(Engine):
    id = "oracle"
    name = "Oracle Database Free"
    image = "gvenzl/oracle-free:slim"
    dialects = ("oracle",)
    modes = ("compile", "execute", "execute-seeded", "lineage-trace")  # no parse-only: a DDL parse runs the DDL
    ERR = re.compile(r"\b(ORA|PLS|SP2)-\d{4,5}\b")
    BLOCK = re.compile(r"^(DECLARE|BEGIN|CREATE\s+(OR\s+REPLACE\s+)?(EDITIONABLE\s+|NONEDITIONABLE\s+)?"
                       r"(PROCEDURE|FUNCTION|PACKAGE|TRIGGER|TYPE))\b", re.I)
    DML = re.compile(r"^(SELECT|WITH|INSERT|UPDATE|DELETE|MERGE)\b", re.I)

    def docker_run_args(self):
        return ["-e", "ORACLE_PASSWORD=" + self.password, self.image]

    def sqlplus(self, script: str) -> str:
        head = ("WHENEVER SQLERROR CONTINUE\nSET ECHO OFF FEEDBACK OFF HEADING OFF PAGESIZE 0 LINESIZE 4000 TRIMSPOOL ON "
                "SQLBLANKLINES ON DEFINE OFF VERIFY OFF\n")
        cmd = 'sqlplus -S -L system/"$ORACLE_PASSWORD"@//localhost:1521/FREEPDB1'
        return sh(["docker", "exec", "-i", self.container, "bash", "-c", cmd], input=head + script + "\nEXIT\n", check=False)

    def ping(self):
        return "READY" in self.sqlplus("SELECT 'READY' FROM dual;")

    def version(self):
        out = self.sqlplus("SELECT 'v|' || banner_full FROM v$version;")
        m = re.search(r"^v\|(.*)$", out, re.M)
        if not m:
            raise RuntimeError("could not read the Oracle version: " + out[-300:])
        return re.sub(r"\s+", " ", m.group(1)).strip()

    def literal(self, m):
        return self.literal_text(m.kind, m.token)

    def map_type(self, typ):
        t = (typ or "").strip().lower()
        k = type_kind(t)
        if k == "int" or t == "bit":
            return "NUMBER(38)"
        if k == "num":
            m = re.match(r"(decimal|numeric)\s*\(\s*(\d+)\s*(?:,\s*(\d+))?\s*\)", t)
            return f"NUMBER({m.group(2)},{m.group(3) or 0})" if m else "NUMBER"
        if k == "bool":
            return "NUMBER(1)"
        if k == "date":
            return "DATE"
        if k == "ts":
            return "TIMESTAMP WITH TIME ZONE" if t in ("timestamptz", "datetimeoffset") else "TIMESTAMP"
        if k == "str":
            ln = type_length(t)
            return f"VARCHAR2({min(ln, 4000)})" if ln else "VARCHAR2(4000)"
        return "VARCHAR2(4000)"

    def compilable(self, case):
        return any(self.DML.match(s["text"].lstrip()) for s in case.statements())

    @staticmethod
    def terminate(text: str, block: bool) -> str:
        t = text.rstrip()
        if block:
            return t + ("" if t.endswith(";") else ";") + "\n/"
        return t.rstrip(";").rstrip() + ";"

    def run_script(self, case, cat, units, mode, seed, probes):
        mc = self.mapped_catalog(cat)
        schemas = sorted({t["name"].split(".")[-2] for t in (mc or {"tables": []})["tables"] if "." in t["name"]})
        # stored PL/SQL resolves names with direct privileges only, not through the DBA role
        setup = ["GRANT SELECT ANY TABLE, INSERT ANY TABLE, UPDATE ANY TABLE, DELETE ANY TABLE, CREATE ANY PROCEDURE TO system;"]
        for sc in schemas:
            # quoted, because some schema names (raw) are reserved words in Oracle: the case SQL then fails on its own
            setup += [f'DROP USER IF EXISTS "{sc.upper()}" CASCADE;',
                      f'CREATE USER "{sc.upper()}" NO AUTHENTICATION DEFAULT TABLESPACE users QUOTA UNLIMITED ON users;',
                      f'GRANT SELECT ANY TABLE, INSERT ANY TABLE, UPDATE ANY TABLE, DELETE ANY TABLE TO "{sc.upper()}";']
        quote = lambda st: re.sub(r"^(CREATE TABLE|INSERT INTO) (\w+)\.", lambda m: f'{m.group(1)} "{m.group(2).upper()}".', st)
        for st in self.create_statements(cat):
            setup.append(quote(st.rstrip().rstrip(";")) + ";")
        for st in self.insert_statements(cat, seed or {}):
            setup.append(quote(st) + ";")
        setup.append("COMMIT;")
        out = self.sqlplus("\n".join(setup))
        if (errs := [ln for ln in out.splitlines() if self.ERR.search(ln)]):
            return [f"setup: {errs[0].strip()}"], {}
        script = ["ALTER SESSION SET NLS_DATE_FORMAT = 'YYYY-MM-DD\"T\"HH24:MI:SS';",
                  "ALTER SESSION SET NLS_TIMESTAMP_FORMAT = 'YYYY-MM-DD\"T\"HH24:MI:SS';",
                  "ALTER SESSION SET NLS_TIMESTAMP_TZ_FORMAT = 'YYYY-MM-DD\"T\"HH24:MI:SS TZR';"]
        if (ds := (cat or {}).get("default_schema")):
            script.append(f"ALTER SESSION SET CURRENT_SCHEMA = {ds};")
        by_unit: dict[int, list[Probe]] = {}
        for p in probes:
            by_unit.setdefault(p.unit, []).append(p)
        stmts = case.statements()
        for u in units:
            script.append(f"PROMPT @@unit {u.index}")
            for st in (stmts[i]["text"] for i in u.statements):
                block = bool(self.BLOCK.match(st.lstrip()))
                if mode == "compile":
                    if self.DML.match(st.lstrip()):
                        script.append("EXPLAIN PLAN FOR " + self.terminate(st, False))
                    continue
                script.append(self.terminate(st, block))
                if block and re.match(r"CREATE\b", st.lstrip(), re.I):
                    script.append("SHOW ERRORS")
            for p in by_unit.get(u.index, []):
                script += [f"PROMPT @@probe-start {p.index}",
                           f"SELECT '@@probe {p.index}|' || NVL(CAST({p.column} AS VARCHAR2(4000)), '<NULL>') FROM {p.table};"]
        raw = self.sqlplus("\n".join(script))
        return parse_marked(raw, self.ERR, False)


class Spark(Engine):
    id = "spark"
    name = "Apache Spark with Delta Lake"
    image = "apache/spark:4.0.0"
    delta = "io.delta:delta-spark_2.13:4.0.0"
    dialects = ("databricks", "spark")
    modes = ("compile", "execute", "execute-seeded", "lineage-trace")
    DML = re.compile(r"^(SELECT|WITH|INSERT|UPDATE|DELETE|MERGE|VALUES|TABLE)\b", re.I)
    ERR = re.compile(r"(\[[A-Z_.]{4,}\]|Error in query|AnalysisException|ParseException|Exception in thread)")

    def docker_run_args(self):
        return ["--user", "root", "--entrypoint", "sleep", self.image, "infinity"]

    def spark_sql(self, script: str) -> str:
        sh(["docker", "exec", "-i", self.container, "bash", "-c", "cat > /tmp/case.sql"], input=script)
        cmd = ("cd /tmp && rm -rf metastore_db spark-warehouse derby.log && /opt/spark/bin/spark-sql "
               f"--packages {self.delta} "
               "--conf spark.sql.extensions=io.delta.sql.DeltaSparkSessionExtension "
               "--conf spark.sql.catalog.spark_catalog=org.apache.spark.sql.delta.catalog.DeltaCatalog "
               "--conf spark.ui.enabled=false --conf spark.driver.extraJavaOptions=-Duser.timezone=UTC "
               "-f /tmp/case.sql 2>&1")
        return sh(["docker", "exec", self.container, "bash", "-c", cmd], check=False, timeout=300)

    def ping(self):
        return "READY" in sh(["docker", "exec", self.container, "echo", "READY"], check=False)

    def version(self):
        out = self.spark_sql("SELECT concat('v|', version());")
        m = re.search(r"^v\|(\S+)", out, re.M)
        if not m:
            raise RuntimeError("could not read the Spark version: " + out[-300:])
        return f"{m.group(1)} with delta-spark {self.delta.rsplit(':', 1)[1]}"

    def literal(self, m):
        return self.literal_text(m.kind, m.token)

    def map_type(self, typ):
        t = (typ or "").strip()
        k = type_kind(t)
        if k == "ts":
            return "timestamp"
        if k == "bool":
            return "boolean"
        if k in ("int", "num", "date"):
            return t.lower()
        if k == "str":
            return "string" if t.lower().startswith(("nvarchar", "nchar")) else t
        return t if re.match(r"(array|map|struct)<", t, re.I) else "string"

    def create_statements(self, cat):
        return [s.rstrip().rstrip(";") + " USING DELTA" for s in super().create_statements(cat)]

    def reduce(self, case: Case, cat: dict | None) -> dict | None:
        """Only the catalog tables the case mentions: creating a Delta table costs about a second."""
        if not cat:
            return cat
        text = (case.sql() + " " + " ".join(str(v) for v in (case.load("lineage") or {}).get("datasets", {}).values())).lower()
        keep = [t for t in cat.get("tables", []) if re.search(rf"(?<![\w]){re.escape(t['name'].split('.')[-1].lower())}(?![\w])", text)]
        return {**cat, "tables": keep}

    def run_script(self, case, cat, units, mode, seed, probes):
        full = cat
        cat = self.reduce(case, cat)
        mc = self.mapped_catalog(cat)
        s = []
        schemas = sorted({t["name"].split(".")[-2] for t in (self.mapped_catalog(full) or {"tables": []})["tables"] if "." in t["name"]})
        for sc in schemas:
            s += [f"DROP SCHEMA IF EXISTS {sc} CASCADE;", f"CREATE SCHEMA {sc};"]
        s += [st + ";" for st in self.create_statements(cat)]
        s += [st + ";" for st in self.insert_statements(cat, seed or {})]
        if (ds := (cat or {}).get("default_schema")):
            s.append(f"USE {ds};")
        s.append("SELECT '@@setup-done';")
        by_unit: dict[int, list[Probe]] = {}
        for p in probes:
            by_unit.setdefault(p.unit, []).append(p)
        stmts = case.statements()
        for u in units:
            s.append(f"SELECT '@@unit {u.index}';")
            for i in u.statements:
                st = stmts[i]["text"].rstrip().rstrip(";").rstrip()
                s.append(("EXPLAIN " + st if mode == "compile" and self.DML.match(st) else st) + ";")
            for p in by_unit.get(u.index, []):
                s += [f"SELECT '@@probe-start {p.index}';",
                      f"SELECT concat('@@probe {p.index}|', coalesce(CAST(`{p.column}` AS STRING), '<NULL>')) FROM {p.table};"]
        raw = self.spark_sql("\n".join(s) + "\n")
        if "@@setup-done" not in raw:
            errs = [ln.strip() for ln in raw.splitlines() if self.ERR.search(ln)]
            return [f"setup: {errs[0] if errs else raw[-300:]}"], {}
        # spark-sql prints the markers as result rows and stops at the first failing statement
        return parse_marked(raw.split("@@setup-done", 1)[1], self.ERR, False, unit_marker="@@unit ",
                            probe_marker="@@probe-start ")


def end_statement(text: str) -> str:
    """The statement ending in one semicolon. A comment after the closing semicolon is dropped (it would otherwise
    become an empty statement); an unterminated one gets the semicolon on a line of its own, outside any comment."""
    t = text.rstrip()
    t = re.sub(r";(?:\s*(?:--[^\n]*|/\*(?:(?!\*/).)*\*/))+$", ";", t, flags=re.S)
    return t if t.endswith(";") else t + "\n;"


class DockerSql(Engine):
    """Shared shape of the engines that run a script through a client in the container (PostgreSQL, MySQL, Trino): each
    statement is sent as written, `@@unit` / `@@probe-start` rows say where an error belongs and `@@probe` rows carry
    the target values. In `compile` mode DML runs under EXPLAIN and everything else runs for real, because later DML
    needs the tables an earlier CREATE made."""
    DML = re.compile(r"^(SELECT|WITH|INSERT|UPDATE|DELETE|MERGE|REPLACE|VALUES|TABLE)\b", re.I)
    ERR = re.compile(r"^ERROR\b")
    SETUP_DONE = "@@setup-done"

    def literal(self, m):
        return self.literal_text(m.kind, m.token)

    def compilable(self, case):
        return any(self.DML.match(s["text"].lstrip()) for s in case.statements())

    def schemas_of(self, cat) -> list[str]:
        mc = self.mapped_catalog(cat)
        return sorted({t["name"].split(".")[-2] for t in (mc or {"tables": []})["tables"] if "." in t["name"]})

    def setup_script(self, cat, seed) -> list[str]:
        raise NotImplementedError

    def case_prologue(self, cat) -> list[str]:
        return []

    def probe_sql(self, p: "Probe") -> str:
        raise NotImplementedError

    def mark_sql(self, text: str) -> str:
        return f"SELECT '{text}';"

    def end(self, text: str) -> str:
        return end_statement(text)

    def execute(self, script: list[str]) -> str:
        raise NotImplementedError

    def reset(self):
        raise NotImplementedError

    def run_script(self, case, cat, units, mode, seed, probes):
        self.reset()
        setup = self.execute(self.setup_script(cat, seed) + [self.mark_sql(self.SETUP_DONE)])
        done = any(ln.strip().strip('"') == self.SETUP_DONE for ln in setup.splitlines())
        if (errs := [ln.strip() for ln in setup.splitlines() if self.ERR.search(ln)]) or not done:
            return [f"setup: {errs[0] if errs else setup[-300:]}"], {}
        s = self.case_prologue(cat)
        by_unit: dict[int, list[Probe]] = {}
        for p in probes:
            by_unit.setdefault(p.unit, []).append(p)
        stmts = case.statements()
        for u in units:
            s.append(self.mark_sql(f"@@unit {u.index}"))
            for i in u.statements:
                st = self.end(stmts[i]["text"])
                s.append("EXPLAIN " + st if mode == "compile" and self.DML.match(st.lstrip()) else st)
            for p in by_unit.get(u.index, []):
                s += [self.mark_sql(f"@@probe-start {p.index}"), self.probe_sql(p)]
        return parse_marked(self.execute(s), self.ERR, False, unit_marker="@@unit ", probe_marker="@@probe-start ")


class Postgres(DockerSql):
    id = "postgres"
    name = "PostgreSQL"
    image = "postgres:17"
    dialects = ("postgres",)
    modes = ("compile", "execute", "execute-seeded", "lineage-trace")  # no parse-only check in psql
    DB = "etlatlas_chk"
    ERR = re.compile(r"^(psql:\S+\s)?ERROR:")

    def docker_run_args(self):
        return ["-e", "POSTGRES_PASSWORD=" + self.password, self.image]

    def psql(self, script: str, db: str = "postgres") -> str:
        return sh(["docker", "exec", "-i", self.container, "psql", "-U", "postgres", "-X", "-q", "-A", "-t",
                   "-v", "VERBOSITY=terse", "-d", db], input=script, check=False)

    def ping(self):
        # the image's first start runs a throwaway server on the unix socket only: a TCP connection means the real one
        out = sh(["docker", "exec", self.container, "bash", "-c",
                  'PGPASSWORD="$POSTGRES_PASSWORD" psql -h 127.0.0.1 -U postgres -tAc "SELECT 1"'], check=False)
        return out.split() == ["1"]

    def version(self):
        out = self.psql("SELECT 'v|' || current_setting('server_version') || '|' || split_part(version(), ' on ', 2);")
        m = re.search(r"^v\|([^|]*)\|(.*)$", out, re.M)
        if not m:
            raise RuntimeError("could not read the PostgreSQL version: " + out[-300:])
        return f"{m.group(1)} ({m.group(2).strip()})"

    def map_type(self, typ):
        t = (typ or "").strip()
        k = type_kind(t)
        if k == "bool":
            return "boolean"
        if k == "ts":
            return {"timestamptz": "timestamptz", "datetimeoffset": "timestamptz"}.get(t.lower(), "timestamp")
        if k == "str":
            return "text" if re.search(r"\(\s*max\s*\)", t, re.I) or t.lower() == "string" else re.sub(r"^n(var)?char", r"\1char", t, flags=re.I)
        if k in ("int", "num", "date"):
            return {"tinyint": "smallint", "number": "numeric", "money": "numeric(19,4)", "smallmoney": "numeric(10,4)"}.get(t.lower(), t)
        if re.match(r"(variant|struct|map)\b|array<", t, re.I):
            return "jsonb"
        return t or "text"

    def value_literal(self, typ, kind, text):
        return ("TRUE" if text not in ("0", "") else "FALSE") if type_kind(typ) == "bool" else self.literal_text(kind, text)

    def reset(self):
        out = self.psql(f"DROP DATABASE IF EXISTS {self.DB} WITH (FORCE);\nCREATE DATABASE {self.DB};\n")
        if self.ERR.search(out):
            raise RuntimeError("could not create the check database: " + out[-300:])

    def execute(self, script):
        return self.psql("\n".join(script) + "\n", self.DB)

    def setup_script(self, cat, seed):
        s = [f'CREATE SCHEMA "{sc}";' for sc in self.schemas_of(cat) if sc != "public"]
        s += [st + ";" if not st.endswith(";") else st for st in self.create_statements(cat)]
        return s + [st + ";" for st in self.insert_statements(cat, seed or {})]

    def case_prologue(self, cat):
        return [f"SET search_path TO {ds};"] if (ds := (cat or {}).get("default_schema")) else []

    def probe_sql(self, p):
        return f"SELECT '@@probe {p.index}|' || coalesce(CAST(\"{p.column}\" AS text), '<NULL>') FROM {p.table};"


class MySql(DockerSql):
    id = "mysql"
    name = "MySQL"
    image = "mysql:8.4"
    dialects = ("mysql",)
    modes = ("compile", "execute", "execute-seeded", "lineage-trace")
    ERR = re.compile(r"^ERROR \d+")
    SYSTEM = ("mysql", "information_schema", "performance_schema", "sys")

    def docker_run_args(self):
        return ["-e", "MYSQL_ROOT_PASSWORD=" + self.password, self.image]

    def mysql(self, script: str, tcp: bool = False) -> str:
        cmd = ('MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot --force --batch --raw --skip-column-names '
               "--default-character-set=utf8mb4" + (" -h127.0.0.1" if tcp else ""))
        return sh(["docker", "exec", "-i", self.container, "bash", "-c", cmd], input=script, check=False)

    def ping(self):
        # the image's first start runs a throwaway server with networking off: a TCP connection means the real one
        return self.mysql("SELECT 1;", tcp=True).split() == ["1"]

    def version(self):
        out = self.mysql("SELECT CONCAT('v|', VERSION(), '|', @@version_comment);")
        m = re.search(r"^v\|([^|]*)\|(.*)$", out, re.M)
        if not m:
            raise RuntimeError("could not read the MySQL version: " + out[-300:])
        return f"{m.group(1)} ({m.group(2).strip()})"

    def map_type(self, typ):
        t = (typ or "").strip()
        k = type_kind(t)
        if k == "bool":
            return "boolean"
        if k == "ts":
            return {"datetime2": "datetime", "smalldatetime": "datetime", "timestamptz": "timestamp",
                    "datetimeoffset": "datetime"}.get(t.lower(), t)
        if k == "str":
            return "text" if re.search(r"\(\s*max\s*\)", t, re.I) or t.lower() in ("string", "text") else re.sub(r"^n(var)?char", r"\1char", t, flags=re.I)
        if k in ("int", "num", "date"):
            return {"number": "decimal(38,0)", "money": "decimal(19,4)", "smallmoney": "decimal(10,4)"}.get(t.lower(), t)
        if re.match(r"(variant|struct|map)\b|array<", t, re.I):
            return "json"
        return t or "text"

    STORED = re.compile(r"^CREATE\s+(DEFINER\s*=\s*\S+\s+)?(PROCEDURE|FUNCTION|TRIGGER|EVENT)\b", re.I)

    def end(self, text):
        """A stored routine has semicolons inside its body, so the client needs another delimiter around it."""
        if self.STORED.match(text.lstrip()):
            return f"DELIMITER ;;\n{text.rstrip().rstrip(';').rstrip()}\n;;\nDELIMITER ;"
        return end_statement(text)

    def reset(self):
        out = self.mysql("SELECT schema_name FROM information_schema.schemata;")
        drops = [f"DROP DATABASE `{n}`;" for n in out.split() if n.lower() not in self.SYSTEM and not self.ERR.search(n)]
        self.mysql("\n".join(drops))

    def execute(self, script):
        return self.mysql("\n".join(script) + "\n")

    def setup_script(self, cat, seed):
        s = [f"CREATE DATABASE `{sc}`;" for sc in self.schemas_of(cat)]
        if (ds := (cat or {}).get("default_schema")) and ds not in self.schemas_of(cat):
            s.append(f"CREATE DATABASE `{ds}`;")
        s += [st if st.endswith(";") else st + ";" for st in self.create_statements(cat)]
        return s + [st + ";" for st in self.insert_statements(cat, seed or {})]

    def case_prologue(self, cat):
        return [f"USE `{ds}`;"] if (ds := (cat or {}).get("default_schema")) else []

    def probe_sql(self, p):
        return f"SELECT CONCAT('@@probe {p.index}|', COALESCE(CAST(`{p.column}` AS CHAR), '<NULL>')) FROM {p.table};"


class Trino(DockerSql):
    """Trino with its Iceberg connector on a file metastore inside the container: unlike the memory connector it takes
    UPDATE, DELETE and MERGE, so the same engine covers the whole dialect."""
    id = "trino"
    name = "Trino"
    image = "trinodb/trino:latest"
    dialects = ("trino",)
    modes = ("compile", "execute", "execute-seeded", "lineage-trace")
    CATALOG = "iceberg"
    ERR = re.compile(r"(^|\s)Query \S+ failed\b|^Error running command|^trino: error", re.I)
    PROPERTIES = ("connector.name=iceberg\niceberg.catalog.type=TESTING_FILE_METASTORE\n"
                  "hive.metastore.catalog.dir=file:///tmp/etlatlas-iceberg\nfs.hadoop.enabled=true\n")

    def docker_run_args(self):
        return [self.image]

    def start(self, reuse: bool = False):
        import os
        import tempfile
        if reuse and "true" in sh(["docker", "inspect", "-f", "{{.State.Running}}", self.container], check=False):
            return
        sh(["docker", "rm", "-f", self.container], check=False)
        sh(["docker", "create", "--name", self.container, self.image])
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, f"{self.CATALOG}.properties")
            with open(f, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(self.PROPERTIES)
            sh(["docker", "cp", f, f"{self.container}:/etc/trino/catalog/{self.CATALOG}.properties"])
        sh(["docker", "start", self.container])
        self.wait_ready()

    def trino(self, script: str) -> str:
        sh(["docker", "exec", "-i", self.container, "bash", "-c", "cat > /tmp/case.sql"], input=script)
        cmd = f"trino --catalog {self.CATALOG} --output-format CSV_UNQUOTED --file /tmp/case.sql 2>&1"
        return sh(["docker", "exec", self.container, "bash", "-c", cmd], check=False, timeout=300)

    def ping(self):
        out = sh(["docker", "exec", self.container, "trino", "--catalog", self.CATALOG, "--output-format", "CSV_UNQUOTED",
                  "--execute", "SELECT 'READY'"], check=False)
        return out.split() == ["READY"]

    def version(self):
        out = self.trino("SELECT concat('v|', node_version) FROM system.runtime.nodes LIMIT 1;")
        m = re.search(r"^v\|(\S+)", out, re.M)
        if not m:
            raise RuntimeError("could not read the Trino version: " + out[-300:])
        return f"{m.group(1)} with the Iceberg connector"

    def map_type(self, typ):
        t = (typ or "").strip()
        k = type_kind(t)
        if k == "bool":
            return "boolean"
        if k == "ts":
            return {"timestamptz": "timestamp(6) with time zone", "datetimeoffset": "timestamp(6) with time zone"}.get(t.lower(), "timestamp(6)")
        if k == "str":
            return "varchar" if re.search(r"\(\s*max\s*\)", t, re.I) or t.lower() in ("string", "text") else re.sub(r"^n(var)?char|^char", "varchar", t, flags=re.I)
        if k in ("int", "num", "date"):
            return {"tinyint": "tinyint", "number": "decimal(38,0)", "money": "decimal(19,4)", "smallmoney": "decimal(10,4)",
                    "float": "double"}.get(t.lower(), t)
        return t if re.match(r"(array|map|row)\(", t, re.I) else "varchar"

    def value_literal(self, typ, kind, text):
        return ("true" if text not in ("0", "") else "false") if type_kind(typ) == "bool" else self.literal_text(kind, text)

    def reset(self):
        out = self.trino(f"SHOW SCHEMAS FROM {self.CATALOG};")
        drops = [f'DROP SCHEMA "{n}" CASCADE;' for n in out.split()
                 if n.lower() not in ("information_schema", "system") and re.fullmatch(r"\w+", n)]
        if drops:
            self.trino("\n".join(drops))

    def execute(self, script):
        return self.trino("\n".join(script) + "\n")

    def setup_script(self, cat, seed):
        schemas = self.schemas_of(cat)
        if (ds := (cat or {}).get("default_schema")) and ds not in schemas:
            schemas.append(ds)
        s = [f'CREATE SCHEMA IF NOT EXISTS "{sc}";' for sc in schemas]
        s += [st if st.endswith(";") else st + ";" for st in self.create_statements(cat)]
        return s + [st + ";" for st in self.insert_statements(cat, seed or {})]

    def case_prologue(self, cat):
        return [f"USE {self.CATALOG}.{ds};"] if (ds := (cat or {}).get("default_schema")) else []

    def probe_sql(self, p):
        return f"SELECT concat('@@probe {p.index}|', coalesce(CAST(\"{p.column}\" AS varchar), '<NULL>')) FROM {p.table};"


ENGINES: dict[str, type[Engine]] = {"sqlserver": SqlServer, "oracle": Oracle, "spark": Spark, "postgres": Postgres,
                                    "mysql": MySql, "trino": Trino}


# ---------------------------------------------------------------------------------------------------------
# Recording the evidence: a minimal, order-preserving edit of case.yaml


def verified_entry(engine: str, version: str, checks: list[str], notes: str = "", today: str | None = None) -> dict:
    e = {"engine": engine, "version": version, "date": today or datetime.date.today().isoformat(),
         "harness": f"etlatlas verify {__version__}", "checks": list(checks)}
    if notes:
        e["notes"] = notes
    return e


def write_verified(case_yaml: Path, entry: dict) -> bool:
    """Add `entry` to provenance.verified in case.yaml, replacing an entry for the same engine. Everything else in the
    file (key order, quoting, flow/block style, comments) is left as it was. Returns True when the file changed."""
    import io

    from ruamel.yaml import YAML
    from ruamel.yaml.comments import CommentedMap, CommentedSeq
    y = YAML(typ="rt")
    y.preserve_quotes = True
    y.width = 100000
    text = case_yaml.read_bytes().decode("utf-8")
    doc = y.load(text)
    prov = doc["provenance"]
    seq = prov.get("verified")
    if seq is None:
        seq = CommentedSeq()
        prov["verified"] = seq
        seq.fa.set_flow_style() if prov.fa.flow_style() else seq.fa.set_block_style()
    new = CommentedMap(entry)
    checks = CommentedSeq(entry["checks"])
    checks.fa.set_flow_style()
    new["checks"] = checks
    new.fa.set_flow_style() if seq.fa.flow_style() else new.fa.set_block_style()
    for i, old in enumerate(seq):
        if old.get("engine") == entry["engine"]:
            seq[i] = new
            break
    else:
        seq.append(new)
    buf = io.StringIO()
    y.dump(doc, buf)
    if buf.getvalue() == text:
        return False
    case_yaml.write_bytes(buf.getvalue().encode("utf-8"))
    return True


def recorded_checks(case: Case, engine_name: str) -> set[str]:
    return {c for v in (case.manifest.get("provenance", {}).get("verified") or []) if v.get("engine") == engine_name
            for c in v.get("checks", [])}


# ---------------------------------------------------------------------------------------------------------
# The command


def run(engine_id: str, ids: list[str] | None, modes: list[str] | None, write: bool, keep: bool = False,
        strict: bool = False, out=sys.stdout) -> int:
    eng = ENGINES[engine_id]()
    todo = [c for c in cases(ids=ids or None) if eng.supports(c)]
    if not todo:
        print(f"no {eng.name} cases selected", file=out)
        return 0
    want = tuple(m for m in MODES if not modes or m in modes)
    print(f"starting {eng.image} as {eng.container} ...", file=out, flush=True)
    eng.start(reuse=keep)
    regressions, failures, written, verified = 0, 0, 0, 0
    tally = {m: [0, 0, 0] for m in MODES}  # pass, fail, skipped
    try:
        version = eng.version()
        print(f"{eng.name} {version}: {len(todo)} case(s), checks {', '.join(want)}", file=out, flush=True)
        for c in todo:
            rep = eng.verify_case(c, want)
            line = []
            for m in want:
                r = rep.results.get(m)
                if r is None:
                    continue
                tally[m][2 if r.skipped else 0 if r.ok else 1] += 1
                line.append(f"{m}:{'skip' if r.skipped else 'ok' if r.ok else 'FAIL'}")
            print(f"{'FAIL' if rep.failed else 'ok  '} {c.id}  {' '.join(line)}", file=out, flush=True)
            for m in want:
                r = rep.results.get(m)
                for e in (r.errors[:3] if r else []):
                    print(f"       {m}: {e}", file=out)
                if r and r.note:
                    print(f"       {m}{' skipped' if r.skipped else ''}: {r.note}", file=out)
            failures += bool(rep.failed)
            if (prior := recorded_checks(c, eng.name) & set(rep.failed)):
                regressions += 1
                print(f"       REGRESSION: {sorted(prior)} was recorded as passing", file=out)
            if set(rep.passed) & TRUST_CHECKS:
                verified += 1
                if write:
                    notes = "; ".join(f"{m}: {rep.results[m].note}" for m in rep.passed if rep.results[m].note)
                    written += write_verified(c.dir / "case.yaml", verified_entry(eng.name, version, rep.passed, notes))
        print(file=out)
        for m in want:
            p, f, s = tally[m]
            print(f"{m:15} pass {p:3}  fail {f:3}  skipped {s:3}", file=out)
        print(f"{verified}/{len(todo)} case(s) engine-verified on {eng.name}; {failures} with a failed check; "
              f"{regressions} regression(s); {written} case.yaml file(s) written", file=out)
    finally:
        if keep:
            print(f"left container {eng.container} running", file=out)
        else:
            eng.stop()
    return 1 if regressions or (strict and failures) else 0
