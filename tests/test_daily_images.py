from io import BytesIO

import pytest
from PIL import Image

from quantpact.daily_evidence import bind, evidence_digest
from quantpact.daily_types import ChartSpec
from test_daily_article import sample


def test_three_questions_three_distinct_charts():
    from quantpact.daily_images import draw_assets, image_map

    article, evidence = sample()
    assets = draw_assets(article, evidence, synthetic=True)
    mapping = image_map(article, evidence, synthetic=True)
    assert list(assets) == list(mapping) == ["cover", "cut", "size", "past"]
    assert len(set(assets.values())) == 4
    for key, data in assets.items():
        with Image.open(BytesIO(data)) as image:
            assert image.format == "PNG" and not image.info
            if key == "cover":
                w, h = image.size
                left, top, right, bottom = mapping[key]["title_box"]
                assert (w-h)//2 <= left < right <= (w+h)//2 and 0 < top < bottom < h
            else:
                assert image.width == 1600
            image.verify()
        assert "合成" in mapping[key]["alt"]
    assert "target_one" in mapping["size"]["facts"]
    assert mapping["size"]["facts"]["removed_one"]["value"] == "2"
    assert mapping["cut"]["facts"]["rest_one"]["value"] == "-2"

    first, second, last = article.chart_specs
    for charts in ((first, second, first), (first, second),
                   (first, second, last.model_copy(update={"series_ids": ("daily_cash",)})),
                   (first, second, last.model_copy(update={"kind": "ranking"}))):
        with pytest.raises(ValueError):
            draw_assets(article.model_copy(update={"chart_specs": charts}), evidence, synthetic=True)
    with pytest.raises(ValueError):
        draw_assets(article, evidence.model_copy(update={
            "issue": evidence.issue.model_copy(update={"batch_digest": "0"*64})}), synthetic=True)


def _edition(recipe):
    from quantpact.daily_article import validate_copy
    from quantpact.daily_check import recheck
    from quantpact.daily_recipes import compute
    from test_daily_recipes import batch, example, topic

    days = example()
    if recipe == "board_rank":
        rows = {"600001.SH": ["110", "100", "0"], "600002.SH": ["100", "100", "0"],
                "300001.SZ": ["105", "100", "0"], "688001.SH": ["105.001", "100", "0"]}
        days = {"2025-01-01": rows, "2025-01-02": rows}
    elif recipe in ("ma20_breadth", "indicator_explainer"):
        for d in range(21, 25):
            days[f"2025-01-{d}"] = days["2025-01-20"]
    issue, data = batch(days)
    t = topic(recipe)
    e = bind(issue, t, compute(issue, t, data), recheck(issue, t, data))
    ma = ["ma_and_daily", "eligibility_partition", "denominators", "ma_history", "coverage_history"]
    roles = {
        "ma20_breadth": ma, "indicator_explainer": ma,
        "volume_breadth": ["daily_cash daily_breadth", "common_turnover common_breadth", "historical_pairs"],
        "breadth_streak": ["daily_breadth", "first_half_comparison", "membership_contrast", "breadth_range"],
        "board_rank": ["board_returns", "board_up_shares", "board_spread"],
    }[recipe]
    charts = []
    for role in roles:
        keys = tuple(role.split())
        kind = "trend" if (" " in role or "history" in role or role in ("daily_breadth", "board_spread")) else "ranking"
        line = next(s for s in e.series if s.id == keys[0])
        title = {"first_half_comparison": "前后两段的比较", "historical_pairs": "成交与上涨面"}.get(keys[0], line.label)
        charts.append(ChartSpec(id=keys[0], kind=kind, title=title,
                                caption="{{"+line.fact_ids[-1]+"}}。", series_ids=keys))
    a, _ = sample()
    blocks = tuple(b.model_copy(update={"text": b.text.split("。")[0]+"。"+(
        "。".join("{{"+k+"}}" for k in t.required_facts) if i == 0 else "{{counterexamples}}")+
        "。"+b.text[b.text.rindex("}}")+2:]}) for i, b in enumerate(a.blocks))
    a = a.model_copy(update={"blocks": blocks, "chart_specs": tuple(charts), "summary": "观察不同口径下的样本。",
                             "evidence_digest": evidence_digest(e)})
    assert not validate_copy(a, e)
    return a, e


@pytest.mark.parametrize("recipe", ["volume_breadth", "board_rank", "breadth_streak", "ma20_breadth", "indicator_explainer"])
def test_recipe_labels_and_dates(recipe):
    from quantpact.daily_images import image_map

    article, evidence = _edition(recipe)
    charts = image_map(article, evidence, synthetic=True)
    if recipe == "volume_breadth":
        daily = charts["daily_cash"]
        common = charts["common_turnover"]
        for part in (daily, common):
            x, y = part["series"].values()
            assert [part["facts"][k]["as_of"] for k in x] == [part["facts"][k]["as_of"] for k in y]
        assert common["period"] == "2025-01-19 至 2025-01-20"
    elif recipe == "board_rank":
        ranks = charts["board_returns"]["facts"]
        assert ranks["board_return_rank_sh"]["value"] == ranks["board_return_rank_growth"]["value"] == "2"
    elif recipe == "breadth_streak":
        assert charts["first_half_comparison"]["period"] == "2025-01-01 至 2025-01-20"
    else:
        ratios = charts["ma_and_daily"]["facts"]
        assert ratios["ma_share"]["denominator"] == "7" and ratios["up_share"]["denominator"] == "10"


def test_changed_denominator_or_mismatched_panel_dates_rejected():
    from quantpact.daily_images import image_map

    article, evidence = _edition("ma20_breadth")
    facts = tuple(f.model_copy(update={"denominator": "10", "value": "40"})
                  if f.id == "ma_share" else f for f in evidence.facts)
    bad = evidence.model_copy(update={"facts": facts})
    with pytest.raises(ValueError):
        image_map(article.model_copy(update={"evidence_digest": evidence_digest(bad)}), bad, synthetic=True)
    article, evidence = _edition("volume_breadth")
    series = tuple(s.model_copy(update={"fact_ids": s.fact_ids[1:]})
                   if s.id == "daily_cash" else s for s in evidence.series)
    bad = evidence.model_copy(update={"series": series})
    with pytest.raises(ValueError):
        image_map(article.model_copy(update={"evidence_digest": evidence_digest(bad)}), bad, synthetic=True)


def test_missing_font_oversized_labels_and_unknown_glyph_fail_closed(monkeypatch):
    from quantpact import daily_images as graphics, figures

    article, e = sample()
    for title in ("读懂成员变化"*12, "观察\U00020000\U00020234"):
        with pytest.raises(ValueError):
            graphics.draw_assets(article.model_copy(update={
                "cover": article.cover.model_copy(update={"title": title})}), e, synthetic=True)
    chart = article.chart_specs[0].model_copy(update={"title": "观察变化"*10})
    with pytest.raises(ValueError):
        graphics.draw_assets(article.model_copy(update={
            "chart_specs": (chart, *article.chart_specs[1:])}), e, synthetic=True)
    graphics._font.cache_clear()
    monkeypatch.setattr(figures, "_FONTS", ())
    with pytest.raises(ValueError, match="中文字体"):
        graphics.draw_assets(article, e, synthetic=True)


def test_gaps_extremes_zero_and_insufficient_evidence():
    from quantpact.daily_images import ImageTheme, draw_chart, image_map

    a, e = sample()
    line = next(s for s in e.series if s.id == "historical_net")
    for gaps in ((line.fact_ids[2],), line.fact_ids[:-1]):
        extremes = {line.fact_ids[0]: "1000", line.fact_ids[1]: "-1000", "rest_one": "0"}
        facts = tuple(f.model_copy(update={"value": None, "status": "missing"}) if f.id in gaps else
                      f.model_copy(update={"value": extremes.get(f.id, f.value)}) for f in e.facts)
        altered = e.model_copy(update={"facts": facts})
        draft = a.model_copy(update={"evidence_digest": evidence_digest(altered)})
        if len(gaps) > 1:
            with pytest.raises(ValueError, match="重新选题"):
                image_map(draft, altered, synthetic=True)
        else:
            out = image_map(draft, altered, synthetic=True)
            assert out["past"]["facts"][gaps[0]]["value"] is None
            assert out["cut"]["facts"]["rest_one"]["value"] == "0"
            theme = ImageTheme(draft, altered, synthetic=True)
            with pytest.raises(ValueError):
                draw_chart(draft.chart_specs[0], e, theme)


def test_two_point_charts_blocked_when_either_date_changes():
    from quantpact.daily_images import image_map

    article, evidence = _edition("volume_breadth")
    facts = tuple(f.model_copy(update={"as_of":"2025-01-15"}) if f.id.startswith("common_prior_")
                  and f.comparison == evidence.issue.as_of else f for f in evidence.facts)
    bad = evidence.model_copy(update={"facts": facts})
    with pytest.raises(ValueError):
        image_map(article.model_copy(update={"evidence_digest": evidence_digest(bad)}), bad, synthetic=True)


def test_target_count_and_tail_period_are_bound_to_the_threshold():
    from quantpact.daily_images import image_map

    article, e = sample()
    for field, value in (("value", "5000"), ("comparison", "2024-01-01")):
        facts = tuple(f.model_copy(update={field: value}) if f.id == "target_one" else f for f in e.facts)
        bad = e.model_copy(update={"facts": facts})
        with pytest.raises(ValueError):
            image_map(article.model_copy(update={"evidence_digest": evidence_digest(bad)}), bad, synthetic=True)


def test_reader_flags_and_private_map_are_separate():
    from quantpact.daily_images import draw_assets, image_map

    article, e = sample()
    fake = draw_assets(article, e, synthetic=True)
    ordinary = draw_assets(article, e, synthetic=False)
    assert all(fake[k] != ordinary[k] for k in fake)
    for item in image_map(article, e, synthetic=True).values():
        assert "Tushare" not in item["alt"]
    with pytest.raises(ValueError):
        draw_assets(article, e, synthetic=None)


def test_optional_trends_cannot_replace_the_main_question():
    from quantpact.daily_images import draw_assets

    article, e = _edition("ma20_breadth")
    charts = article.chart_specs[2:]
    with pytest.raises(ValueError, match="主要图位"):
        draw_assets(article.model_copy(update={"chart_specs": charts}), e, synthetic=True)


def test_cover_keeps_all_non_ring_references():
    from quantpact.daily_images import image_map

    a, e = sample()
    cover = a.cover.model_copy(update={"title": "{{common_net}}", "subtitle": "剩余净额为{{value:rest_one}}"})
    result = image_map(a.model_copy(update={"cover": cover}), e, synthetic=True)["cover"]
    assert set(result["facts"]) == {"target_one", "removed_one", "common_count", "common_net", "rest_one"}
    assert result["facts"]["rest_one"]["value"] == "-2"
    cover = a.cover.model_copy(update={"title": "{{net_direction}}"})
    result = image_map(a.model_copy(update={"cover": cover}), e, synthetic=True)["cover"]
    assert "common_net" in result["facts"]


def test_sub_display_precision_png_alt_and_caption_keep_direction(monkeypatch):
    from copy import deepcopy

    from quantpact import daily_images
    from quantpact.daily_check import recheck
    from quantpact.daily_recipes import compute
    from test_daily_recipes import batch, example, topic

    days = example()
    days["2025-01-21"] = deepcopy(days["2025-01-20"])
    days["2025-01-21"]["600000.SH"][2] = "1499999.99998"
    days["2025-01-21"]["600001.SH"][2] = "1500000.00001"
    issue, data = batch(days)
    t = topic("turnover_concentration")
    e = bind(issue, t, compute(issue, t, data), recheck(issue, t, data))
    a, _ = sample()
    a = a.model_copy(update={"evidence_digest": evidence_digest(e)})
    labels = []
    original = daily_images._Page.text

    def record(page, x, y, label, *args, **kw):
        labels.append(label)
        return original(page, x, y, label, *args, **kw)

    monkeypatch.setattr(daily_images._Page, "text", record)
    result = daily_images.image_map(a, e, synthetic=True)
    assert ">-0.01" in labels and "<0.01" in labels
    assert "剔除前>-0.01亿元" in result["cut"]["alt"]
    assert "剩余净变化<0.01亿元" in result["cut"]["alt"]
    assert "末期共同样本成交额净变化为>-0.01亿元" in result["past"]["alt"]
    assert "<0.01亿元" in result["cut"]["caption"]
    assert ">-0.01亿元" in result["past"]["caption"]
