"""Packaging, neutrality check, score details and the static site."""
import json

from etlatlas import __version__, cases, corpus_hash
from etlatlas.neutrality import check
from etlatlas.score import score_columns, score_split


def test_neutrality_flags_expectations_with_scoring_code():
    exp, scoring = check(["corpus/sql/tsql/a/expected.yaml", "src/etlatlas/score.py", "README.md"])
    assert exp == ["corpus/sql/tsql/a/expected.yaml"] and scoring == ["src/etlatlas/score.py"]
    exp, scoring = check(["corpus/sql/tsql/a/input.sql", "corpus/sql/tsql/a/case.yaml", "src/etlatlas/adapters/sqlglot.py"])
    assert exp == [] and scoring == ["src/etlatlas/adapters/sqlglot.py"]
    exp, scoring = check(["corpus/etl/adf/x/embedded.yaml", "bench/results/sqlglot.json", "docs/scoreboard.md"])
    assert exp and not scoring


def test_corpus_hash_is_stable_hex():
    h = corpus_hash()
    assert len(h) == 64 and int(h, 16) >= 0 and h == corpus_hash()


def test_scores_keep_misses_and_extras():
    c, _, _ = score_split([{"text": "SELECT 1", "type": "select"}, {"text": "SELECT 2", "type": "select"}],
                          [{"text": "SELECT 1;", "type": "SELECT"}, {"text": "SELECT 3", "type": "SELECT"}], "sqlparse")
    assert (c.missed, c.extra) == (["SELECT 2"], ["SELECT 3"])
    lin = {"datasets": {"s": "dbo.s", "t": "dbo.t"},
           "processes": [{"id": "p", "reads": ["s"], "writes": ["t"],
                          "columns": [{"to": "t.a", "from": ["s.a"]}, {"to": "t.a", "from": ["s.f"], "transform": "indirect/filter"}]}]}
    c = score_columns(lin, [("dbo.s", "b", "dbo.t", "b")])
    assert c.missed == [("dbo.s", "a", "dbo.t", "a", True)] and c.extra == [("dbo.s", "b", "dbo.t", "b")]
    assert "missed" not in c.as_dict()


def test_site_builds_with_working_links(tmp_path):
    from etlatlas.site import broken_links, build, case_file
    res = tmp_path / "results"
    res.mkdir()
    c = cases(dialect="tsql")[0]
    (res / "fake.json").write_text(json.dumps({
        "runner": "fake", "version": "1", "corpus_sha256": corpus_hash(), "layers": ["L3"],
        "totals": {"units": 1, "parse_ok": 1, "skipped": 0}, "by_dialect": {},
        "units": {c.id: {"ok": True, "tables": {"tp": 0, "fp": 1, "fn": 1, "precision": 0, "recall": 0, "f1": 0,
                                                 "missed": ["read dbo.<x>"], "extra": ["read dbo.y"]}}}}), encoding="utf-8")
    n = build(tmp_path / "site", res)
    assert n == len(cases()) + 4 and broken_links(tmp_path / "site") == []
    page = (tmp_path / "site" / "cases" / case_file(c)).read_text(encoding="utf-8")
    assert "read dbo.&lt;x&gt;" in page and "fake" in page and __version__ in page


def _case(prov):
    from etlatlas.core import Case
    from pathlib import Path
    return Case(Path("."), {"id": "sql/tsql/x", "provenance": {"origin": "authored", **prov}})


def test_trust_rule():
    from etlatlas.core import trust_status
    run = lambda checks: {"verified": [{"engine": "e", "version": "1", "date": "2026-01-01", "harness": "h", "checks": checks}]}
    assert trust_status(_case({"reviewed": False})) == "unreviewed"
    assert trust_status(_case(run(["parse", "compile"]))) == "unreviewed"
    for k in ("execute", "execute-seeded", "lineage-trace"):
        assert trust_status(_case(run(["parse", k]))) == "engine-verified"
    assert trust_status(_case({"reviewed": True})) == "unreviewed"  # no reviewer named
    assert trust_status(_case({"reviewed": True, "reviewed_by": "me", "reviewed_on": "2026-01-01"})) == "reviewed"


def test_site_trust_uses_core_rule():
    from etlatlas.site import trust
    from etlatlas.core import trust_status
    assert all(trust(c) == trust_status(c) for c in cases())


def _errors(prov):
    import jsonschema
    from etlatlas.core import schema
    m = {"id": "sql/tsql/x", "title": "t", "dialect": "tsql", "features": ["f"], "tier": "smoke",
         "provenance": {"origin": "authored", **prov}}
    return list(jsonschema.Draft202012Validator(schema("case")).iter_errors(m))


def test_schema_provenance_fields():
    ok = {"engine": "SQL Server", "version": "2022", "date": "2026-12-02", "harness": "h", "checks": ["parse", "execute"]}
    assert not _errors({"verified": [ok]})
    assert not _errors({"reviewed": True, "reviewed_by": "me", "reviewed_on": "2026-12-02"})
    assert not _errors({"reviewed": False})
    assert _errors({"reviewed": True})
    assert _errors({"reviewed": True, "reviewed_by": "me"})
    assert _errors({"verified": [{**ok, "checks": []}]})
    assert _errors({"verified": [{**ok, "checks": ["parse", "parse"]}]})
    assert _errors({"verified": [{**ok, "checks": ["bogus"]}]})
    assert _errors({"verified": [{**ok, "date": "12/02/2026"}]})
    assert _errors({"verified": [{k: v for k, v in ok.items() if k != "harness"}]})


def test_require_trust_flags_unverified_cases():
    from etlatlas.core import trust_status
    from etlatlas.validate import validate_all
    default, strict = validate_all(), validate_all(require_trust=True)
    assert not default.errors
    assert len(strict.errors) == sum(trust_status(c) == "unreviewed" for c in cases())


def test_coverage_min_cases_groups_and_exit_code(capsys):
    from etlatlas.cli import main
    from etlatlas.coverage import thin
    from etlatlas.core import features
    t = thin(1)
    assert all(c == 0 for v in t.values() for _, c in v)
    assert thin(10**6)  # everything is below an enormous threshold
    ids = {i for v in thin(10**6).values() for i, _ in v}
    assert ids == set(features())
    assert main(["coverage", "--min-cases", "1"]) in (0,)
    assert main(["coverage", "--min-cases", str(10**6), "--fail"]) == 1
    assert "feature(s) below" in capsys.readouterr().out
