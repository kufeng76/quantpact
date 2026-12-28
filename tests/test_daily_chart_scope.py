"""Read what was painted, including detached figures, in each new edition."""
from copy import deepcopy

import pytest

from quantpact import daily_article as article, daily_chart_scope as scope
from quantpact import daily_composition as writing, daily_images as art
from quantpact.daily_chart_facts import rows
from quantpact.daily_dispute import witnesses
from quantpact.daily_renew import renew
from quantpact.daily_render import _placements
from test_daily_proof import frozen, PLAN
from test_daily_study_flow import draft, joint
from evaluations.r29.run import batch


def _doc(e):
    return writing.compose(e, writing.editorial_outline(e), draft(), stable=True)


@pytest.mark.parametrize("case", [*PLAN["normal"], PLAN["auto"]], ids=lambda c: c["id"])
def test_new_titles_notes_and_all_scoped_replacements_render_and_replay(case, monkeypatch):
    e = joint(case.get("recipe", "breadth_streak"), batch(case)["days"])
    original = _doc(e)
    old = writing.compose(e, writing.editorial_outline(e), draft(), planned=True)
    assert not any(scope.active(c) for c in old.chart_specs)
    assert all("沪深" in c.title for c in original.chart_specs)
    targets = [(f"chart.{c.id}.{part}", n) for c in original.chart_specs
               for part, n in (("title", 1), ("caption", 1), ("caption", 2))]
    second = renew(e, original, targets)
    painted = []
    paint = art._Page.text

    def record(page, x, y, label, *args, **kwargs):
        painted.append(label)
        return paint(page, x, y, label, *args, **kwargs)

    monkeypatch.setattr(art._Page, "text", record)
    for doc in (original, second):
        assert writing.compose(e, writing.editorial_outline(e), draft(), source=doc) == doc
        body = article._review_content(doc, e)
        view, checked = rows(body, e), witnesses(body)
        assert rows(body) == view
        theme = art.ImageTheme(doc, e, True)
        mapping = {}
        for chart in doc.chart_specs:
            painted.clear()
            _, mapping[chart.id] = art._chart(chart, theme)
            note = view[chart.id]["note"]
            assert note == checked[chart.id]["note"] and note in mapping[chart.id]["alt"]
            assert chart.title in "".join(painted) and note in "".join(painted)
        assert all(len(group) == 1 for group in _placements(doc, mapping))
    assert witnesses(article._review_content(original, e))["observation"]["note"] == checked["observation"]["note"]


def test_auto_shows_both_date_ranges_inside_figure_and_detects_an_inconsistent_cut():
    e = joint("breadth_streak", batch(PLAN["auto"])["days"])
    doc = _doc(e)
    chart = doc.chart_specs[1]
    data = article._review_content(doc, e)
    note = rows(data, e)["comparison"]["note"]
    assert "前段  2025-03-18 至 2025-04-02。" in note
    assert "后段  2025-04-03 至 2025-04-18。" in note
    assert "严格过半" in note and "本段有效期数" in note
    facts = {f.id: f for f in e.facts}
    lines = {s.id: s.fact_ids for s in e.series}
    facts["first_half_share"] = facts["first_half_share"].model_copy(update={"as_of": "2025-04-01"})
    with pytest.raises(ValueError, match="分段"):
        scope.footer(chart, facts, lines)


@pytest.mark.parametrize("key", ["M3", "E1"])
def test_window_is_fixed_and_visible_without_the_body_and_mixing_versions_is_rejected(key):
    e = frozen(key)
    doc = _doc(e)
    chart, = [c for c in doc.chart_specs if c.series_ids == ("ma_and_daily",)]
    data = article._review_content(doc, e)
    note = witnesses(data)[chart.id]["note"]
    for expected in ("2025-03-24 至 2025-04-18", "20期", "未复权收盘价", "算术平均", "严格高于",
                     "合格家数", "当日记录所列前收盘价", "当日样本总家数"):
        assert expected in note
    stale = deepcopy(data)
    stale["fields"][f"chart.{chart.id}.title"] = "站上均线占比与当日上涨占比"
    with pytest.raises(ValueError):
        rows(stale, e)
    facts = {f.id: f for f in e.facts}
    facts["ma_share"] = facts["ma_share"].model_copy(update={"comparison": "2025-03-25"})
    with pytest.raises(ValueError, match="固定窗口"):
        scope.footer(chart, facts, {s.id: s.fact_ids for s in e.series})


@pytest.mark.parametrize("key,ending", [("V2", "0对，有行名但没有着色横条。"), ("V3", "1对。")])
def test_historical_pairs_dynamic_caption_does_not_repeat_the_zero_condition(key, ending):
    e = frozen(key)
    revised = renew(e, _doc(e), [("chart.context.caption", 1)])
    label = article.resolve_text(revised.chart_specs[-1].caption, e).partition("。")[0] + "。"
    assert label.endswith(ending)
