"""`etlatlas review`: step through corpus cases in the terminal and approve or flag them by hand.

Only the maintainer approves, by running this tool. Approving edits `provenance` in case.yaml in place and
touches nothing else; flagging appends to a notes file under out/ (not committed).
"""
from __future__ import annotations

import datetime
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

from .core import Case, cases, in_checkout, root, trust_status

REPO = "https://github.com/clouddwau/ETLAtlas"
_PROV = re.compile(r"^(provenance:\s*)\{(.*)\}[ \t]*$", re.M)
_REV = re.compile(r"reviewed:\s*(true|false)")
_EXTRA = re.compile(r",\s*reviewed_(?:by|on):\s*(?:\"[^\"]*\"|'[^']*'|[^,}]*)")


def default_reviewer() -> str:
    try:
        r = subprocess.run(["git", "config", "user.name"], capture_output=True, text=True, timeout=10)
        return r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def queue(ids=None, dialect=None, tool=None, include_all=False) -> list[Case]:
    cs = cases(dialect=dialect, tool=tool, ids=list(ids) if ids else None)
    return cs if (include_all or ids) else [c for c in cs if trust_status(c) == "unreviewed"]


# ---- the edit ------------------------------------------------------------------------------------------------

def _q(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def approve(c: Case, reviewer: str, on: str | None = None) -> None:
    """Set provenance.reviewed: true, reviewed_by and reviewed_on in case.yaml, keeping every other byte.
    Needs the flow-style one-line `provenance: {...}` that every corpus case uses."""
    path = c.dir / "case.yaml"
    raw = path.read_bytes().decode("utf-8")
    m = _PROV.search(raw)
    if not m:
        raise ValueError(f"{c.id}: provenance is not a one-line `provenance: {{...}}` mapping; edit case.yaml by hand")
    body = _EXTRA.sub("", m.group(2))
    stamp = f"reviewed: true, reviewed_by: {_q(reviewer)}, reviewed_on: {_q(on or datetime.date.today().isoformat())}"
    if _REV.search(body):
        body = _REV.sub(stamp, body, count=1)
    else:
        body = f"{body.rstrip()}, {stamp}"
    path.write_bytes((raw[:m.start()] + f"{m.group(1)}{{{body}}}" + raw[m.end():]).encode("utf-8"))


_AI = re.compile(r",?\s*ai_reviewed:\s*\{(?:\"(?:[^\"\\]|\\.)*\"|[^{}\"])*\}")


def ai_approve(c: Case, reviewer: str, sources: list[str], notes: str | None = None, on: str | None = None) -> None:
    """Record an independent AI review as provenance.ai_reviewed in case.yaml, replacing an earlier one and keeping
    every other byte. It never sets `reviewed`, which stays a maintainer's."""
    if not reviewer or not sources:
        raise ValueError("an AI review needs a reviewer and at least one source")
    path = c.dir / "case.yaml"
    raw = path.read_bytes().decode("utf-8")
    m = _PROV.search(raw)
    if not m:
        raise ValueError(f"{c.id}: provenance is not a one-line `provenance: {{...}}` mapping; edit case.yaml by hand")
    body = _AI.sub("", m.group(2)).rstrip()
    stamp = (f"ai_reviewed: {{reviewer: {_q(reviewer)}, date: {_q(on or datetime.date.today().isoformat())}, "
             f"sources: [{', '.join(_q(s) for s in sources)}]" + (f", notes: {_q(notes)}" if notes else "") + "}")
    path.write_bytes((raw[:m.start()] + f"{m.group(1)}{{{body}, {stamp}}}" + raw[m.end():]).encode("utf-8"))


def flag_file() -> Path:
    return root() / "out" / "review-flags.md"


def flag(c: Case, reviewer: str, note: str, on: str | None = None, out: Path | None = None) -> str:
    """Append the note to review-flags.md and return a ready-to-paste `gh issue create` command."""
    on = on or datetime.date.today().isoformat()
    out = out or flag_file()
    out.parent.mkdir(parents=True, exist_ok=True)
    new = not out.exists()
    with out.open("a", encoding="utf-8", newline="\n") as f:
        if new:
            f.write("# Review flags\n")
        f.write(f"\n## {c.id}\n- reviewer: {reviewer}\n- date: {on}\n- note: {note}\n")
    body = f"Case: {c.id}\n\nWhat is wrong: {note}\n\nEvidence: (add the vendor documentation link or an engine run)\n"
    return (f"gh issue create --repo clouddwau/ETLAtlas --title {_sh('Wrong expectation: ' + c.id)} "
            f"--label expectation --body {_sh(body)}"
            f"  # template: .github/ISSUE_TEMPLATE/wrong-expectation.yml ({REPO}/issues/new?template=wrong-expectation.yml"
            f"&title={quote('Wrong expectation: ' + c.id)})")


def _sh(s: str) -> str:
    return '"' + s.replace("`", "``").replace('"', '`"').replace("\n", "`n") + '"'  # PowerShell double-quoted


# ---- the view ------------------------------------------------------------------------------------------------

def _numbered(text: str) -> list[str]:
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return [f"{i:>4} | {x}" for i, x in enumerate(lines, 1)]


def _span(s: dict) -> str:
    return f"lines {s['lines']}" if "lines" in s else f"{s.get('start')}-{s.get('end')}"


def _name(lin: dict, key: str) -> str:
    d = (lin.get("datasets") or {}).get(key, key)
    if isinstance(d, str):
        return d
    return f"{d.get('namespace', '')} {d['name']}".strip() if d.get("namespace") else d["name"]


def _col(lin: dict, ref: str) -> str:
    k, _, col = ref.partition(".")
    return f"{_name(lin, k)}.{col}" if k in (lin.get("datasets") or {}) else ref


def _clip(s: str, n: int = 100) -> str:
    s = " ".join(s.split())
    return s if len(s) <= n else s[:n - 3] + "..."


def render(c: Case, pos: str = "") -> str:
    m, p = c.manifest, c.manifest.get("provenance", {})
    out: list[str] = []
    h = lambda t: out.extend(["", f"--- {t} " + "-" * max(3, 74 - len(t))])  # noqa: E731
    out += ["=" * 78, f"{pos}  {c.id}".strip(), f"{m.get('title', '')}", "=" * 78,
            f"{'Dialect' if c.dialect else 'ETL tool'}: {c.dialect or c.tool}    tier: {c.tier}    level: {c.level}    "
            f"trust: {trust_status(c)}",
            f"Features: {', '.join(c.features)}"]
    if m.get("scenario"):
        out.append(f"Scenario: {m['scenario']}")
    if m.get("notes"):
        out += ["Notes: " + " ".join(str(m["notes"]).split())]
    prov = ", ".join(f"{k}={v}" for k, v in p.items() if k != "verified")
    out.append(f"Provenance: {prov}")
    for v in p.get("verified") or []:
        out.append(f"  verified: {v.get('engine')} {v.get('version', '')} {v.get('date', '')} {v.get('checks', [])}")
    if c.kind == "sql":
        h("Input")
        out += _numbered(c.sql())
        stmts = c.statements()
        if stmts:
            h("Expected statement split")
            for i, s in enumerate(stmts):
                out.append(f"[{i}] {_span(s):<12} {s['type']:<16} {_clip(s['text'], 70)}")
        checks = (c.load("lexical") or {}).get("checks", [])
        if checks:
            h("Lexical / token checks (line:col  text  class)")
            out += [f"{x['at']:>8}  {x['text']!r:<24} {x['class']}" for x in checks]
    else:
        h("Input files")
        for f in sorted(x for x in c.input_path.rglob("*") if x.is_file()):
            out.append(f"{f.relative_to(c.dir).as_posix()}")
        for fr in c.fragments():
            h(f"Fragment {fr['id']}: {fr.get('role', '')} {fr.get('dialect', '')} process {fr.get('process', '')}")
            out.append(f"from {fr.get('file')}  at  {fr.get('locator') or '(whole file)'}")
            out += _numbered(fr["text"]) if fr.get("text") else [fr.get("error", "(no extracted SQL)")]
            sp = (fr.get("split") or {}).get("statements")
            for i, s in enumerate(sp or []):
                out.append(f"  split [{i}] {_span(s):<12} {s['type']}")
    lin = c.load("lineage")
    if lin and c.level != "none":
        h("Expected table lineage")
        for pr in lin.get("processes", []):
            st = f" (statement {pr['statement']})" if "statement" in pr else ""
            out.append(f"{pr.get('kind', 'process')} {pr['id']}{st}")
            out.append("  reads : " + (", ".join(_name(lin, r) for r in pr.get("reads", [])) or "-"))
            out.append("  writes: " + (", ".join(_name(lin, r) for r in pr.get("writes", [])) or "-"))
        edges = [(pr["id"], e) for pr in lin.get("processes", []) for e in pr.get("columns", [])]
        if edges:
            h("Expected column edges  (target <- sources  [kind])")
            for pid, e in edges:
                out.append(f"{pid}: {_col(lin, e['to'])} <- {', '.join(_col(lin, x) for x in e['from'])}"
                           f"  [{e.get('transform', 'direct/identity')}]")
    return "\n".join(out)


# ---- the loop ------------------------------------------------------------------------------------------------

def open_folder(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(path)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


def list_queue(cs: list[Case], file=None) -> None:
    file = file or sys.stdout
    for c in cs:
        print(f"{c.id}\t{c.dialect or c.tool}\t{trust_status(c)}", file=file)
    print(f"{len(cs)} case(s)", file=file)


def run(cs: list[Case], reviewer: str, *, input_fn=input, out=None, opener=open_folder, today: str | None = None,
        flags: Path | None = None) -> dict:
    out = out or sys.stdout
    say = lambda s="": print(s, file=out)  # noqa: E731
    tally = {"approved": 0, "flagged": 0, "skipped": 0}
    if not reviewer:
        say("No reviewer name: pass --reviewer or set git config user.name.")
        return tally
    for n, c in enumerate(cs, 1):
        say(render(c, f"{n}/{len(cs)}"))
        while True:
            try:
                key = input_fn(f"\n[{n}/{len(cs)}] (a)pprove  (f)lag  (s)kip  (o)pen folder  (q)uit > ").strip().lower()[:1]
            except EOFError:
                key = "q"
            if key == "a":
                try:
                    approve(c, reviewer, today)
                except ValueError as e:
                    say(str(e))
                    continue
                tally["approved"] += 1
                say(f"approved {c.id} as {reviewer}")
            elif key == "f":
                try:
                    note = input_fn("What is wrong (one line)? ").strip()
                except EOFError:
                    note = ""
                if not note:
                    say("no note, not flagged")
                    continue
                cmd = flag(c, reviewer, note, today, flags)
                tally["flagged"] += 1
                say(f"flagged {c.id}; note added to {flags or flag_file()}\nOpen an issue with:\n{cmd}")
            elif key == "s":
                tally["skipped"] += 1
            elif key == "o":
                try:
                    opener(c.dir)
                except Exception as e:  # noqa: BLE001
                    say(f"could not open {c.dir}: {e}")
                say(str(c.dir))
                continue
            elif key == "q":
                say(f"quit: {tally['approved']} approved, {tally['flagged']} flagged, {tally['skipped']} skipped")
                return tally
            else:
                say("a, f, s, o or q")
                continue
            break
    say(f"done: {tally['approved']} approved, {tally['flagged']} flagged, {tally['skipped']} skipped")
    return tally


def main(a) -> int:
    if not in_checkout():
        print("review edits case.yaml, so it needs a clone of the repository", file=sys.stderr)
        return 2
    if getattr(a, "ai_approve", False):
        if not a.case or not a.reviewer or not a.source:
            print("--ai-approve needs --case, --reviewer and at least one --source", file=sys.stderr)
            return 2
        for c in queue(a.case, include_all=True):
            ai_approve(c, a.reviewer, a.source, a.note)
            print(f"ai-reviewed {c.id}")
        return 0
    cs = queue(a.case, a.dialect, a.tool, a.all)
    if a.list:
        list_queue(cs)
        return 0
    if not cs:
        print("nothing to review")
        return 0
    run(cs, a.reviewer or default_reviewer())
    return 0
