"""Adjudication notes describe what readers can verify and never issue a verdict."""

from copy import deepcopy

import pytest

from evaluations.r29.run import PLAN
from quantpact import daily_article as article, daily_composition as writing, daily_images as art
from quantpact.daily_dispute import guidance, witnesses
from quantpact.daily_proof import verify
from test_daily_proof import frozen
from test_daily_study_flow import draft


def _inputs(key):
    proof = frozen(key)
    doc = writing.compose(proof, writing.editorial_outline(proof), draft())
    return proof, article._review_content(doc, proof) | {"verification": verify(proof)}


@pytest.mark.parametrize("case", PLAN["normal"], ids=lambda case: case["id"])
def test_png_witnesses_use_actual_plot_order_and_preserve_the_record(case):
    e, material = _inputs(case["id"])
    before = deepcopy(material)
    notes = witnesses(material)
    assert material == before
    assert list(notes) == material["blocks"]
    facts = {f.id: f for f in e.facts}
    for role, entry in zip(material["blocks"], material["evidence_index"], strict=True):
        series = material["plots"][role]
        key = series[0]
        rows = [facts[k] for k in material["charts"][key]]
        note = notes[role]
        assert note["period"] == art._period(key, rows, e)
        assert note["note"] == art._NOTES.get(key, art._MA_NOTE)
        assert note["title"] == material["fields"][f"chart.{role}.title"]
        assert note["boundary"] == entry["boundary"]
        assert set(note) == {"title", "period", "axes", "note", "boundary"}
        assert all(facts[material["charts"][s][-1]].unit in note["axes"][i]
                   for i, s in enumerate(series))


def test_distinguish_axes_and_do_not_use_caption_as_a_title_qualifier():
    _, m = _inputs("V2")
    notes = witnesses(m)
    assert notes["observation"]["axes"] == ["逐日成交额 / 亿元", "逐日上涨占比 / %"]
    assert notes["comparison"]["axes"] == ["共同样本成交额 / 亿元", "共同样本上涨占比 / %"]
    assert notes["context"]["period"] == "2025-03-24 至 2025-04-18"
    m["fields"]["chart.observation.caption"] = "另加的限制条件"
    assert witnesses(m) == notes
    m["fields"]["chart.observation.title"] = "超出图示范围的表述"
    assert witnesses(m)["observation"]["title"] == "超出图示范围的表述"


def test_gap_at_left_edge_cannot_move_start_forward_or_infer_zero():
    e, m = _inputs("T1")
    count = next(f for f in e.facts if f.id == "common_count")
    assert article.fact_text(count) in witnesses(m)["comparison"]["axes"][0]
    first = m["charts"]["historical_net"][0]
    m["facts"] = [f for f in m["facts"] if f["id"] != first]
    assert witnesses(m)["context"]["period"] is None


def test_unknown_or_mismatched_series_does_not_get_a_plausible_label():
    _, m = _inputs("S1")
    m["plots"]["context"] = ["new_series"]
    with pytest.raises(ValueError):
        witnesses(m)
    m["plots"]["context"] = ["breadth_range"]
    next(f for f in m["facts"] if f["id"] == m["charts"]["breadth_range"][0])["unit"] = "只"
    with pytest.raises(ValueError):
        witnesses(m)


def test_all_desks_check_even_fixed_fields_and_require_evidence():
    for desk in ("facts", "editor", "ruling"):
        rule = guidance(desk)
        assert all(word in rule for word in ("全部字段", "固定句", "反例", "试删", "图题", "verification"))
    assert len({guidance(d) for d in ("facts", "editor", "ruling")}) == 3
