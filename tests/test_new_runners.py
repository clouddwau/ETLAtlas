"""sqlfluff, openlineage-sql and DataHub runners: reply normalisation is tested with canned worker replies, and
each runner end to end only when its parser is installed (they run in a subprocess)."""
import importlib.util

import pytest

from etlatlas.adapters import datahub, openlineage_sql, sqlfluff

TSQL = {"parser_dialects": {"sqlfluff": "tsql", "openlineage-sql": "mssql", "datahub": "mssql"}}


def unit(sql, dialect=TSQL, catalog=None):
    return {"key": "k", "sql": sql, "dialect": dialect, "catalog": catalog}


def test_sqlfluff_normalise_types_and_tokens():
    sql = "CREATE TABLE a AS SELECT 1"
    r = sqlfluff.normalise(sql, {
        "statements": [{"start": 0, "end": 26, "type": "create_table_statement", "kids": ["select_statement"], "text": sql},
                       {"start": 28, "end": 30, "type": "mystery_statement", "kids": [], "text": "go"}],
        "tokens": [[0, 6, ["keyword"]], [13, 14, ["naked_identifier", "identifier"]], [25, 26, ["numeric_literal"]]],
        "unparsable": [], "violations": []})
    assert [s["type"] for s in r["statements"]] == ["create_table_as_select", "unknown"] and r["ok"]
    assert r["tokens"](0, "CREATE") == {"keyword"} and r["tokens"](13, "a") == {"identifier"}
    assert r["tokens"](25, "1") == {"number"} and r["tokens"](1, "REATE") == set()
    bad = sqlfluff.normalise(sql, {"statements": [], "tokens": [], "unparsable": ["FROM x"], "violations": []})
    assert not bad["ok"] and "unparsable" in bad["error"]
    assert sqlfluff.normalise(sql, {"fatal": "boom"})["error"] == "boom"


def test_sqlfluff_materialized_view_type():
    assert sqlfluff.statement_type("create_view_statement", [], "create or replace materialized view v as select 1") \
        == "create_materialized_view"
    assert sqlfluff.statement_type("create_view_statement", [], "create view v as select 1") == "create_view"


def test_openlineage_normalise_columns():
    r = openlineage_sql.normalise({"errors": [], "reads": ["s.t"], "writes": ["a.b"],
                                   "columns": [{"to": "c1", "to_table": None, "from": [["s.t", "c1"]]}]})
    assert r["tables"] == [("read", "s.t"), ("write", "a.b")] and r["columns"] == [("s.t", "c1", "a.b", "c1")]
    # several targets and no origin: the edge cannot be attributed, so it is dropped
    r = openlineage_sql.normalise({"errors": ["bad"], "reads": [], "writes": ["a", "b"],
                                   "columns": [{"to": "c", "to_table": None, "from": [["s.t", "c"]]}]})
    assert r["columns"] == [] and not r["ok"] and r["error"] == "bad"


def test_datahub_normalise():
    r = datahub.normalise({"reads": ["s.t"], "writes": ["a.b"], "columns": [["s.t", "c", "a.b", "x"]],
                           "errors": ["E: x", "E: x"]})
    assert r["columns"] == [("s.t", "c", "a.b", "x")] and r["error"] == "E: x" and not r["ok"]


def test_workers_report_missing_parser_as_import_error(monkeypatch):
    monkeypatch.setenv("ETLATLAS_DATAHUB_PYTHON", "python-that-does-not-exist")
    with pytest.raises((ImportError, OSError)):
        datahub.run_many([unit("SELECT 1")])


@pytest.mark.skipif(importlib.util.find_spec("sqlfluff") is None, reason="sqlfluff not installed")
def test_sqlfluff_runner_end_to_end():
    sql = "SELECT a FROM t;\nINSERT INTO x SELECT 1"
    r = sqlfluff.run_many([unit(sql)])["k"]
    assert r["ok"] and [s["type"] for s in r["statements"]] == ["select", "insert"]
    assert r["tokens"](0, "SELECT") == {"keyword"}


@pytest.mark.skipif(importlib.util.find_spec("openlineage_sql") is None, reason="openlineage-sql not installed")
def test_openlineage_runner_end_to_end():
    r = openlineage_sql.run_many([unit("INSERT INTO a.b SELECT t.c FROM s.t AS t")])["k"]
    assert ("read", "s.t") in r["tables"] and ("write", "a.b") in r["tables"]
    assert ("s.t", "c", "a.b", "c") in r["columns"]


@pytest.mark.skipif(importlib.util.find_spec("datahub") is None, reason="acryl-datahub not installed in this environment")
def test_datahub_runner_end_to_end():
    r = datahub.run_many([unit("INSERT INTO a.b (x) SELECT t.c FROM s.t AS t")])["k"]
    assert r["tables"] == [("read", "s.t"), ("write", "a.b")] and ("s.t", "c", "a.b", "x") in r["columns"]
