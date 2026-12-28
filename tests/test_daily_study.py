"""Verify current cross-classifications against the source rows, not inferred overlaps."""
from itertools import product
import re

import pytest

from quantpact.daily_article import _unsafe
from quantpact.daily_check import recheck
from quantpact.daily_evidence import bind
from quantpact.daily_findings import build as previous
from quantpact.daily_recipes import compute
from quantpact.daily_study import build
from quantpact.daily_topics import SPECS
from test_daily_recipes import batch, example, topic
from test_daily_story import A, B, C, D, DAYS, proof


def research(recipe, days, empty=()):
    issue, data = batch(days, empty)
    t = topic(recipe)
    return bind(issue, t, compute(issue, t, data, study=True), recheck(issue, t, data, study=True))


@pytest.mark.parametrize("recipe", SPECS)
def test_research_chapter_has_closed_references_and_only_qualitative_writer_cues(recipe):
    e = research(recipe, example())
    found = build(e)
    assert tuple(i.role for i in found) == ("observation", "comparison", "context")
    available = {f.id for f in e.facts} | {c.id for c in e.checks}
    for item in found:
        assert item.refs and len(set(item.refs)) == len(item.refs) and set(item.refs) <= available
        assert re.search(r"\d", item.text) and item.text.endswith("。")
        assert re.fullmatch("[一-龥，、]+", item.brief) and not _unsafe(item.brief, {}, ())
    assert any(k.startswith("joint_") for item in found for k in item.refs)
    with pytest.raises(ValueError):
        build(proof(recipe))
    with pytest.raises(ValueError):
        build(e.model_copy(update={"checks": ()}))


def test_same_aggregate_evidence_cannot_identify_repeat_winners():
    def market(swap):
        return {DAYS[0]: {A: [11, 10, 1], B: [10, 10, 1]},
                DAYS[1]: {A: [10+int(not swap), 10, 2], B: [10+int(swap), 10, 2]}}
    r = "volume_breadth"
    old = [proof(r, market(x)) for x in (False, True)]
    assert old[0].facts == old[1].facts and previous(old[0]) == previous(old[1])
    stable, rotated = [build(research(r, market(x)))[1].text for x in (False, True)]
    assert "两次都收涨的有1只" in stable and "两次都收涨的有0只" in rotated
    assert "由未收涨转为收涨的有1只" in rotated and "由收涨转为未收涨的有1只" in rotated


def test_same_aggregate_evidence_cannot_identify_which_risers_were_above_the_ma():
    def market(swap):
        days = {d: {A: [10, 10, 1], B: [10, 10, 1]} for d in DAYS}
        days[DAYS[-1]] = {A: [11, 10+int(swap), 1], B: [10, 10-int(swap), 1]}
        return days
    r = "ma20_breadth"
    old = [proof(r, market(x)) for x in (False, True)]
    assert old[0].facts == old[1].facts and previous(old[0]) == previous(old[1])
    matched, disjoint = [build(research(r, market(x)))[2].text for x in (False, True)]
    assert "既收涨又站上的有1只" in matched
    assert "既收涨又站上的有0只" in disjoint and "收涨却未站上的有1只" in disjoint


def test_source_rows_split_every_riser_and_keep_the_ineligible_out_of_the_denominator():
    for bits in product([0, 1], repeat=3):
        days = {d: {A: [10, 10, 1], B: [10, 10, 1]} for d in DAYS}
        x, y, z = bits
        days[DAYS[-1]] = {A: [11, 11-x, 1], B: [10, 10-y, 1], C: [11, 11-z, 1]}
        coverage, groups, rates = build(research("indicator_explainer", days))
        if any(bits):
            assert f"收涨者中有{z}只历史不足" in coverage.text
        else:
            assert "当天没有股票收涨" in coverage.text and "其中收涨的占0.00%" in coverage.text
        assert f"合格组内收涨占比为{(x+y)*50}.00%" in coverage.text
        assert f"既收涨又站上的有{x}只" in groups.text
        assert f"收涨却未站上的有{y}只" in groups.text
        assert "滚动" not in rates.text


def test_streak_has_no_duplicate_censoring_claim_and_uses_daily_sample_weights():
    days = {DAYS[0]: {A: [10, 10, 1]},
            DAYS[1]: {A: [11, 10, 1], B: [10, 10, 1]},
            DAYS[3]: {A: [11, 10, 1], B: [11, 10, 1], C: [10, 10, 1]}}
    first, middle, last = build(research("breadth_streak", days, [DAYS[2]]))
    assert "两次都收涨的有1只" in first.text
    assert "3次收涨" in middle.text and "60.00%" in middle.text
    assert "紧邻" not in first.text and "接续" not in last.text and "后续" not in last.text
    assert "恰好一半的有1期" in last.text and "高于末期的有0期" in last.text


def test_volume_daily_change_separates_sample_size_from_per_stock_change():
    days = {DAYS[0]: {A: [11, 10, 300000]},
            DAYS[1]: {A: [11, 10, 200000], B: [10, 10, 200000]}}
    first, _, last = build(research("volume_breadth", days))
    assert "6.00亿元" in first.text and "少2.00亿元" in first.text and "平均每只" in first.text
    assert "此前" in last.text


def test_board_pool_recomputes_flat_members_and_respects_single_date():
    rows = {A: [110, 100, 1], B: [100, 100, 1], "300001.SZ": [105, 100, 1]}
    first, middle, last = build(research("board_rank", {DAYS[0]: rows}))
    assert "平盘1只" in middle.text and "100.00%" in middle.text and "66.67%" in middle.text
    assert "收涨家数也相同，都是1只" in first.text and "此前" in last.text
    rows[A][0] = rows["300001.SZ"][0] = 100
    middle = build(research("board_rank", {DAYS[0]: rows}))[1]
    assert "分母为零" in middle.text and "100.00%" not in middle.text


def test_turnover_tied_cut_and_no_intersection_do_not_count_a_zero():
    days = {DAYS[0]: {D: [10, 10, 1]},
            DAYS[1]: {A: [10, 10, 300000], B: [10, 10, 300000], C: [10, 10, 300000]},
            DAYS[2]: {A: [10, 10, 100000], B: [11, 10, 100000], C: [10, 10, 400000]}}
    first, second, last = build(research("turnover_concentration", days))
    assert "133.33%" in first.text and "减少4.00亿元" in first.text
    assert "剔除组中有1只收涨" in second.text and "1对无交集" in last.text


@pytest.mark.parametrize("field", ["joint_gain", "joint_size", "joint_loss", "joint_both"])
def test_bad_joint_measurements_are_not_rendered(field):
    e = research("volume_breadth", example())
    for patch in ({"unit": "期"}, {"value": "9999"}, {"comparison": None}):
        changed = tuple(f.model_copy(update=patch) if f.id == field else f for f in e.facts)
        with pytest.raises(ValueError):
            build(e.model_copy(update={"facts": changed}))


def test_volume_ranks_exact_means_including_days_with_different_sizes():
    days = {DAYS[0]: {A: [10, 10, 300000]},
            DAYS[1]: {A: [10, 10, 1], B: [11, 10, 1]},
            DAYS[2]: {A: [11, 10, 300001], B: [11, 10, 299998]}}
    first, _, last = build(research("volume_breadth", days))
    assert "高于末期的有1期" in first.text and "与末期相同的有0期" in first.text
    assert "turnover_" + DAYS[0] in first.refs and "up_share_" + DAYS[0] in first.refs
    assert "个百分点" in last.text


def test_streak_without_half_shares_compares_to_the_preceding_peak():
    e = research("breadth_streak", {day: {A: [10+i, 10, 1]} for i, day in enumerate(DAYS[:3])})
    last = build(e)[-1]
    assert "恰好一半" not in last.text and "放宽" not in last.text
    assert "末期之前" in last.text


def test_board_tie_works_when_prior_membership_differs():
    key = "300001.SZ"
    days = {DAYS[0]: {A: [11, 10, 1], B: [11, 10, 1], key: [10, 10, 1]},
            DAYS[1]: {B: [11, 10, 1], C: [11, 10, 1], key: [11, 10, 1]}}
    first, _, _ = build(research("board_rank", days))
    assert "共同" in first.text and "两次都收涨的有1只" in first.text
    assert "2只" in first.text


def test_exclusive_members_do_not_make_the_common_sample_shrink_twice():
    days = {DAYS[0]: {A: [11, 10, 1], B: [11, 10, 1]},
            DAYS[1]: {A: [10, 10, 3], C: [11, 10, 3], D: [11, 10, 2]}}
    text = build(research("volume_breadth", days))[1].text
    assert "前期独有组有1只收涨" in text and "末期独有组有2只收涨" in text
    assert "由收涨转为未收涨的有1只" in text


def test_the_latest_change_appears_once_even_when_its_magnitude_matches_a_control():
    days = {DAYS[0]: {A: [10, 10, 1], B: [10, 10, 1]},
            DAYS[1]: {A: [11, 10, 1], B: [10, 10, 1]},
            DAYS[2]: {A: [11, 10, 3], B: [11, 10, 4]}}
    first, _, last = build(research("volume_breadth", days))
    assert "50.00个百分点" in first.text and "等于" in last.text
    assert last.text.count("50.00个百分点") == 1


def test_rolled_coverage_distinguishes_a_larger_universe_from_fewer_qualified_names():
    days = {d: {A: [10, 10, 1], B: [10, 10, 1]} for d in DAYS}
    days["2025-01-21"] = {A: [11, 10, 1], B: [11, 10, 1], C: [10, 10, 1]}
    _, coverage, _ = build(research("ma20_breadth", days))
    assert "合格家数不变" in coverage.text and "样本家数多了1只" in coverage.text
    assert "coverage_" + DAYS[-1] in coverage.refs


def test_board_tied_leaders_have_one_historical_comparison():
    rows = {A: [110, 100, 1], B: [100, 100, 1], "300001.SZ": [105, 100, 1]}
    first, _, _ = build(research("board_rank", {DAYS[0]: rows, DAYS[1]: rows}))
    assert "沪市主板" not in first.text and "创业板" not in first.text


def test_same_daily_number_does_not_imply_same_members():
    days = {d: {A: [10, 10, 1], B: [10, 10, 1]} for d in DAYS}
    days["2025-01-21"] = {A: [11, 10, 1], C: [11, 10, 1]}
    _, coverage, _ = build(research("ma20_breadth", days))
    assert "当日样本家数不变" in coverage.text and "合格家数少了1只" in coverage.text


def test_single_cut_is_not_described_again_as_a_mean_of_one():
    days = {DAYS[0]: {A: [10, 10, 300000], B: [10, 10, 300000]},
            DAYS[1]: {A: [10, 10, 100000], B: [10, 10, 400000]}}
    first, _, last = build(research("turnover_concentration", days))
    assert first.text.count("减少2.00亿元") == 1
    assert "状态相同" not in last.text and "前期" in last.text
