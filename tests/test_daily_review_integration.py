"""An editor still receives every claim and can address every editable sentence."""
import json

import pytest

from quantpact import daily_article as a, daily_composition as c
from quantpact.daily_host import _prompt
from quantpact.daily_review_pack import unpack
from test_daily_article import _editor_policy
from daily_support import COPY
from test_daily_images import _edition
from test_daily_story import proof


@pytest.mark.parametrize("recipe", c._PLANS)
def test_review_wire_retains_verified_facts_and_displayed_citations(tmp_path, recipe):
    e = _edition(recipe)[1] if recipe == "board_rank" else proof(recipe)
    p = c.parse_prose(COPY)
    article = c.compose(e, c.editorial_outline(e), p)
    material = a.critique_material(article, e, _editor_policy(tmp_path, e.issue.account_alias))
    material["editable"] = c.editable(e, p)
    original = json.dumps(material, ensure_ascii=False, separators=(",", ":"))
    raw = _prompt("critique", material).rsplit("\n", 1)[1]
    assert json.loads(original) == material
    wire = json.loads(raw)
    assert wire["facts"]["tables"] and len(raw) < len(original)
    recovered = unpack(wire)
    assert recovered.pop("series_count") == {k: len(v) for k, v in material["plots"].items()}
    assert recovered == material
    refs = a.reference_texts(e)
    used = {key for _, s in a._fields(article) for key in a.TOKEN.findall(s)}
    assert material["references"] == {k: refs[k] for k in used}
    assert len(used) < len(refs)
    assert material["fields"] == {k: a.resolve_text(s, e) for k, s in a._fields(article)}
    for chart in article.chart_specs:
        if chart.series_ids[0] in ("first_half_comparison", "ma_and_daily", "board_up_shares"):
            assert "斜线左为分子、右为分母" in recovered["display"]["geometry"][chart.id]
    assert all("source" not in row for row in recovered["facts"])
    assert not any(key in raw for key in ("source_digest", "batch_digest", "account_alias", str(tmp_path)))


def test_unresolved_local_issue_blocks_false_clear_without_duplicate_objections(tmp_path):
    e = proof("ma20_breadth")
    outline = c.editorial_outline(e)
    policy = _editor_policy(tmp_path, e.issue.account_alias)
    p = c.parse_prose(COPY)
    article = c.compose(e, outline, p)
    bad = article.model_copy(update={"summary": "缺历史者无法站上，扣去已站上者时其家数原样留在余下样本，改变的只是占比分母。"})
    # The faulty wording must reach independent review, so the reviewer can offer a correction.
    assert a.critique_material(bad, e, policy)["fields"]["summary"] == bad.summary
    def review(draft, *issues):
        report = a.Critique(copy_digest=a.copy_digest(draft), reviewed=tuple(b.block_id for b in draft.blocks),
                            objections=tuple(issues))
        return [(f.block_id, f.sentence, f.code)
                for f in a.review(outline, draft, e, policy, report, isolated=True)]

    issue = a.Objection(block_id="summary", sentence=1, code="scope")
    other = a.Objection(block_id="title", sentence=1, code="unsupported")
    assert review(bad) == [("summary", 1, "scope")]
    assert review(bad, other, issue) == [("title", 1, "unsupported"), ("summary", 1, "scope")]
    assert review(bad, other) == [("title", 1, "unsupported"), ("summary", 1, "scope")]
    with pytest.raises(ValueError):
        a.require_article(bad, e, policy)
    assert not review(article)
    assert a.require_article(article, e, policy) == article
    from quantpact.daily_policy import OperatorSettings
    OperatorSettings(policy.root).revoke("public_charts")
    unresolved = a.review(outline, bad, e, policy, None)
    assert {f.code for f in unresolved} >= {"public_charts", "manual", "scope"}


def test_fact_checks_include_titles_and_unique_cover_text(tmp_path):
    e = proof("ma20_breadth")
    p = _editor_policy(tmp_path, e.issue.account_alias)
    bad = c.compose(e, c.editorial_outline(e), c.parse_prose(COPY | {"title": "历史不足者一律算作未站上"}))
    with pytest.raises(ValueError):
        a.require_article(bad, e, p)
    assert [f.block_id for f in a._consistency_findings(bad, e)] == ["title"]
    cover = bad.cover.model_copy(update={"title": "缺历史者无法站上"})
    assert [f.block_id for f in a._consistency_findings(bad.model_copy(update={"cover": cover}), e)] == [
        "title", "cover.title"]
