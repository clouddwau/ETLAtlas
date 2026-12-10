"""Load the registry and corpus."""
from __future__ import annotations

import hashlib
import json
import os
import re
from functools import cache
from pathlib import Path

import yaml


def root() -> Path:
    if env := os.environ.get("ETLATLAS_ROOT"):
        return Path(env)
    here = Path(__file__).resolve().parent
    for p in (here.parent.parent, here / "data"):
        if (p / "schemas" / "v1").is_dir():
            return p
    raise RuntimeError("ETLAtlas data not found; set ETLATLAS_ROOT")


def in_checkout() -> bool:
    """True in a clone of the repository, False when the data comes from an installed wheel."""
    return (root() / "pyproject.toml").is_file()


DATA_DIRS = ("schemas", "registry", "formats", "corpus")


@cache
def corpus_hash() -> str:
    """SHA-256 over every data file (path and content), so results can name the exact corpus they used.
    The same corpus gives the same hash in a checkout, on any OS, and in the installed wheel: CRLF line
    endings count as LF."""
    h, r = hashlib.sha256(), root()
    for sub in DATA_DIRS:
        for p in sorted((r / sub).rglob("*"), key=lambda x: x.relative_to(r).as_posix()):
            if p.is_file() and "__pycache__" not in p.parts:
                h.update(p.relative_to(r).as_posix().encode() + b"\0")
                h.update(p.read_bytes().replace(b"\r\n", b"\n"))
                h.update(b"\0")
    return h.hexdigest()


def read_yaml(p: Path):
    return yaml.safe_load(Path(p).read_text(encoding="utf-8"))


@cache
def schema(name: str) -> dict:
    return json.loads((root() / "schemas" / "v1" / f"{name}.schema.json").read_text(encoding="utf-8"))


def _entries(sub: str) -> dict[str, dict]:
    out = {}
    for p in sorted((root() / "registry" / sub).glob("*.yaml")):
        d = read_yaml(p) or {}
        if "id" in d:
            out[d["id"]] = d
    return out


@cache
def dialects() -> dict[str, dict]:
    """Dialects with `extends` resolved: lexical keys inherited, extra_keywords concatenated."""
    raw = _entries("dialects")

    def res(i: str, seen: tuple = ()) -> dict:
        d = raw[i]
        parent = d.get("extends")
        if not parent or parent not in raw or parent in seen:
            return d
        p = res(parent, seen + (i,))
        plex, dlex = p.get("lexical", {}), d.get("lexical", {})
        lex = {**plex, **dlex}
        kws = list(dict.fromkeys(plex.get("extra_keywords", []) + dlex.get("extra_keywords", [])))
        if kws:
            lex["extra_keywords"] = kws
        base = {k: v for k, v in p.items() if k not in ("notes", "docs", "aka", "description", "id", "name")}
        return {**base, **d, "lexical": lex,
                "parser_dialects": {**p.get("parser_dialects", {}), **d.get("parser_dialects", {})}}

    return {i: res(i) for i in raw}


@cache
def tools() -> dict[str, dict]:
    return _entries("tools")


@cache
def features() -> dict[str, dict]:
    out = {}
    for p in sorted((root() / "registry" / "features").glob("*.yaml")):
        for f in (read_yaml(p) or {}).get("features", []):
            out[f["id"]] = {**f, "_file": p.name}
    return out


@cache
def statement_types() -> dict[str, dict]:
    p = root() / "registry" / "statement-types.yaml"
    return {t["id"]: t for t in read_yaml(p)["statement_types"]}


def type_labels(type_id: str, tool: str) -> list[str]:
    """Labels `tool` may correctly give a statement of this type: maps.<tool> holds one label or a list
    (first = primary). Empty when the registry has no mapping for the tool."""
    v = statement_types().get(type_id, {}).get("maps", {}).get(tool)
    return [] if v is None else [v] if isinstance(v, str) else list(v)


@cache
def locators(tool: str) -> dict | None:
    p = root() / "formats" / tool / "locators.yaml"
    return read_yaml(p) if p.exists() else None


_DEFAULTS = {"split": "split.yaml", "lexical": "lexical.yaml", "lineage": "expected.yaml",
             "embedded": "embedded.yaml", "bindings": "bindings.yaml", "catalog": None}


class Case:
    def __init__(self, path: Path, manifest: dict):
        self.dir, self.manifest, self._c = path, manifest, {}

    def __repr__(self) -> str:
        return f"Case({self.id!r})"

    id = property(lambda s: s.manifest.get("id", ""))
    kind = property(lambda s: s.id.split("/")[0])
    dialect = property(lambda s: s.manifest.get("dialect"))
    tool = property(lambda s: s.manifest.get("tool"))
    features = property(lambda s: s.manifest.get("features", []))
    tier = property(lambda s: s.manifest.get("tier"))
    expect = property(lambda s: s.manifest.get("expect", {}))

    @property
    def input_path(self) -> Path:
        return self.dir / self.manifest.get("input", "input.sql" if self.kind == "sql" else "input")

    def sql(self) -> str:
        return self.input_path.read_text(encoding="utf-8")

    def path(self, key: str) -> Path | None:
        rel = (self.expect if key in ("split", "lexical", "lineage") else self.manifest).get(key) or _DEFAULTS[key]
        if not rel:
            return None
        p = (self.dir / rel).resolve()
        return p if p.exists() else None

    def load(self, key: str):
        if key not in self._c:
            p = self.path(key)
            self._c[key] = read_yaml(p) if p else None
        return self._c[key]

    @property
    def level(self) -> str:
        return self.expect.get("level", "column" if self.load("lineage") else "none")

    @property
    def namespace(self) -> str:
        return (self.manifest.get("default_namespace")
                or dialects().get(self.dialect or "", {}).get("default_namespace") or "default")

    def statements(self) -> list[dict]:
        """Expected statements for a sql case: [{text, type, batch}]."""
        sp = self.load("split")
        if not sp or self.kind != "sql":
            return []
        text = self.sql()
        return [{**s, "text": span_text(text, s)} for s in sp["statements"]]

    def fragments(self) -> list[dict]:
        emb = self.load("embedded") or {}
        out = []
        for f in emb.get("fragments", []):
            p = self.dir / f["sql"] if f.get("sql") else None
            out.append({**f, "text": p.read_text(encoding="utf-8") if p and p.exists() else None})
        return out


TRUST_CHECKS = frozenset({"execute", "execute-seeded", "lineage-trace"})  # a parse- or compile-only run is not enough


def trust_status(c: Case) -> str:
    """The one trust rule, strongest first: "engine-verified" when a `provenance.verified` entry has a check in
    TRUST_CHECKS; else "reviewed" when `reviewed` is true and `reviewed_by` is set (a maintainer); else
    "ai-reviewed" when `ai_reviewed` is set (an independent AI review against vendor docs); else "unreviewed"."""
    p = c.manifest.get("provenance", {})
    if any(TRUST_CHECKS & set(v.get("checks", [])) for v in p.get("verified") or []):
        return "engine-verified"
    if p.get("reviewed") is True and p.get("reviewed_by"):
        return "reviewed"
    return "ai-reviewed" if p.get("ai_reviewed") else "unreviewed"


def span_text(text: str, st: dict) -> str:
    lines = text.splitlines()
    if "lines" in st:
        a, _, b = st["lines"].partition("-")
        return "\n".join(lines[int(a) - 1:int(b or a)])
    (l1, c1), (l2, c2) = (tuple(map(int, st[k].split(":"))) for k in ("start", "end"))
    if l1 == l2:
        return lines[l1 - 1][c1 - 1:c2]
    return "\n".join([lines[l1 - 1][c1 - 1:], *lines[l1:l2 - 1], lines[l2 - 1][:c2]])


_COMMENT = re.compile(r"--[^\n]*|/\*.*?\*/", re.S)


def norm_sql(s: str) -> str:
    """Normalise statement text for comparison: no comments, collapsed whitespace, no trailing ';'."""
    s = _COMMENT.sub(" ", s or "")
    return re.sub(r"\s+", " ", s).strip().rstrip(";").strip()


def load_case(case_dir: Path) -> Case:
    return Case(case_dir, read_yaml(case_dir / "case.yaml") or {})


def cases(kind: str | None = None, dialect: str | None = None, tool: str | None = None,
          feature: str | None = None, tier: str | None = None, ids: list[str] | None = None) -> list[Case]:
    out = []
    for m in sorted((root() / "corpus").glob("*/*/*/case.yaml")):
        c = load_case(m.parent)
        if ((kind and c.kind != kind) or (dialect and c.dialect != dialect) or (tool and c.tool != tool)
                or (feature and feature not in c.features) or (tier and c.tier != tier)
                or (ids and not any(c.id == i or c.id.startswith(i.rstrip("/") + "/") for i in ids))):
            continue
        out.append(c)
    return out
