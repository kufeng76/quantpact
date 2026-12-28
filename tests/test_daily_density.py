"""Plan separate explanations for fixed evidence, using only synthetic local batches."""
from fractions import Fraction

import pytest

from quantpact.daily_archived_copy import ARCHIVED_INSTRUCTIONS
from quantpact.daily_reading import method
from quantpact.daily_story import _level
from test_daily_story import A, B, C, D, DAYS, plan, proof, streak


@pytest.mark.parametrize("recipe", ["ma20_breadth", "indicator_explainer"])
def test_ma_count_gap_threshold_and_price_equality_are_distinct(recipe):
    # The rates agree, yet a smaller eligible population also means fewer names above.
    days = {day: {A: [10, 10, 1], B: [10, 10, 1]} for day in DAYS}
    days[DAYS[-1]] = {A: [11, 10, 1], B: [10, 10, 1], C: [11, 10, 1], D: [10, 10, 1]}
    first, middle, last = plan(proof(recipe, days)).sections
    rates, coverage, groups = (first, middle, last) if recipe == "ma20_breadth" else (last, first, middle)
    assert "站上占比压线，收涨占比压线" in rates.relation
    assert "站上家数少于收涨家数" in groups.relation
    assert "原始家数" in method(recipe) and "舍入" in method(recipe)
    assert "平盘" in rates.tasks[1] and "前收盘" in rates.tasks[1]
    assert "重合" in "".join(coverage.tasks)
    assert all(word not in "".join(groups.tasks) for word in ("放宽", "等于均线", "换组"))
    assert "缺历史" in groups.tasks[0] and "收涨状态" in groups.tasks[1] and "合格率" in groups.tasks[2]


def test_midpoint_cue_requires_exact_equality_even_when_the_printed_number_agrees():
    rates = [Fraction(n, 100000) for n in (49999, 50000, 50001)]
    assert {f"{float(rate):.2%}" for rate in rates} == {"50.00%"}
    assert list(map(_level, rates)) == ["未到中点", "压线", "严格越线"]
    assert "压线只指原始家数" in method("ma20_breadth")


@pytest.mark.parametrize("old_extra,new_extra,amount", [(2, 2, "相等"), (1, 3, "有别")])
def test_volume_isolates_cash_and_rising_members_on_the_correct_end(old_extra, new_extra, amount):
    days = {DAYS[0]: {A: [10, 10, 1], B: [11, 10, 2], C: [11, 10, old_extra]},
            DAYS[1]: {A: [11, 10, 8], B: [11, 10, 3], D: [10, 10, new_extra]}}
    first, middle, history = plan(proof("volume_breadth", days)).sections
    assert "前后独有组成交额" + amount in middle.relation
    assert "前期独有组全员收涨" in middle.relation and "末期独有组无人收涨" in middle.relation
    assert "同分母" in first.tasks[0]
    assert "成交额差" in middle.tasks[0]
    assert "前期" in middle.tasks[1] and "末期" in middle.tasks[1]
    assert "共同" in middle.tasks[2] and "收涨家数" in middle.tasks[2]
    assert all("独有组" not in task for task in history.tasks)
    assert "同日" in method("volume_breadth") and "跨日" in method("volume_breadth")


def test_no_exit_or_entry_is_different_from_a_group_with_zero_turnover():
    rows = {DAYS[0]: {A: [10, 10, 1]}, DAYS[1]: {A: [11, 10, 2], D: [10, 10, 0]}}
    second = plan(proof("volume_breadth", rows)).sections[1]
    assert "前期独有组为空" in second.relation and "末期独有组无人收涨" in second.relation
    assert "前后独有组成交额相等" in second.relation


def test_streak_gaps_have_one_owner_and_followup_tests_a_different_claim():
    first, middle, last = plan(streak((1, 1, 0, 1, 1, 1), skip=1)).sections
    assert "日期间隔" in first.tasks[2]
    assert all(term not in "".join(middle.tasks + last.tasks)
               for term in ("空日", "日期间隔", "位置", "点距"))
    assert "未达标" in middle.tasks[0] and "分母" in middle.tasks[0]
    assert "权重" in middle.tasks[1] and "对调" in middle.tasks[2]
    assert "中位" in last.tasks[0] and "触发日" in last.tasks[2]


def test_board_width_and_turnover_cuts_have_evidence_beyond_definitions():
    board = plan(proof("board_rank"))
    assert "首位板块内样本家数" in board.sections[1].relation
    assert "家数" in board.sections[1].tasks[0]
    turn = plan(proof("turnover_concentration"))
    assert "名额" in turn.sections[1].relation and "中间档" in turn.sections[0].tasks[1]
    assert "抵消" in turn.sections[0].tasks[2]


@pytest.mark.parametrize("old", [
    "放宽站上条件纳入等于均线者，换组家数最多受哪组限制？",
    "前期移出独有组时分子分母分别扣什么，若只删未收涨者何时占比不动？",
    "计算段内达标频率，未达标的有效观测要不要计入分母？",
])
def test_retired_tasks_stay_in_the_local_copy_guard(old):
    assert old in ARCHIVED_INSTRUCTIONS


@pytest.mark.parametrize("sh,growth,winners", [
    ((1, 1, 0), (1,), "互不重合"), ((0, 0), (0,), "完全相同"), ((1, 1), (1,), "部分重合")
])
def test_breadth_leaders_rechecked_against_counts_even_at_zero(sh, growth, winners):
    rows = {key: [10+up, 10, 1] for key, up in zip((A, B, C), sh)}
    rows["300001.SZ"] = [10+growth[0], 10, 1]
    middle = plan(proof("board_rank", {DAYS[0]: rows})).sections[1]
    assert "收涨家数与占比首位" + winners in middle.relation
    if not any(sh + growth):
        assert "无人收涨" in middle.tasks[0]


def test_archive_retains_pre_extension_dynamic_cues():
    from quantpact.daily_archived_copy import archived_relations
    for recipe, markers in {
        "volume_breadth": ("逐日收涨家数", "前后独有组成交额", "此前"),
        "ma20_breadth": ("站上占比离中点", None, "站上家数"),
        "breadth_streak": (None, None, "末期相对窗口中位数"),
        "turnover_concentration": (None, "各档预设名额", None),
        "board_rank": (None, "首位板块内样本家数", None)
    }.items():
        for section, marker in zip(plan(proof(recipe)).sections, markers, strict=True):
            if marker:
                previous, separator, _ = section.relation.partition("，" + marker)
                assert separator and archived_relations(section.relation) == (previous,)
            else:
                assert archived_relations(section.relation) == ()


def test_volume_rising_total_does_not_determine_per_name_average_or_prior_comparisons():
    rows = {DAYS[0]: {A: [10, 10, 4]}, DAYS[1]: {A: [10, 10, 3], B: [11, 10, 2]}}
    first, _, last = plan(proof("volume_breadth", rows)).sections
    assert "逐日金额较大" in first.relation and "平均每家成交额较小" in first.relation
    assert "此前没有入选配对" in last.relation
    assert "拿掉末期" in last.tasks[0]


def test_streak_uses_the_margin_once_and_distinguishes_a_fall_from_a_break():
    days = {d: {c: [11 if i < n else 10, 10, 1] for i, c in enumerate((A, B, C))}
            for d, n in zip(DAYS, (3, 2, 3))}
    first, _, last = plan(proof("breadth_streak", days)).sections
    assert "改作平盘" in first.tasks[0]
    assert "变小仍达标" in last.relation and "变小" in last.tasks[2]


@pytest.mark.parametrize("recipe", ["ma20_breadth", "indicator_explainer"])
def test_ma_zero_and_nonzero_above_have_distinct_remainder_and_full_rates(recipe):
    # Keep eligibility (4/6), the daily rate (2/6), and both threshold tests fixed.
    names = [f"60000{i}.SH" for i in range(6)]
    days = {day: {k: [10, 10, 1] for k in names[:4]} for day in DAYS}
    cases = []
    for above in (0, 1):
        days[DAYS[-1]] = {k: [10 + (i < above), 9 if i < 2 else 10, 1] for i, k in enumerate(names)}
        parts = plan(proof(recipe, days)).sections
        groups = parts[2 if recipe == "ma20_breadth" else 1]
        assert "站上家数少于收涨家数" in groups.relation
        assert {"ma_above", "ma_missing", "ma_eligible", "stock_count"} <= set(groups.fact_ids)
        cases.append(groups)
    empty, some = cases
    assert "无人站上" in empty.relation and "有成员站上" in some.relation
    assert "余下样本的缺历史占比不变" in empty.relation
    assert "余下样本的缺历史占比较大" in some.relation
    assert "全体站上占比与合格组相同" in empty.relation
    assert "全体站上占比与合格组有别" in some.relation
    assert "拆开已站上者" not in empty.tasks[1]
    # A task that used to be universal also remains blocked in its retired branch.
    assert some.tasks[1] in ARCHIVED_INSTRUCTIONS


def test_ma_all_above_leaves_no_remainder_to_divide_by():
    days = {day: {A: [10, 10, 1], B: [10, 10, 1]} for day in DAYS}
    days[DAYS[-1]] = {A: [11, 10, 1], B: [11, 10, 1]}
    groups = plan(proof("ma20_breadth", days)).sections[2]
    assert "余下样本为空" in groups.relation and "不算占比" in groups.relation
    assert "余下样本的缺历史占比" not in groups.relation and "占比" not in groups.tasks[0]
    assert "全体站上占比与合格组相同" in groups.relation


@pytest.mark.parametrize("zero", [True, False])
def test_constant_window_distinguishes_zero_from_proportional_riser_counts(zero):
    from quantpact import daily_composition as composition
    from daily_support import COPY

    days = {day: {f"60000{i}.SH": [10 + (not zero and i % 3 == 0), 10, 1] for i in range(n)}
            for day, n in zip(DAYS, (3, 3, 6))}
    evidence = proof("breadth_streak", days)
    final = plan(evidence).sections[2]
    assert "末期占比与窗口中位数相等" in final.relation
    assert "末期相对窗口中位数不变" not in final.relation
    if zero:
        assert "逐日均无人收涨" in final.relation and "无人收涨" in final.tasks[0]
    else:
        assert "逐日均有收涨者" in final.relation and "分母" in final.tasks[0]
    old = final.relation.partition("，末期占比与窗口中位数相等")[0] + "，末期相对窗口中位数不变"
    for text in (old, "窗口内读数都在中位数处，能认定逐日收涨家数始终相等吗？"):
        errors = composition._prose_issues(composition.parse_prose(COPY | {"summary": text}), evidence)
        assert any(issue["code"] == "meta" and issue["field"] == "summary" for issue in errors)
