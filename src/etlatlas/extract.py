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


def resolve(value, bindings: dict | None, tool: str | None = None, doc=None) -> str:
    """Resolve a raw artifact value into plain text using case bindings.

    `doc` is the parsed artifact the value came from; Matillion uses it to resolve `$T{component}` references."""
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
    if tool == "matillion":
        value = matillion_resolve_tables(value, doc)
    return value


# ---- Matillion $T{component} table references ---------------------------------------------
_T_REF = re.compile(r"\$T\{([^{}]+)\}")
_DEFAULT = "[Environment Default]"


def matillion_table_outputs(doc) -> dict[str, str]:
    """Map component name -> physical table for components that name one (Table Input, Rewrite Table)."""
    comps = ((doc or {}).get("pipeline") or {}).get("components") if isinstance(doc, dict) else None
    out = {}
    for name, c in (comps or {}).items():
        if not isinstance(c, dict) or c.get("type") not in ("table-input", "rewrite-table", "table-update"):
            continue
        p = c.get("parameters") or {}
        if not p.get("targetTable"):
            continue
        parts = [p.get(k) for k in ("database", "schema", "targetTable")]
        out[name] = ".".join(str(x) for x in parts if x and x != _DEFAULT)
    return out


def matillion_resolve_tables(text: str, doc=None) -> str:
    """Replace `$T{Component}` with the table a Table Input / Rewrite Table component names in the same pipeline.

    A reference to any other component (its output is an intermediate result, not a table) stays as the
    `$T{...}` placeholder, which a case maps through `bindings.replace`. Bindings run first, so they win."""
    tables = matillion_table_outputs(doc)
    return _T_REF.sub(lambda m: tables.get(m.group(1), m.group(0)), text)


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


# ---- ADF mapping data flow script: option values ------------------------------------------
_DFS_ESC = {"n": "\n", "t": "\t", "r": "\r"}


def _dfs_skip(text: str, i: int) -> int:
    """Index after the string or regex literal that starts at text[i] (quote, double quote or backtick)."""
    q, j = text[i], i + 1
    while j < len(text):
        c = text[j]
        if c == "\\" and q != "`":
            j += 2
        elif q == '"' and c == "{":  # {expression} inside an interpolated string may hold nested quotes
            depth, j = 1, j + 1
            while j < len(text) and depth:
                if text[j] in "'\"`":
                    j = _dfs_skip(text, j)
                    continue
                depth += {"{": 1, "}": -1}.get(text[j], 0)
                j += 1
        elif c == q:
            return j + 1
        else:
            j += 1
    raise ValueError("unterminated string in data flow script")


def dfs_string(lit: str) -> str:
    """Unquote a data flow script string literal: '...' or interpolated "..."; backslash escapes are removed.

    `{expression}` parts of a double-quoted string are kept verbatim for a binding to map."""
    body = lit[1:-1]
    return re.sub(r"\\(.)", lambda m: _DFS_ESC.get(m.group(1), m.group(1)) if lit[0] != "`" else m.group(0), body, flags=re.S)


def _dfs_split(text: str) -> list[str]:
    """Split on top-level commas, ignoring commas inside brackets and string literals."""
    parts, depth, start, i = [], 0, 0, 0
    while i < len(text):
        c = text[i]
        if c in "'\"`":
            i = _dfs_skip(text, i)
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c == "," and depth == 0:
            parts.append(text[start:i])
            start = i + 1
        i += 1
    parts.append(text[start:])
    return parts


def dfs_transformations(script: str) -> list[dict]:
    """Parse a data flow script into transformations: name (`~> name`), kind, and string options.

    Each statement is `[input, ...] kind(args) ~> name`. Only options whose value is a string literal or an
    array of string literals are read (query, preSQLs, postSQLs, format, ...); expressions are skipped."""
    out, start, depth, i = [], 0, 0, 0
    lead = re.match(r"\s*parameters\s*\{", script)  # a leading `parameters{ name as type (default), ... }` block
    if lead:
        i, depth = lead.end(), 1
        while i < len(script) and depth:
            if script[i] in "'\"`":
                i = _dfs_skip(script, i)
                continue
            depth += {"{": 1, "}": -1}.get(script[i], 0)
            i += 1
        start = i
    while i < len(script):
        c = script[i]
        if c in "'\"`":
            i = _dfs_skip(script, i)
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif depth == 0 and script.startswith("~>", i):
            m = re.match(r"\s*([\w$]+)", script[i + 2:])
            stmt, i = script[start:i], i + 2 + (m.end() if m else 0)
            start = i
            h = re.match(r"\s*(?:[\w$.]+(?:\s*,\s*[\w$.]+)*\s+)?(\w+)\s*\(", stmt)
            if h and m:
                args = stmt[h.end():stmt.rstrip().rfind(")")]
                out.append({"name": m.group(1), "kind": h.group(1), "options": _dfs_options(args)})
            continue
        i += 1
    return out


def _dfs_options(args: str) -> dict[str, str | list[str]]:
    opts = {}
    for piece in _dfs_split(args):
        m = re.match(r"\s*(\w+)\s*:\s*(.*?)\s*$", piece, re.S)
        if not m:
            continue
        key, val = m.groups()
        if val[:1] in ("'", '"') and _dfs_skip(val, 0) == len(val):
            opts[key] = dfs_string(val)
        elif val.startswith("[") and val.endswith("]"):
            items = [x.strip() for x in _dfs_split(val[1:-1]) if x.strip()]
            if items and all(x[0] in "'\"" and _dfs_skip(x, 0) == len(x) for x in items):
                opts[key] = [dfs_string(x) for x in items]
    return opts


def dfs_script_text(node) -> str | None:
    """The script of a data flow resource's typeProperties: scriptLines joined by newlines, or legacy script."""
    if isinstance(node, list):
        return "\n".join(str(x) for x in node)
    if not isinstance(node, dict):
        return node if isinstance(node, str) else None
    if isinstance(node.get("scriptLines"), list):
        return "\n".join(str(x) for x in node["scriptLines"])
    return node.get("script") if isinstance(node.get("script"), str) else None


_DFS_LOC = re.compile(r"^(.*)#([^#/]+)\.(\w+)(?:\[(\d+)\])?$", re.S)


def dfs_option_values(script: str, stream: str | None, option: str, kind: str | None = None) -> list[tuple[str, str]]:
    """(stream, value) for each transformation (optionally one stream, one kind) that sets `option`.

    A string option gives one value; an array option (preSQLs, postSQLs) gives one per element."""
    hits = []
    for t in dfs_transformations(script):
        if stream not in (None, "*", t["name"]) or kind not in (None, "any", t["kind"]) or option not in t["options"]:
            continue
        v = t["options"][option]
        hits += [(t["name"], x) for x in (v if isinstance(v, list) else [v])]
    return hits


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


def locate(path: Path, locator: str, namespaces: dict | None = None, doc=None):
    """Value at `locator`. For data flow scripts a `<json-pointer>#<stream>.<option>[<n>]` locator reads a
    string option (query, preSQLs, postSQLs) of the transformation `~> stream` out of the script."""
    doc = load_doc(path) if doc is None else doc
    m = _DFS_LOC.match(locator) if isinstance(doc, (dict, list)) else None
    if m:
        script = dfs_script_text(json_pointer(doc, m.group(1)))
        if script is None:
            raise KeyError(m.group(1))
        vals = [v for _, v in dfs_option_values(script, m.group(2), m.group(3))]
        if not vals:
            raise KeyError(f"option {m.group(3)} of stream {m.group(2)}")
        if m.group(4) is not None:
            return vals[int(m.group(4))]
        return vals[0] if len(vals) == 1 else ";\n".join(vals)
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


def scan_script_options(found: list, opt: dict) -> list[tuple[str, str]]:
    """Expand selected data flow `typeProperties` objects into (`path#stream.option`, value) hits."""
    out = []
    for path, node in found:
        script = dfs_script_text(node)
        key = "scriptLines" if isinstance(node, dict) and "scriptLines" in node else "script"
        ptr = "/" + "/".join(x.strip("'").replace("~", "~0").replace("/", "~1") for x in path.split(".")) + "/" + key
        for stream, v in dfs_option_values(script or "", None, opt["option"], opt.get("transformation")):
            out.append((f"{ptr}#{stream}.{opt['option']}", v))
    return out


def glob_re(pattern: str) -> re.Pattern:
    """Compile a path glob: `*` stays inside one folder, `**/` spans any number of folders, `/` separates."""
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


def scan(tool: str, target: Path) -> list[dict]:
    """Apply formats/<tool>/locators.yaml to every artifact file under target.

    A locator may carry its own `syntax` (default: the file's) and `files` (globs relative to `target`; default: all)."""
    spec = locators(tool)
    if not spec:
        raise ValueError(f"no locators for tool {tool}")
    files = [target] if target.is_file() else sorted(p for p in target.rglob("*") if p.is_file())
    base = target.parent if target.is_file() else target
    hits = []
    for f in files:
        try:
            doc = load_doc(f)
        except Exception:
            continue
        rel = f.relative_to(base).as_posix()
        for L in spec["locators"]:
            syntax = L.get("syntax", spec["syntax"])
            if L.get("files") and not any(glob_re(g).match(rel) for g in L["files"]):
                continue
            try:
                if syntax in ("json", "yaml") and isinstance(doc, (dict, list)):
                    from jsonpath_ng.ext import parse
                    found = [(str(m.full_path), m.value) for m in parse(L["select"]).find(doc)]
                    if L.get("script_option"):
                        found = scan_script_options(found, L["script_option"])
                elif syntax == "xml" and hasattr(doc, "xpath"):
                    found = [(L["select"], r if isinstance(r, str) else "".join(r.itertext()))
                             for r in doc.xpath(L["select"], namespaces=spec.get("namespaces") or {})]
                elif syntax == "text" and isinstance(doc, str):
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
            doc = load_doc(case.dir / f["file"])
            raw = locate(case.dir / f["file"], f["locator"], spec.get("namespaces"), doc)
            rec["resolved"] = resolve(raw, case.load("bindings"), case.tool, doc)
        except Unresolved as e:
            rec["error"] = f"unresolved expression: {e}"
        except Exception as e:
            rec["error"] = f"locator failed: {type(e).__name__} {e}"
        out.append(rec)
    return out
