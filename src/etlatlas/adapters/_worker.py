"""Run a runner's worker script in its own Python process and read its JSON reply.

The three workers under `bench/runners/` (sqlfluff, openlineage, datahub) import only their parser, so they run
in any interpreter that has it: by default the one running ETLAtlas, or the one named by the environment
variable `ETLATLAS_<RUNNER>_PYTHON` (for example a separate venv, when a parser pins versions that clash with
the other runners'). A worker reads `[{"key", "sql", ...}]` as JSON on stdin and writes `{key: reply}` on stdout.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from ..core import root

RUNNERS_DIR = Path("bench") / "runners"


def python_for(runner: str) -> str:
    return os.environ.get(f"ETLATLAS_{runner.upper()}_PYTHON") or sys.executable


def require(runner: str, module: str) -> str:
    """The interpreter for `runner`, or ImportError (`etlatlas bench` then skips the runner) if it lacks `module`."""
    py = python_for(runner)
    probe = subprocess.run([py, "-c", f"import {module}"], capture_output=True)
    if probe.returncode:
        raise ImportError(f"{module} is not installed for the {runner} runner "
                          f"(interpreter {py}; set ETLATLAS_{runner.upper()}_PYTHON to use another)")
    return py


def worker(runner: str) -> Path:
    p = root() / RUNNERS_DIR / runner / "worker.py"
    if not p.is_file():
        raise FileNotFoundError(f"{runner} worker not found at {p}")
    return p


def call(runner: str, module: str, payload: list[dict], timeout: int = 1800) -> dict | str:
    """Run the worker on `payload`; returns its parsed reply, or the tail of stderr when it did not answer."""
    py = require(runner, module)
    proc = subprocess.run([py, "-I", str(worker(runner))], input=json.dumps(payload, default=str).encode("utf-8"),
                          capture_output=True, timeout=timeout)
    try:
        return json.loads(proc.stdout.decode("utf-8"))
    except ValueError:
        return proc.stderr.decode("utf-8", "replace").strip()[-300:] or f"exit code {proc.returncode}"


def version(runner: str, dist: str) -> str:
    py = require(runner, "importlib.metadata")
    out = subprocess.run([py, "-c", f"from importlib.metadata import version; print(version({dist!r}))"],
                         capture_output=True, text=True)
    return out.stdout.strip() or "unknown"
