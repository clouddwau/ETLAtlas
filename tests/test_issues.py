"""Upstream issue drafts: grouping, exclusions, tiers, links, the ledger, the site page and the upstream checks."""
import json
from collections import Counter

import pytest

from etlatlas import issues as iss
from etlatlas.core import cases, trust_status


@pytest.fixture(scope="module")
def idx():
    return iss.unit_index()


def by_trust(kind, want, n=3, dialect=None):
    out = [c for c in cases(kind=kind, dialect=dialect) if trust_status(c) == want]
    assert len(out) >= n
    return out[:n]


def result(runner, units, version="1.0"):
    return {"runner": runner, "version": version, "layers": [], "units": units, "by_dialect": {},
            "totals": {"units": len(units), "parse_ok": 0, "skipped": 0}}


def fail(msg):
    return {"ok": False, "error": msg}


def lineage(layer, missed=(), extra=()):
    return {"ok": True, layer: {"tp": 0, "fp": len(extra), "fn": len(missed), "missed": list(missed), "extra": list(extra)}}


UP = {
    "version": 1,
    "styles": {"md": {"sections": [{"heading": "Describe the bug", "parts": ["summary"]},
                                   {"heading": "Repro", "parts": ["sql", "repro", "expected", "actual"]},
                                   {"heading": "More", "parts": ["versions", "dialect", "affected", "evidence", "note"]}]},
               "form": {"heading": "h3", "sections": [{"heading": "What", "parts": ["summary"]},
                                                      {"heading": "Repro", "parts": ["sql", "repro"]}]}},
    "projects": {
        "sqlglot": {"name": "sqlglot", "repo": "tobymao/sqlglot", "style": "md", "template": {"file": "bug_report.md", "kind": "markdown"}},
        "sqlfluff": {"name": "SQLFluff", "repo": "sqlfluff/sqlfluff", "style": "form", "template": {"file": "bug-report.yml", "kind": "form"}},
        "fields": {"name": "Fields", "repo": "o/fields", "style": "form",
                   "template": {"file": "b.yml", "kind": "form", "fields": {"what": ["summary"], "repro": ["sql", "repro"]}}},
        "nowhere": {"name": "Nowhere", "repo": None, "style": "md"},
        "fork": {"name": "sqlparse fork", "label": "our fork", "repo": "clouddwau/sqlparse", "style": "md"},
    },
    "runners": {"sqlglot": {"project": "sqlglot"}, "sqlfluff": {"project": "sqlfluff"}, "sqlparse-profile": {"skip": "internal"},
                "sqlparser": {"project": "fork"}, "sqllineage": {"project": "nowhere"}, "datahub": {"project": "fields"},
                "openlineage-sql": {"project": "nowhere"}},
}


def test_every_runner_has_an_upstream_and_flowscope_is_not_guessed():
    from etlatlas.bench import RUNNERS
    up = iss.load_upstreams()
    assert set(up["runners"]) == set(RUNNERS)
    assert up["runners"]["sqlparse-profile"].get("skip")
    assert up["runners"]["sqlparser"]["project"] == up["runners"]["sqllineage-sqlparser"]["project"] == "sqlparse-fork"
    assert up["projects"]["sqlparse-fork"]["repo"] == "clouddwau/sqlparse" and up["projects"]["sqlparse-fork"]["label"]
    assert up["projects"]["flowscope"]["repo"] == "pondpilot/flowscope"   # from the npm metadata
    want = {"sqlglot": "tobymao/sqlglot", "sqllineage": "reata/sqllineage", "sqlparse": "andialbrecht/sqlparse",
            "sqlfluff": "sqlfluff/sqlfluff", "openlineage-sql": "OpenLineage/OpenLineage", "datahub": "datahub-project/datahub"}
    assert {k: up["projects"][k]["repo"] for k in want} == want


def test_message_normalisation_drops_position_and_identifiers():
    a = iss.normalise_message("ParseError: Expecting ). Line 1, Col: 29.\n  WITH (sku varchar(20) '$.sku')")
    b = iss.normalise_message("ParseError: Expecting ). Line 7, Col: 3.\n  something else")
    assert a == b == "ParseError: Expecting )"
    c = iss.normalise_message("Parse error: Parse error at line 1, column 17: sql parser error: Expected: TABLE, found: DATA at Line: 1, Column: 17")
    d = iss.normalise_message("Parse error: Parse error at line 9, column 2: sql parser error: Expected: TABLE, found: DATA at Line: 4, Column: 80")
    assert c == d and "17" not in c and "DATA" in c
    e = iss.normalise_message("UnsupportedStatementTypeError: Got unsupported syntax for statement: CREATE EXTERNAL DATA SOURCE landing_blob; ParseError: x")
    f = iss.normalise_message("UnsupportedStatementTypeError: Got unsupported syntax for statement: CREATE EXTERNAL DATA SOURCE remote_crm; ParseError: y")
    assert e == f
    assert iss.normalise_message("unparsable: FROM raw.t WHERE x; Line 1") == "Found unparsable section"
    assert iss.is_generic("Found unparsable section") and iss.is_generic("InvalidSyntaxException") and not iss.is_generic(c)


def test_same_root_cause_is_one_draft_listing_every_case(idx):
    a, b, c = (x.id for x in by_trust("sql", "engine-verified", 3, "tsql"))
    res = result("sqlglot", {a: fail("ParseError: Cannot handle the frobnicate clause here. Line 1, Col: 29."),
                             b: fail("ParseError: Cannot handle the frobnicate clause here. Line 9, Col: 4."),
                             c: fail("ParseError: Unknown widget pragma blocks nothing. Line 2, Col: 2.")})
    rep = iss.make_report([res], {}, UP, idx=idx)
    assert len(rep.drafts) == 2
    big = max(rep.drafts, key=lambda d: len(d.cases))
    assert sorted(big.cases) == sorted([a, b]) and big.kind == "parse-error" and big.runner == "sqlglot"
    assert big.id.startswith("sqlglot:parse-error:") and "Cannot handle the frobnicate clause" in big.body
    assert big.repo == "tobymao/sqlglot" and big.project == "sqlglot"


def test_lineage_kinds_group_by_shared_feature_then_case(idx):
    cs = [c for c in cases(kind="sql") if "insert-select" in c.features and c.dialect == "tsql"][:2]
    used = set(cs[0].features) | set(cs[1].features)
    solo = next(c for c in cases(kind="sql", dialect="oracle") if not set(c.features) & used and not iss.directive_classes(idx[c.id]))
    res = result("sqlfluff", {c.id: lineage("tables", missed=["read dbo.nowhere"]) for c in (cs[0], cs[1], solo)})
    rep = iss.make_report([res], {}, UP, idx=idx)
    assert sum(len(d.cases) for d in rep.drafts) == 3
    shared = [d for d in rep.drafts if d.signature.startswith("feature:")]
    assert shared and all(len(d.cases) >= 2 for d in shared)
    assert any(d.signature.startswith("case:") for d in rep.drafts)


def test_missed_and_extra_are_separate_kinds(idx):
    c = by_trust("sql", "engine-verified", 1, "tsql")[0].id
    rep = iss.make_report([result("sqlfluff", {c: {"ok": True, "tables": {"missed": ["read dbo.a"], "extra": ["write dbo.b"]},
                                                  "columns": {"missed": ["dbo.a.x -> dbo.b.x"]}, "split": {"missed": ["SELECT 1"], "extra": []}}})],
                         {}, UP, idx=idx)
    assert {d.kind for d in rep.drafts} == {"table-missed", "table-extra", "column-missed", "split"}


def test_a_unit_that_did_not_parse_only_has_the_parse_error(idx):
    c = by_trust("sql", "engine-verified", 1, "tsql")[0].id
    rep = iss.make_report([result("sqlglot", {c: {"ok": False, "error": "ParseError: Invalid expression here", "tables": {"missed": ["read a"]}}})],
                          {}, UP, idx=idx)
    assert [d.kind for d in rep.drafts] == ["parse-error"]


def test_skipped_unknown_and_our_own_runners(idx):
    c = by_trust("sql", "engine-verified", 1, "tsql")[0].id
    err = {c: fail("ParseError: Invalid expression thing")}
    rep = iss.make_report([result("sqlparse-profile", err), result("sqlparser", err), result("mystery", err)], {}, UP, idx=idx)
    assert rep.skipped_runners == {"sqlparse-profile": "internal"} and rep.unknown_runners == ["mystery"]
    assert [(d.runner, d.project, d.repo) for d in rep.drafts] == [("sqlparser", "fork", "clouddwau/sqlparse")]
    assert iss.make_report([result("sqlparser", err), result("sqlglot", err)], {}, UP, ["sqlglot"], idx=idx).drafts[0].runner == "sqlglot"


def test_adapter_and_unsupported_failures_are_excluded(idx):
    c = by_trust("sql", "engine-verified", 1, "tsql")[0].id
    cat = next(x for x in cases(kind="sql") if x.load("catalog")).id
    single = next(x.id for x in cases(kind="sql", dialect="tsql") if x.load("lineage")
                  and all(len(p.get("writes", [])) <= 1 for p in x.load("lineage")["processes"]))
    res = [result("sqlglot", {c: {"ok": True, "split": {"missed": ["a"], "extra": []}, "tables": {"missed": ["read a"], "extra": []}}}),
           result("sqlfluff", {c: fail("no sqlfluff dialect")}),
           result("datahub", {c: fail("UnsupportedStatementTypeError: Can only generate column-level lineage for select-like inner statements"),
                              cat: {"ok": True, "columns": {"missed": ["a.x -> b.x"], "extra": []}}}),
           result("sqllineage", {c: {"ok": True, "tables": {"missed": [], "extra": ["read t", "write t", "read other"]}}}),
           result("openlineage-sql", {single: {"ok": True, "columns": {"missed": ["a.x -> t.name"], "extra": ["a.x -> t.col", "a.y -> t.z"]}}})]
    rep = iss.make_report(res, {}, UP, idx=idx)
    assert set(rep.excluded) >= {"sqlglot-own-splitter", "sqlglot-adapter-lineage", "no-dialect", "datahub-select-only-columns",
                                 "datahub-catalog-not-passed", "sqllineage-intermediate-tables", "openlineage-select-list-names"}
    left = {(d.runner, d.kind): d for d in rep.drafts}
    assert set(left) == {("sqllineage", "table-extra"), ("openlineage-sql", "column-extra")}   # what is left is the tool's
    assert "read other" in left[("sqllineage", "table-extra")].body and "read t" not in left[("sqllineage", "table-extra")].body
    assert "a.y -> t.z" in left[("openlineage-sql", "column-extra")].body and "a.x -> t.col" not in left[("openlineage-sql", "column-extra")].body


def test_every_exclusion_has_a_reason_and_is_documented():
    from pathlib import Path
    doc = (Path(__file__).resolve().parent.parent / "docs" / "upstream-issues.md").read_text(encoding="utf-8")
    for ex in iss.EXCLUSIONS:
        assert len(ex.reason) > 40 and f"`{ex.id}`" in doc
    for extra in ("client-directives", "client-directives-unverified"):
        assert f"`{extra}`" in doc


def test_tier_comes_from_the_representative_case_and_the_others_keep_their_labels(idx):
    ev = by_trust("sql", "engine-verified", 2, "tsql")
    ai = by_trust("sql", "ai-reviewed", 2)
    msg = "ParseError: Cannot handle the frobnicate clause here. Line 1, Col: 2."
    ready = iss.make_report([result("sqlglot", {ev[0].id: fail(msg), ev[1].id: fail(msg)})], {}, UP, idx=idx).drafts
    mixed = iss.make_report([result("sqlglot", {ev[0].id: fail(msg), ai[0].id: fail(msg)})], {}, UP, idx=idx).drafts
    unsure = iss.make_report([result("sqlglot", {ai[0].id: fail(msg), ai[1].id: fail(msg)})], {}, UP, idx=idx).drafts
    assert [d.tier for d in ready] == ["ready"]
    assert len(mixed) == 1 and mixed[0].tier == "ready" and mixed[0].representative == ev[0].id   # the trusted case is the repro
    assert mixed[0].trust == {ev[0].id: "engine-verified", ai[0].id: "ai-reviewed"}
    assert f"[{ai[0].id}]" in mixed[0].body and "ai-reviewed" in mixed[0].body                     # the other case keeps its own label
    assert [d.tier for d in unsure] == ["needs a look"]
    assert "execute" in ready[0].body or "reviewed" in ready[0].body
    assert "AI review" in iss.evidence(ai[0])


def test_body_follows_the_template_and_calls_the_tool_directly(idx):
    c = by_trust("sql", "engine-verified", 1, "tsql")[0]
    d = iss.make_report([result("sqlglot", {c.id: fail("ParseError: Invalid expression here")}, "30.1.0")], {}, UP, idx=idx).drafts[0]
    for part in ("**Describe the bug**", "```sql", "import sqlglot", "sqlglot.parse(sql, read='tsql')", "sqlglot 30.1.0",
                 "ETLAtlas benchmark", "drafted with AI assistance", "out of scope", iss.case_url(c.id)):
        assert part in d.body
    assert "etlatlas" not in d.body.split("```python")[1].split("```")[0].lower()
    assert d.url.startswith("https://github.com/tobymao/sqlglot/issues/new?template=bug_report.md&title=") and "&body=" in d.url
    assert len(d.title) <= 100


def test_snippets_are_at_most_ten_lines_and_call_the_tool():
    from etlatlas.bench import RUNNERS
    for r in RUNNERS:
        for k in iss.KINDS:
            lines = iss.snippet(r, k, "tsql", {"dbo.t": ["a"]})
            if r in ("sqllineage-sqlparse",) or lines:
                assert len(lines) <= 11, (r, k)   # the flowscope loader comment is the one extra line
    assert iss.snippet("openlineage-sql", "column-missed", "mssql")[2] == "r = o.parse([sql], 'mssql', None)"
    assert all("etlatlas" not in x.lower() for r in RUNNERS for x in iss.snippet(r, "parse-error", "tsql"))


def test_links_form_without_ids_long_url_and_unknown_repo(idx, monkeypatch):
    c = by_trust("sql", "engine-verified", 1, "tsql")[0].id
    err = {c: fail("ParseError: Invalid expression here")}
    form = iss.make_report([result("sqlfluff", err)], {}, UP, idx=idx).drafts[0]
    assert form.url is None and form.link.startswith("https://github.com/sqlfluff/sqlfluff/issues/new?template=bug-report.yml&title=")
    assert "no field ids" in form.note and "body=" not in form.link
    fields = iss.make_report([result("datahub", err)], {}, UP, idx=idx).drafts[0]
    assert fields.url.startswith("https://github.com/o/fields/issues/new?template=b.yml&title=") and "&what=" in fields.url and "&repro=" in fields.url
    nowhere = iss.make_report([result("sqllineage", err)], {}, UP, idx=idx).drafts[0]
    assert nowhere.url is None and nowhere.link is None and "not known" in nowhere.note and nowhere.body
    monkeypatch.setattr(iss, "MAX_URL", 300)
    long = iss.make_report([result("sqlglot", err)], {}, UP, idx=idx).drafts[0]
    assert long.url is None and long.link and "too long" in long.note and len(long.link) < 300


def test_default_url_budget_is_about_7500():
    assert iss.MAX_URL == 7500


def test_ledger_states_filed_not_a_bug_regrouped_and_fixed(idx):
    a, b = (x.id for x in by_trust("sql", "engine-verified", 2, "tsql"))
    res = result("sqlglot", {a: fail("ParseError: Expecting closing parenthesis here. Line 1, Col: 2."), b: fail("ParseError: Required keyword missing here. Line 1, Col: 2.")})
    d0 = {d.cases[0]: d for d in iss.make_report([res], {}, UP, idx=idx).drafts}
    ledger = {d0[a].id: {"state": "filed", "url": "https://github.com/tobymao/sqlglot/issues/1", "date": "2026-12-15"},
              d0[b].id: {"state": "not-a-bug", "reason": "by design", "date": "2026-12-15"}}
    rep = iss.make_report([res], ledger, UP, idx=idx)
    st = {d.cases[0]: d for d in rep.drafts}
    assert st[a].state == "filed" and st[a].filed_url.endswith("/issues/1") and st[b].state == "not-a-bug" and st[b].reason == "by design"
    assert [d.cases[0] for d in sum(iss.by_project(rep.drafts).values(), [])] == [a]        # not-a-bug is hidden
    # the grouping changed since it was filed: the runner, kind and a case in common still find the issue
    moved = {"old-id": {"state": "filed", "url": "https://github.com/tobymao/sqlglot/issues/2", "date": "2026-12-15",
                        "runner": "sqlglot", "kind": "parse-error", "cases": [a, "sql/gone/x"]}}
    assert {d.cases[0]: d for d in iss.make_report([res], moved, UP, idx=idx).drafts}[a].filed_url.endswith("/issues/2")
    # no longer fails: appears fixed, in the version now benchmarked
    ok = result("sqlglot", {a: {"ok": True}}, "31.0")
    fixed = iss.make_report([ok], moved, UP, idx=idx).fixed
    assert fixed and fixed[0]["fixed_in"] == "31.0" and fixed[0]["url"].endswith("/issues/2")
    assert not iss.make_report([result("sqlfluff", {})], moved, UP, idx=idx).fixed      # runner not benchmarked: unknown, not fixed


def test_ledger_and_upstreams_schemas(tmp_path):
    import jsonschema

    from etlatlas.core import schema
    v = jsonschema.Draft202012Validator(schema("issues"))
    ok = {"version": 1, "signatures": {"x": {"state": "filed", "url": "https://github.com/a/b/issues/3", "date": "2026-12-15",
                                              "runner": "sqlglot", "kind": "parse-error"}}}
    assert not list(v.iter_errors(ok))
    assert list(v.iter_errors({"version": 1, "signatures": {"x": {"state": "filed", "date": "2026-12-15"}}}))
    assert list(v.iter_errors({"version": 1, "signatures": {"x": {"state": "not-a-bug", "date": "2026-12-15"}}}))
    assert list(v.iter_errors({"version": 1, "signatures": {"x": {"state": "filed", "url": "http://elsewhere", "date": "2026-12-15", "runner": "r", "kind": "split"}}}))
    assert not list(jsonschema.Draft202012Validator(schema("upstreams")).iter_errors(iss.load_upstreams()))


def test_validate_checks_the_ledger_and_upstreams(tmp_path, monkeypatch):
    from etlatlas import validate
    (tmp_path / "bench").mkdir()
    ledger = tmp_path / "bench" / "issues.yaml"
    ledger.write_text("version: 1\nsignatures:\n  x: {state: filed, date: 2026-12-15}\n", encoding="utf-8")
    ups = tmp_path / "bench" / "upstreams.yaml"
    ups.write_text("version: 1\nstyles: {s: {sections: [{heading: h, parts: [summary]}]}}\nprojects: {p: {name: P, style: s}}\n"
                   "runners: {sqlglot: {project: missing}}\n", encoding="utf-8")
    monkeypatch.setattr(validate, "root", lambda: tmp_path)
    monkeypatch.setattr(validate.core, "in_checkout", lambda: True)
    rep = validate.Report()
    validate.validate_bench(rep)
    assert any("issues.yaml" in e and "issues schema" in e for e in rep.errors)
    ledger.write_text("version: 1\nsignatures:\n  y: {state: draft, date: 2026-12-15, runner: nope, cases: [sql/no/such]}\n", encoding="utf-8")
    ups.write_text("version: 1\nstyles: {s: {sections: [{heading: h, parts: [summary]}]}}\nprojects: {p: {name: P, style: nope}}\n"
                   "runners: {sqlglot: {project: missing}}\n", encoding="utf-8")
    rep = validate.Report()
    validate.validate_bench(rep)
    text = "\n".join(rep.errors)
    for want in ("unknown runner nope", "unknown case sql/no/such", "unknown project missing", "unknown style nope", "has no project and no skip reason"):
        assert want in text












def test_cli_renders_markdown_and_json(tmp_path, capsys):
    from etlatlas.cli import main
    res = tmp_path / "r"
    res.mkdir()
    c = by_trust("sql", "engine-verified", 1, "tsql")[0].id
    (res / "sqlfluff.json").write_text(json.dumps(result("sqlfluff", {c: fail("unparsable: x; Line 1")}, "4.5.0")), encoding="utf-8")
    assert main(["issues", "--results", str(res), "--runner", "sqlfluff", "--format", "json"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert d["drafts"][0]["project"] == "sqlfluff" and d["drafts"][0]["tier"] == "ready"
    out = tmp_path / "o.md"
    assert main(["issues", "--results", str(res), "--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert "# Upstream issue drafts" in text and "SQLFluff" in text and "````markdown" in text
    assert main(["issues", "--results", str(tmp_path / "none")]) == 2


def test_directive_decisions_are_documented_with_links():
    from pathlib import Path
    doc = (Path(__file__).resolve().parent.parent / "docs" / "upstream-issues.md").read_text(encoding="utf-8")
    from etlatlas.bench import RUNNERS
    assert {r for d in iss.DIRECTIVE_DECISIONS for r in d.runners} >= set(RUNNERS)
    for d in iss.DIRECTIVE_DECISIONS:
        assert d.doc in doc and len(d.reason) > 40


def test_directive_support_per_tool(idx):
    assert "go" in iss.SUPPORTS["sqlfluff"] and "go" in iss.SUPPORTS["datahub"]
    assert not iss.SUPPORTS["sqlglot"] and not iss.SUPPORTS["flowscope"]
    assert iss.directive_classes(idx["sql/tsql/go-batches-temp-table"]) == {"go"}
    assert iss.directive_classes(idx["sql/mysql/stored-procedure-delimiter"]) == {"delimiter"}
    assert iss.directive_classes(idx["sql/oracle/plsql-block-slash"]) == {"slash"}
    assert not iss.directive_classes(idx["sql/tsql/delete-output-into"])


def test_generic_message_names_statement_and_construct_in_the_title(idx):
    msg = "ParseError: Invalid expression / Unexpected token. Line 1, Col: 40."
    a, b = "sql/tsql/delete-output-into", "sql/tsql/merge-output-audit"
    rep = iss.make_report([result("sqlglot", {a: fail(msg), b: fail(msg)})], {}, UP, idx=idx)
    assert len(rep.drafts) == 2                                    # one bug each, though the message is the same
    titles = {d.title for d in rep.drafts}
    assert any("DELETE" in t and "OUTPUT" in t for t in titles) and not any("Invalid expression" in t for t in titles)
    assert all(d.title.startswith("tsql:") for d in rep.drafts)


def test_directive_failure_without_probe_is_not_drafted(idx):
    msg = "ParseError: Invalid expression / Unexpected token. Line 2, Col: 1."
    k = "sql/tsql/go-batches-temp-table"
    rep = iss.make_report([result("sqlglot", {k: fail(msg)})], {}, UP, idx=idx)
    assert not rep.drafts and rep.excluded["client-directives-unverified"] == 1
    sqlfl = iss.make_report([result("sqlfluff", {k: fail(msg)})], {}, UP, idx=idx)
    assert len(sqlfl.drafts) == 1                                  # sqlfluff documents GO, so it stays a draft


def test_probe_decides_whether_a_directive_failure_survives(idx):
    msg = "ParseError: Invalid expression / Unexpected token. Line 2, Col: 1."
    k = "sql/tsql/go-batches-temp-table"
    res = result("sqlglot", {k: fail(msg)})
    need = []
    iss.make_report([res], {}, UP, idx=idx, probes={}, need=need)
    assert need and all(r == "sqlglot" and key == k for r, key, _ in need)
    passes = {iss.probe_key(*n): {"version": "1.0", "ok": True} for n in need}       # fine once GO is gone
    rep = iss.make_report([res], {}, UP, idx=idx, probes=passes)
    assert not rep.drafts and rep.excluded["client-directives"] == 1
    fails = {iss.probe_key(*n): {"version": "1.0", "ok": False, "error": "ParseError: Invalid expression / Unexpected token. Line 1, Col: 5."}
             for n in need}
    rep = iss.make_report([res], {}, UP, idx=idx, probes=fails)
    assert len(rep.drafts) == 1 and "GO" not in rep.drafts[0].body.split("```")[1].upper().split()   # no directive in the repro


def test_top_ten_per_project_and_all(idx):
    ids = [c.id for c in cases(kind="sql", dialect="tsql") if not iss.directive_classes(idx[c.id])][:14]
    words = "alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima mike november".split()
    units = {c: fail(f"ParseError: Cannot handle the {words[n]} clause anywhere. Line 1, Col: 2.") for n, c in enumerate(ids)}
    rep = iss.make_report([result("sqlglot", units)], {}, UP, idx=idx)
    md = iss.to_markdown(rep, UP, {})
    full = iss.to_markdown(rep, UP, {}, show_all=True)
    assert sum(d.priority == "top" for d in rep.drafts) == iss.TOP_PER_PROJECT
    assert sum(d.priority == "lower" for d in rep.drafts) == len(rep.drafts) - iss.TOP_PER_PROJECT
    assert len(md) < len(full) and "lower priority" in full
