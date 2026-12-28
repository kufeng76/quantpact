"""Display-specific evidence and chart navigation checks for the new layout."""
import pytest

from quantpact import daily_images as images
from quantpact.daily_article import resolve_text
from quantpact.daily_layout import references
from test_daily_layout import _issue
from test_daily_layout_versions import generate
from test_daily_story import DAYS, streak


def test_common_chart_locates_the_pair_even_if_daily_axis_omits_prior_date(monkeypatch):
    e = _issue("volume_breadth")
    _, article = generate(e)
    daily, common, _ = article.chart_specs
    labels = []
    original = images._Page.text

    def capture(page, x, y, label, *args, **kwargs):
        labels.append(label)
        return original(page, x, y, label, *args, **kwargs)

    monkeypatch.setattr(images._Page, "text", capture)
    theme = images.ImageTheme(article, e, synthetic=True)
    images.draw_chart(daily, e, theme)
    assert "01/20" in labels and "01/19" not in labels
    lines = {s.id: s.fact_ids for s in e.series}
    dates = {f.id: f.as_of for f in e.facts}
    for a, b in zip(daily.series_ids, common.series_ids, strict=True):
        assert [dates[k] for k in lines[a][-2:]] == [dates[k] for k in lines[b]] == DAYS[-2:]
    caption = resolve_text(common.caption, e)
    assert "逐日图最右边的两个点" in caption and "按横轴日期" not in caption


@pytest.mark.parametrize("recipe,key,token,change", [
    ("breadth_streak", "gaps", "gaps", dict(comparison=None)),
    ("breadth_streak", "gaps", "gaps", dict(comparison=DAYS[2])),
    ("breadth_streak", "gaps", "gaps", dict(unit="期")),
    ("breadth_streak", "streak", "streak", dict(unit="次")),
    ("breadth_streak", "replacements", "replacements", dict(unit="只")),
    ("breadth_streak", "replacements", "replacements", dict(comparison=None)),
    ("breadth_streak", "events", "observed", dict(unit="对")),
    ("breadth_streak", "events", "observed", dict(comparison=DAYS[2])),
    ("breadth_streak", "observed", "observed", dict(unit="期")),
    ("breadth_streak", "observed", "observed", dict(comparison=None)),
    ("board_rank", "board_return_rank_star", "board_return", dict(unit="只")),
    ("board_rank", "board_up_rank_growth", "board_up_share", dict(unit="期")),
    ("board_rank", "board_return_rank_star", "board_return", dict(comparison=DAYS[0])),
    ("board_rank", "spread", "spread", dict(unit="亿元")),
    ("volume_breadth", "entered", "entered", dict(unit="对")),
    ("volume_breadth", "common_count", "common_count", dict(unit="期")),
    ("volume_breadth", "events", "events", dict(unit="次")),
    ("volume_breadth", "comparable", "pairs", dict(unit="只")),
    ("turnover_concentration", "removed_half", "rest_half", dict(unit="名")),
    ("turnover_concentration", "rest_two", "rest_two", dict(unit="个百分点")),
    ("ma20_breadth", "stock_count", "stock_count", dict(unit="期")),
    ("indicator_explainer", "ma_eligible", "ma_eligible", dict(unit="次")),
])
def test_reading_rejects_the_wrong_unit_or_period_even_on_an_indirect_dependency(recipe, key, token, change):
    e = _issue(recipe)
    marker = "{{read:" + token + "}}"
    assert resolve_text(marker, e)
    facts = tuple(f.model_copy(update=change) if f.id == key else f for f in e.facts)
    bad = e.model_copy(update={"facts": facts})
    with pytest.raises(ValueError):
        resolve_text(marker, bad)
    if token != key:
        assert resolve_text("{{" + token + "}}", bad) == resolve_text("{{" + token + "}}", e)


def test_an_empty_current_run_has_no_start_but_window_counts_still_do():
    e = streak((1, 1, 0), skip=1)
    assert next(f.comparison for f in e.facts if f.id == "streak") is None
    refs = references(e)
    assert "0期" in refs["read:streak"]
    assert DAYS[0] in refs["read:gaps"] and DAYS[3] in refs["read:gaps"]
