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


def test_score_split_ignores_delimiter_commands():
    exp = [{"text": "CREATE PROCEDURE p() BEGIN SELECT 1; END", "type": "create_procedure"},
           {"text": "CALL p();", "type": "execute"}]
    proc = "CREATE PROCEDURE p()\nBEGIN\n  SELECT 1;\nEND"
    # The command and the delimiter as statements of their own, or the delimiter left on the statement it ends.
    for texts in ((["delimiter //", proc, "//", "-- back\nDELIMITER ;", "CALL p();"]),
                  (["DELIMITER '$$'", proc + "\n$$", "DELIMITER ;", "CALL p();"]),
                  (["DELIMITER ;;", proc + ";;", "DELIMITER ;", "CALL p()"])):
        act = [{"text": t, "type": None} for t in texts]
        c, _, _ = score_split(exp, act, "sqlparse", None, "DELIMITER")
        assert (c.tp, c.fp, c.fn) == (2, 0, 0), texts
        # Without the command in the dialect's profile they count as wrong statements.
        c, _, _ = score_split(exp, act, "sqlparse")
        assert c.fp >= 2
    # A command glued to the routine is still one wrong statement and one missed.
    act = [{"text": "DELIMITER //\n" + proc, "type": None}, {"text": "//", "type": None}, {"text": "CALL p();", "type": None}]
    c, _, _ = score_split(exp, act, "sqlparse", None, "DELIMITER")
    assert (c.tp, c.fp, c.fn) == (1, 2, 1)


def test_delimiter_command_and_plain_begins_are_recorded():
    from etlatlas.core import dialects
    assert [i for i, d in dialects().items() if d.get("lexical", {}).get("delimiter_command")] == ["mysql"]
    assert dialects()["teradata-bteq"]["lexical"]["non_block_begins"] == ["BEGIN LOADING"]  # inherited from teradata


def test_score_split_accepts_any_mapped_label():
    # sqlparse labels BEGIN UNKNOWN but COMMIT as COMMIT, and keeps the source's spacing in CREATE OR REPLACE
    exp = [{"text": t, "type": ty} for t, ty in (("BEGIN", "transaction"), ("COMMIT", "transaction"),
                                                 ("CREATE OR\n  REPLACE VIEW v AS SELECT 1", "create_view"),
                                                 ("CREATE TABLE t (a int)", "create_table"), ("ROLLBACK", "transaction"))]
    act = [{"text": "BEGIN;", "type": "UNKNOWN"}, {"text": "COMMIT;", "type": "COMMIT"},
           {"text": "CREATE OR\n  REPLACE VIEW v AS SELECT 1;", "type": "CREATE OR\n  REPLACE"},
           {"text": "CREATE TABLE t (a int);", "type": "CREATE"}, {"text": "ROLLBACK;", "type": "SELECT"}]
    _, ok, total = score_split(exp, act, "sqlparse")
    assert (ok, total) == (4, 5)


def test_type_labels_and_sqlparse_export():
    from etlatlas.core import type_labels
    from etlatlas.export import _sqlparse_types
    assert type_labels("insert", "sqlparse") == ["INSERT"]
    assert type_labels("transaction", "sqlparse")[0] == "UNKNOWN" and "COMMIT" in type_labels("transaction", "sqlparse")
    assert type_labels("insert", "no-such-tool") == [] and type_labels("no_such_type", "sqlparse") == []
    assert _sqlparse_types("create_view") == {"type": "CREATE", "accepted_types": type_labels("create_view", "sqlparse")}


def test_optional_edges_are_neither_missed_nor_false_positives():
    lin = {"datasets": {"s": "dbo.src", "t": "dbo.tgt"}, "processes": [{"id": "p", "columns": [
        {"to": "t.a", "from": ["s.a"], "transform": "direct/identity"},
        {"to": "t.a", "from": ["s.flag"], "transform": "indirect/filter"}]}]}
    c = score_columns(lin, [("dbo.src", "flag", "dbo.tgt", "a")])
    assert (c.tp, c.fp, c.fn) == (0, 0, 1)


def test_talend_java_concat():
    from etlatlas.extract import resolve
    v = '"SELECT id FROM " + context.src_schema + ".customers WHERE note = \\"x\\""'
    assert resolve(v, {"context": {"src_schema": "sales"}}, "talend") == 'SELECT id FROM sales.customers WHERE note = "x"'


def test_openlineage_events():
    from etlatlas import cases
    from etlatlas.openlineage import events
    (c,) = cases(ids=["sql/tsql/merge-scd1"])
    (ev,) = events(c)
    out = ev["outputs"][0]
    assert out["name"] == "dw.dim_customer" and ev["inputs"][0]["name"] == "dbo.customers"
    f = out["facets"]["columnLineage"]["fields"]["name"]["inputFields"][0]
    assert f["field"] == "name" and f["transformations"] == [{"type": "DIRECT", "subtype": "IDENTITY"}]
    assert ev["job"]["facets"]["sql"]["query"].startswith("MERGE")


def test_sqlglot_adapter_lineage():
    pytest.importorskip("sqlglot")
    from etlatlas.adapters import sqlglot as g
    tsql = {"parser_dialects": {"sqlglot": "tsql"}}
    cat = {"tables": [{"name": "stg.o", "columns": ["id int", "amt int"]}]}
    r = g.run_sql("INSERT INTO dw.f (id, total) SELECT id, amt * 2 FROM stg.o;\nUPDATE d SET total = 0 FROM dw.f AS d",
                  tsql, cat)
    assert r["ok"], r["error"]
    assert [s["type"] for s in r["statements"]] == ["insert", "update"]
    assert ("read", "stg.o") in r["tables"] and ("write", "dw.f") in r["tables"]
    assert ("stg.o", "amt", "dw.f", "total") in r["columns"]
    assert g.run_sql("SELECT 1", {"parser_dialects": {}})["ok"] is False  # no sqlglot dialect: skipped by the bench


def test_sqlparse_aliases_cover_every_submodule(tmp_path, monkeypatch):
    import sys

    from etlatlas.adapters.sqllineage_sqlparse import aliases
    pkg = tmp_path / "fake_sqlparse_fork"
    (pkg / "engine").mkdir(parents=True)
    for f in ("__init__.py", "sql.py", "engine/__init__.py", "engine/grouping.py"):
        (pkg / f).write_text("", encoding="utf-8")
    (pkg / "__main__.py").write_text("raise SystemExit('__main__ must not be imported')", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    before = sys.modules.get("sqlparse")
    a = aliases("fake_sqlparse_fork")
    assert sorted(a) == ["sqlparse", "sqlparse.engine", "sqlparse.engine.grouping", "sqlparse.sql"]
    assert a["sqlparse.engine.grouping"].__name__ == "fake_sqlparse_fork.engine.grouping"
    assert sys.modules.get("sqlparse") is before  # only the subprocess registers them


def test_sqllineage_sqlparse_runners():
    from etlatlas.adapters import sqllineage
    assert sqllineage.run_sql("SELECT 1", {"parser_dialects": {}})["error"] == "no sqllineage dialect"
    pytest.importorskip("sqllineage")
    from etlatlas.adapters import sqllineage_sqlparse
    cat = {"default_schema": "dbo", "tables": [{"name": "stg.o", "columns": ["id int", "amt int"]}]}
    units = [{"key": "a", "sql": "INSERT INTO dw.f (id, total)\nSELECT id, amt * 2 AS total FROM stg.o;", "catalog": cat},
             {"key": "b", "sql": "SELECT 1", "catalog": None}]
    runners = [sqllineage_sqlparse]
    try:
        from etlatlas.adapters import sqllineage_sqlparser  # needs the fork installed
        runners.append(sqllineage_sqlparser)
    except ImportError:
        pass
    for mod in runners:  # same assertions for upstream and fork: they share all their code
        r = mod.run_many(units)
        assert r["a"]["ok"], r["a"]["error"]
        assert ("read", "stg.o") in r["a"]["tables"] and ("write", "dw.f") in r["a"]["tables"]
        assert ("stg.o", "amt", "dw.f", "total") in r["a"]["columns"]
        assert r["b"]["ok"] and r["b"]["tables"] == []
        assert mod.version().startswith(sqllineage.version() + " on ")


def test_profiles_export(tmp_path):
    import json

    from etlatlas.export import profiles
    d = json.loads(profiles(tmp_path).read_text(encoding="utf-8"))
    serverless = d["dialects"]["synapse-serverless"]
    assert serverless["extends"] == "tsql"
    assert serverless["lexical"]["batch_separator"] == "GO"  # inherited from tsql
    assert "OPENROWSET" in serverless["lexical"]["extra_keywords"]
    assert d["statement_types"]["insert"]["maps"]["sqlparse"] == "INSERT"


def test_detect_rules_respect_comments_and_dialect_family():
    from etlatlas.detect import detect
    sql = "-- MERGE INTO x\nSELECT a.* FROM OPENROWSET(BULK 'x.parquet', FORMAT = 'PARQUET') AS a"
    found = detect(sql, "azure-sql")
    assert "openrowset-bulk" in found and "select-star" in found
    assert "merge" not in found  # only in a comment
    assert "openrowset-bulk" in detect(sql, "tsql")  # same family as synapse-serverless
    assert "snowflake-lateral-flatten" not in detect("SELECT * FROM t, LATERAL FLATTEN(input => t.v)", "tsql")


def test_survey_reports_without_sql(tmp_path):
    from etlatlas.survey import markdown, survey
    (tmp_path / "a.sql").write_text("SELECT id FROM secret_tbl UNION SELECT id FROM other_tbl;\n", encoding="utf-8")
    r = survey(tmp_path, "tsql", runners=())
    assert r["files"] == 1 and "union" in r["features"]
    assert r["features"]["union"]["where"] == ["a.sql:1"]
    assert "secret_tbl" not in markdown(r)


def test_survey_with_sqlglot(tmp_path):
    pytest.importorskip("sqlglot")
    import json

    from etlatlas.survey import survey
    (tmp_path / "a.sql").write_text("RAISERROR('x', 16, 1);\nSELECT ( FROM secret_tbl;\nINSERT INTO t SELECT 1;\n",
                                    encoding="utf-8")
    r = survey(tmp_path, "tsql", runners=["sqlglot"])
    assert r["statement_types"]["insert"] == 1
    assert [h["where"] for h in r["unparsed_statements"]["SELECT"]] == ["a.sql:2"]
    assert "secret_tbl" not in json.dumps(r)
    assert "secret_tbl" in json.dumps(survey(tmp_path, "tsql", runners=["sqlglot"], show_sql=True))


def _lineage_unit(key, dialect="tsql", parser="x"):
    lin = {"datasets": {"s": "dbo.s", "t": "dbo.t"},
           "processes": [{"reads": ["s"], "writes": ["t"], "columns": [
               {"from": ["s.a"], "to": "t.a"}, {"from": ["s.b"], "to": "t.b"},
               {"from": ["s.k"], "to": "t.a", "transform": "indirect/filter"}]}]}  # optional: never missed
    return {"key": key, "sql": "", "dialect_id": dialect, "dialect": {"parser_dialects": {"fake": parser}},
            "catalog": None, "statements": [{"text": "SELECT 1", "type": "select"}], "lineage": lin,
            "level": "column", "lexical": []}


def _bench(monkeypatch, us, outputs):
    """run_runner on made-up units with a fake dialect-aware tool that returns `outputs` by unit key."""
    from types import SimpleNamespace

    from etlatlas import bench
    mod = SimpleNamespace(NAME="fake", DIALECT_AWARE=True, version=lambda: "1",
                          run_many=lambda units, **_: {u["key"]: outputs[u["key"]] for u in units})
    monkeypatch.setitem(bench.RUNNERS, "fake", ("fake", {}, {"L1", "L3", "L4"}))
    monkeypatch.setattr(bench.importlib, "import_module", lambda *_: mod)
    monkeypatch.setattr(bench, "units", lambda c: [c])
    return bench.run_runner("fake", us)


GOOD = {"ok": True, "error": None, "tokens": None, "statements": [{"text": "SELECT 1", "type": None}],
        "tables": [("read", "dbo.s"), ("write", "dbo.t")],
        "columns": [("dbo.s", "a", "dbo.t", "a"), ("dbo.s", "b", "dbo.t", "b")]}
FAILED = {"ok": False, "error": "boom", "tokens": None, "statements": None, "tables": None, "columns": None}


def test_failed_unit_counts_as_missed(monkeypatch):
    r = _bench(monkeypatch, [_lineage_unit("good"), _lineage_unit("bad")], {"good": GOOD, "bad": FAILED})
    t = r["totals"]
    assert (t["units"], t["parse_ok"], t["failed"], t["no_output"], t["skipped"]) == (2, 1, 1, 1, 0)
    assert r["units"]["bad"]["no_output"] == {"split": 1, "tables": 2, "columns": 2}
    for k, n in (("split", 1), ("tables", 2), ("columns", 2)):
        assert (t[k]["tp"], t[k]["fn"], t[k]["f1"]) == (n, 0, 1.0)  # scored units only
        x = t["with_failed"][k]
        assert (x["tp"], x["fp"], x["fn"], x["recall"], x["f1"]) == (n, 0, n, 0.5, 0.667)
    assert r["by_dialect"]["tsql"]["with_failed"] == t["with_failed"]


def test_skipped_unit_is_not_missed(monkeypatch):
    r = _bench(monkeypatch, [_lineage_unit("good"), _lineage_unit("other", "teradata", None)], {"good": GOOD})
    t = r["totals"]
    assert (t["units"], t["failed"], t["no_output"], t["skipped"], r["skipped"]) == (1, 0, 0, 1, ["other"])
    assert all(t["with_failed"][k] == t[k] and t[k]["fn"] == 0 for k in ("split", "tables", "columns"))


def test_partial_output_and_unreported_layers(monkeypatch):
    partial = {**FAILED, "statements": [], "tables": [("read", "dbo.s")], "columns": []}  # failed, but returned something
    no_columns = {**GOOD, "columns": None}  # parsed, and does not report the layer
    r = _bench(monkeypatch, [_lineage_unit("p"), _lineage_unit("n")], {"p": partial, "n": no_columns})
    t = r["totals"]
    assert (t["failed"], t["no_output"]) == (1, 0) and "no_output" not in r["units"]["p"]
    assert t["with_failed"] == {k: t[k] for k in ("split", "tables", "columns")}
    assert (t["tables"]["fn"], t["columns"]["fn"]) == (1, 2)


def test_scoreboard_and_site_show_both_views(monkeypatch):
    from etlatlas.bench import FAILED_VIEW, SCORED_VIEW, scoreboard
    from etlatlas.site import page_index
    r = _bench(monkeypatch, [_lineage_unit("good"), _lineage_unit("bad"), _lineage_unit("other", "teradata", None)],
               {"good": GOOD, "bad": FAILED})
    md, html = scoreboard([r]), page_index([], [r])
    assert "| fake | 1 | 2 | 1 | 1 | 1 | 0.67 (1.00/0.50) |" in md  # headline
    assert "| fake | 1 | 1 | 1 | 0.667/0.500 | 1.000/1.000 |" in md
    assert "| `tsql` | 0.67 |" in md
    for text in (md, html):
        assert FAILED_VIEW in text and SCORED_VIEW in text
    assert 'recall 0.50; tp 2 fp 0 fn 2">0.67 / 0.50</td>' in html and 'recall 1.00; tp 2 fp 0 fn 0">1.00 / 1.00</td>' in html
