"""etlatlas command line."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .core import cases, in_checkout, load_case, root


def _filters(p):
    for f in ("kind", "dialect", "tool", "feature", "tier"):
        p.add_argument(f"--{f}")
    p.add_argument("ids", nargs="*", help="case ids or id prefixes")


def _cases(a):
    return cases(kind=a.kind, dialect=a.dialect, tool=a.tool, feature=a.feature, tier=a.tier, ids=a.ids or None)


def cmd_validate(a):
    from .validate import validate_all
    rep = validate_all(require_trust=a.require_trust)
    for w in rep.warnings if a.warnings else []:
        print("warning:", w)
    for e in rep.errors:
        print("error:", e)
    print(f"{len(rep.errors)} error(s), {len(rep.warnings)} warning(s), {len(cases())} case(s)")
    return 1 if rep.errors else 0


def cmd_list(a):
    for c in _cases(a):
        print(f"{c.id}\t{c.tier}\t{','.join(c.features)}")
    return 0


def cmd_export(a):
    from .export import export, profiles
    if a.target == "profiles":
        print(f"wrote {profiles(Path(a.out))}")
        return 0
    n = export(_cases(a), a.target, Path(a.out))
    print(f"exported {n} case(s) to {a.out}")
    return 0


def cmd_extract(a):
    from .extract import extract_case, scan
    if a.case:
        data = [{k: v for k, v in f.items() if k in ("id", "role", "dialect", "resolved", "error")}
                for f in extract_case(load_case(root() / "corpus" / a.case))]
    else:
        data = scan(a.tool, Path(a.path))
    print(json.dumps(data, indent=2, ensure_ascii=False))
    return 0


def cmd_coverage(a):
    from .coverage import render_thin, thin, write
    if a.min_cases is not None:
        print(render_thin(a.min_cases))
        return 1 if a.fail and thin(a.min_cases) else 0
    print("wrote", write(Path(a.out) if a.out else None))
    return 0


def cmd_issues(a):
    import os

    from . import issues as iss
    if not in_checkout():
        print("etlatlas issues needs a checkout of the repository (bench/upstreams.yaml, bench/issues.yaml)", file=sys.stderr)
        return 2
    res_dir = Path(a.results) if a.results else root() / "bench" / "results"
    results = iss.load_results(res_dir)
    if not results:
        print(f"no bench results in {res_dir}: run etlatlas bench first", file=sys.stderr)
        return 2
    up = iss.load_upstreams()
    ledger = iss.load_ledger(Path(a.ledger) if a.ledger else None)
    probes_file = Path(a.probes) if a.probes else None
    probes, need = iss.load_probes(probes_file), []
    rep = iss.make_report(results, ledger, up, a.runner or None, probes=probes, need=need)
    for _ in range(6 if a.probe else 0):   # each round's probes can name statements to narrow down to
        if not need:
            break
        todo = list(dict.fromkeys(need))
        print(f"probing: running {len(todo)} repro(s) directly on their tools", file=sys.stderr)
        probes.update(iss.run_probes(todo, iss.unit_index()))
        need = []
        rep = iss.make_report(results, ledger, up, a.runner or None, probes=probes, need=need)
    if a.probe:
        print("wrote", iss.save_probes(probes, probes_file), file=sys.stderr)
    checks_path = Path(a.checks) if a.checks else None
    if a.check_upstream:
        checks = iss.check_upstream(rep, up, os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"), checks_path)
        if not checks["searched"]:
            print("note: no GITHUB_TOKEN: duplicate search skipped", file=sys.stderr)
    else:
        checks = iss.load_checks(checks_path)
    text = iss.to_json(rep, up, checks) if a.format == "json" else iss.to_markdown(rep, up, checks, a.all)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
        print(f"wrote {a.out}: {len(rep.drafts)} draft(s)")
    else:
        sys.stdout.write(text)
    return 0


def cmd_site(a):
    from .site import build
    n = build(Path(a.out), Path(a.results) if a.results else None, Path(a.checks) if a.checks else None)
    print(f"wrote {n} page(s) to {a.out}")
    return 0


def cmd_survey(a):
    from .core import dialects
    from .survey import gaps, markdown, survey
    if a.dialect not in dialects():
        print(f"unknown dialect {a.dialect}; one of: {', '.join(sorted(dialects()))}", file=sys.stderr)
        return 2
    r = survey(Path(a.path), a.dialect, a.runner, a.show_sql, a.glob)
    text = json.dumps(r, indent=2) + "\n" if a.format == "json" else markdown(r)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
        print(f"wrote {a.out}: {r['files']} file(s), {gaps(r)} gap(s)")
    else:
        sys.stdout.write(text)
    return 1 if a.strict and gaps(r) else 0


def cmd_bench(a):
    from .bench import run
    return run(a.runner or None, _cases(a), Path(a.out), write_docs=not a.ids and not a.dialect)


def cmd_verify(a):
    from .verify import MODES, run
    bad = [m for m in a.checks or [] if m not in MODES]
    if bad:
        print(f"unknown check(s) {bad}; one of: {', '.join(MODES)}", file=sys.stderr)
        return 2
    return run(a.engine, a.case, a.checks, a.write, keep=a.keep, strict=a.strict)


def cmd_draft(a):
    """Draft split.yaml from sqlparse output for a human to correct."""
    import sqlparse

    from .score import norm_label
    c = load_case(root() / "corpus" / a.case)
    target = c.dir / "split.yaml"
    if target.exists() and not a.force:
        print("split.yaml exists (use --force)")
        return 1
    text, pos, out = c.sql(), 0, ["# DRAFT from sqlparse: check every span and type, then delete this line", "statements:"]
    rev = {"SELECT": "select", "INSERT": "insert", "UPDATE": "update", "DELETE": "delete", "MERGE": "merge",
           "CREATE": "create_table", "CREATE OR REPLACE": "create_table", "ALTER": "alter_table", "DROP": "drop_table",
           "TRUNCATE": "truncate_table", "START": "transaction", "COMMIT": "transaction", "ROLLBACK": "transaction"}
    for s in sqlparse.split(text):
        st = s.strip()
        if not st:
            continue
        i = text.index(st, pos)
        a1, a2 = text.count("\n", 0, i) + 1, text.count("\n", 0, i + len(st)) + 1
        pos = i + len(st)
        out.append(f"  - {{lines: \"{a1}-{a2}\", type: {rev.get(norm_label(sqlparse.parse(st)[0].get_type()), 'execute')}}}")
    target.write_text("\n".join(out) + "\n", encoding="utf-8")
    print("wrote", target)
    return 0


def main(argv=None) -> int:
    from . import __version__
    from .core import corpus_hash
    ap = argparse.ArgumentParser(prog="etlatlas", description="Test corpus and benchmark for SQL and ETL lineage parsers.")
    ap.add_argument("--version", action="version", version=f"etlatlas {__version__} (corpus sha256 {corpus_hash()[:12]})")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("validate", help="validate registry, formats and corpus")
    p.add_argument("--warnings", action="store_true")
    p.add_argument("--require-trust", action="store_true",
                   help="also fail every case that is not engine-verified, reviewed or AI-reviewed")
    p.set_defaults(fn=cmd_validate)
    p = sub.add_parser("list", help="list cases")
    _filters(p)
    p.set_defaults(fn=cmd_list)
    p = sub.add_parser("export", help="export cases for a consumer")
    p.add_argument("--target", required=True, choices=["sqlparse", "sqllineage", "flowscope", "openlineage", "bundle", "profiles"])
    p.add_argument("--out", default="out")
    _filters(p)
    p.set_defaults(fn=cmd_export)
    p = sub.add_parser("extract", help="extract embedded SQL from an ETL case or any artifact")
    p.add_argument("--case")
    p.add_argument("--tool")
    p.add_argument("path", nargs="?")
    p.set_defaults(fn=cmd_extract)
    p = sub.add_parser("coverage", help="write docs/coverage.md (coverage.md when installed from a wheel)")
    p.add_argument("--out", help="write here instead")
    p.add_argument("--min-cases", type=int, metavar="N",
                   help="instead of writing the file, list features with fewer than N cases, grouped by dialect or tool")
    p.add_argument("--fail", action="store_true", help="with --min-cases, exit 1 if any feature is below N (for CI)")
    p.set_defaults(fn=cmd_coverage)
    p = sub.add_parser("site", help="build the static website: scoreboard, coverage, case browser, review queue")
    p.add_argument("--out", default="_site")
    p.add_argument("--results", help="folder of bench results (default: bench/results in a checkout)")
    p.add_argument("--checks", help="JSON written by `etlatlas issues --check-upstream`: latest releases and possible duplicates")
    p.set_defaults(fn=cmd_site)
    p = sub.add_parser("issues", help="draft upstream issues from the bench results (nothing is filed)")
    p.add_argument("--runner", action="append", help="only this runner (repeatable)")
    p.add_argument("--results", help="folder of bench results (default: bench/results)")
    p.add_argument("--format", choices=["md", "json"], default="md")
    p.add_argument("--out", help="write here instead of stdout")
    p.add_argument("--ledger", help="ledger file (default: bench/issues.yaml)")
    p.add_argument("--check-upstream", action="store_true",
                   help="look up each tool's latest release and search its repository for duplicates (network; "
                        "GITHUB_TOKEN enables the search; at most 25 requests a minute)")
    p.add_argument("--checks", help="file for the --check-upstream results (also its cache), or to read them from")
    p.add_argument("--all", action="store_true", help="list every draft, not each project's 10 most impactful")
    p.add_argument("--probe", action="store_true",
                   help="run each repro directly on its tool (installed in this environment) and cache what it did, so a failure caused "
                        "only by a client-side directive (GO, DELIMITER, `/`, BTEQ) is not drafted")
    p.add_argument("--probes", help="the probe cache (default: bench/issue-probes.json)")
    p.set_defaults(fn=cmd_issues)
    p = sub.add_parser("bench", help="score parsers against the corpus")
    p.add_argument("--runner", action="append", help="sqlparse, sqlparse-profile, sqlparser, sqllineage, "
                   "sqllineage-sqlparse, sqllineage-sqlparser, flowscope, sqlglot, sqlfluff, openlineage-sql, datahub")
    p.add_argument("--out", default=str(root() / "bench" / "results") if in_checkout() else "bench-results")
    _filters(p)
    p.set_defaults(fn=cmd_bench)
    p = sub.add_parser("survey", help="report what ETLAtlas and the parsers understand in a folder of SQL files")
    p.add_argument("path")
    p.add_argument("--dialect", required=True)
    p.add_argument("--runner", action="append", help="default: sqlparse, sqlglot, sqllineage, flowscope")
    p.add_argument("--glob", default="*.sql", help="file pattern under PATH (default *.sql)")
    p.add_argument("--format", choices=["md", "json"], default="md")
    p.add_argument("--out", help="write the report here instead of stdout")
    p.add_argument("--show-sql", action="store_true", help="include SQL snippets, table names and parser messages")
    p.add_argument("--strict", action="store_true", help="exit 1 if anything is not understood")
    p.set_defaults(fn=cmd_survey)
    p = sub.add_parser("verify", help="check cases against a real engine in local Docker and record the evidence")
    p.add_argument("--engine", required=True, choices=["sqlserver", "oracle", "spark", "postgres", "mysql", "trino"])
    p.add_argument("--case", action="append", help="case id or id prefix (repeatable); default: every case the engine can run")
    p.add_argument("--checks", action="append", help="parse, compile, execute, execute-seeded, lineage-trace (repeatable; default all)")
    p.add_argument("--write", action="store_true", help="record the passing checks in provenance.verified of each case.yaml")
    p.add_argument("--keep", action="store_true", help="leave the container running afterwards")
    p.add_argument("--strict", action="store_true", help="exit 1 on any failed check, not only on a regression")
    p.set_defaults(fn=cmd_verify)
    p = sub.add_parser("draft", help="draft split.yaml from sqlparse output")
    p.add_argument("--case", required=True)
    p.add_argument("--force", action="store_true")
    p.set_defaults(fn=cmd_draft)
    p = sub.add_parser("review", help="review cases by hand: approve or flag, one at a time")
    p.add_argument("--case", nargs="+", help="review these case ids or id prefixes (even if already reviewed)")
    p.add_argument("--dialect")
    p.add_argument("--tool")
    p.add_argument("--all", action="store_true", help="include cases that are already engine-verified or reviewed")
    p.add_argument("--reviewer", help="name recorded on approval (default: git config user.name)")
    p.add_argument("--list", action="store_true", help="print the queue (id, dialect or tool, trust) and exit")
    p.add_argument("--ai-approve", action="store_true",
                   help="non-interactive: record an independent AI review (provenance.ai_reviewed) on each --case; "
                        "needs --reviewer and at least one --source")
    p.add_argument("--source", action="append", default=[], help="vendor doc URL the AI review checked against (repeatable)")
    p.add_argument("--note", help="short note recorded with --ai-approve")
    p.set_defaults(fn=lambda a: __import__("etlatlas.review", fromlist=["main"]).main(a))
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
