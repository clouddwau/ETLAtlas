"""Export a case's expected lineage as OpenLineage RunEvents (one per process that reads or writes)."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

from . import __version__

PRODUCER = "https://github.com/clouddwau/ETLAtlas"
RUN_EVENT = "https://openlineage.io/spec/2-0-2/OpenLineage.json#/$defs/RunEvent"
COLUMN_LINEAGE = "https://openlineage.io/spec/facets/1-2-0/ColumnLineageDatasetFacet.json#/$defs/ColumnLineageDatasetFacet"
SQL_FACET = "https://openlineage.io/spec/facets/1-1-0/SQLJobFacet.json#/$defs/SQLJobFacet"
JOB_TYPE = "https://openlineage.io/spec/facets/2-0-3/JobTypeJobFacet.json#/$defs/JobTypeJobFacet"
EVENT_TIME = "2024-01-01T00:00:00Z"  # fixed so exports are reproducible


def _dataset(spec, default_ns: str) -> dict:
    if isinstance(spec, str):
        return {"namespace": default_ns, "name": spec}
    return {"namespace": spec.get("namespace", default_ns), "name": spec["name"]}


def _transform(t: str) -> dict:
    kind, _, sub = (t or "direct/identity").partition("/")
    return {"type": kind.upper(), "subtype": sub.upper()}


def events(c) -> list[dict]:
    lin = c.load("lineage")
    if not lin:
        return []
    ns = c.namespace or "default"
    ds = {k: _dataset(v, ns) for k, v in lin["datasets"].items()}
    stmts = c.statements() if c.kind == "sql" else []
    integration = (c.tool or c.dialect or "sql").upper()
    out = []
    for p in lin["processes"]:
        if not (p.get("reads") or p.get("writes")):
            continue
        fields: dict[str, dict] = {}
        for e in p.get("columns", []):
            tk, tc = e["to"].split(".", 1)
            for f in e["from"]:
                fk, fc = f.split(".", 1)
                fields.setdefault(tk, {}).setdefault(tc, {"inputFields": []})["inputFields"].append(
                    {**ds[fk], "field": fc, "transformations": [_transform(e.get("transform"))]})
        outputs = []
        for k in p.get("writes", []):
            o = dict(ds[k])
            if k in fields:
                o["facets"] = {"columnLineage": {"_producer": PRODUCER, "_schemaURL": COLUMN_LINEAGE, "fields": fields[k]}}
            outputs.append(o)
        job_facets = {"jobType": {"_producer": PRODUCER, "_schemaURL": JOB_TYPE, "processingType": "BATCH",
                                  "integration": integration, "jobType": p["kind"].upper()}}
        if "statement" in p and p["statement"] < len(stmts):
            job_facets["sql"] = {"_producer": PRODUCER, "_schemaURL": SQL_FACET,
                                 "query": stmts[p["statement"]]["text"], "dialect": c.dialect}
        out.append({
            "eventType": "COMPLETE",
            "eventTime": EVENT_TIME,
            "run": {"runId": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{PRODUCER}/{c.id}#{p['id']}"))},
            "job": {"namespace": "etlatlas", "name": f"{c.id}#{p.get('name') or p['id']}", "facets": job_facets},
            "inputs": [ds[k] for k in p.get("reads", [])],
            "outputs": outputs,
            "producer": f"{PRODUCER}/tree/v{__version__}",
            "schemaURL": RUN_EVENT,
        })
    return out


def to_openlineage(c, d: Path) -> None:
    (Path(d) / "openlineage.json").write_text(json.dumps(events(c), indent=2) + "\n", encoding="utf-8")
