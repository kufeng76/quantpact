"""Recompute synthetic observations and check inferences against the underlying rows."""
from dataclasses import FrozenInstanceError
from itertools import combinations, product
import re

import pytest

from quantpact.daily_article import _unsafe
from quantpact.daily_findings import build
from quantpact.daily_topics import SPECS
from test_daily_story import A, B, C, DAYS, proof, streak


@pytest.mark.parametrize("recipe", SPECS)
def test_conclusions_are_local_and_only_the_qualitative_brief_can_travel(recipe):
    e = proof(recipe)
    items = build(e)
    assert isinstance(items, tuple)
    assert tuple(item.role for item in items) == ("observation", "comparison", "context")
    support = {f.id for f in e.facts} | {"counterexamples"}
    for item in items:
        assert item.refs and len(set(item.refs)) == len(item.refs) and set(item.refs) <= support
        assert re.search(r"\d", item.text) and item.text.endswith("。")
        assert re.fullmatch("[一-龥，、]+", item.brief) and not _unsafe(item.brief, {}, ())
        with pytest.raises(FrozenInstanceError):
            item.text = "改写"
    checks = tuple(c for c in e.checks if c.id != "independent")
    with pytest.raises(ValueError):
        build(e.model_copy(update={"checks": checks}))


def test_per_stock_average_can_move_against_total_and_last_pair_can_be_the_only_hit():
    days = {DAYS[0]: {A: [11, 10, 300000]},
            DAYS[1]: {A: [11, 10, 200000], B: [10, 10, 200000]}}
    first, middle, last = build(proof("volume_breadth", days))
    assert "总额多了1.00亿元" in first.text and "每只反而少了1.00亿元" in first.text
    assert "两天都收涨的恰有1只" in middle.text
    assert "此前没有" in last.text and "收窄" in last.text
    assert {"common_count", "common_up_share", "common_prior_share"} <= set(middle.refs)


def test_volume_intersection_and_turnover_in_status_are_sharp_for_every_small_group():
    names = (A, B, C)
    for a, b in product(range(4), repeat=2):
        days = {DAYS[i]: {c: [10 + (j < size), 10, 1+i] for j, c in enumerate(names)}
                for i, size in enumerate((a, b))}
        middle = build(proof("volume_breadth", days))[1]
        overlaps = {len(set(x) & set(y)) for x in combinations(names, a) for y in combinations(names, b)}
        expected = (f"恰有{min(overlaps)}只" if len(overlaps) == 1
                    else f"有{min(overlaps)}至{max(overlaps)}只")
        assert "两天都收涨的" + expected in middle.text
        if a != b:
            assert f"至少{abs(a-b)}只" in middle.text
    days[DAYS[2]] = {c: [10, 10, 3] for c in names}
    days[DAYS[3]] = {c: [10, 10, 4] for c in names}
    last = build(proof("volume_breadth", days))[2]
    assert "此前有2对" in last.text and "收窄的有1对" in last.text


def test_frequency_and_survival_have_different_denominators():
    first, second, last = build(streak((1, 0, 1), skip=1))
    assert "1只" in first.text and "3期" in second.text and "2期" in second.text
    assert "跨过已知空日" in last.text and "末期" in last.text and "0次" in last.text
    assert "未达标" not in last.text
    assert "没有" in build(streak((0, 0, 0)))[2].text
    days = {d: {c: [10+(j < n), 10, 1] for j, c in enumerate((A, B, C))}
            for d, n in zip(DAYS, (3, 2, 0, 3, 3))}
    last = build(proof("breadth_streak", days))[2]
    assert "仍过半的有2次" in last.text and "回落但仍过半的有1次" in last.text
    assert {"falls", "counterexamples", "observed", "events"} <= set(last.refs)


def test_eligible_and_above_are_distinct_even_if_both_pass():
    ratios, coverage, partition = build(proof("ma20_breadth"))
    explainer = build(proof("indicator_explainer"))
    assert [p.text for p in explainer] == [p.text for p in (coverage, partition, ratios)]
    assert "4只" in ratios.text and "6只" in ratios.text
    assert "3至6只" in coverage.text and "至少2只" in partition.text
    # Only two complete histories, no risers, then three risers, one without history.
    days = {day: {A: [9, 10, 1], B: [9, 10, 1]} for day in DAYS}
    for up in (0, 3):
        days[DAYS[-1]] = {c: [10, 9 if i < up else 10, 1] for i, c in enumerate((A, B, C))}
        first, middle, _ = build(proof("indicator_explainer", days))
        assert f"恰有{min(up, 2)}只" in first.text
        assert "未站上" not in middle.text or "历史不足" in middle.text


def test_signed_tail_difference_zero_touch_and_missing_history():
    first, _, _ = build(proof("turnover_concentration"))
    assert "10.00亿元" in first.text and "2.00亿元" in first.text
    rows = {f"600{i:03}.SH": [10, 10, 500000] for i in range(101)}
    days = {DAYS[0]: {"300001.SZ": [10, 10, 1]}, DAYS[1]: rows, DAYS[2]: rows,
            DAYS[3]: {**rows, A: [10, 10, 0]}}
    first, middle, last = build(proof("turnover_concentration", days))
    assert "减少" in first.text and "5.00亿元" in first.text and "恰好" in first.text
    assert "同向" in middle.text and "无交集" in last.text and "为零" in last.text
    assert "common_net_" + DAYS[1] in last.refs
    days[DAYS[3]].update({B: [10, 10, 100000], C: [10, 10, 200000]})
    _, middle, _ = build(proof("turnover_concentration", days))
    assert "多剔除2只" in middle.text and "7.00亿元" in middle.text


def test_exact_leader_sets_even_with_partial_ties_and_equal_rounded_scores():
    rows = {A: [110, 100, 1], B: [100, 100, 1], "300001.SZ": [105, 100, 1]}
    first, middle, last = build(proof("board_rank", {DAYS[0]: rows}))
    assert "3只" in first.text and "1只未收涨" in first.text
    assert "并列" in middle.text and "1个" in last.text and "此前" in last.text
    changed = {**rows, "300001.SZ": ["105.0001", 100, 1]}
    first, _, last = build(proof("board_rank", {DAYS[0]: rows, DAYS[1]: changed}))
    assert "创业板" in first.text and "沪市主板" not in first.text
    assert "此前" in last.text and "1期" in last.text


def test_empty_groups_and_all_ties_do_not_imply_members_or_comparisons():
    history = build(proof("turnover_concentration"))[-1]
    assert "没有" in history.text and "0对原净额有" not in history.text
    assert "扣掉0次" not in build(streak((1, 1, 1)))[2].text
    days = {d: {A: [10, 10, 1], "300001.SZ": [10, 10, 1]} for d in DAYS}
    first, middle, last = build(proof("board_rank", days))
    assert "未收涨" in first.text and "无人收涨" in middle.text and "2个" in last.text
    days[DAYS[-1]][A][1] = 9
    grouped = build(proof("ma20_breadth", days))[-1]
    assert "无人站上" in grouped.text and "即使0只" not in grouped.text


@pytest.mark.parametrize("recipe,key", [("turnover_concentration", "removed_one"),
                                         ("breadth_streak", "falls"),
                                         ("volume_breadth", "both_up"),
                                         ("indicator_explainer", "ma_missing"),
                                         ("board_rank", "board_return_rank_sh")])
def test_malformed_units_cannot_change_the_meaning_of_exact_counts(recipe, key):
    e = proof(recipe)
    facts = tuple(f.model_copy(update={"unit": "期"}) if f.id == key else f for f in e.facts)
    with pytest.raises(ValueError):
        build(e.model_copy(update={"facts": facts}))


def test_early_crossing_count_excludes_last_and_amounts_subtracted_before_display_rounding():
    days = {DAYS[0]: {A: [10, 10, 1], B: [10, 10, 2]},
            DAYS[1]: {A: [10, 10, 3], B: [10, 10, 1]},
            DAYS[2]: {A: [10, 10, 1], B: [10, 10, 2]}}
    first, _, last = build(proof("turnover_concentration", days))
    assert "不到0.01亿元" in first.text and "减少" in first.text
    assert "此前" in last.text and "跨零的有1对" in last.text


def test_filtered_pairs_are_checked_against_unselected_pairs_not_just_counted():
    days = {DAYS[0]: {A: [10, 10, 1]},
            DAYS[1]: {A: [11, 10, 1]},
            DAYS[2]: {A: [11, 10, 1]},
            DAYS[3]: {A: [10, 10, 1]},
            DAYS[4]: {A: [10, 10, 2]}}
    last = build(proof("volume_breadth", days))[-1]
    assert "25.00%" in last.text and "扩大1对" in last.text and "收窄1对" in last.text
    assert "pairs" in last.refs


def test_window_rate_is_weighted_by_number_of_observations():
    _, middle, _ = build(streak((1, 1, 0, 0, 0)))
    assert "40.00%" in middle.text and "50.00%" not in middle.text


def test_falling_after_a_hit_does_not_count_all_declines():
    days = {d: {c: [10+(j < n), 10, 1] for j, c in enumerate((A, B))}
            for d, n in zip(DAYS, (1, 0, 2, 1, 0, 2))}
    assert "可核对的达标配对中，唯一一次占比回落" in build(proof("breadth_streak", days))[2].text
