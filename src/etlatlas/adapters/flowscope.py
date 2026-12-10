"""FlowScope runner (L0, L1, L3, L4) via its npm package in bench/runners/flowscope (Node 22+)."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from ..core import root
from . import result

NAME = "flowscope"
DIALECT_AWARE = True
RUNNER = Path("bench") / "runners" / "flowscope"
TABLE_TYPES = {"table", "view"}
FLOW = {"data_flow", "derivation"}


def version() -> str:
    p = root() / RUNNER / "node_modules" / "@pondpilot" / "flowscope-core" / "package.json"
    return json.loads(p.read_text(encoding="utf-8"))["version"]


def _slice(sql: str, span: dict) -> str:
    b = sql.encode("utf-8")  # spans are byte offsets
    return b[span["start"]:span["end"]].decode("utf-8", "replace")


def normalise(sql: str, out: dict) -> dict:
    if "error" in out:
        return result(ok=False, error=out["error"][:200])
    r, split = out["result"], out.get("split") or {}
    errors = [i["message"] for i in r.get("issues", []) if i.get("severity") == "error"]
    stmts = [{"text": _slice(sql, s["span"]), "type": s.get("statementType")} for s in r.get("statements", []) if s.get("span")]
    if not stmts and isinstance(split.get("statements"), list):
        stmts = [{"text": _slice(sql, s), "type": None} for s in split["statements"]]
    nodes = {n["id"]: n for n in r.get("nodes", [])}
    owner = {e["to"]: e["from"] for e in r.get("edges", []) if e.get("type") == "ownership"}

    def tname(nid):
        n = nodes[nid]
        return n.get("qualifiedName") or n.get("label")

    def is_table(nid):
        return nodes.get(nid, {}).get("type") in TABLE_TYPES

    reads, writes = set(), set()
    incoming: dict[str, set[str]] = {}
    for e in r.get("edges", []):
        f, t, ty = e["from"], e["to"], e.get("type")
        if ty in FLOW or ty == "join_dependency":
            ft, tt = owner.get(f, f), owner.get(t, t)
            if is_table(ft):
                reads.add(tname(ft))
            if is_table(tt) and ty in FLOW:
                writes.add(tname(tt))
        if ty in FLOW and nodes.get(f, {}).get("type") == "column" and nodes.get(t, {}).get("type") == "column":
            incoming.setdefault(t, set()).add(f)

    def sources(col, seen=()):
        """Walk back through columns owned by CTEs/subqueries to columns owned by real tables."""
        out = set()
        for s in incoming.get(col, ()):
            if s in seen:
                continue
            out |= {s} if is_table(owner.get(s, "")) else sources(s, seen + (s,))
        return out

    cols = set()
    for c in incoming:
        if is_table(owner.get(c, "")):
            for s in sources(c):
                cols.add((tname(owner[s]), nodes[s]["label"], tname(owner[c]), nodes[c]["label"]))
    return result(ok=not errors, error="; ".join(errors)[:200] or None, statements=stmts,
                  tables=[("read", t) for t in reads] + [("write", t) for t in writes], columns=sorted(cols))


def run_many(units: list[dict], **_) -> dict[str, dict]:
    if not (root() / RUNNER / "node_modules").is_dir():  # e.g. installed from a wheel: `etlatlas bench` skips it
        raise FileNotFoundError(f"FlowScope runner not installed: run npm ci --prefix {RUNNER}")
    from ..export import flowscope_schema
    lines = []
    for u in units:
        d = (u["dialect"] or {}).get("parser_dialects", {}).get("flowscope")
        if d:
            req = {"id": u["key"], "sql": u["sql"], "dialect": d}
            if u.get("catalog"):
                req["schema"] = flowscope_schema(u["catalog"])
            lines.append(json.dumps(req))
    proc = subprocess.run(["node", "--import", "./register.mjs", "run.mjs"], input="\n".join(lines) + "\n",
                          capture_output=True, text=True, encoding="utf-8", cwd=root() / RUNNER, timeout=1800)
    raw = {}
    for line in proc.stdout.splitlines():
        if line.strip():
            d = json.loads(line)
            raw[d["id"]] = d
    sql = {u["key"]: u["sql"] for u in units}
    out = {}
    for u in units:
        if u["key"] in raw:
            out[u["key"]] = normalise(sql[u["key"]], raw[u["key"]])
        else:
            out[u["key"]] = result(ok=False, error="no flowscope dialect" if not (u["dialect"] or {}).get(
                "parser_dialects", {}).get("flowscope") else f"runner failed: {proc.stderr[-200:]}")
    return out
