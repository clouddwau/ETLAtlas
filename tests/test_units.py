import pytest

from etlatlas.core import norm_sql, span_text
from etlatlas.extract import Unresolved, resolve
from etlatlas.score import name_match, score_columns, score_split

B = {"parameters": {"schema": "stg", "table": "orders"}, "item": {"name": "x"}, "variables": {"v": "1"}}


def test_resolve_interpolation_and_whole_expressions():
    assert resolve("SELECT * FROM @{pipeline().parameters.schema}.@{pipeline().parameters.table}", B) == "SELECT * FROM stg.orders"
    assert resolve("@concat('TRUNCATE TABLE ', pipeline().parameters.schema, '.', item().name)", B) == "TRUNCATE TABLE stg.x"
    assert resolve({"value": "@variables('v')", "type": "Expression"}, B) == "1"
    assert resolve("@@literal", B) == "@literal"
    assert resolve("WHERE d = '$$LOAD_DATE'", {"replace": {"$$LOAD_DATE": "2024-01-01"}}, "informatica-powercenter") == "WHERE d = '2024-01-01'"
    with pytest.raises(Unresolved):
        resolve("@{utcnow()}", B)


def test_spans_and_normalisation():
    text = "SELECT 1\nGO\nSELECT a,\n  b FROM t;"
    assert span_text(text, {"lines": "3-4"}) == "SELECT a,\n  b FROM t;"
    assert span_text(text, {"start": "3:8", "end": "4:10"}) == "a,\n  b FROM t"
    assert norm_sql("-- c\nSELECT  a /* x */ FROM t ;") == "SELECT a FROM t"


def test_name_match():
    assert name_match("dbo.t", "lakehouse.dbo.t") and name_match("<default>.T", "t")
    assert name_match("[dbo].[t]", "dbo.t") and not name_match("dbo.t", "dbo.u")


def test_score_split_ignores_batch_separator():
    exp = [{"text": "SELECT 1", "type": "select"}, {"text": "SELECT 2", "type": "select"}]
    act = [{"text": "SELECT 1\n", "type": "SELECT"}, {"text": "GO", "type": None}, {"text": "SELECT 2;", "type": "SELECT"}]
    c, ok, total = score_split(exp, act, "sqlparse", "GO")
    assert (c.tp, c.fp, c.fn, ok, total) == (2, 0, 0, 2, 2)


def test_optional_edges_are_neither_missed_nor_false_positives():
    lin = {"datasets": {"s": "dbo.src", "t": "dbo.tgt"}, "processes": [{"id": "p", "columns": [
        {"to": "t.a", "from": ["s.a"], "transform": "direct/identity"},
        {"to": "t.a", "from": ["s.flag"], "transform": "indirect/filter"}]}]}
    c = score_columns(lin, [("dbo.src", "flag", "dbo.tgt", "a")])
    assert (c.tp, c.fp, c.fn) == (0, 0, 1)
