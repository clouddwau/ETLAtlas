"""Latest releases and duplicate search: rate limited, cached, and optional."""
import json

import pytest

from etlatlas import issues as iss
from etlatlas.core import cases, trust_status
from test_issues import UP, by_trust, fail, idx, result  # noqa: F401  (idx is a fixture)

def test_duplicate_search_is_rate_limited_cached_and_optional(idx):
    a = by_trust("sql", "engine-verified", 1, "tsql")[0].id
    ds = iss.make_report([result("sqlglot", {a: fail("ParseError: Expecting the thing. Line 1")})], {}, UP, idx=idx).drafts * 3
    calls, sleeps, now = [], [], [0.0]
    hit = {"items": [{"number": 7, "title": "T", "html_url": "https://github.com/tobymao/sqlglot/issues/7", "state": "open"}]}

    def fetch(url, token=None):
        calls.append((url, token))
        return hit
    lim = iss.Limiter(25, clock=lambda: now[0], sleep=lambda s: (sleeps.append(s), now.__setitem__(0, now[0] + s)))
    assert iss.find_duplicates(ds, None, fetch=fetch) == {} and not calls          # no token: nothing is searched
    out = iss.find_duplicates(ds, "tok", {}, fetch, lim)
    assert out[ds[0].id][0]["number"] == 7 and len(calls) == 1                      # the same query is searched once
    other = iss.make_report([result("sqlglot", {a: fail("ParseError: Different thing happened. Line 1")})], {}, UP, idx=idx).drafts
    calls.clear()
    iss.find_duplicates(ds[:1] + other + other, "tok", {}, fetch, lim)
    assert len(calls) == 2 and sleeps and sleeps[-1] == pytest.approx(60 / 25) and "repo%3Atobymao%2Fsqlglot" in calls[0][0]

    def limited(url, token=None):
        import urllib.error
        raise urllib.error.HTTPError(url, 403, "rate limited", {}, None)
    assert iss.find_duplicates(ds[:1] + other, "tok", {}, limited, lim) == {}      # over a limit: stop quietly

def test_check_upstream_degrades_without_network_or_token(tmp_path, idx):
    a = by_trust("sql", "engine-verified", 1, "tsql")[0].id
    rep = iss.make_report([result("sqlglot", {a: fail("ParseError: Expecting the thing. Line 1")})], {}, UP, idx=idx)

    def offline(url, token=None):
        raise OSError("no network")
    up = {"projects": {"sqlglot": {"package": {"registry": "pypi", "name": "sqlglot"}}}}
    p = tmp_path / "c" / "checks.json"
    c = iss.check_upstream(rep, up, "tok", p, fetch=offline, limiter=iss.Limiter(sleep=lambda s: None))
    assert c["latest"] == {} and c["duplicates"] == {} and json.loads(p.read_text())["searched"] is True
    assert iss.check_upstream(rep, up, None, None, fetch=offline)["searched"] is False
    got = iss.latest_versions({"projects": {"a": {"package": {"registry": "pypi", "name": "x"}},
                                            "b": {"package": {"registry": "npm", "name": "@s/p"}}}},
                              lambda url, token=None: {"info": {"version": "2.0"}, "version": "3.0"})
    assert got == {"a": "2.0", "b": "3.0"}
    assert iss.newer("1.10.0", "1.9.2") and not iss.newer("1.9.2", "1.9.2 on sqlparse 0.6") and not iss.newer(None, "1")
