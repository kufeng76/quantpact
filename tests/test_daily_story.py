"""Only synthetic, independently recomputed batches enter the story planner."""
from dataclasses import FrozenInstanceError
from fractions import Fraction
from itertools import product, takewhile
import re

import pytest

from quantpact.daily_check import recheck
from quantpact.daily_evidence import bind
from quantpact.daily_recipes import compute
from quantpact.daily_topics import SPECS
from test_daily_recipes import batch, example, topic


def proof(recipe, days=None, empty=()):
    issue, data = batch(days or example(), empty)
    t = topic(recipe)
    return bind(issue, t, compute(issue, t, data), recheck(issue, t, data))


def plan(e):
    from quantpact.daily_story import story
    return story(e)


@pytest.mark.parametrize("recipe", SPECS)
def test_immutable_traceable_and_only_qualitative_questions(recipe):
    e = proof(recipe)
    s = plan(e)
    assert tuple(p.role for p in s.sections) == ("observation", "comparison", "context")
    words = [s.question, s.angle]
    for p in s.sections:
        assert p.fact_ids and len(set(p.fact_ids)) == len(p.fact_ids)
        assert set(p.fact_ids) <= {f.id for f in e.facts}
        assert set(p.check_ids) <= {c.id for c in e.checks}
        assert type(p.tasks) is tuple and len(p.tasks) == 3
        words.extend((p.relation, p.boundary, *p.tasks))
    assert all(re.fullmatch(r"[\u4e00-\u9fff，、？]+", w) for w in words)
    assert len({q for p in s.sections for q in p.tasks if q.endswith("？")}) == 9
    with pytest.raises(FrozenInstanceError):
        s.sections[0].relation = "不应改动"
    private = "甲乙股份秘密"
    changed = e.model_copy(update={
        "issue": e.issue.model_copy(update={"column": private}),
        "topic": e.topic.model_copy(update={"reasons": (private,)}),
        "facts": tuple(f.model_copy(update={"source": private}) for f in e.facts),
        "series": tuple(series.model_copy(update={"label": private}) for series in e.series),
    })
    assert plan(changed) == s


DAYS = [f"2025-01-{i:02}" for i in range(1, 21)]
A, B, C, D = [f"60000{i}.SH" for i in range(4)]


def test_each_endpoint_uses_its_own_unique_members():
    def effect(before, after):
        return "较大" if after > before else "较小" if after < before else "不变"

    for a, b, x, c, d, y in product((0, 1), repeat=6):
        days = {DAYS[0]: {A: [10, 10-a, 1], B: [10, 10-b, 1], C: [10, 10-x, 1]},
                DAYS[1]: {A: [10+c, 10, 2], B: [10+d, 10, 2], D: [10+y, 10, 2]}}
        first, second, last = plan(proof("volume_breadth", days)).sections
        left, right = Fraction(a+b+x, 3), Fraction(c+d+y, 3)
        assert "逐日上涨占比" + effect(left, right) in first.relation
        assert "前期扣除独有成员后占比" + effect(left, Fraction(a+b, 2)) in second.relation
        assert "末期加回独有成员后占比" + effect(Fraction(c+d, 2), right) in second.relation
        assert {"up_share_"+DAYS[0], "common_prior_share", "common_up_share", "up_share"} <= set(second.fact_ids)
        assert "无人收涨" in second.boundary and "全员收涨" in second.boundary
        assert ("有收涨范围变小的配对" in last.relation) == (left > right)


def test_eligible_intersection_is_not_above_and_up():
    groups = [{c for c, keep in zip((A, B, C), bits) if keep} for bits in product((0, 1), repeat=3)]
    for size, rising in product(range(1, 4), range(4)):
        counts = {len(e & u) for e, u in product(groups, repeat=2) if len(e) == size and len(u) == rising}
        days = {day: {c: [11, 11, 1] for c in (A, B, C)[:size]} for day in DAYS[:-1]}
        days[DAYS[-1]] = {c: [10, 9 if i < rising else 10, 1] for i, c in enumerate((A, B, C))}
        for recipe in ("ma20_breadth", "indicator_explainer") if size < 3 else ("ma20_breadth",):
            s = plan(proof(recipe, days))
            coverage = s.sections[int(recipe == "ma20_breadth")]
            assert {"up_share", "stock_count", "ma_eligible", "ma_missing"} <= set(coverage.fact_ids)
            assert ("重合家数确定" in coverage.relation) == (len(counts) == 1)
            assert ("必有重合" in coverage.relation) == (min(counts) > 0)
            assert ("收涨者可能全在合格组外" in coverage.relation) == (rising > 0 and min(counts) == 0)
            assert ("收涨者能全部合格" in coverage.relation) == (rising > 0 and max(counts) == rising)
            assert "含当日" in coverage.boundary and "补" in coverage.boundary


def streak(flags, skip=None):
    days = {DAYS[i+(skip is not None and i >= skip)]: {A: [11, 10, 1], B: [10+flag, 10, 1]}
            for i, flag in enumerate(flags)}
    return proof("breadth_streak", days, [DAYS[skip]] if skip is not None else [])


def test_frequency_does_not_decide_order_or_followup():
    for flags in product((0, 1), repeat=6):
        first, second, last = plan(streak(flags)).sections
        length = sum(takewhile(bool, reversed(flags)))
        assert ("末期压线" in first.relation) == (length == 0)
        assert ("仅末期" in first.relation) == (length == 1)
        assert ("前后段频率相等" in second.relation) == (sum(flags[:3]) == sum(flags[3:]))
        assert ("末期达标无后续" in last.relation) == bool(flags[-1])
        assert ("无可验证配对" in last.relation) == (not any(flags[:-1]))
        assert ("验证日压线" in last.relation) == any(a > b for a, b in zip(flags, flags[1:]))
        assert last.check_ids == ("counterexamples",)


def test_gaps_do_not_count_as_failures_and_falling_can_still_pass():
    first, _, last = plan(streak((1, 0, 1), skip=1)).sections
    assert "已知空日" in first.relation
    assert "无可验证配对" in last.relation and "验证日压线" not in last.relation
    days = {d: {c: [11 if j < n else 10, 10, 1] for j, c in enumerate((A, B, C))}
            for d, n in zip(DAYS, (3, 2, 0))}
    last = plan(proof("breadth_streak", days)).sections[-1]
    assert "变小仍达标" in last.relation and "验证日压线" not in last.relation


def test_ties_reversal_shortfall_and_touching_zero():
    first, middle, last = plan(proof("turnover_concentration")).sections
    assert "跨零" in first.relation and "并列超额" in middle.relation
    assert "本对命中" in last.relation
    keys = [f"600{i:03}.SH" for i in range(101)]
    days = {DAYS[0]: {k: [10, 10, 10] for k in keys},
            DAYS[1]: {k: [10, 10, 5 if k == A else 10] for k in keys}}
    first, middle, last = plan(proof("turnover_concentration", days)).sections
    assert "原净额在零线下方" in first.relation and "归零" in first.relation
    assert "同向不足" in middle.relation and "本对未命中" in last.relation


@pytest.mark.parametrize("price,expected", [(105, "首位部分重合"), (104, "首位没有交集"), (106, "首位相同")])
def test_board_ties_and_unequal_denominators(price, expected):
    days = {DAYS[0]: {A: [110, 100, 2], B: [100, 100, 1], "300001.SZ": [price, 100, 1]}}
    first, middle, last = plan(proof("board_rank", days)).sections
    assert ("等权首位并列" in first.relation) == (price == 105)
    assert "板内分母有别" in middle.relation and expected in last.relation
    assert {"board_return_rank_sh", "board_up_rank_sh", "spread"} <= set(last.fact_ids)


@pytest.mark.parametrize("recipe,key,changes", [
    ("ma20_breadth", "ma_missing", {"value": "1"}),
    ("indicator_explainer", "up_share", {"status": "conflict"}),
    ("volume_breadth", "common_prior_share", {"as_of": DAYS[0]}),
    ("volume_breadth", "entered", {"value": "1"}),
    ("board_rank", "board_up_rank_growth", {"value": "4"}),
    ("turnover_concentration", "rest_half", {"value": "0"}),
    ("breadth_streak", "observed", {"value": "0"}),
    ("breadth_streak", "first_half_share", {"as_of": DAYS[8]}),
])
def test_refuse_conflicting_or_absent_support(recipe, key, changes):
    e = proof(recipe)
    assert key in {f.id for f in e.facts}
    with pytest.raises(ValueError):
        plan(e.model_copy(update={"facts": tuple(f for f in e.facts if f.id != key)}))
    with pytest.raises(ValueError):
        plan(e.model_copy(update={"facts": tuple(f.model_copy(update=changes) if f.id == key else f for f in e.facts)}))
    with pytest.raises(ValueError):
        plan(e.model_copy(update={"checks": tuple(c for c in e.checks if c.id != "independent")}))


def test_zero_denominator_history_is_not_an_observed_reversal():
    days = {DAYS[0]: {C: [10, 10, 1]},
            DAYS[1]: {A: [10, 10, 1], B: [10, 10, 1]},
            DAYS[2]: {A: [10, 10, 2], B: [10, 10, 1]}}
    last = plan(proof("turnover_concentration", days)).sections[-1]
    assert "此前无可比净额" in last.relation


@pytest.mark.parametrize("recipe", SPECS)
def test_reject_inconsistent_counterexample_dates(recipe):
    e = proof(recipe)
    checks = tuple(c.model_copy(update={"detail": c.detail.replace("的日期为", "的日期为2099-01-01、")})
                   if c.id == "counterexamples" else c for c in e.checks)
    with pytest.raises(ValueError):
        plan(e.model_copy(update={"checks": checks}))


def test_both_rankings_can_tie_without_an_outside_board():
    rows = {A: [101, 100, 2], "300001.SZ": [101, 100, 1]}
    first, middle, last = plan(proof("board_rank", {DAYS[0]: rows})).sections
    assert "首位并列" in first.relation and "首位并列" in middle.relation
    assert "首位相同" in last.relation and "首尾" in last.tasks[1]


def test_crossing_half_does_not_imply_consecutive_observations():
    e = streak((1, 1, 1), skip=2)
    first, _, last = plan(e).sections
    assert "仅末期" in first.relation and "跨已知空日被剔除" in last.relation
    assert "都续达标" in last.relation
    facts = tuple(f.model_copy(update={"value": "0"}) if f.id == "gaps" else f for f in e.facts)
    with pytest.raises(ValueError):
        plan(e.model_copy(update={"facts": facts}))


def test_question_switches_with_equal_and_changed_breadth_and_single_hit():
    days = {day: {A: [10, 10, i]} for i, day in enumerate(DAYS[:3], start=1)}
    flat = plan(proof("volume_breadth", days))
    days[DAYS[2]][A][0] = 11
    rising = plan(proof("volume_breadth", days))
    assert "同步" not in flat.question and flat.angle != rising.angle
    single = plan(proof("breadth_streak", days))
    days[DAYS[1]][A][0] = 11
    assert single.angle != plan(proof("breadth_streak", days)).angle


def test_earlier_missing_ma_does_not_block_current_valid_overlap():
    days = example()
    days[DAYS[0]] = {D: [10, 10, 1]}
    days[DAYS[1]] = {A: [10, 10, 1]}
    days["2025-01-21"] = days[DAYS[-1]]
    s = plan(proof("ma20_breadth", days))
    assert "收涨者" in s.sections[1].relation


def change_values(e, **values):
    return e.model_copy(update={"facts": tuple(f.model_copy(update={"value": str(values[f.id])})
                                               if f.id in values else f for f in e.facts)})


@pytest.mark.parametrize("key", ["window_min", "window_median", "window_max"])
@pytest.mark.parametrize("changes", [{"value": "90"}, {"comparison": DAYS[1]}])
def test_streak_window_statistics_match_daily_values_and_start(key, changes):
    e = streak((1, 1, 1))
    facts = tuple(f.model_copy(update=changes) if f.id == key else f for f in e.facts)
    with pytest.raises(ValueError):
        plan(e.model_copy(update={"facts": facts}))


def test_streak_window_projects_the_exact_median_once_and_indexes_chart_order():
    # The middle rates are one third and one half. Averaging the projected
    # percentages instead of the fractions can change the last digit.
    days = {day: {c: [10 + (i < up), 10, 1] for i, c in enumerate((A, B, C)[:total])}
            for day, (up, total) in zip(DAYS, ((0, 3), (1, 3), (1, 2), (3, 3)))}
    e = proof("breadth_streak", days)
    ids = ("window_min", "window_median", "window_max")
    assert next(f.value for f in e.facts if f.id == "window_median") == "41." + "6"*45 + "7"
    assert set(ids) <= set(plan(e).sections[-1].fact_ids)
    with pytest.raises(ValueError):
        plan(change_values(e, window_median="41." + "6"*46))
    series = tuple(s.model_copy(update={"fact_ids": ids[::-1]}) if s.id == "breadth_range" else s
                   for s in e.series)
    with pytest.raises(ValueError):
        plan(e.model_copy(update={"series": series}))


@pytest.mark.parametrize("size,deltas,cut,count,rest", [
    (10, (4, 3, 2), "two", 2, 2),            # All targets round to one.
    (200, (4, 4, 4, 3, 2), "one", 4, 2),     # The narrow tie already covers the next target.
    (200, (4, -1), "two", 2, -2),            # All same-sign candidates were already removed.
])
def test_turnover_cannot_extend_a_covered_cut_or_an_exhausted_pool(size, deltas, cut, count, rest):
    before = {f"600{i:03}.SH": [10, 10, 1000000] for i in range(size)}
    after = before | {f"600{i:03}.SH": [10, 10, (10+delta)*100000] for i, delta in enumerate(deltas)}
    e = proof("turnover_concentration", {DAYS[0]: before, DAYS[1]: after})
    plan(e)
    updates = {"removed_"+cut: {"value": str(count)}, "rest_"+cut: {"value": str(rest)},
               "removed_share_"+cut: {"numerator": str(count), "value": str(Fraction(count*100, size))}}
    facts = tuple(f.model_copy(update=updates[f.id]) if f.id in updates else f for f in e.facts)
    with pytest.raises(ValueError):
        plan(e.model_copy(update={"facts": facts}))


def change_note(e, key, old, new):
    checks = tuple(c.model_copy(update={"detail": c.detail.replace(old, new)}) if c.id == key else c
                   for c in e.checks)
    assert checks != e.checks
    return e.model_copy(update={"checks": checks})


def test_volume_opposites_include_nonqualifying_pairs_and_reject_false_counts():
    days = {DAYS[0]: {A: [10, 10, 10], B: [11, 10, 10], C: [11, 10, 10]},
            DAYS[1]: {A: [11, 10, 1], D: [10, 10, 1]},
            DAYS[2]: {A: [11, 10, 2], D: [10, 10, 2]}}
    e = proof("volume_breadth", days)
    last = plan(e).sections[-1]
    assert "有名单切换后高低对调" in last.relation and "所有有交集" in last.boundary
    assert "common_prior_share_" + DAYS[1] in last.fact_ids and "contrast" in last.check_ids
    with pytest.raises(ValueError):
        plan(change_note(e, "contrast", DAYS[1], DAYS[2]))
    with pytest.raises(ValueError):
        plan(change_values(e, opposite=0))
    flat = proof("volume_breadth", {k: days[k] for k in DAYS[1:3]})
    with pytest.raises(ValueError):
        plan(change_values(flat, opposite=1))


def test_volume_earlier_date_and_group_counts_are_rechecked():
    days = {day: {A: [10+flag, 10, i+1]} for i, (day, flag) in enumerate(zip(DAYS, (1, 0, 1, 1)))}
    e = proof("volume_breadth", days)
    with pytest.raises(ValueError):
        plan(change_note(e, "counterexamples", "日期为"+DAYS[1], "日期为"+DAYS[2]))
    with pytest.raises(ValueError):
        plan(change_values(e, both_up=0, breadth_flat=2))
    with pytest.raises(ValueError):
        plan(change_values(e, **{"exited_"+DAYS[2]: 1}))


def test_volume_earlier_empty_intersection_is_excluded():
    e = proof("volume_breadth", {DAYS[0]: {B: [10, 10, 1]}, DAYS[1]: {A: [11, 10, 2]},
                                 DAYS[2]: {A: [10, 10, 3]}})
    assert "common_count_"+DAYS[1] in plan(e).sections[-1].fact_ids
    with pytest.raises(ValueError):
        plan(change_values(e, comparable=2))


@pytest.mark.parametrize("change", [{"gaps": 1}, {"falls": 1, "flat": 1}])
def test_streak_all_observed_cannot_have_gaps_or_falls(change):
    with pytest.raises(ValueError):
        plan(change_values(streak((1, 1, 1)), **change))


def test_streak_tail_and_censored_directions_must_be_jointly_possible():
    days = {d: {c: [11 if j < n else 10, 10, 1] for j, c in enumerate((A, B, C))}
            for d, n in zip(DAYS[::2], (3, 2, 2))}
    e = proof("breadth_streak", days, [DAYS[1]])
    assert "起点是紧邻前项" in plan(e).sections[0].relation
    # The only possible fall is across the gap before the run. The run itself must be flat.
    with pytest.raises(ValueError):
        plan(change_values(e, falls=1, flat=0))


def test_streak_boundary_with_gap_after_a_nontrigger():
    e = streak((0, 1, 1), skip=1)
    assert "起点是紧邻前项" in plan(e).sections[0].relation
    changed = e.model_copy(update={"facts": tuple(
        f.model_copy(update={"value": "1", "comparison": f.as_of}) if f.id == "streak" else f
        for f in e.facts)})
    with pytest.raises(ValueError):
        plan(changed)


def test_ma_all_historical_hits_must_match_their_own_daily_ratio():
    days = {d: {A: [10, 10, 1]} for d in DAYS}
    days[DAYS[-1]][A][1] = 9
    days["2025-01-21"] = {A: [10, 10, 1]}
    days["2025-01-22"] = {A: [10, 10, 1]}
    e = proof("ma20_breadth", days)
    with pytest.raises(ValueError):
        plan(change_note(e, "counterexamples", "日期为"+DAYS[-1], "日期为2025-01-21"))


@pytest.mark.parametrize("flags,required", [
    ((0, 0, 0), "达标事件"), ((0, 0, 1), "末期"), ((1, 1, 1), "续达标"), ((1, 0, 0), "触发日"),
])
def test_followup_only_occupies_one_task_and_membership_is_bound(flags, required):
    e = streak(flags)
    last = plan(e).sections[-1]
    window, membership, follow = last.tasks
    assert "窗口" in window and "共同" in membership and required in follow
    assert all(word not in window+membership for word in ("验证", "触发", "后续", "中断"))
    assert {"common_up_share", "common_count", "entered", "exited", "up_share"} <= set(last.fact_ids)
    assert "共同" in last.relation
    with pytest.raises(ValueError):
        plan(change_values(e, common_count=1))


def test_followup_does_not_invent_missing_members_or_observations():
    rows = {day: {k: [11, 10, 1] for k in (A, B, C)} for day in DAYS[:3]}
    rows[DAYS[2]] = {A: [10, 10, 1], B: [11, 10, 1], D: [11, 10, 1]}
    last = plan(proof("breadth_streak", rows)).sections[-1]
    assert "共同占比压线" in last.relation and "末期独有" in last.tasks[1]
    censored = plan(streak((1, 0, 1), skip=1)).sections[-1]
    assert "空日" in censored.tasks[-1] and "续达标" not in censored.tasks[-1]
