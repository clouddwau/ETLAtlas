"""Static website: scoreboard, coverage, case browser and review queue.

Built from the corpus and the JSON files `etlatlas bench` writes. Plain HTML and one stylesheet, so it can be
served from GitHub Pages or opened from disk. `build` checks every relative link it wrote and fails on a broken one.
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from html import escape
from pathlib import Path
from urllib.parse import quote

from . import __version__
from .bench import FAILED_VIEW, SCORED_VIEW, VIEW_NOTES, headline
from .core import Case, cases, corpus_hash, dialects, features, in_checkout, root, tools, trust_status
from .issues import TOP_PER_PROJECT, load_checks

REPO = "https://github.com/clouddwau/ETLAtlas"
LAYERS = [("L1", "statement split and type"), ("L2", "token spot-checks"), ("L3", "table lineage"),
          ("L4", "column lineage")]

CSS = """
:root { --bg: #fff; --fg: #1d2127; --muted: #5d6673; --line: #d9dde3; --soft: #f4f6f8; --link: #0b5cad;
        --ok: #1a7f37; --bad: #b42318; --warn: #9a6700; font-family: system-ui, -apple-system, "Segoe UI", sans-serif; }
@media (prefers-color-scheme: dark) {
  :root { --bg: #15181c; --fg: #e3e6ea; --muted: #9aa3ae; --line: #343a42; --soft: #1e2227; --link: #6cb6ff;
          --ok: #4ac26b; --bad: #ff7b72; --warn: #d29922; }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--fg); line-height: 1.5; font-size: 15px; }
a { color: var(--link); }
header { border-bottom: 1px solid var(--line); background: var(--soft); }
header nav, main, footer { max-width: 1180px; margin: 0 auto; padding: 0 20px; }
header nav { display: flex; gap: 22px; align-items: center; height: 52px; flex-wrap: wrap; }
header nav a { text-decoration: none; color: var(--fg); }
header nav a.brand { font-weight: 700; margin-right: 10px; }
header nav a.on { color: var(--link); font-weight: 600; }
header nav .gh { margin-left: auto; }
main { padding-top: 8px; padding-bottom: 40px; }
footer { color: var(--muted); font-size: 13px; padding-bottom: 30px; }
h1 { font-size: 26px; margin: 22px 0 6px; } h2 { font-size: 19px; margin: 30px 0 10px; } h3 { font-size: 16px; margin: 20px 0 8px; }
.lede { font-size: 17px; color: var(--muted); max-width: 820px; }
.muted { color: var(--muted); }
table { border-collapse: collapse; width: 100%; margin: 6px 0 14px; font-size: 14px; }
th, td { border-bottom: 1px solid var(--line); padding: 6px 8px; text-align: left; vertical-align: top; }
th { background: var(--soft); font-weight: 600; white-space: nowrap; }
td.n, th.n { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
code, pre { font-family: ui-monospace, "Cascadia Mono", Consolas, monospace; font-size: 13px; }
pre { background: var(--soft); border: 1px solid var(--line); border-radius: 6px; padding: 10px 12px; overflow-x: auto; }
pre .ln { color: var(--muted); user-select: none; display: inline-block; width: 3.2em; }
.stats { display: flex; gap: 12px; flex-wrap: wrap; margin: 16px 0; }
.stat { border: 1px solid var(--line); border-radius: 8px; padding: 10px 16px; min-width: 130px; }
.stat b { display: block; font-size: 22px; }
.badge { display: inline-block; border-radius: 10px; padding: 0 8px; font-size: 12px; border: 1px solid currentColor; white-space: nowrap; }
.engine-verified, .yes { color: var(--ok); } .reviewed { color: var(--link); } .ai-reviewed { color: var(--muted, #888); } .unreviewed, .no { color: var(--warn); }
.err { color: var(--bad); }
dl.meta { display: grid; grid-template-columns: max-content 1fr; gap: 4px 16px; margin: 12px 0; }
dl.meta dt { color: var(--muted); } dl.meta dd { margin: 0; }
details { margin: 6px 0; } summary { cursor: pointer; }
input#q { width: 100%; max-width: 420px; padding: 7px 10px; border: 1px solid var(--line); border-radius: 6px;
          background: var(--bg); color: var(--fg); font-size: 14px; margin: 8px 0; }
.warn { border-left: 4px solid var(--warn); background: var(--soft); padding: 8px 12px; }
.card { border: 1px solid var(--line); border-radius: 8px; padding: 6px 16px 10px; margin: 12px 0; }
.card h3 { margin: 10px 0 6px; } .card h4 { margin: 14px 0 4px; font-size: 14px; } .card p { margin: 6px 0; }
.card .draft { border-top: 1px solid var(--line); margin-top: 8px; }
.ready { color: var(--ok); } .needs-a-look { color: var(--warn); } .filed { color: var(--link); }
.btn { display: inline-block; border: 1px solid var(--link); border-radius: 6px; padding: 3px 12px; font-size: 14px;
       background: var(--bg); color: var(--link); text-decoration: none; cursor: pointer; font-family: inherit; }
.actions { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; margin: 8px 0; }
"""


def _e(x) -> str:
    return escape(str(x), quote=True)


def case_file(c: Case) -> str:
    return c.id.replace("/", ".") + ".html"


def trust(c: Case) -> str:
    """engine-verified, reviewed, ai-reviewed or unreviewed; the rule lives in core.trust_status."""
    return trust_status(c)


def load_results(d: Path | None) -> list[dict]:
    if d is None or not d.is_dir():
        return []
    from .bench import RUNNERS
    order = {n: i for i, n in enumerate(RUNNERS)}
    out = [json.loads(p.read_text(encoding="utf-8")) for p in d.glob("*.json")]
    return sorted(out, key=lambda r: (order.get(r.get("runner"), len(order)), r.get("runner", "")))


def _page(title: str, body: str, depth: int = 0, on: str = "") -> str:
    up = "../" * depth
    nav = [("index.html", "Scoreboard", "scoreboard"), ("cases/index.html", "Cases", "cases"),
           ("coverage.html", "Coverage", "coverage"), ("issues.html", "Issues", "issues"), ("review.html", "Review queue", "review")]
    links = "".join(f'<a href="{up}{h}"{" class=on" if k == on else ""}>{t}</a>' for h, t, k in nav)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)} · ETLAtlas</title>
<link rel="stylesheet" href="{up}site.css">
</head>
<body>
<header><nav><a class="brand" href="{up}index.html">ETLAtlas</a>{links}<a class="gh" href="{REPO}">GitHub</a></nav></header>
<main>
{body}
</main>
<footer>ETLAtlas {_e(__version__)} · corpus sha256 <code>{corpus_hash()[:12]}</code> ·
<a href="{REPO}/blob/main/CONTRIBUTING.md">Contributing</a> · Apache-2.0</footer>
</body>
</html>
"""


def _f1(d: dict | None, key: str, recall: bool = False) -> str:
    if not d or key not in d:
        return '<td class="n muted">–</td>'
    x = d[key]
    rec = f' / {x["recall"]:.2f}' if recall else ""
    return (f'<td class="n" title="precision {x["precision"]:.2f}, recall {x["recall"]:.2f}; '
            f'tp {x["tp"]} fp {x["fp"]} fn {x["fn"]}">{x["f1"]:.2f}{rec}</td>')


def _unit_f1(u: dict, key: str) -> str:
    """Like _f1 for one unit; a failed unit with no output shows what was missed."""
    if n := u.get("no_output", {}).get(key):
        return f'<td class="n" title="failed with no output: {n} expected, all missed">0.00</td>'
    return _f1(u, key)


def _ratio(v) -> str:
    return f'<td class="n">{v:.2f}</td>' if isinstance(v, (int, float)) else '<td class="n muted">–</td>'


def _dialect_or_tool(c: Case, up: str = "") -> str:
    if c.dialect:
        return f'<a href="{up}coverage.html#d-{_e(c.dialect)}">{_e(dialects().get(c.dialect, {}).get("name", c.dialect))}</a>'
    return f'<a href="{up}coverage.html#t-{_e(c.tool)}">{_e(tools().get(c.tool, {}).get("name", c.tool))}</a>'


def _badge(status: str) -> str:
    return f'<span class="badge {status}">{status}</span>'


# ---------------------------------------------------------------- pages

def page_index(cs: list[Case], results: list[dict]) -> str:
    by_trust = Counter(trust(c) for c in cs)
    h = corpus_hash()
    stale = [r["runner"] for r in results if r.get("corpus_sha256") and r["corpus_sha256"] != h]
    unknown = [r["runner"] for r in results if not r.get("corpus_sha256")]
    body = [f"""<h1>ETLAtlas</h1>
<p class="lede">A test corpus and benchmark for SQL and ETL lineage parsers. Each case is a real-world-shaped
script in a proprietary SQL dialect (T-SQL, Synapse, Fabric, Snowflake, BigQuery, Redshift, Teradata, Oracle, ...)
or an exported ETL definition (Azure Data Factory, SSIS, Informatica, Talend, ...), with the statement split and
the table and column lineage that the database or ETL tool really produces. Parsers are scored against those
answers, layer by layer, without favouring any of them.</p>
<pre>pip install etlatlas
etlatlas list --dialect snowflake
etlatlas export --target bundle --out out/    # all cases as one JSON file, for any language</pre>
<div class="stats">
<div class="stat"><b>{len(cs)}</b>cases</div>
<div class="stat"><b>{len({c.dialect for c in cs if c.dialect})}</b>SQL dialects</div>
<div class="stat"><b>{len({c.tool for c in cs if c.tool})}</b>ETL formats</div>
<div class="stat"><b>{len(features())}</b>features</div>
<div class="stat"><b>{len(results)}</b>parser runners</div>
</div>
<p>Trust: {by_trust['engine-verified']} engine-verified, {by_trust['reviewed']} reviewed by a maintainer,
{by_trust['ai-reviewed']} AI-reviewed against vendor docs (an independent model, not a person),
<a href="review.html">{by_trust['unreviewed']} awaiting verification or review</a>.</p>
<h2 id="scoreboard">Scoreboard</h2>"""]
    if not results:
        body.append('<p class="muted">No bench results were found when this site was built.</p>')
    else:
        if stale or unknown:
            body.append('<p class="warn">Some results were produced on a different corpus than this one: '
                        + _e(", ".join(stale + unknown)) + ". Re-run <code>etlatlas bench</code> to refresh them.</p>")
        body.append("<p>F1 per layer; hover a cell for precision, recall and counts. "
                    + "; ".join(f"<b>{k}</b> {v}" for k, v in LAYERS)
                    + ". ETL cases contribute their SQL fragments at L1 only. A dash means the runner does not "
                    "report that layer.</p>"
                    f'<p><b>Headline figures.</b> {FAILED_VIEW} The <a href="#both-views">other view</a> is below.</p>')
        body.append('<table><tr><th>Runner</th><th>Version</th><th class="n">Units</th><th class="n">Parsed</th>'
                    '<th class="n">Failed</th><th class="n">Skipped</th><th class="n">L1 split</th><th class="n">L1 types</th><th class="n">L2 tokens</th>'
                    '<th class="n">L3 tables</th><th class="n">L4 columns</th></tr>')
        for r in results:
            t, h = r["totals"], headline(r["totals"])
            body.append(f'<tr><td>{_e(r["runner"])}</td><td><code>{_e(r["version"])}</code></td>'
                        f'<td class="n">{t["units"]}</td><td class="n">{t["parse_ok"]}</td>'
                        f'<td class="n">{t["units"] - t["parse_ok"]}</td><td class="n">{t["skipped"]}</td>{_f1(h, "split")}'
                        f'{_ratio(t.get("type_accuracy"))}{_ratio(t.get("lexical_accuracy"))}{_f1(h, "tables")}{_f1(h, "columns")}</tr>')
        body.append("</table>")
        body.append('<p class="muted">Units = units the tool was run on (skipped ones are not included). Failed = the tool '
                    'reported an error. Skipped = the tool has no parser for the dialect.</p>'
                    f'<h2 id="both-views">Both views</h2><p>F1 / recall; hover a cell for precision and counts.</p><ul><li>{FAILED_VIEW}</li>'
                    f'<li>{SCORED_VIEW}</li></ul><p>{VIEW_NOTES}</p>'
                    '<table><tr><th rowspan="2">Runner</th><th class="n" rowspan="2">Failed</th><th class="n" rowspan="2">No output</th>'
                    '<th class="n" rowspan="2">Skipped</th>'
                    + "".join(f'<th class="n" colspan="2">{k}</th>' for k in ("L1 split", "L3 tables", "L4 columns"))
                    + "</tr><tr>" + '<th class="n">failed as missed</th><th class="n">scored only</th>' * 3 + "</tr>")
        for r in results:
            t = r["totals"]
            body.append(f'<tr><td>{_e(r["runner"])}</td><td class="n">{t["units"] - t["parse_ok"]}</td>'
                        f'<td class="n">{t.get("no_output", "–")}</td><td class="n">{t["skipped"]}</td>'
                        + "".join(_f1(headline(t), k, True) + _f1(t, k, True) for k in ("split", "tables", "columns")) + "</tr>")
        body.append("</table>")
        ds = sorted({d for r in results for d in r["by_dialect"]})
        body.append("<h2>By dialect</h2><p>Main metric per runner: split F1 for sqlparse-family runners, column F1 "
                    "(else table F1) for lineage tools. Failed units count as missed.</p><table><tr><th>Dialect</th>"
                    + "".join(f'<th class="n">{_e(r["runner"])}</th>' for r in results) + "</tr>")
        for d in ds:
            cells = []
            for r in results:
                x = headline(r["by_dialect"].get(d, {}))
                key = "split" if r["runner"].startswith("sqlparse") else ("columns" if "columns" in x else "tables")
                cells.append(_f1(x, key))
            name = dialects().get(d, {}).get("name", d)
            body.append(f'<tr><td><a href="coverage.html#d-{_e(d)}">{_e(name)}</a></td>{"".join(cells)}</tr>')
        body.append("</table>")
    body.append(f"""<h2>Use it</h2>
<ul>
<li>Browse the <a href="cases/index.html">cases</a>: input, expected split and lineage, and how each parser did.</li>
<li>See what is <a href="coverage.html">covered</a> by dialect, ETL tool and feature.</li>
<li>Add your parser: <a href="{REPO}/blob/main/docs/adding-a-runner.md">adding a runner</a>.</li>
<li>Use the corpus from any language: <a href="{REPO}/blob/main/docs/using-the-bundle.md">the JSON bundle</a>.</li>
<li>Report a wrong expectation or propose a case: <a href="{REPO}/issues/new/choose">open an issue</a>.</li>
</ul>""")
    return _page("Scoreboard", "\n".join(body), on="scoreboard")


def page_coverage(cs: list[Case]) -> str:
    by_d, by_t, by_f = defaultdict(list), defaultdict(list), defaultdict(list)
    for c in cs:
        (by_d[c.dialect] if c.dialect else by_t[c.tool]).append(c)
        for f in c.features:
            by_f[f].append(c)

    def links(lst):
        return ", ".join(f'<a href="cases/{case_file(c)}">{_e(c.id.split("/")[-1])}</a>' for c in lst)
    body = ["<h1>Coverage</h1>",
            (f"<p>{len(cs)} cases across {len(dialects())} SQL dialects, {len(tools())} ETL "
             f"tools and {len(features())} features. Features with a single case are the next to deepen.</p>"),
            ('<h2>SQL dialects</h2><table><tr><th>Dialect</th><th>Extends</th><th class="n">Cases</th>'
             "<th>Parser dialect names</th></tr>")]
    for i, d in sorted(dialects().items(), key=lambda x: (x[1].get("phase", 9), x[0])):
        pd = ", ".join(f"{_e(k)}: <code>{_e(v)}</code>" for k, v in d.get("parser_dialects", {}).items() if v)
        body.append(f'<tr id="d-{_e(i)}"><td>{_e(d.get("name", i))} <code>{_e(i)}</code></td><td>{_e(d.get("extends") or "")}</td>'
                    f'<td class="n">{len(by_d[i])}</td><td>{pd}</td></tr>')
    body.append('</table><h2>ETL tools</h2><table><tr><th>Tool</th><th>Artifact</th><th class="n">Cases</th><th>Format guide</th></tr>')
    for i, t in sorted(tools().items(), key=lambda x: (x[1].get("phase", 9), x[0])):
        guide = (f'<a href="{REPO}/blob/main/formats/{_e(i)}/README.md">formats/{_e(i)}</a>'
                 if (root() / "formats" / i / "README.md").exists() else "–")
        body.append(f'<tr id="t-{_e(i)}"><td>{_e(t.get("name", i))} <code>{_e(i)}</code></td>'
                    f'<td>{_e(t.get("artifact", {}).get("syntax", ""))}</td><td class="n">{len(by_t[i])}</td><td>{guide}</td></tr>')
    body.append('</table><h2>Features</h2><table><tr><th>Feature</th><th>Kind</th><th class="n">Cases</th><th>Covered by</th></tr>')
    for i, f in sorted(features().items(), key=lambda x: (x[1]["kind"], len(by_f[x[0]]), x[0])):
        n = len(by_f[i])
        body.append(f'<tr id="f-{_e(i)}"><td>{_e(f["title"])} <code>{_e(i)}</code></td><td>{_e(f["kind"])}</td>'
                    f'<td class="n{"" if n > 1 else " no"}">{n}</td><td>{links(by_f[i])}</td></tr>')
    body.append("</table>")
    return _page("Coverage", "\n".join(body), on="coverage")


def page_cases(cs: list[Case]) -> str:
    rows = []
    for c in cs:
        rows.append(f'<tr><td><a href="{case_file(c)}">{_e(c.id)}</a><br><span class="muted">{_e(c.manifest.get("title", ""))}</span></td>'
                    f"<td>{_dialect_or_tool(c, '../')}</td><td>{_e(c.tier)}</td><td>{_e(c.level)}</td>"
                    f"<td>{_badge(trust(c))}</td><td>{', '.join(_e(f) for f in c.features)}</td></tr>")
    body = f"""<h1>Cases</h1>
<p>Every case in the corpus. Filter by any text: a dialect, a feature id, <code>hard</code>, <code>unreviewed</code>.</p>
<input id="q" type="search" placeholder="Filter cases" aria-label="Filter cases">
<table id="cases"><thead><tr><th>Case</th><th>Dialect or tool</th><th>Tier</th><th>Lineage</th><th>Trust</th><th>Features</th></tr></thead>
<tbody>
{chr(10).join(rows)}
</tbody></table>
<script>
document.getElementById("q").addEventListener("input", e => {{
  const q = e.target.value.toLowerCase();
  for (const tr of document.querySelectorAll("#cases tbody tr"))
    tr.hidden = q && !tr.textContent.toLowerCase().includes(q);
}});
</script>"""
    return _page("Cases", body, depth=1, on="cases")


def _code(text: str) -> str:
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return "<pre>" + "\n".join(f'<span class="ln">{i:>4}</span>{_e(x)}' for i, x in enumerate(lines, 1)) + "</pre>"


def _span(s: dict) -> str:
    return f'lines {s["lines"]}' if "lines" in s else f'{s.get("start")}–{s.get("end")}'


def _dataset(d) -> str:
    if isinstance(d, str):
        return f"<code>{_e(d)}</code>"
    ns = f'<span class="muted">{_e(d["namespace"])}</span> ' if d.get("namespace") else ""
    kind = f' <span class="muted">({_e(d["kind"])})</span>' if d.get("kind") and d["kind"] != "table" else ""
    return f'{ns}<code>{_e(d["name"])}</code>{kind}'


def _lineage(lin: dict) -> str:
    out = ["<table><tr><th>Key</th><th>Dataset</th></tr>"]
    out += [f"<tr><td><code>{_e(k)}</code></td><td>{_dataset(d)}</td></tr>" for k, d in lin.get("datasets", {}).items()]
    out.append("</table>")
    for p in lin.get("processes", []):
        stmt = f' · statement {p["statement"]}' if "statement" in p else ""
        out.append(f'<h3>{_e(p.get("kind", "process"))} <code>{_e(p["id"])}</code>{_e(stmt)}</h3>'
                   f'<p>Reads {", ".join(f"<code>{_e(x)}</code>" for x in p.get("reads", [])) or "nothing"}; '
                   f'writes {", ".join(f"<code>{_e(x)}</code>" for x in p.get("writes", [])) or "nothing"}.</p>')
        if p.get("columns"):
            out.append("<table><tr><th>Target column</th><th>From</th><th>Transform</th><th>Required</th></tr>")
            for e in p["columns"]:
                req = e.get("required", not e.get("transform", "direct/").startswith("indirect"))
                out.append(f'<tr><td><code>{_e(e["to"])}</code></td><td>{", ".join(f"<code>{_e(x)}</code>" for x in e["from"])}</td>'
                           f'<td>{_e(e.get("transform", ""))}</td><td class="{"yes" if req else "muted"}">{"yes" if req else "optional"}</td></tr>')
            out.append("</table>")
    return "\n".join(out)


def _results_for(c: Case, results: list[dict]) -> str:
    rows, details = [], []
    for r in results:
        for key, u in sorted(r["units"].items()):
            if key != c.id and not key.startswith(c.id + "#"):
                continue
            unit = key.partition("#")[2] or "–"
            types = u.get("types")
            lex = u.get("lexical")
            rows.append(f'<tr><td>{_e(r["runner"])}</td><td>{_e(unit)}</td>'
                        f'<td class="{"yes" if u["ok"] else "err"}">{"yes" if u["ok"] else "no"}</td>{_unit_f1(u, "split")}'
                        f'<td class="n">{f"{types[0]}/{types[1]}" if types else "–"}</td>'
                        f'<td class="n">{f"{lex[0]}/{lex[1]}" if lex else "–"}</td>{_unit_f1(u, "tables")}{_unit_f1(u, "columns")}'
                        f'<td class="err">{_e(u.get("error", ""))[:300]}</td></tr>')
            miss = []
            for layer in ("split", "tables", "columns"):
                for k, label in (("missed", "missed"), ("extra", "extra")):
                    for item in (u.get(layer) or {}).get(k, []):
                        miss.append(f"<tr><td>{layer}</td><td>{label}</td><td><code>{_e(item)}</code></td></tr>")
            if miss:
                details.append(f'<details><summary>{_e(r["runner"])}{" · " + _e(unit) if unit != "–" else ""}: '
                               f'{len(miss)} miss(es) or extra(s)</summary><table><tr><th>Layer</th><th></th><th>Item</th></tr>'
                               + "".join(miss) + "</table></details>")
    if not rows:
        return '<p class="muted">No bench results for this case.</p>'
    return ('<table><tr><th>Runner</th><th>Unit</th><th>Parsed</th><th class="n">L1 split</th><th class="n">L1 types</th>'
            '<th class="n">L2 tokens</th><th class="n">L3 tables</th><th class="n">L4 columns</th><th>Error</th></tr>'
            + "".join(rows) + "</table>" + "".join(details))


def page_case(c: Case, results: list[dict]) -> str:
    m, p = c.manifest, c.manifest.get("provenance", {})
    ref = p.get("reference")
    if ref:  # a URL, or a path in this repository (e.g. a format guide's examples)
        url = ref if re.match(r"^[a-z]+://", ref) else f"{REPO}/tree/main/{ref.lstrip('/')}"
        ref = f'<a href="{_e(url)}">{_e(ref)}</a>'
    else:
        ref = "–"
    verified = "".join(f'<br>{_e(v.get("engine"))} {_e(v.get("version", ""))}, {_e(v.get("date", ""))}: '
                       f'{_e(", ".join(v.get("checks", [])))}' for v in p.get("verified", []) or [])
    feats = ", ".join(f'<a href="../coverage.html#f-{_e(f)}">{_e(f)}</a>' for f in c.features)
    issue = (f"{REPO}/issues/new?template=wrong-expectation.yml&title="
             + quote(f"Wrong expectation: {c.id}"))
    body = [f"<h1>{_e(m.get('title', c.id))}</h1>",
            (f'<p><code>{_e(c.id)}</code> · <a href="{REPO}/tree/main/corpus/{_e(c.id)}">source files</a> · '
             f'<a href="{_e(issue)}">report a wrong expectation</a></p>'),
            '<dl class="meta">',
            f"<dt>{'Dialect' if c.dialect else 'ETL tool'}</dt><dd>{_dialect_or_tool(c, '../')}</dd>",
            f"<dt>Tier</dt><dd>{_e(c.tier)}</dd><dt>Features</dt><dd>{feats}</dd>"]
    if m.get("scenario"):
        body.append(f"<dt>Scenario</dt><dd>{_e(m['scenario'])}</dd>")
    body += [f"<dt>Trust</dt><dd>{_badge(trust(c))}{verified}</dd>",
             f"<dt>Origin</dt><dd>{_e(p.get('origin', ''))}</dd><dt>Reference</dt><dd>{ref}</dd>", "</dl>"]
    if m.get("notes"):
        body.append(f"<p>{_e(m['notes'])}</p>")
    if c.kind == "sql":
        body += ["<h2>Input</h2>", _code(c.sql())]
        stmts = c.statements()
        if stmts:
            body.append('<h2>Expected statements (L1)</h2><table><tr><th class="n">#</th><th>Span</th><th>Type</th><th>Statement</th></tr>')
            for i, s in enumerate(stmts):
                st = " ".join(s["text"].split())
                body.append(f'<tr><td class="n">{i}</td><td>{_e(_span(s))}</td><td><code>{_e(s["type"])}</code></td>'
                            f'<td><code>{_e(st[:220] + ("..." if len(st) > 220 else ""))}</code></td></tr>')
            body.append("</table>")
        lex = (c.load("lexical") or {}).get("checks", [])
        if lex:
            body.append("<h2>Token checks (L2)</h2><table><tr><th>At</th><th>Text</th><th>Class</th></tr>"
                        + "".join(f'<tr><td>{_e(x["at"])}</td><td><code>{_e(x["text"])}</code></td><td>{_e(x["class"])}</td></tr>' for x in lex)
                        + "</table>")
    else:
        body.append("<h2>Input files</h2>")
        for f in sorted(p for p in c.input_path.rglob("*") if p.is_file()):
            rel = f.relative_to(c.dir).as_posix()
            try:
                text = f.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                body.append(f"<p><code>{_e(rel)}</code> (binary)</p>")
                continue
            body.append(f"<details><summary><code>{_e(rel)}</code> · {len(text.splitlines())} lines</summary>{_code(text)}</details>")
        frags = c.fragments()
        if frags:
            body.append("<h2>Embedded SQL</h2>")
            for fr in frags:
                head = " · ".join(_e(x) for x in (fr.get("role"), fr.get("dialect"), fr.get("process") and f'process {fr["process"]}') if x)
                body.append(f'<h3><code>{_e(fr["id"])}</code> <span class="muted">{head}</span></h3>')
                body.append(_code(fr.get("text") or "") if fr.get("text") else f'<p class="err">{_e(fr.get("error", "not resolved"))}</p>')
    lin = c.load("lineage")
    if lin and c.level != "none":
        body += [f"<h2>Expected lineage ({'L3 and L4' if c.level == 'column' else 'L3'})</h2>", _lineage(lin)]
    body += ["<h2>How each parser did</h2>", _results_for(c, results)]
    return _page(m.get("title", c.id), "\n".join(body), depth=1, on="cases")


def page_review(cs: list[Case]) -> str:
    queue = [c for c in cs if trust(c) == "unreviewed"]
    by = defaultdict(list)
    for c in queue:
        by[c.dialect or c.tool].append(c)
    body = [f"""<h1>Review queue</h1>
<p>A benchmark is only as good as its answers. Before ETLAtlas 1.0 every case will either have run on the real
engine (recorded under <code>provenance.verified</code>) or have been reviewed by a maintainer. These
{len(queue)} of {len(cs)} cases are neither yet.</p>
<p>You can help: check a case against the engine or the vendor's documentation and
<a href="{REPO}/issues/new/choose">open an issue</a> with what you found.</p>"""]
    for k in sorted(by):
        lst = by[k]
        body.append(f"<h2>{_dialect_or_tool(lst[0])} <span class='muted'>({len(lst)})</span></h2><table>"
                    "<tr><th>Case</th><th>Tier</th><th>Origin</th></tr>")
        body += [f'<tr><td><a href="cases/{case_file(c)}">{_e(c.id)}</a> <span class="muted">{_e(c.manifest.get("title", ""))}</span></td>'
                 f'<td>{_e(c.tier)}</td><td>{_e(c.manifest.get("provenance", {}).get("origin", ""))}</td></tr>' for c in lst]
        body.append("</table>")
    return _page("Review queue", "\n".join(body), on="review")


COPY_JS = """document.addEventListener("click", e => {
  const b = e.target.closest("button.copy"); if (!b) return;
  const t = document.getElementById(b.dataset.copy), done = () => { b.textContent = "Copied"; setTimeout(() => b.textContent = "Copy Markdown", 1500); };
  const fallback = () => { t.hidden = false; t.select(); document.execCommand("copy"); t.hidden = true; done(); };
  navigator.clipboard ? navigator.clipboard.writeText(t.value).then(done, fallback) : fallback();
});"""
MAX_CARDS = TOP_PER_PROJECT   # drafts shown per project; the rest go to the project's own page, marked lower priority


def _card(d, up: dict, checks: dict, up_dir: str = "") -> str:
    from .issues import md_html, newer
    p = up["projects"][d.project]
    sid = re.sub(r"[^A-Za-z0-9_-]", "-", d.id)
    tier = d.tier.replace(" ", "-")
    meta = [f'<span class="badge {tier}">{_e(d.tier)}</span>', f'<span class="badge">{_e(d.kind)}</span>']
    if d.priority == "lower":
        meta.append('<span class="badge">lower priority</span>')
    meta += [
            f'{len(d.cases)} case{"s" if len(d.cases) != 1 else ""}', f'<code>{_e(d.dialect)}</code>',
            f'{_e(d.runner)} <code>{_e(d.version)}</code>']
    notes = []
    if newer(checks.get("latest", {}).get(d.project), d.version):
        notes.append(f'<p class="warn">Benchmarked on {_e(d.version)}; the latest release is {_e(checks["latest"][d.project])}. '
                     "Re-run the repro on it before filing.</p>")
    dups = checks.get("duplicates", {}).get(d.id, [])
    if dups:
        notes.append("<p>Possible duplicate: " + ", ".join(
            f'<a href="{_e(x["url"])}" title="{_e(x["title"])}" rel="noopener">{_e(x["repo"])}#{x["number"]}</a>' for x in dups) + "</p>")
    if d.state == "filed":
        act = f'<span class="badge filed">filed</span> <a href="{_e(d.filed_url)}" rel="noopener">{_e(d.filed_url)}</a>'
    else:
        act = ""
        if d.url:
            act = f'<a class="btn" href="{_e(d.url)}" target="_blank" rel="noopener">Open on GitHub</a>'
        elif d.link:
            act = f'<a class="btn" href="{_e(d.link)}" target="_blank" rel="noopener">Open on GitHub (title only)</a>'
        act += f' <button class="btn copy" type="button" data-copy="md-{sid}">Copy Markdown</button>'
        if d.note:
            act += f' <span class="muted">{_e(d.note[0].upper() + d.note[1:])}.</span>'
    affected = ", ".join(f'<a href="{up_dir}cases/{_e(c.replace("/", "."))}.html">{_e(c.split("/", 2)[-1])}</a>'
                         for c in d.cases[:8]) + (f" and {len(d.cases) - 8} more" if len(d.cases) > 8 else "")
    return (f'<article class="card" id="{sid}"><h3>{_e(d.title)}</h3><p>{" · ".join(meta)}</p>{"".join(notes)}'
            f'<div class="actions">{act}</div><p class="muted">Cases: {affected}</p>'
            f'<details><summary>Draft</summary><div class="draft">{md_html(d.body)}</div></details>'
            f'<textarea id="md-{sid}" readonly hidden>{_e(d.body)}</textarea></article>')


def _project_head(k: str, pr: dict, lst: list, level: str = "h2") -> str:
    repo = (f'<a href="https://github.com/{_e(pr["repo"])}" rel="noopener">{_e(pr["repo"])}</a>' if pr.get("repo")
            else "upstream repository not known: copy only")
    return (f'<{level} id="p-{_e(k)}">{_e(pr["name"])}{" (" + _e(pr["label"]) + ")" if pr.get("label") else ""} '
            f'<span class="muted">{repo} · {len(lst)} draft{"s" if len(lst) != 1 else ""}, '
            f'{len({c for d in lst for c in d.cases})} cases</span></{level}>')


def pages_issues(results: list[dict], checks: dict | None = None) -> dict[str, str]:
    """issues.html, plus issues/<project>.html for the drafts of a project beyond the first MAX_CARDS."""
    from .issues import by_project, load_probes, load_upstreams, make_report
    up, checks = load_upstreams(), checks or {}
    rep = make_report(results, up=up, probes=load_probes() if in_checkout() else {}) if up["runners"] and results else None
    body = [f"""<h1>Issues</h1>
<p class="lede">Where the benchmarked parsers fail the corpus, written up as issue drafts for their own repositories.
Nothing is filed automatically: a person reads a draft, opens it on GitHub or copies the Markdown, and files it.</p>
<p><b>ready</b>: every affected case has run on the real engine or was reviewed by a maintainer, so the expected result is firm.
<b>needs a look</b>: at least one case was checked against vendor documentation by an AI review only; confirm it before filing.
Failures caused by our adapters, and dialects a tool does not support, are left out
(<a href="{REPO}/blob/main/docs/upstream-issues.md">how drafts are made</a>).</p>"""]
    if rep is None:
        body.append('<p class="muted">No drafts: no bench results, or no upstream map, were found when this site was built.</p>')
        return {"issues.html": _page("Issues", "\n".join(body), on="issues")}
    vis = by_project(rep.drafts)
    pages = {}
    if not checks.get("searched"):
        body.append('<p class="muted">Possible duplicates were not searched for in this build.</p>')
    body.append(f'<p>{sum(len(v) for v in vis.values())} drafts for {len(vis)} projects: '
                + ", ".join(f'<a href="#p-{_e(k)}">{_e(up["projects"][k]["name"])}</a> ({len(v)})' for k, v in vis.items()) + ".</p>")
    for k, lst in vis.items():
        pr = up["projects"][k]
        body.append(_project_head(k, pr, lst))
        body += [_card(d, up, checks) for d in lst[:MAX_CARDS]]
        if len(lst) > MAX_CARDS:
            rest = lst[MAX_CARDS:]
            body.append(f'<p><a href="issues/{_e(k)}.html">{len(rest)} more draft{"s" if len(rest) != 1 else ""} for {_e(pr["name"])}</a>'
                        " (lower priority: fewer cases affected, or a case that is not yet verified)</p>")
            pages[f"issues/{k}.html"] = _page(f"Issues: {pr['name']}", f'<p><a href="../issues.html#p-{_e(k)}">All projects</a></p>'
                                              + _project_head(k, pr, rest, "h1") + "".join(_card(d, up, checks, "../") for d in rest)
                                              + f"<script>{COPY_JS}</script>", depth=1, on="issues")
    if rep.fixed:
        body.append("<h2>Appear fixed</h2><ul>" + "".join(
            f'<li><a href="{_e(f["url"])}" rel="noopener">{_e(f["url"])}</a>: {_e(f["id"])} appears fixed in {_e(f["runner"])} {_e(f["fixed_in"])}</li>'
            for f in rep.fixed) + "</ul>")
    body.append(f"<script>{COPY_JS}</script>")
    return {"issues.html": _page("Issues", "\n".join(body), on="issues"), **pages}


# ---------------------------------------------------------------- build

_HREF = re.compile(r'(?:href|src)="([^"]+)"')


def broken_links(out: Path) -> list[str]:
    bad = []
    for page in out.rglob("*.html"):
        for h in _HREF.findall(page.read_text(encoding="utf-8")):
            if re.match(r"^[a-z]+:|^#|^//", h):
                continue
            target = (page.parent / h.split("#")[0]).resolve()
            if not target.exists():
                bad.append(f"{page.relative_to(out).as_posix()}: {h}")
    return bad


def build(out: Path, results_dir: Path | None = None, checks_path: Path | None = None) -> int:
    if results_dir is None and in_checkout():
        results_dir = root() / "bench" / "results"
    cs, results = cases(), load_results(results_dir)
    (out / "cases").mkdir(parents=True, exist_ok=True)
    (out / "issues").mkdir(exist_ok=True)
    pages = {"index.html": page_index(cs, results), "coverage.html": page_coverage(cs),
             "review.html": page_review(cs), "cases/index.html": page_cases(cs),
             **pages_issues(results, load_checks(checks_path))}
    pages.update({f"cases/{case_file(c)}": page_case(c, results) for c in cs})
    for rel, text in pages.items():
        (out / rel).write_text(text, encoding="utf-8")
    (out / "site.css").write_text(CSS.lstrip(), encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    if bad := broken_links(out):
        raise RuntimeError("broken links in the generated site:\n  " + "\n  ".join(bad))
    return len(pages)
