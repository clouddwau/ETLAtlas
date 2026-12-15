"""Data flow script option locators, Matillion DPL locators and $T{} resolution."""
import json

import pytest

from etlatlas.extract import (dfs_option_values, dfs_string, dfs_transformations, locate, matillion_resolve_tables,
                              resolve, scan)

BS = chr(92)  # backslash, spelled out so test source needs no escape reasoning


def q(s: str) -> str:
    """Quote like a data flow script string: backslash-escape single quotes and backslashes."""
    return "'" + s.replace(BS, BS + BS).replace("'", BS + "'") + "'"


def test_dfs_single_quoted_string_escapes():
    assert dfs_string(q("SELECT 'a' FROM t")) == "SELECT 'a' FROM t"
    assert dfs_string(q("path " + BS + "x")) == "path " + BS + "x"
    assert dfs_string("'a" + BS + "nb'") == "a\nb"


def test_dfs_query_with_escaped_quotes_and_parens():
    script = f"source(allowSchemaDrift: true,\n  query: {q(chr(40) + 'x' + chr(41) + ' WHERE n = ' + chr(39) + 'it' + chr(39) + 's' + chr(39))},\n  format: 'query') ~> src"
    assert dfs_option_values(script, "src", "query") == [("src", "(x) WHERE n = 'it's'")]


def test_dfs_options_are_per_stream_and_kind():
    script = (
        "source(query: 'SELECT 1', format: 'query') ~> a\n"
        "source(query: 'SELECT 2', format: 'query') ~> b\n"
        "a, b join(a.id == b.id, joinType: 'inner') ~> j\n"
        "j sink(preSQLs: ['DELETE FROM t', 'TRUNCATE TABLE u'], postSQLs: ['EXEC p']) ~> out"
    )
    assert [t["name"] for t in dfs_transformations(script)] == ["a", "b", "j", "out"]
    assert dfs_option_values(script, "b", "query") == [("b", "SELECT 2")]
    assert [v for _, v in dfs_option_values(script, None, "query", "source")] == ["SELECT 1", "SELECT 2"]
    assert dfs_option_values(script, None, "query", "sink") == []
    assert [v for _, v in dfs_option_values(script, "out", "preSQLs")] == ["DELETE FROM t", "TRUNCATE TABLE u"]


def test_dfs_double_quoted_interpolation_kept_verbatim():
    script = 'source(query: "select * from {$tablename} where d = {iif(a, \'x\', \"y\")}", format: \'query\') ~> s'
    (_, v), = dfs_option_values(script, "s", "query")
    assert v == "select * from {$tablename} where d = {iif(a, 'x', \"y\")}"
    assert resolve(v, {"replace": {"{$tablename}": "dbo.sales"}}, "adf-mapping-dataflow").startswith("select * from dbo.sales")


def test_dfs_ignores_tilde_arrow_and_commas_inside_strings():
    script = "source(query: 'SELECT a, b ~> c FROM t', format: 'query') ~> s"
    assert dfs_option_values(script, "s", "query") == [("s", "SELECT a, b ~> c FROM t")]


def test_dfs_locator_pointer_form(tmp_path):
    doc = {"properties": {"typeProperties": {"scriptLines": ["source(query: 'SELECT 1',", "  format: 'query') ~> s",
                                                            "s sink(preSQLs: ['A', 'B']) ~> k"]}}}
    f = tmp_path / "df.json"
    f.write_text(json.dumps(doc))
    base = "/properties/typeProperties/scriptLines"
    assert locate(f, base + "#s.query") == "SELECT 1"
    assert locate(f, base + "#k.preSQLs[1]") == "B"
    assert locate(f, base + "#k.preSQLs") == "A;\nB"
    with pytest.raises(KeyError):
        locate(f, base + "#s.nothing")
    legacy = {"properties": {"typeProperties": {"script": "source(query: 'SELECT 2') ~> s"}}}
    f.write_text(json.dumps(legacy))
    assert locate(f, "/properties/typeProperties/script#s.query") == "SELECT 2"


def test_dfs_scan_finds_query_and_sql_options(tmp_path):
    doc = {"properties": {"typeProperties": {"scriptLines": ["source(query: 'SELECT 1') ~> s",
                                                            "s sink(postSQLs: ['EXEC p']) ~> k"]}}}
    d = tmp_path / "x"
    d.mkdir()
    (d / "df.json").write_text(json.dumps(doc))
    hits = {(h["locator"], h["path"].split("#")[1]): h["value"] for h in scan("adf-mapping-dataflow", d) if "#" in h["path"]}
    assert hits[("dataflow-source-query", "s.query")] == "SELECT 1"
    assert hits[("dataflow-sink-post-sql", "k.postSQLs")] == "EXEC p"


# ---- Matillion DPL ----------------------------------------------------------------------
TRAN = {"pipeline": {"components": {
    "Read Orders": {"type": "table-input", "parameters": {"database": "[Environment Default]", "schema": "raw", "targetTable": "orders"}},
    "Fully Named": {"type": "table-input", "parameters": {"database": "DB", "schema": "S", "targetTable": "T"}},
    "Step": {"type": "sql", "sources": ["Read Orders"], "parameters": {"query": "SELECT 1 FROM $T{Read Orders}"}},
}}}


def test_matillion_table_refs_resolve_from_the_pipeline():
    assert matillion_resolve_tables("FROM $T{Read Orders} o JOIN $T{Fully Named}", TRAN) == "FROM raw.orders o JOIN DB.S.T"


def test_matillion_non_table_component_stays_placeholder():
    assert matillion_resolve_tables("FROM $T{Step}", TRAN) == "FROM $T{Step}"
    assert matillion_resolve_tables("FROM $T{Read Orders}", None) == "FROM $T{Read Orders}"


def test_matillion_bindings_win_over_builtin():
    out = resolve("FROM $T{Read Orders} JOIN $T{Step}", {"replace": {"$T{Read Orders}": "x.y", "$T{Step}": "tmp.step"}},
                  "matillion", TRAN)
    assert out == "FROM x.y JOIN tmp.step"
    assert resolve("FROM $T{Read Orders}", {}, "matillion", TRAN) == "FROM raw.orders"


def test_matillion_dpl_locators_scan(tmp_path):
    import yaml
    orch = {"type": "orchestration", "pipeline": {"components": {
        "Reset": {"type": "sql-script", "parameters": {"sqlScript": "TRUNCATE TABLE a.b;"}},
        "Go": {"type": "run-transformation", "parameters": {"transformationJob": "build"}},
        "Sub": {"type": "run-orchestration", "parameters": {"orchestrationJob": "folder/other"}},
        "Hwm": {"type": "query-to-scalar", "parameters": {"query": "SELECT MAX(d) FROM a.b"}},
    }}}
    (tmp_path / "x.orch.yaml").write_text(yaml.safe_dump(orch))
    (tmp_path / "x.tran.yaml").write_text(yaml.safe_dump({"type": "transformation", **TRAN}))
    hits = {h["locator"]: h["value"] for h in scan("matillion", tmp_path)}
    assert hits["orch-sql-script"] == "TRUNCATE TABLE a.b;"
    assert hits["orch-run-transformation"] == "build"
    assert hits["orch-run-orchestration"] == "folder/other"
    assert hits["orch-query-to-scalar"] == "SELECT MAX(d) FROM a.b"
    assert hits["tran-table-input-sql"] == "SELECT 1 FROM $T{Read Orders}"


# ---- dbt: per-locator syntax and files ------------------------------------------------------
def test_glob_re_star_stays_in_folder_and_double_star_spans_folders():
    from etlatlas.extract import glob_re
    g = glob_re("models/**/*.sql")
    assert g.match("models/a.sql") and g.match("models/staging/a.sql") and g.match("models/x/y/a.sql")
    assert not g.match("macros/a.sql") and not g.match("models/a.sqlx")
    assert not glob_re("models/*.sql").match("models/x/a.sql")
    assert glob_re("dbt_project.yml").match("dbt_project.yml") and not glob_re("dbt_project.yml").match("x/dbt_project.yml")


def test_dbt_scan_reads_manifest_sql_and_yaml_by_file():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent / "formats" / "dbt" / "examples"
    hits = scan("dbt", root)
    by = {}
    for h in hits:
        by.setdefault(h["locator"], []).append(h)
    compiled = {h["path"]: h["value"] for h in by["manifest-compiled-code"]}
    fct = next(v for p, v in compiled.items() if "fct_orders" in p)
    assert '"etlatlas_chk"."analytics"."stg_orders"' in fct and "{{" not in fct
    assert [h["value"] for h in by["manifest-source-relation"]] == ['"etlatlas_chk"."raw"."orders"']
    assert any(h["value"] == ["model.shop.stg_orders", "model.shop.stg_customers"] for h in by["manifest-depends-on-nodes"])
    assert all(h["file"].endswith(".sql") and "{{" in h["value"] for h in by["model-sql"])
    assert len(by["model-sql"]) == 2
    assert [h["value"] for h in by["yaml-source-tables"]] == ["orders", "customers"]
    assert by["project-on-run-end"][0]["value"] == ["grant usage on schema analytics to reporting"]
    # a locator only reads the files it names: the manifest locators never fire on sources.yml
    assert not any(h["file"].endswith(".yml") and h["locator"].startswith("manifest-") for h in hits)


def test_dbt_scan_filters_project_macros_from_adapter_macros(tmp_path):
    (tmp_path / "target").mkdir()
    macros = {"macro.shop.cents": {"unique_id": "macro.shop.cents", "macro_sql": "{% macro cents() %}1{% endmacro %}"},
              "macro.dbt.is_incremental": {"unique_id": "macro.dbt.is_incremental", "macro_sql": "x"},
              "macro.dbt_postgres.pg": {"unique_id": "macro.dbt_postgres.pg", "macro_sql": "y"}}
    (tmp_path / "target" / "manifest.json").write_text(json.dumps({"nodes": {}, "sources": {}, "macros": macros}))
    vals = [h["value"] for h in scan("dbt", tmp_path) if h["locator"] == "manifest-project-macros"]
    assert vals == ["{% macro cents() %}1{% endmacro %}"]
