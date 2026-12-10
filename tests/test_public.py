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
