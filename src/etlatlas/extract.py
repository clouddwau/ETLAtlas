"""Reference extractor: locate embedded SQL in ETL artifacts and resolve parameter expressions."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .core import locators, read_yaml

XML_EXT = (".xml", ".dtsx", ".item", ".isx", ".dsx")
YAML_EXT = (".yaml", ".yml")


class Unresolved(Exception):
    pass


# ---- ADF / Synapse expression language (subset) -------------------------------------------
def _adf_call(name: str, args: list, b: dict):
    n = name.lower()
    if n == "pipeline":
        return {"parameters": b.get("parameters", {}), "globalParameters": b.get("globalParameters", {}),
                **b.get("pipeline", {})}
    if n in ("item", "dataset", "linkedservice"):
        return b.get({"linkedservice": "linkedService"}.get(n, n), {})
    if n == "variables":
        return b.get("variables", {})[args[0]]
    if n == "activity":
        return b.get("activity", {})[args[0]]
    if n == "concat":
        return "".join(str(a) for a in args)
    if n in ("toupper", "tolower"):
        return str(args[0]).upper() if n == "toupper" else str(args[0]).lower()
    if n == "replace":
        return str(args[0]).replace(str(args[1]), str(args[2]))
    if n == "string":
        return str(args[0])
    if n == "coalesce":
        return next((a for a in args if a is not None), None)
    if name in b.get("functions", {}):
        return b["functions"][name]
    raise Unresolved(f"function {name}() has no binding")


def adf_eval(expr: str, b: dict):
    s, i = expr, 0

    def ws():
        nonlocal i
        while i < len(s) and s[i].isspace():
            i += 1

    def value():
        nonlocal i
        ws()
        if s[i] == "'":
            j, out = i + 1, []
            while True:
                k = s.index("'", j)
                out.append(s[j:k])
                if s[k + 1:k + 2] == "'":
                    out.append("'")
                    j = k + 2
                else:
                    i = k + 1
                    break
            v = "".join(out)
        elif s[i].isdigit() or s[i] == "-":
            m = re.match(r"-?\d+(\.\d+)?", s[i:])
            i += m.end()
            v = float(m.group()) if m.group(1) else int(m.group())
        else:
            m = re.match(r"\w+", s[i:])
            if not m:
                raise Unresolved(f"cannot parse {s!r} at {i}")
            name = m.group()
            i += m.end()
            ws()
            if s[i:i + 1] != "(":
                if name in ("true", "false", "null"):
                    return {"true": True, "false": False, "null": None}[name]
                raise Unresolved(f"bare name {name}")
            i += 1
            args = []
            ws()
            while s[i] != ")":
                args.append(value())
                ws()
                if s[i] == ",":
                    i += 1
            i += 1
            v = _adf_call(name, args, b)
        while True:  # property access
            ws()
            if s[i:i + 1] == ".":
                m = re.match(r"\.\??(\w+)", s[i:])
                i += m.end()
                v = v[m.group(1)]
            elif s[i:i + 2] == "['":
                k = s.index("']", i)
                v = v[s[i + 2:k]]
                i = k + 2
            elif s[i:i + 1] == "?" and s[i:i + 2] == "?.":
                i += 1
            else:
                return v

    out = value()
    ws()
    if i != len(s):
        raise Unresolved(f"trailing text in {s!r}")
    return out


def resolve(value, bindings: dict | None, tool: str | None = None) -> str:
    """Resolve a raw artifact value into plain text using case bindings."""
    b = bindings or {}
    if isinstance(value, dict) and "value" in value:
        value = value["value"]
    if not isinstance(value, str):
        return json.dumps(value) if not isinstance(value, (int, float)) else str(value)
    if tool in ("adf", "synapse-pipelines", "adf-mapping-dataflow", None):
        if value.startswith("@@"):
            value = value[1:]
        elif value.startswith("@") and not value.startswith("@{"):
            value = str(adf_eval(value[1:], b))
        else:
            value = re.sub(r"@\{(.*?)\}", lambda m: str(adf_eval(m.group(1), b)), value, flags=re.S)
    elif tool == "talend" and value.lstrip().startswith(("\"", "context.")):
        value = java_concat(value, b)
    for k, v in (b.get("replace") or {}).items():
        value = value.replace(k, str(v))
    return value


_JAVA_TOK = re.compile(r'\s*(?:"((?:\\.|[^"\\])*)"|context\.(\w+)|\+)\s*')
_JAVA_ESC = {"n": "\n", "t": "\t"}


def java_concat(expr: str, b: dict) -> str:
    """Evaluate a Talend Java string expression made of literals, context.<name> and +."""
    out, pos = [], 0
    while pos < len(expr):
        m = _JAVA_TOK.match(expr, pos)
        if not m or m.end() == pos:
            raise Unresolved(expr[pos:pos + 40])
        if m.group(1) is not None:
            out.append(re.sub(r"\\(.)", lambda e: _JAVA_ESC.get(e.group(1), e.group(1)), m.group(1)))
        elif m.group(2):
            ctx = b.get("context", {})
            if m.group(2) not in ctx:
                raise Unresolved(f"context.{m.group(2)}")
            out.append(str(ctx[m.group(2)]))
        pos = m.end()
    return "".join(out)


# ---- locating values ----------------------------------------------------------------------
def load_doc(path: Path):
    if path.suffix.lower() == ".json":
        return json.loads(path.read_text(encoding="utf-8-sig"))
    if path.suffix.lower() in YAML_EXT:
        return read_yaml(path)
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() in XML_EXT and text.lstrip().startswith("<"):  # .dsx may be the classic text export
        from lxml import etree
        return etree.parse(str(path))
    return text


def json_pointer(doc, ptr: str):
    if ptr in ("", "/"):
        return doc
    for raw in ptr.lstrip("/").split("/"):
        key = raw.replace("~1", "/").replace("~0", "~")
        doc = doc[int(key)] if isinstance(doc, list) else doc[key]
    return doc


def locate(path: Path, locator: str, namespaces: dict | None = None):
    doc = load_doc(path)
    if isinstance(doc, (dict, list)):
        return json_pointer(doc, locator)
    if isinstance(doc, str):
        m = re.search(locator, doc, re.M | re.S)
        if not m:
            raise KeyError(locator)
        return m.group(1) if m.groups() else m.group()
    r = doc.xpath(locator, namespaces=namespaces or {})
    if not r:
        raise KeyError(locator)
    r = r[0]
    return r if isinstance(r, str) else ("".join(r.itertext()) if hasattr(r, "itertext") else str(r))


def scan(tool: str, target: Path) -> list[dict]:
    """Apply formats/<tool>/locators.yaml to every artifact file under target."""
    spec = locators(tool)
    if not spec:
        raise ValueError(f"no locators for tool {tool}")
    files = [target] if target.is_file() else sorted(p for p in target.rglob("*") if p.is_file())
    hits = []
    for f in files:
        try:
            doc = load_doc(f)
        except Exception:
            continue
        for L in spec["locators"]:
            try:
                if spec["syntax"] in ("json", "yaml") and isinstance(doc, (dict, list)):
                    from jsonpath_ng.ext import parse
                    found = [(str(m.full_path), m.value) for m in parse(L["select"]).find(doc)]
                elif spec["syntax"] == "xml" and hasattr(doc, "xpath"):
                    found = [(L["select"], r if isinstance(r, str) else "".join(r.itertext()))
                             for r in doc.xpath(L["select"], namespaces=spec.get("namespaces") or {})]
                elif spec["syntax"] == "text" and isinstance(doc, str):
                    found = [(L["select"], m.group(1) if m.groups() else m.group())
                             for m in re.finditer(L["select"], doc, re.M | re.S)]
                else:
                    found = []
            except Exception as e:  # bad selector
                found = [("error", str(e))]
            hits += [{"file": str(f), "locator": L["id"], "role": L["role"], "path": p, "value": v} for p, v in found]
    return hits


def extract_case(case) -> list[dict]:
    """Resolve every embedded fragment of an ETL case; returns fragments with resolved text and any error."""
    spec = locators(case.tool) or {}
    out = []
    for f in case.fragments():
        rec = {**f, "resolved": None, "error": None}
        try:
            raw = locate(case.dir / f["file"], f["locator"], spec.get("namespaces"))
            rec["resolved"] = resolve(raw, case.load("bindings"), case.tool)
        except Unresolved as e:
            rec["error"] = f"unresolved expression: {e}"
        except Exception as e:
            rec["error"] = f"locator failed: {type(e).__name__} {e}"
        out.append(rec)
    return out
