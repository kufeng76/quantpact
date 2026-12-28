"""The second chart must answer a question that the daily endpoints cannot answer."""
import json

import pytest

from quantpact import daily_article as article, daily_composition as writing, daily_flow as flow
from quantpact import daily_images as art
from quantpact.daily_chart_facts import rows
from quantpact.daily_checked_review import attach
from quantpact.daily_host import _prompt
from quantpact.daily_render import _placements
from quantpact.daily_renew import renew
from quantpact.daily_sentence import unpack
from test_daily_cross import joint
from test_daily_proof import frozen
from test_daily_story import A, B, C, D, DAYS
from test_daily_study_flow import draft


def _input(key):
    evidence = frozen(key)
    doc = writing.compose(evidence, writing.editorial_outline(evidence), draft(), planned=True)
    return evidence, doc, article._review_content(doc, evidence)


@pytest.mark.parametrize("key, counts", [("V1", "4402"), ("V2", "3034"), ("V3", "5005")])
def test_crossed_cells_and_zero_rows_reach_the_reader_and_each_reviewer(key, counts, monkeypatch):
    e, doc, body = _input(key)
    spec = doc.chart_specs[1]
    assert spec.kind == "ranking" and spec.series_ids == ("common_turnover", "common_breadth")
    assert flow.active(spec)
    attach(body, e)
    wire = unpack(json.loads(_prompt("critique", body).splitlines()[-1]))
    view = wire["rendered"]["comparison"]
    assert "panels" not in view and view == rows(body, e)["comparison"] == rows(body)["comparison"]
    assert view["period"] == "2025-04-17 至 2025-04-18"
    assert view["columns"] == wire["witnesses"]["comparison"]["axes"] == ["前期", "末期", "家数（只）"]
    assert view["common"] == "共同样本  10只"
    assert view["rows"] == [["收涨", "收涨", counts[0]], ["收涨", "未收涨", counts[1]],
                            ["未收涨", "收涨", counts[2]], ["未收涨", "未收涨", counts[3]]]
    if key == "V2":
        assert view["change"] == "末期成交总额较前期增加6.00%"
    labels = []
    original = art._Page.text

    def painted(self, x, y, label, *args, **kwargs):
        labels.append(label)
        return original(self, x, y, label, *args, **kwargs)

    monkeypatch.setattr(art._Page, "text", painted)
    _, mapping = art._chart(spec, art.ImageTheme(doc, e, True))
    assert set(flow.SUPPORT) <= mapping["facts"].keys()
    cells = iter(labels)
    assert all(v in cells for v in [view["period"], spec.title, view["common"], view["change"], *view["columns"]])
    for old, new, count in view["rows"]:
        assert old in cells and new in cells and count in cells
        assert f"前期{old}、末期{new}的有{count}只" in mapping["alt"]
    assert view["note"] in cells
    assert [len(group) for group in _placements(doc, art.image_map(doc, e, synthetic=True))] == [1, 1, 1]


def test_preserve_the_visual_question_when_revising_titles_and_captions():
    e, doc, body = _input("V2")
    changed = renew(e, doc, [("chart.comparison.title", 1), ("chart.comparison.caption", 1),
                             ("chart.comparison.caption", 2)])
    assert changed.chart_specs[1].title == flow.ALT_TITLE
    assert rows(article._review_content(changed, e), e) == rows(body, e)
    assert writing.compose(e, writing.editorial_outline(e, source=changed), draft(), source=changed) == changed
    assert art.image_map(changed, e, synthetic=True)["comparison"]["caption"] == flow.FOCUS + "。" + flow.ALT_READING


def test_matching_headcounts_do_not_imply_identical_lists_and_archive_is_never_reselected():
    e, doc, body = _input("V4")
    assert not flow.active(doc.chart_specs[1]) and len(rows(body, e)["comparison"]["panels"]) == 2
    assert [f.value for f in e.facts if f.id in ("entered", "exited")] == ["3", "3"]
    _, replacement, _ = _input("V2")
    with pytest.raises(ValueError):
        art.check_chart_specs(replacement.chart_specs, e)
    old = frozen("V2")
    historical = writing.compose(old, writing.editorial_outline(old), draft())
    assert not flow.active(historical.chart_specs[1])
    assert len(rows(article._review_content(historical, old), old)["comparison"]["panels"]) == 2


@pytest.mark.parametrize("prior, change", [(0, "无法计算增幅"), (7, "增加约14.29%"), (200000, "增加不到0.01%")])
def test_equal_rates_can_conceal_simultaneous_entry_and_exit(prior, change):
    days = {day: {code: [10 + int(code in ({A, B} if i < 2 else {A, C})), 10, prior + int(i == 2)]
                  for code in (A, B, C, D)} for i, day in enumerate(DAYS[:3])}
    e = joint("volume_breadth", days)
    f = {v.id: v for v in e.facts}
    assert f["common_prior_share"].value == f["common_up_share"].value
    view = flow.labels(f, {s.id: s.fact_ids for s in e.series})
    assert view["change"].endswith(change)
    assert [row[2] for row in view["rows"]] == ["1"] * 4


@pytest.mark.parametrize("key, field, value", [
    ("joint_loss", "value", "1"), ("joint_gain", "comparison", "2025-04-01"),
    ("joint_size", "as_of", "2025-04-17"), ("entered", "value", "1"),
    ("common_cash", "value", "106.000001"), ("joint_both", "unit", "对"),
])
def test_inconsistent_intersections_do_not_acquire_plausible_labels(key, field, value):
    e, _, body = _input("V2")
    next(row for row in body["facts"] if row["id"] == key)[field] = value
    with pytest.raises(ValueError):
        rows(body)
    with pytest.raises(ValueError):
        rows(body, e)
