"""sqllineage-sqlparse runner (L3-L4): sqllineage's `non-validating` analyzer, which is built on sqlparse, so
its score follows sqlparse's grouping. The sqllineage-sqlparser runner runs this same code on the clouddwau fork
of sqlparse (see sqllineage_sqlparser); the only difference is which library answers to `import sqlparse`.

Each runner analyses all its units in one fresh `python -m` subprocess (`main` below). For the fork, the
subprocess first registers the fork's modules under the `sqlparse` names in `sys.modules`, so sqllineage runs on
the fork unchanged. The subprocess also keeps the patches sqllineage makes to the sqlparse lexer on import away
from the in-process runners. The analyzer has no dialects, so no unit is skipped for want of one.

sqllineage has deprecated `non-validating` and plans to remove it in 1.6; with a sqllineage that no longer has
the analyzer, `etlatlas bench` skips these runners.
"""
from __future__ import annotations

import contextlib
import importlib
import importlib.util
import json
import pkgutil
import subprocess
import sys
from pathlib import Path

from . import result

NAME = "sqllineage-sqlparse"
DIALECT = "non-validating"  # sqllineage's sqlparse-based analyzer
SRC = Path(__file__).resolve().parents[2]  # the directory holding the etlatlas package


def version(backend: str = "sqlparse") -> str:
    from importlib.metadata import version as v
    return f"{v('sqllineage')} on {backend} {importlib.import_module(backend).__version__}"


def aliases(target: str) -> dict:
    """{"sqlparse": target, "sqlparse.x": target.x, ...} for every module in package `target`."""
    pkg = importlib.import_module(target)
    out = {"sqlparse": pkg}
    for m in pkgutil.walk_packages(pkg.__path__, target + "."):
        if m.name.rsplit(".", 1)[-1] != "__main__":
            out["sqlparse" + m.name[len(target):]] = importlib.import_module(m.name)
    return out


def run_many(units: list[dict], **_) -> dict[str, dict]:
    return run_backend(units, "sqlparse")


def run_backend(units: list[dict], backend: str) -> dict[str, dict]:
    """Analyse `units` with sqllineage `non-validating` on `backend` ("sqlparse" or an API-compatible fork)."""
    spec = importlib.util.find_spec("sqllineage")
    if spec is None or not any((Path(p) / "core" / "parser" / "sqlparse").is_dir()
                               for p in spec.submodule_search_locations or ()):
        raise ImportError("sqllineage with its sqlparse analyzer (`non-validating`) is not installed")
    payload = json.dumps([{"key": u["key"], "sql": u["sql"], "catalog": u["catalog"]} for u in units], default=str)
    proc = subprocess.run([sys.executable, "-m", __name__, backend], input=payload.encode("utf-8"),
                          capture_output=True, cwd=SRC, timeout=1800)
    try:
        out = json.loads(proc.stdout.decode("utf-8"))
    except ValueError:
        err = proc.stderr.decode("utf-8", "replace").strip()[-200:]
        return {u["key"]: result(ok=False, error=f"runner failed: {err}") for u in units}
    if out["sqlparse"] != backend:  # never score one library under the other's name
        raise RuntimeError(f"`import sqlparse` gave {out['sqlparse']}, not {backend}")
    res = {}
    for u in units:
        r = out["results"][u["key"]]
        res[u["key"]] = result(ok=r["ok"], error=r["error"],
                               tables=None if r["tables"] is None else [tuple(t) for t in r["tables"]],
                               columns=None if r["columns"] is None else [tuple(c) for c in r["columns"]])
    return res


def main(argv: list[str] | None = None) -> int:
    """Subprocess entry: units as JSON on stdin, {"sqlparse": module name, "results": {key: result}} on stdout."""
    backend = (sys.argv[1:] if argv is None else argv)[0]
    stdout = sys.stdout.buffer
    with contextlib.redirect_stdout(sys.stderr):  # keep stdout for the JSON reply
        if backend != "sqlparse":
            sys.modules.update(aliases(backend))
        import sqlparse

        from .sqllineage import lineage
        res = {}
        for u in json.loads(sys.stdin.buffer.read().decode("utf-8")):
            r = lineage(u["sql"], DIALECT, u["catalog"])
            res[u["key"]] = {k: r[k] for k in ("ok", "error", "tables", "columns")}
    stdout.write(json.dumps({"sqlparse": sqlparse.__name__, "results": res}).encode("utf-8"))
    stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
