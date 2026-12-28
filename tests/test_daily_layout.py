"""Reader text paired with the actual synthetic charts, including their scope and precision."""
import re

import pytest

from quantpact import daily_composition as writing
from quantpact.daily_article import TOKEN, reader_sentences, reference_id, resolve_text
from quantpact.daily_images import image_map
from quantpact.daily_topics import SPECS
from daily_support import COPY
from test_daily_images import _edition
from test_daily_story import A, B, C, DAYS, proof, streak


def _issue(recipe):
    return _edition(recipe)[1] if recipe == "board_rank" else proof(recipe)


def _body(e):
    from quantpact.daily_layout import enrich
    panels, _ = enrich(e, *writing._original_panels(e))
    return tuple(resolve_text(p.facts, e) for p in panels)


@pytest.mark.parametrize("recipe", SPECS)
def test_outline_sentences_and_chart_attribution(recipe):
    from quantpact.daily_layout import enrich, references

    e = _issue(recipe)
    original = writing._original_panels(e)
    panels, charts = enrich(e, *original)
    assert "{{read:" in panels[0].facts
    article = writing.compose(e, writing.editorial_outline(e), writing.parse_prose(COPY))
    assert charts == article.chart_specs
    rendered = image_map(article, e, synthetic=True)
    refs = references(e)
    assert all(key.startswith(("guide:", "read:")) for key in refs)
    for before, after, old_chart, chart, block in zip(
            original[0], panels, original[1], charts, article.blocks, strict=True):
        assert before.heading == after.heading and after.facts in block.text
        assert chart.model_copy(update={"caption": old_chart.caption}) == old_chart
        assert chart.caption == after.citation + after.reading
        original_ids = tuple(map(reference_id, TOKEN.findall(before.facts)))
        assert original_ids == tuple(map(reference_id, TOKEN.findall(after.facts)))
        figure = rendered[chart.id]
        assert figure["caption"] == resolve_text(chart.caption, e)
        assert not re.search(r"[\d%]", figure["caption"] + after.reading + after.supplied)
        guides = TOKEN.findall(chart.caption)
        assert guides and all(g.startswith("guide:") and g in refs for g in guides)
        assert all(reference_id(g) in figure["facts"] for g in guides)
        for previous, current in ((before.facts, after.facts), (old_chart.caption, chart.caption)):
            previous_count = len(list(reader_sentences(resolve_text(previous, e))))
            assert previous_count == len(list(reader_sentences(resolve_text(current, e))))
        assert all(m[0] not in resolve_text(after.facts, e) for m in reader_sentences(figure["caption"]))


@pytest.mark.parametrize("recipe", SPECS)
def test_writer_labels_and_layout_independent_of_private_metadata(recipe):
    from quantpact.daily_layout import enrich, references

    e = _issue(recipe)
    private = "未经许可的私密资料"
    changed = e.model_copy(update={
        "issue": e.issue.model_copy(update={"column": private}),
        "topic": e.topic.model_copy(update={"reasons": (private,)}),
        "facts": tuple(f.model_copy(update={"source": private}) for f in e.facts),
        "series": tuple(s.model_copy(update={"label": private}) for s in e.series),
    })
    assert enrich(changed, *writing._original_panels(changed)) == enrich(e, *writing._original_panels(e))
    assert references(e) == references(changed)


def test_volume_binds_both_dates_even_when_the_pair_crosses_a_year():
    old, new = "2024-12-31", "2025-01-02"
    e = proof("volume_breadth", {
        old: {A: [10, 10, 100000], B: [10, 9, 200000]},
        new: {A: [11, 10, 400000], C: [10, 10, 100000], "300001.SZ": [10, 10, 0]},
    })
    first, middle, last = _body(e)
    assert new in first.split("。")[0] and old in first.split("。")[1]
    for date, amount, rate in ((old, "1.00亿元", "0.00%"), (new, "4.00亿元", "100.00%")):
        for value in (amount, rate):
            assert date in middle.split(value)[0].rsplit("，", 1)[-1]
    assert "2只中有1只收涨" in first and "3只中有1只收涨" in first
    assert "1只中有0只收涨" in middle and "1只中有1只收涨" in middle
    assert f"{old}至{new}" in last and "1对" in last


def test_streak_segment_dates_denominators_and_trigger_are_separate():
    e = streak((1, 0, 1, 0, 1), skip=2)
    first, middle, last = _body(e)
    assert "2只中有2只收涨" in first and "跨过已知空日" in first
    assert f"{DAYS[0]}至{DAYS[1]}，前段2期中有1期收涨家数严格过半，占50.00%" in middle
    assert f"{DAYS[3]}至{DAYS[5]}，后段3期中有2期收涨家数严格过半，占66.67%" in middle
    assert "2次" in last and "最近一次的触发日为" + DAYS[3] in last
    assert DAYS[4] in last and DAYS[5] in last
    first, _, last = _body(streak((0, 0, 0)))
    assert "0期" in first and "0次" in last and "None" not in first + last


@pytest.mark.parametrize("recipe", ["indicator_explainer", "ma20_breadth"])
def test_ma_counts_expose_the_sample_for_each_rate(recipe):
    sections = _body(_issue(recipe))
    rates, counts, groups = sections if recipe == "ma20_breadth" else (sections[2], *sections[:2])
    assert "7只中有4只" in rates and "57.14%" in rates
    assert "10只中有6只收涨" in rates and "60.00%" in rates
    assert "2025-01-01至2025-01-20" in counts and "20期" in counts and "70.00%" in counts
    assert "合格但未站上为3只" in groups and "历史不足为3只" in groups
    assert "未复权收盘等于均线" in groups


def test_rank_uses_verified_places_even_for_matching_display_values():
    returns, shares, spread = _body(_issue("board_rank"))
    assert returns.count("5.00%") == 3
    assert "科创板等权涨跌幅为+5.00%（1只，第1名）" in returns
    assert returns.count("第2名") == 2
    assert shares.count("第1名") == 2 and "2只中有1只收涨" in shares
    assert "<0.01个百分点" in spread and "板块集合与当日相同的观测共2期" in spread


def test_turnover_dates_and_shared_count_survive_a_missing_historical_pair():
    days = {DAYS[0]: {C: [10, 10, 1]}, DAYS[1]: {A: [10, 10, 1], B: [10, 10, 1]},
            DAYS[2]: {A: [10, 10, 2], B: [10, 10, 1]}, DAYS[3]: {A: [10, 10, 1], B: [10, 10, 1]}}
    e = proof("turnover_concentration", days)
    first, middle, _ = _body(e)
    assert DAYS[2] in first and DAYS[3] in first and "2只" in first and ">-0.01亿元" in first
    assert "50.00%" in middle and "0.5%档剔除后余1只" in middle and "2%档剔除后余1只" in middle
    article = writing.compose(e, writing.editorial_outline(e), writing.parse_prose(COPY))
    assert "缺" in resolve_text(article.chart_specs[-1].caption, e)


@pytest.mark.parametrize("recipe,key,update", [
    ("breadth_streak", "first_half_share", dict(comparison=DAYS[3])),
    ("volume_breadth", "common_prior_share", dict(as_of=DAYS[1])),
    ("ma20_breadth", "ma_share", dict(denominator="10", value="40")),
    ("board_rank", "board_return", dict(status="conflict")),
    ("turnover_concentration", "common_count", dict(status="conflict")),
])
def test_read_tokens_fail_closed_on_inconsistent_data(recipe, key, update):
    e = _issue(recipe)
    bad = e.model_copy(update={"facts": tuple(f.model_copy(update=update) if f.id == key else f for f in e.facts)})
    with pytest.raises(ValueError):
        resolve_text("{{read:" + key + "}}", bad)


@pytest.mark.parametrize("up,position", [(5000, "低于"), (5001, "高于")])
def test_rounded_midpoint_uses_counts_for_the_side_of_the_line(up, position):
    # A sparse start keeps the moving-average denominator very different from the
    # daily one. Both daily readings round to the same displayed percentage.
    rows = {}
    for i in range(10001):
        prefix = ("600", "601", "603", "605", "688", "000", "001", "002", "003", "300", "301")[i // 1000]
        suffix = "SH" if i < 5000 else "SZ"
        rows[f"{prefix}{i % 1000:03}.{suffix}"] = [11 if i < up else 10, 10, 1]
    days = {day: {A: [10, 10, 1], B: [10, 10, 1]} for day in DAYS[:-1]}
    days[DAYS[-1]] = rows
    rates, _, _ = _body(proof("ma20_breadth", days))
    assert f"10001只中有{up}只收涨" in rates
    assert f"50.00%，未舍入时{position}中点" in rates


def test_ma_window_with_no_eligible_members_is_not_a_comparable_day():
    days = {day: {A: [10, 10, 1]} for day in DAYS}
    days[DAYS[0]] = {B: [10, 10, 1]}
    days["2025-01-21"] = {A: [10, 10, 1]}
    _, coverage, _ = _body(proof("ma20_breadth", days))
    assert f"{DAYS[1]}至2025-01-21" in coverage
    assert "检索的2期中，有1期" in coverage


def test_volume_filter_is_separate_from_matching_members():
    days = {DAYS[0]: {C: [10, 10, 1]}, DAYS[1]: {A: [11, 10, 2]},
            DAYS[2]: {A: [10, 10, 1]}, DAYS[3]: {A: [10, 10, 1]}, DAYS[4]: {A: [11, 10, 2]}}
    _, _, history = _body(proof("volume_breadth", days))
    assert "相邻有效观测共4对，其中3对有交集" in history
    assert "逐日样本成交额后期严格高于前期的有2对" in history
    assert "扩大2对" in history and "不变0对" in history and "收窄0对" in history
