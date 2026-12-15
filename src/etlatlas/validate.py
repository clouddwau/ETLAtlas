"""Validate the registry, formats and corpus."""
from __future__ import annotations

import re
from pathlib import Path

import jsonschema

from . import core
from .core import cases, dialects, features, read_yaml, root, schema, span_text, statement_types, tools

SECRETS = [re.compile(p) for p in (
    r"AccountKey=(?!<)[A-Za-z0-9+/=]{20,}", r"AKIA[0-9A-Z]{16}", r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    r"gh[pousr]_[A-Za-z0-9]{30,}", r"xox[baprs]-[A-Za-z0-9-]{10,}", r"(?i)\bsig=[A-Za-z0-9%]{30,}",
    r"(?i)\b(password|pwd)\s*=\s*(?![<*${])[^\s;\"'<]{4,}")]
TEXT_EXT = {".yaml", ".yml", ".json", ".sql", ".xml", ".dtsx", ".item", ".dsx", ".isx", ".md", ".txt", ".btq"}


class Report:
    def __init__(self):
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def err(self, where, msg):
        self.errors.append(f"{where}: {msg}")

    def warn(self, where, msg):
        self.warnings.append(f"{where}: {msg}")


def _check(rep: Report, where, data, name: str) -> bool:
    v = jsonschema.Draft202012Validator(schema(name))
    errs = sorted(v.iter_errors(data), key=lambda e: list(e.path))
    for e in errs[:5]:
        rep.err(where, f"{name} schema: {'/'.join(map(str, e.path)) or '<root>'}: {e.message[:200]}")
    return not errs


def _rel(p: Path) -> str:
    try:
        return p.relative_to(root()).as_posix()
    except ValueError:
        return str(p)


def validate_registry(rep: Report):
    r = root()
    for sub, name in (("dialects", "dialect"), ("tools", "tool")):
        for p in sorted((r / "registry" / sub).glob("*.yaml")):
            d = read_yaml(p) or {}
            if _check(rep, _rel(p), d, name) and d["id"] != p.stem:
                rep.err(_rel(p), f"id {d['id']!r} must equal file name")
    for i, d in dialects().items():
        if d.get("extends") and d["extends"] not in dialects():
            rep.err(f"registry/dialects/{i}.yaml", f"extends unknown dialect {d['extends']}")
    seen = {}
    for p in sorted((r / "registry" / "features").glob("*.yaml")):
        d = read_yaml(p) or {}
        if _check(rep, _rel(p), d, "feature"):
            for f in d["features"]:
                if f["id"] in seen:
                    rep.err(_rel(p), f"duplicate feature id {f['id']} (also in {seen[f['id']]})")
                seen[f["id"]] = p.name
                for x in f.get("dialects", []):
                    if x not in dialects():
                        rep.err(_rel(p), f"feature {f['id']}: unknown dialect {x}")
                for x in f.get("tools", []):
                    if x not in tools():
                        rep.err(_rel(p), f"feature {f['id']}: unknown tool {x}")
                if f.get("detect"):
                    try:
                        re.compile(f["detect"])
                    except re.error as e:
                        rep.err(_rel(p), f"feature {f['id']}: bad detect rule: {e}")
    _check(rep, "registry/statement-types.yaml", read_yaml(r / "registry" / "statement-types.yaml"), "statement-type")
    for p in sorted((r / "formats").glob("*/locators.yaml")):
        d = read_yaml(p) or {}
        if _check(rep, _rel(p), d, "locators") and d["tool"] not in tools():
            rep.err(_rel(p), f"unknown tool {d['tool']}")
    for p in sorted((r / "formats").glob("*/schema/*.json")):
        try:
            import json
            jsonschema.Draft202012Validator.check_schema(json.loads(p.read_text(encoding="utf-8")))
        except Exception as e:
            rep.err(_rel(p), f"invalid JSON Schema: {str(e).splitlines()[0]}")


def _check_split(rep, where, sp: dict, text: str | None):
    stypes = statement_types()
    prev_end = (0, 0)
    nlines = len(text.splitlines()) if text is not None else None
    for n, s in enumerate(sp.get("statements", [])):
        if s["type"] not in stypes:
            rep.err(where, f"statement {n}: unknown type {s['type']}")
        if "lines" in s:
            a, _, b = s["lines"].partition("-")
            start, end = (int(a), 0), (int(b or a), 10 ** 6)
        else:
            start, end = (tuple(map(int, s[k].split(":"))) for k in ("start", "end"))
        if start > end or start <= prev_end:
            rep.err(where, f"statement {n}: span overlaps or is out of order")
        if nlines is not None and end[0] > nlines:
            rep.err(where, f"statement {n}: span ends past line {nlines}")
        elif text is not None and not core.norm_sql(span_text(text, s)):
            rep.err(where, f"statement {n}: span is empty")
        prev_end = end


def _check_lineage(rep, where, lin: dict, nstmts: int):
    keys = set(lin.get("datasets", {}))
    for p in lin.get("processes", []):
        for k in p.get("reads", []) + p.get("writes", []):
            if k not in keys:
                rep.err(where, f"process {p['id']}: unknown dataset key {k}")
        for e in p.get("columns", []):
            for ref in [e["to"], *e["from"]]:
                if ref.split(".", 1)[0] not in keys:
                    rep.err(where, f"process {p['id']}: column ref {ref} uses unknown dataset key")
        if "statement" in p and nstmts and p["statement"] >= nstmts:
            rep.err(where, f"process {p['id']}: statement {p['statement']} out of range ({nstmts})")


def _check_detect(rep, where, c):
    """Each tagged feature's detect rule must match the case; untagged dialect features that match are flagged."""
    from .detect import detect, rules
    try:
        rules()
    except re.error:
        return  # reported by validate_registry
    text = c.sql() if c.kind == "sql" else "\n".join(f.get("text") or "" for f in c.fragments())
    found = detect(text, any_dialect=True)
    for f in c.features:
        if f in rules() and f not in found:
            rep.err(where, f"tagged {f}, but its detect rule does not match the input")
    if c.kind == "sql":
        for f in detect(text, c.dialect):
            if f not in c.features and features()[f].get("dialects"):
                rep.warn(where, f"detect rule for {f} matches but the case is not tagged with it")


def validate_case(rep: Report, c):
    where = _rel(c.dir)
    if not _check(rep, where + "/case.yaml", c.manifest, "case"):
        return
    if c.id != c.dir.relative_to(root() / "corpus").as_posix():
        rep.err(where, f"id {c.id!r} must equal its path under corpus/")
    if c.kind == "sql" and c.dialect not in dialects():
        rep.err(where, f"unknown dialect {c.dialect}")
    if c.kind == "etl" and c.tool not in tools():
        rep.err(where, f"unknown tool {c.tool}")
    for f in c.features:
        if f not in features():
            rep.err(where, f"unknown feature {f}")
    if not c.input_path.exists():
        rep.err(where, f"missing input {c.input_path.name}")
        return
    _check_detect(rep, where, c)
    for key in ("catalog", "bindings"):
        rel = c.manifest.get(key)
        if rel and not (c.dir / rel).exists():
            rep.err(where, f"{key} file {rel} not found")
    if c.manifest.get("catalog") and c.path("catalog"):
        _check(rep, where + "/" + c.manifest["catalog"], c.load("catalog"), "catalog")
    text = c.sql() if c.kind == "sql" else None
    sp = c.load("split")
    if c.kind == "sql":
        if not sp:
            rep.err(where, "sql cases need split.yaml")
        elif _check(rep, where + "/split.yaml", sp, "split"):
            _check_split(rep, where + "/split.yaml", sp, text)
    lex = c.load("lexical")
    if lex and _check(rep, where + "/lexical.yaml", lex, "lexical") and text is not None:
        lines = text.splitlines()
        for chk in lex["checks"]:
            ln, col = map(int, chk["at"].split(":"))
            got = lines[ln - 1][col - 1:col - 1 + len(chk["text"])] if ln <= len(lines) else ""
            if got != chk["text"]:
                rep.err(where + "/lexical.yaml", f"at {chk['at']} expected {chk['text']!r}, found {got!r}")
    lin = c.load("lineage")
    if c.expect.get("level", "column") != "none" and not lin:
        rep.err(where, "missing expected.yaml (or set expect.level: none)")
    if lin and _check(rep, where + "/expected.yaml", lin, "lineage"):
        _check_lineage(rep, where + "/expected.yaml", lin, len(sp["statements"]) if sp else 0)
    if c.kind == "etl":
        emb = c.load("embedded")
        if not emb:
            rep.warn(where, "etl case has no embedded.yaml")
        elif _check(rep, where + "/embedded.yaml", emb, "embedded"):
            from .extract import extract_case
            procs = {p["id"] for p in (lin or {}).get("processes", [])}
            for f in extract_case(c):
                fw = f"{where}/embedded.yaml#{f['id']}"
                if f["error"]:
                    rep.err(fw, f["error"])
                elif f.get("text") is not None and core.norm_sql(f["resolved"]) != core.norm_sql(f["text"]):
                    rep.err(fw, f"resolved value differs from {f['sql']}")
                if f.get("dialect") and f["dialect"] not in dialects():
                    rep.err(fw, f"unknown dialect {f['dialect']}")
                if f.get("process") and f["process"] not in procs:
                    rep.err(fw, f"unknown process {f['process']}")
                if f.get("split"):
                    if _check(rep, fw, f["split"], "split"):
                        _check_split(rep, fw, f["split"], f.get("text"))


def validate_bench(rep: Report):
    """bench/upstreams.yaml (where each runner's issues go) and bench/issues.yaml (the ledger), in a checkout."""
    if not core.in_checkout():
        return
    from .bench import RUNNERS
    b = root() / "bench"
    if (p := b / "upstreams.yaml").is_file():
        d = read_yaml(p) or {}
        if _check(rep, _rel(p), d, "upstreams"):
            for r in RUNNERS:
                if r not in d["runners"]:
                    rep.err(_rel(p), f"runner {r} has no project and no skip reason")
            for r, m in d["runners"].items():
                if r not in RUNNERS:
                    rep.err(_rel(p), f"unknown runner {r}")
                elif "project" in m and m["project"] not in d["projects"]:
                    rep.err(_rel(p), f"runner {r}: unknown project {m['project']}")
            for k, pr in d["projects"].items():
                if pr["style"] not in d["styles"]:
                    rep.err(_rel(p), f"project {k}: unknown style {pr['style']}")
                if pr.get("template", {}).get("fields") and pr["template"].get("kind") != "form":
                    rep.err(_rel(p), f"project {k}: template fields only apply to issue forms")
    if (p := b / "issues.yaml").is_file():
        from .issues import plain
        d = plain(read_yaml(p) or {})
        if _check(rep, _rel(p), d, "issues"):
            known = {x.id for x in cases()}
            for sid, e in d["signatures"].items():
                if e.get("runner") and e["runner"] not in RUNNERS:
                    rep.err(_rel(p), f"{sid}: unknown runner {e['runner']}")
                for c in e.get("cases", []):
                    if c.split("#")[0] not in known:
                        rep.err(_rel(p), f"{sid}: unknown case {c}")


def scan_secrets(rep: Report):
    for base in ("corpus", "formats", "registry"):
        for p in (root() / base).rglob("*"):
            if p.is_file() and p.suffix.lower() in TEXT_EXT:
                t = p.read_text(encoding="utf-8", errors="replace")
                for rx in SECRETS:
                    if m := rx.search(t):
                        rep.err(_rel(p), f"possible secret: {m.group()[:12]}...")


def validate_all(require_trust: bool = False) -> Report:
    for f in (core.dialects, core.tools, core.features, core.statement_types, core.locators):
        f.cache_clear()
    rep = Report()
    validate_registry(rep)
    for c in cases():
        validate_case(rep, c)
        if require_trust and core.trust_status(c) == "unreviewed":
            rep.err(f"corpus/{c.id}", "not trusted: needs a provenance.verified entry with execute, execute-seeded or "
                                       "lineage-trace, reviewed: true with reviewed_by, or ai_reviewed")
    scan_secrets(rep)
    validate_bench(rep)
    return rep
