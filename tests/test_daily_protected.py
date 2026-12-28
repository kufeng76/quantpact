"""A repair is only a claim about an addressed sentence, never a new ruling."""
from dataclasses import replace
import itertools

import pytest

from quantpact.daily_article import reader_sentences
from quantpact.daily_protected import rewrite
from quantpact.daily_study import build
from test_daily_structure import CASES, proof
from test_daily_study import research
from test_daily_story import A, B, C, D, DAYS


def lines(items):
    return {(item.role, i): part[0] for item in items for i, part in enumerate(reader_sentences(item.text))}


def check_all(e):
    initial = build(e, planned=True)
    assert rewrite(e, initial, {}) == initial
    original = lines(initial)
    masks = {f.role: (1 << len(list(reader_sentences(f.text)))) - 1 for f in initial}
    amended = rewrite(e, initial, masks)
    assert tuple(replace(a, text=b.text) for a, b in zip(amended, initial, strict=True)) == initial
    after = lines(amended)
    assert original.keys() == after.keys()
    assert not set(original.values()).intersection(after.values())
    for key in original:
        role, i = key
        actual = lines(rewrite(e, initial, {role: 1 << i}))
        assert actual == original | {key: after[key]}
    return after


@pytest.mark.parametrize("key", CASES)
def test_each_planned_sentence_has_a_composable_local_alternative(key):
    check_all(proof(key))


def test_both_protected_ends_in_the_m3_repeat_pair_have_independent_replacements():
    e = proof("M3")
    draft = build(e, planned=True)
    first = rewrite(e, draft, {"observation": 1})[0].text
    assert "严格过半" in first
    assert "12.50个百分点" in first and "10.00个百分点" in first
    assert "至少要有5只" in first and "至少要有6只" in first
    all_three = rewrite(e, draft, {"observation": 7})[0].text
    assert "8只" in all_three and "5只" in all_three and "62.50%" in all_three
    assert "10只" in all_three and "6只" in all_three and "60.00%" in all_three


def test_terminal_day_trial_and_all_previous_records_have_separate_scopes():
    revised = check_all(proof("S1"))
    assert "末期" in revised["observation", 1] and "3只" in revised["observation", 1]
    assert "5只" in revised["observation", 1] and "6只" in revised["observation", 1]
    assert "20期" in revised["context", 0]
    assert "4期" in revised["context", 2]


def test_movement_uses_original_counts_and_keep_union_anchor():
    revised = check_all(proof("V2"))
    assert "6只" in revised["comparison", 1]
    assert "3只" in revised["comparison", 2]
    assert "2025-04-16" in revised["context", 0] and "2025-04-18" in revised["context", 1]


@pytest.mark.parametrize("bad", [{"observation": True}, {"observation": -1}, {"observation": 16},
                                 {"unknown": 0}, {"comparison": 0.5}, {"context": "1"}, None, []])
def test_only_existing_sentence_addresses_are_accepted(bad):
    e = proof("M3")
    with pytest.raises(ValueError):
        rewrite(e, build(e, planned=True), bad)


def test_reject_substituted_study_before_renewal():
    e = proof("M3")
    draft = build(e, planned=True)
    foreign = (replace(draft[0], text="任意文本。"), *draft[1:])
    for other in (foreign, build(proof("M2"), planned=True)):
        with pytest.raises(ValueError):
            rewrite(e, other, {"observation": 1})


def test_edge_denominators_and_missing_dates():
    for prices in itertools.product((10, 11), repeat=3):
        check_all(research("breadth_streak", {day: {A: [p, 10, 1]} for day,p in zip(DAYS, prices)}))
    for p in (10, 11):
        for recipe in ("indicator_explainer", "ma20_breadth"):
            days = {d: {A: [p, 10, 1], B: [10, 10, 1]} for d in DAYS}
            if recipe == "indicator_explainer":
                days[DAYS[-1]][C] = [10, 10, 1]
            check_all(research(recipe, days))
        check_all(research("board_rank", {DAYS[0]: {A: [p, 10, 1], "300001.SZ": [10, 10, 1]}}))
    check_all(research("volume_breadth", {DAYS[0]: {A: [10, 10, 0]},
                                         DAYS[1]: {A: [11, 10, 1], B: [11, 10, 1]}}))
    check_all(research("turnover_concentration", {
        DAYS[0]: {D: [10, 10, 1]},
        DAYS[1]: {A: [10, 10, 300000], B: [10, 10, 300000], C: [10, 10, 300000]},
        DAYS[2]: {A: [10, 10, 100000], B: [11, 10, 100000], C: [10, 10, 400000]},
    }))


@pytest.mark.parametrize("key", CASES)
def test_locally_regenerated_values_are_backed_by_the_same_role_references(key):
    e = proof(key)
    series = {s.id: s.fact_ids for s in e.series}
    draft = build(e, planned=True)
    masks = {f.role: (1 << len(list(reader_sentences(f.text)))) - 1 for f in draft}
    first, middle, last = (set(f.refs) for f in rewrite(e, draft, masks))
    known = {f.id for f in e.facts} | {c.id for c in e.checks}
    assert (first | middle | last) <= known
    if e.topic.recipe in {"indicator_explainer", "ma20_breadth"}:
        rates, groups, coverage = (last, middle, first) if e.topic.recipe == "indicator_explainer" else (first, last, middle)
        assert {"ma_share", "up_share", *series["ma_history"]} <= rates
        assert {"ma_eligible", "ma_missing", "up_share", "joint_missing", series["coverage_history"][-2]} <= coverage
        assert {"ma_share", "stock_count", "joint_above", "joint_below"} <= groups
    elif e.topic.recipe == "volume_breadth":
        assert {*series["daily_cash"], *series["daily_breadth"]} <= first & last
        assert {"common_count", "joint_size", "joint_both", "joint_gain", "joint_loss",
                *series["common_breadth"], *series["daily_breadth"][-2:]} <= middle
    elif e.topic.recipe == "breadth_streak":
        assert {"up_share", "joint_size", "joint_both", "joint_gain", "joint_loss"} <= first
        assert set(series["daily_breadth"]) <= middle & last
    elif e.topic.recipe == "turnover_concentration":
        assert {"common_net", "rest_one", "common_count", "removed_one"} <= first
        assert {"common_count", "joint_both", "joint_gain", "joint_cut_up",
                "removed_half", "removed_one", "removed_two", "target_half", "target_two", "rest_half", "rest_two"} <= middle
        assert set(series["historical_net"]) <= last
    else:
        assert set(series["board_up_shares"]) <= first & middle
        assert {"joint_size", "joint_gain", "joint_loss"} <= first
        assert "joint_flat" in middle
        assert set(series["board_spread"]) <= last
        for prefix, target in (("board_up_rank_", middle), ("board_return_rank_", first)):
            assert {f.id for f in e.facts if f.id.startswith(prefix)} <= target & last
