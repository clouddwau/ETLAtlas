"""The Issues page."""
import json

import pytest

from etlatlas import issues as iss
from etlatlas.core import cases, trust_status
from test_issues import UP, by_trust, fail, idx, result  # noqa: F401  (idx is a fixture)

def test_site_page_cards_links_and_ledger(tmp_path, idx):
    from etlatlas.site import broken_links, build
    a, b = (x.id for x in by_trust("sql", "engine-verified", 2, "tsql"))
    res_dir = tmp_path / "results"
    res_dir.mkdir()
    (res_dir / "sqlglot.json").write_text(json.dumps(result("sqlglot", {
        a: fail("ParseError: Expecting closing parenthesis here. Line 1, Col: 2."), b: fail("ParseError: Required keyword missing here. Line 1, Col: 2.")})), encoding="utf-8")
    out = tmp_path / "site"
    build(out, res_dir)
    page = (out / "issues.html").read_text(encoding="utf-8")
    assert "Open on GitHub" in page and 'class="btn copy"' in page and "navigator.clipboard" in page and "ready" in page
    assert '<a href="issues.html"' in (out / "index.html").read_text(encoding="utf-8")
    assert broken_links(out) == []
    # a project's drafts past the first MAX_CARDS go to their own page
    words = "alpha beta gamma delta epsilon zeta theta iota kappa lambda sigma omega".split()
    many = {c.id: fail(f"ParseError: {words[i]} construct was unexpected here") for i, c in enumerate(by_trust("sql", "engine-verified", 12))}
    (res_dir / "sqlglot.json").write_text(json.dumps(result("sqlglot", many)), encoding="utf-8")
    from etlatlas import site
    up_runners = {"sqlglot": {"project": "sqlglot"}}
    real = iss.load_upstreams()
    real["runners"] = up_runners
    import etlatlas.issues as m
    m_load = m.load_upstreams
    m.load_upstreams = lambda path=None: real
    try:
        pages = site.pages_issues([json.loads((res_dir / "sqlglot.json").read_text())])
    finally:
        m.load_upstreams = m_load
    assert "issues/sqlglot.html" in pages and "more draft" in pages["issues.html"]
    assert pages["issues.html"].count('<article class="card"') == site.MAX_CARDS

def test_filed_card_shows_the_link_instead_of_the_button(idx):
    from etlatlas import site
    a = by_trust("sql", "engine-verified", 1, "tsql")[0].id
    rep = iss.make_report([result("sqlglot", {a: fail("ParseError: Expecting closing parenthesis here. Line 1, Col: 2.")})],
                          {"x": {"state": "filed", "url": "https://github.com/tobymao/sqlglot/issues/9", "date": "2026-12-15",
                                 "runner": "sqlglot", "kind": "parse-error", "cases": [a]}}, UP, idx=idx)
    html = site._card(rep.drafts[0], UP, {})
    assert "issues/9" in html and "Open on GitHub" not in html and "filed" in html

def test_markdown_rendering_escapes():
    h = iss.md_html("**Head**\n\ntext with `<code>` and [l](https://x.y/z) <b>\n\n```sql\nSELECT '<'\n```\n\n- a\n- b")
    assert "<h4>Head</h4>" in h and "<code>&lt;code&gt;</code>" in h and 'href="https://x.y/z"' in h
    assert "<b>" not in h.replace("<b>", "", 0) or "&lt;b&gt;" in h
    assert "SELECT &#x27;&lt;&#x27;" in h and "<li>a</li>" in h

def test_stale_version_note_on_the_card(idx):
    from etlatlas import site
    a = by_trust("sql", "engine-verified", 1, "tsql")[0].id
    d = iss.make_report([result("sqlglot", {a: fail("ParseError: Expecting the thing. Line 1")}, "30.22.0")], {}, UP, idx=idx).drafts[0]
    html = site._card(d, UP, {"latest": {"sqlglot": "30.40.0"}, "duplicates": {d.id: [{"repo": "tobymao/sqlglot", "number": 5, "title": "T", "url": "https://github.com/tobymao/sqlglot/issues/5"}]}})
    assert "latest release is 30.40.0" in html and "tobymao/sqlglot#5" in html
