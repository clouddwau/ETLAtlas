"""Tests for etlatlas verify that need no Docker: batching, marker seeding, the trace check and the YAML write."""
from pathlib import Path

import pytest

from etlatlas import verify as v
from etlatlas.core import load_case, trust_status

CATALOG = """default_schema: dbo
tables:
  - {name: dbo.src, columns: [a int, b varchar(20), d date, flag bit, payload nvarchar(max), customer_id int, region varchar(20)]}
  - {name: dbo.other, columns: [customer_id int, c decimal(18,2)]}
  - {name: dbo.tgt, columns: [x int, y varchar(20), z date, customer_id int, region varchar(20)]}
"""
EXPECTED = """datasets: {s: dbo.src, t: dbo.tgt}
processes:
  - id: s0
    kind: statement
    statement: 1
    reads: [s]
    writes: [t]
    columns:
      - {to: t.x, from: [s.a], transform: direct/identity}
      - {to: t.y, from: [s.b], transform: direct/transformation}
      - {to: t.z, from: [s.d], transform: direct/identity}
      - {to: t.region, from: [s.region], transform: direct/aggregation}
      - {to: t.x, from: [s.b], transform: indirect/conditional}
"""
SPLIT = """statements:
  - {lines: "1-2", type: declare, batch: 1}
  - {lines: "3", type: insert, batch: 1}
  - {lines: "5", type: insert, batch: 2}
"""
SPLIT_NO_BATCH = """statements:
  - {lines: "1", type: declare}
  - {lines: "2", type: insert}
"""
CASE = """id: sql/tsql/fixture
title: fixture
dialect: tsql
tier: standard
catalog: catalog.yaml
provenance: {origin: authored, author: test, reviewed: false}
"""
SQL = "DECLARE @a int = 1\nSET @a = 2\nINSERT INTO dbo.tgt (x) SELECT a FROM dbo.src\nGO\nINSERT INTO dbo.tgt (x) SELECT a FROM dbo.src\n"


def make_case(tmp_path: Path, split: str = SPLIT, expected: str = EXPECTED):
    for name, text in (("case.yaml", CASE), ("catalog.yaml", CATALOG), ("split.yaml", split), ("expected.yaml", expected),
                       ("input.sql", SQL)):
        (tmp_path / name).write_text(text, encoding="utf-8", newline="\n")
    return load_case(tmp_path)


def test_units_group_statements_by_batch_number(tmp_path):
    us = v.units_of(make_case(tmp_path))
    assert [u.statements for u in us] == [[0, 1], [2]]
    assert us[0].text == "DECLARE @a int = 1\nSET @a = 2\n" + "INSERT INTO dbo.tgt (x) SELECT a FROM dbo.src"
    assert v.unit_of_statement(us, 2) == 1


def test_statements_without_batch_numbers_are_one_batch_only_for_tsql(tmp_path):
    c = make_case(tmp_path, SPLIT_NO_BATCH)
    assert [u.statements for u in v.units_of(c, one_batch_without_numbers=True)] == [[0, 1]]
    assert [u.statements for u in v.units_of(c)] == [[0], [1]]


def test_markers_are_distinct_and_fit_their_columns(tmp_path):
    cat = make_case(tmp_path).load("catalog")
    ms = v.marker_table(cat)
    assert ms[("dbo.src", "a")].token == "11" and ms[("dbo.src", "b")].token == "m12"
    assert ms[("dbo.src", "d")].kind == "date" and ms[("dbo.src", "d")].token.startswith("2001-")
    assert ("dbo.src", "flag") not in ms and ("dbo.src", "payload") not in ms  # bit cannot be distinct; payload is JSON
    tokens = [m.token for m in ms.values()]
    assert len(tokens) == len(set(tokens))
    assert v.marker_for("varchar(2)", 123) is None and v.marker_for("tinyint", 99).token == "99"


def test_aligned_keys_share_a_marker_across_tables(tmp_path):
    cat = make_case(tmp_path).load("catalog")
    ms = v.marker_table(cat, align_keys=True)
    assert ms[("dbo.src", "customer_id")] == ms[("dbo.other", "customer_id")] == ms[("dbo.tgt", "customer_id")]
    assert v.marker_table(cat)[("dbo.src", "customer_id")] != v.marker_table(cat)[("dbo.other", "customer_id")]
    assert ("dbo.src", "region") not in v.marker_table(cat, plain=v.FILTER_COLUMNS)


def test_seed_rows_use_marker_tokens_or_plausible_values(tmp_path):
    cat = make_case(tmp_path).load("catalog")
    ms = v.marker_table(cat)
    seed = v.seed_rows(cat, ms, skip_tables=frozenset({"dbo.tgt"}))
    assert "dbo.tgt" not in seed and seed["dbo.src"]["a"] == ("int", "11")
    assert seed["dbo.src"]["flag"] == ("int", "1") and seed["dbo.src"]["payload"][1].startswith('{"items"')
    plain = v.seed_rows(cat)
    assert plain["dbo.src"]["b"] == ("str", "x") and plain["dbo.src"]["region"] == ("str", "NA")


def test_insert_statements_are_built_from_the_seed(tmp_path):
    cat = make_case(tmp_path).load("catalog")
    sql = v.SqlServer().insert_statements(cat, v.seed_rows(cat, v.marker_table(cat), frozenset({"dbo.src", "dbo.tgt"})))
    assert sql == ["INSERT INTO dbo.other (customer_id, c) VALUES (" + str(v.marker_table(cat)[("dbo.other", "customer_id")].n)
                   + ", " + str(v.marker_table(cat)[("dbo.other", "c")].n) + ")"]


def test_trace_edges_checks_direct_edges_and_counts_the_rest(tmp_path):
    c = make_case(tmp_path)
    edges, skipped = v.trace_edges(c, "dbo")
    assert [(e.src, e.tgt, e.transform) for e in edges] == [
        ([("dbo.src", "a")], ("dbo.tgt", "x"), "direct/identity"),
        ([("dbo.src", "b")], ("dbo.tgt", "y"), "direct/transformation"),
        ([("dbo.src", "d")], ("dbo.tgt", "z"), "direct/identity")]
    assert skipped == {"non-direct": 1, "aggregation": 1}


def test_trace_passes_when_the_engine_delivers_the_markers(tmp_path):
    cat = make_case(tmp_path).load("catalog")
    ms = v.marker_table(cat)
    edges, _ = v.trace_edges(make_case(tmp_path), "dbo")
    got = {0: ["11.00"], 1: ["<M12>"], 2: [ms[("dbo.src", "d")].token + "T00:00:00"]}
    assert [v.judge_edge(e, ms, got[i])[0] for i, e in enumerate(edges)] == ["ok", "ok", "ok"]


def test_a_deliberately_broken_expected_column_makes_the_trace_fail(tmp_path):
    """The engine delivered src.a (marker 11) to tgt.x, but expected.yaml claims tgt.x comes from src.b: must fail."""
    broken = EXPECTED.replace("{to: t.x, from: [s.a]", "{to: t.x, from: [s.b]")
    c = make_case(tmp_path, expected=broken)
    cat = c.load("catalog")
    edges, _ = v.trace_edges(c, "dbo")
    verdict, why = v.judge_edge(edges[0], v.marker_table(cat), ["11"])  # what the engine really put in tgt.x
    assert verdict == "fail" and "m12" in why


def test_empty_or_unreadable_targets_are_untraceable_not_failures(tmp_path):
    c = make_case(tmp_path)
    ms = v.marker_table(c.load("catalog"))
    e = v.trace_edges(c, "dbo")[0][0]
    assert v.judge_edge(e, ms, [])[0] == v.judge_edge(e, ms, None)[0] == "untraceable"
    own = str(ms[("dbo.tgt", "x")].n)  # the target's own seeded row is not a result of the statement
    assert v.judge_edge(e, ms, [own])[0] == "untraceable"


def test_parse_marked_attributes_errors_and_reads_probe_values():
    out = "\n".join(["-- @@unit 0", "Msg 208, Level 16, State 1, Server s, Line 3", "Invalid object name 'x'.",
                     "-- @@unit 1", "-- @@probe-start 0", "@@probe 0|11", "@@probe 0|12",
                     "-- @@probe-start 1", "Msg 208, Level 16, State 1, Server s, Line 1", "Invalid object name 'gone'."])
    errors, values = v.parse_marked(out, v.SqlServer.ERR, True, "-- @@unit ", "-- @@probe-start ")
    assert errors == ["unit 0: Msg 208, Level 16, State 1, Server s, Line 3 Invalid object name 'x'."]
    assert values == {0: ["11", "12"], 1: None}


def test_write_verified_edits_only_provenance_and_replaces_by_engine(tmp_path):
    p = tmp_path / "case.yaml"
    p.write_text(CASE + "datasets: {a: x}\n", encoding="utf-8", newline="\n")
    e1 = v.verified_entry("SQL Server", "16.0", ["parse", "execute"], "n", "2026-12-10")
    assert v.write_verified(p, e1)
    text = p.read_text(encoding="utf-8")
    assert text.startswith(CASE.split("provenance:")[0]) and text.endswith("datasets: {a: x}\n")
    assert "harness: etlatlas verify " in text
    assert load_case(tmp_path).manifest["provenance"]["verified"][0]["checks"] == ["parse", "execute"]
    assert trust_status(load_case(tmp_path)) == "engine-verified"
    # same engine replaces, another engine appends, an identical write changes nothing
    v.write_verified(p, v.verified_entry("SQL Server", "16.1", ["parse"], today="2026-12-10"))
    assert not v.write_verified(p, v.verified_entry("SQL Server", "16.1", ["parse"], today="2026-12-10"))
    v.write_verified(p, v.verified_entry("Oracle", "23", ["execute"], today="2026-12-10"))
    vs = load_case(tmp_path).manifest["provenance"]["verified"]
    assert [(x["engine"], x["version"]) for x in vs] == [("SQL Server", "16.1"), ("Oracle", "23")]


def test_write_verified_leaves_the_rest_of_a_real_case_file_alone():
    c = next(x for x in __import__("etlatlas.core", fromlist=["cases"]).cases(ids=["sql/tsql/merge-scd1"]))
    before = (c.dir / "case.yaml").read_text(encoding="utf-8")
    import shutil
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "case.yaml"
        shutil.copy(c.dir / "case.yaml", p)
        entry = dict(c.manifest["provenance"]["verified"][0])
        v.write_verified(p, {**entry, "date": "2026-12-11"})
        after = p.read_text(encoding="utf-8")
    assert after.split("verified:")[0] == before.split("verified:")[0]  # every key and line before the entry is untouched
    assert after.count(chr(10)) == before.count(chr(10)) and "2026-12-11" in after


@pytest.mark.parametrize("t,k", [("int", "int"), ("decimal(18,2)", "num"), ("bit", "bool"), ("datetime2", "ts"),
                                 ("nvarchar(max)", "str"), ("array<struct<a string>>", "other"), ("variant", "other"),
                                 ("json", "json"), ("JSONB", "json")])
def test_type_kind(t, k):
    assert v.type_kind(t) == k


@pytest.mark.parametrize("text,out", [("SELECT 1", "SELECT 1\n;"), ("SELECT 1;\n", "SELECT 1;"),
                                      ("SELECT 1 -- trailing\n", "SELECT 1 -- trailing\n;"), ("SELECT 1; /* done */", "SELECT 1;"),
                                      ("SELECT 1; -- done", "SELECT 1;"), ("SELECT '--' AS x", "SELECT '--' AS x\n;")])
def test_end_statement_ends_with_one_semicolon_outside_comments(text, out):
    assert v.end_statement(text) == out


@pytest.mark.parametrize("name", ["postgres", "mysql", "trino"])
def test_docker_sql_engines_are_registered_and_claim_their_dialect(name):
    eng = v.ENGINES[name]()
    assert eng.id == name and eng.dialects == (name,) and "lineage-trace" in eng.modes and "parse" not in eng.modes
    assert eng.container == f"etlatlas-verify-{name}"


def test_spark_engine_runs_spark_sql_cases_too():
    assert set(v.Spark.dialects) == {"databricks", "spark"}


def test_strict_boolean_engines_seed_true_and_false_not_numbers():
    pg, tr, my = v.Postgres(), v.Trino(), v.MySql()
    assert pg.value_literal("bit", "int", "1") == "TRUE" and tr.value_literal("boolean", "int", "1") == "true"
    assert my.value_literal("bit", "int", "1") == "1"  # MySQL booleans are tinyint(1)
    assert pg.value_literal("int", "int", "7") == "7"


def test_insert_statements_cast_booleans_per_engine(tmp_path):
    cat = {"default_schema": "public", "tables": [{"name": "public.t", "columns": ["id int", "ok bit", "d date"]}]}
    seed = v.seed_rows(cat)
    assert v.Postgres().insert_statements(cat, seed) == ["INSERT INTO public.t (id, ok, d) VALUES (1, TRUE, DATE '2024-01-15')"]
    assert v.Trino().insert_statements(cat, seed)[0].endswith("VALUES (1, true, DATE '2024-01-15')")


def test_column_types_map_to_the_engine():
    pg, my, tr = v.Postgres(), v.MySql(), v.Trino()
    assert [pg.map_type(t) for t in ("nvarchar(max)", "datetime2", "bit", "variant", "decimal(18,2)")] == \
        ["text", "timestamp", "boolean", "jsonb", "decimal(18,2)"]
    assert [my.map_type(t) for t in ("nvarchar(100)", "datetime2", "bit", "variant")] == ["varchar(100)", "datetime", "boolean", "json"]
    assert [tr.map_type(t) for t in ("nvarchar(max)", "timestamp", "bit", "varchar(20)")] == \
        ["varchar", "timestamp(6)", "boolean", "varchar(20)"]


def test_mysql_wraps_stored_routines_in_a_delimiter_block():
    e = v.MySql.__new__(v.MySql)
    body = "CREATE PROCEDURE p()\nBEGIN\n  SELECT 1;\n  SELECT 2;\nEND;"
    out = e.end(body)
    assert out.startswith("DELIMITER ;;") and out.rstrip().endswith("DELIMITER ;") and "SELECT 1;\n  SELECT 2;" in out
    assert e.end("SELECT 1") == "SELECT 1\n;"


def test_docker_command_can_run_inside_wsl(monkeypatch, tmp_path):
    seen = {}

    def run(args, **kw):
        seen["args"], seen["env"] = args, kw["env"]
        return type("P", (), {"stdout": b"ok", "stderr": b"", "returncode": 0})()

    monkeypatch.setattr(v.subprocess, "run", run)
    monkeypatch.delenv("ETLATLAS_DOCKER", raising=False)
    v.sh(["docker", "ps"])
    assert seen["args"] == ["docker", "ps"]
    monkeypatch.setenv("ETLATLAS_DOCKER", "wsl -d Ubuntu -- docker")
    monkeypatch.setenv("WSLENV", "X/u")
    f = tmp_path / "a.properties"
    f.write_text("x")
    v.sh(["docker", "cp", str(f), "c:/etc/a"], env={"ETLATLAS_PW": "p"})
    a = seen["args"]
    assert a[:5] == ["wsl", "-d", "Ubuntu", "--", "docker"] and a[5] == "cp" and a[7] == "c:/etc/a"
    assert a[6] == str(f) if not str(f)[1:2] == ":" else a[6].startswith("/mnt/") and a[6].endswith("/a.properties")
    assert seen["env"]["WSLENV"] == "X/u:ETLATLAS_PW"
