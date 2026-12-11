"""etlatlas review: scripted input against a temporary copy of a case."""
import re
import shutil

import pytest

from etlatlas import review
from etlatlas.core import cases, load_case, root, trust_status


def _copy(tmp_path, cid):
    dst = tmp_path / "case"
    shutil.copytree(root() / "corpus" / cid, dst)
    return load_case(dst)


def _keys(*answers):
    it = iter(answers)
    return lambda prompt="": next(it)


@pytest.fixture
def case(tmp_path):
    # Every case may be trusted, so copy an AI-reviewed SQL case and reset its provenance to unreviewed.
    c = next(c for c in cases() if c.kind == "sql" and trust_status(c) == "ai-reviewed")
    c = _copy(tmp_path, c.id)
    f = c.dir / "case.yaml"
    f.write_bytes(re.sub(rb"(?m)^provenance:[^\r\n]*", b"provenance: {origin: authored, author: Claude, reviewed: false}",
                         f.read_bytes(), count=1))
    return load_case(c.dir)


def test_approve_writes_fields_and_trust_becomes_reviewed(case, tmp_path):
    before = (case.dir / "case.yaml").read_text(encoding="utf-8")
    assert trust_status(case) == "unreviewed"
    t = review.run([case], "Ada Maintainer", input_fn=_keys("a"), out=open(tmp_path / "o.txt", "w"), today="2026-12-11")
    assert t["approved"] == 1
    c = load_case(case.dir)
    p = c.manifest["provenance"]
    assert (p["reviewed"], p["reviewed_by"], p["reviewed_on"]) == (True, "Ada Maintainer", "2026-12-11")
    assert trust_status(c) == "reviewed"
    after = (case.dir / "case.yaml").read_text(encoding="utf-8")
    # minimal edit: only the provenance line changed
    changed = [(x, y) for x, y in zip(before.splitlines(), after.splitlines()) if x != y]
    assert len(changed) == 1 and changed[0][0].startswith("provenance:")
    # approving again does not duplicate the fields
    review.approve(c, "Bo", "2026-12-12")
    assert (case.dir / "case.yaml").read_text(encoding="utf-8").count("reviewed_by") == 1
    assert load_case(case.dir).manifest["provenance"]["reviewed_by"] == "Bo"


def test_flag_writes_note_and_prints_gh_command(case, tmp_path):
    flags, out = tmp_path / "out" / "review-flags.md", tmp_path / "o.txt"
    before = (case.dir / "case.yaml").read_bytes()
    with open(out, "w") as f:
        t = review.run([case], "Ada", input_fn=_keys("f", "split ends one line early"), out=f, today="2026-12-11", flags=flags)
    assert t["flagged"] == 1
    text = flags.read_text(encoding="utf-8")
    assert case.id in text and "Ada" in text and "2026-12-11" in text and "split ends one line early" in text
    assert "gh issue create" in out.read_text() and "Wrong expectation" in out.read_text()
    assert (case.dir / "case.yaml").read_bytes() == before and trust_status(load_case(case.dir)) == "unreviewed"


def test_skip_and_quit_change_nothing(case, tmp_path):
    before = {p: p.read_bytes() for p in case.dir.rglob("*") if p.is_file()}
    with open(tmp_path / "o.txt", "w") as f:
        assert review.run([case], "Ada", input_fn=_keys("s"), out=f)["skipped"] == 1
        review.run([case], "Ada", input_fn=_keys("x", "q"), out=f)
    assert before == {p: p.read_bytes() for p in case.dir.rglob("*") if p.is_file()}


def test_render_shows_the_expected_answers(case):
    text = review.render(case, "1/1")
    for want in ("Expected statement split", "Input", case.id, "trust: unreviewed"):
        assert want in text


def test_render_etl_case_shows_fragments_and_edges():
    c = next(c for c in cases(kind="etl") if c.load("lineage") and c.fragments())
    text = review.render(c)
    assert "Fragment" in text and "Expected table lineage" in text and "reads :" in text


def test_default_queue_is_unreviewed_and_list(case, capsys):
    q = review.queue()  # may be empty once every case is trusted
    assert all(trust_status(c) == "unreviewed" for c in q)
    review.list_queue([case])
    out = capsys.readouterr().out.splitlines()
    assert out[0].count("\t") == 2 and out[0].endswith("unreviewed")


def test_ai_approve_records_its_own_trust_level(case):
    before = (case.dir / "case.yaml").read_text(encoding="utf-8")
    src = ["https://docs.snowflake.com/en/sql-reference/sql/merge", "https://example.com/a?b={c}"]
    review.ai_approve(case, "Claude Sonnet 5.5", src, 'checked "split" and {edges}', "2026-12-11")
    c = load_case(case.dir)
    p = c.manifest["provenance"]
    assert p["ai_reviewed"] == {"reviewer": "Claude Sonnet 5.5", "date": "2026-12-11", "sources": src,
                                "notes": 'checked "split" and {edges}'}
    assert p["reviewed"] is False and trust_status(c) == "ai-reviewed"
    after = (case.dir / "case.yaml").read_text(encoding="utf-8")
    changed = [(x, y) for x, y in zip(before.splitlines(), after.splitlines()) if x != y]
    assert len(changed) == 1 and changed[0][0].startswith("provenance:")
    # a second AI review replaces the first; a maintainer's review then outranks it
    review.ai_approve(c, "Claude Sonnet 5.5", src[:1], on="2026-12-12")
    assert (case.dir / "case.yaml").read_text(encoding="utf-8").count("ai_reviewed") == 1
    assert load_case(case.dir).manifest["provenance"]["ai_reviewed"]["date"] == "2026-12-12"
    review.approve(load_case(case.dir), "Ada", "2026-12-13")
    assert trust_status(load_case(case.dir)) == "reviewed"
    with pytest.raises(ValueError):
        review.ai_approve(c, "Claude", [])
