"""Exercise the editor's choices on real recomputed evidence and the host wire."""
import json
from dataclasses import replace

import pytest

from quantpact import daily_composition as c
from quantpact.daily_host import _prompt
from quantpact.daily_policy import DailyPolicy
from test_daily_story import proof
from evaluations.r29.run import batch


def volume(new):
    return proof("volume_breadth", batch(dict(last=[4, 3], new=new, extra=new, cash=[4, 4]))["days"])


def wire(e, root, scope=None):
    policy = DailyPolicy(root, e.issue.account_alias, None)
    return _prompt("repair" if scope else "copy", c.writer_material(
        e, policy, synthetic=True, repair_scope=scope))


def test_empty_exclusive_groups_do_not_supply_alternative_headlines(tmp_path):
    for n in (0, 2):
        e = volume(n)
        content = wire(e, tmp_path)
        choices = next(s for s in content.splitlines() if s.startswith("alternatives "))
        if n:
            assert "进出" in choices
        else:
            assert "收涨家数" in choices and "独有" not in choices
            assert "换份名单再看收涨范围" not in content


def test_ma_followup_changes_the_target_of_the_opening(tmp_path):
    e = proof("ma20_breadth")
    end = next(s for s in wire(e, tmp_path).splitlines() if s.startswith("follow_up "))
    assert "中点" in end and "收涨" in end and "距离" in end


def test_repair_keeps_boundaries_without_reassigning_sibling_work(tmp_path):
    e = proof("breadth_streak")
    change = wire(e, tmp_path, {"comparison": {3}})
    assert json.loads(change.splitlines()[-1]) == {"changes": {"comparison": {"3": ""}}}
    assert "权重" in change and "期数" in change
    assert c.story(e).sections[1].tasks[1] not in change


def test_streak_same_list_has_a_real_check_beyond_saying_it_is_the_same():
    from test_daily_story import streak
    task = c.story(streak((1, 0, 1))).sections[-1].tasks[1]
    assert "共同" in task and "交集" in task


def test_editor_assignments_are_complete_and_scoped_before_dispatch():
    from quantpact.daily_editorial import allocate
    from quantpact.daily_topics import SPECS
    for recipe in SPECS:
        e = proof(recipe)
        sections = c.story(e).sections
        axes = [p.series[0] for p in c._PLANS[recipe]]
        allocation = allocate(axes, sections)
        assert tuple(allocation) == ("observation", "comparison", "context")
        assert len({op for group in allocation.values() for op in group}) == 9
        with pytest.raises(ValueError):
            allocate(axes, (sections[0], sections[0], sections[-1]))
        with pytest.raises(ValueError):
            allocate(axes, (*sections[:2], replace(sections[2], tasks=sections[0].tasks)))
        with pytest.raises(ValueError):
            allocate(axes[::-1], sections)


@pytest.mark.parametrize("scope", [None, {"context": {2}}])
def test_readers_already_have_the_bound_facts_in_the_word_budget(tmp_path, scope):
    e = volume(0)
    text = wire(e, tmp_path, scope)
    assert "每段只写一句" in text and "分号续写" in text
    assert "平均约百字" not in text
    assert "没有独有成员" in text and "交集" in text
    assert "人名" not in text


def test_tied_and_single_groups_never_imply_unobserved_subgroups(tmp_path):
    for end in (0, 10):
        e = proof("volume_breadth", batch(dict(last=[4, end], cash=[2]))["days"])
        choices = next(s for s in wire(e, tmp_path).splitlines() if s.startswith("alternatives "))
        assert "金额份额" not in choices and "收涨家数" in choices


def test_editorial_work_orders_cannot_be_published_as_copy(tmp_path):
    from daily_support import COPY

    e = volume(0)
    text = wire(e, tmp_path)
    line = next(s for s in text.splitlines() if s.startswith("解读每段只写一句"))
    with pytest.raises(c.WriterError) as caught:
        c.compose(e, c.editorial_outline(e), c.parse_prose(COPY | {"summary": line.split("。")[0]}))
    assert any(item["code"] == "meta" for item in caught.value.feedback)


@pytest.mark.parametrize("recipe", ("volume_breadth", "breadth_streak", "ma20_breadth"))
def test_no_chart_work_order_is_a_reader_claim(tmp_path, recipe):
    from daily_support import COPY
    e = volume(0) if recipe == "volume_breadth" else proof(recipe)
    lines = wire(e, tmp_path).splitlines()
    start = next(i for i, s in enumerate(lines) if s.startswith("解读每段只写一句"))
    for sentence in lines[start+1].split("。"):
        if any(term in sentence for term in ("段只", "资格段", "标题都")):
            with pytest.raises(c.WriterError) as caught:
                c.compose(e, c.editorial_outline(e), c.parse_prose(COPY | {"summary": sentence+"。"}))
            assert any(item["code"] == "meta" for item in caught.value.feedback)


def test_space_for_short_fact_sections_preserves_the_issue_target():
    from quantpact.daily_editorial import paragraph_target
    for length in (230, 320, 450, 520, 700):
        target = paragraph_target(length)
        assert 1200 <= 9 * target + 100 + length <= 1360
    assert paragraph_target(230) > paragraph_target(450) > paragraph_target(700)
    assert paragraph_target(1800) > 0


@pytest.mark.parametrize("size,leaders,required", [
    (10, 1, "单个"), (101, 1, "同向不足"), (101, 2, "恰好"), (101, 3, "多取"),
])
def test_turnover_checks_capacity_before_asking_about_the_boundary(size, leaders, required):
    from test_daily_story import DAYS
    codes = [f"600{i:03}.SH" for i in range(size)]
    days = {DAYS[0]: {k: [10, 10, 10] for k in codes},
            DAYS[1]: {k: [10, 10, 12 if n < leaders else 10] for n, k in enumerate(codes)}}
    mid = c.story(proof("turnover_concentration", days)).sections[1]
    assert required in mid.tasks[1]


def test_frequency_without_an_event_is_not_an_empty_denominator(tmp_path):
    p = wire(volume(0), tmp_path)
    assert "分母为空" in p and "命中为空" in p


def test_empty_rising_group_and_no_ma_decision_are_separate():
    e = proof("indicator_explainer", batch(dict(last=[0], new=3))["days"])
    plan = c.story(e)
    assert "无人收涨" in plan.question
    assert "缺历史" in plan.sections[1].tasks[1]
    assert "状态不同" not in plan.sections[1].tasks[1]


def test_alternatives_have_new_questions_not_fixed_headings(tmp_path):
    for recipe, feature in (("ma20_breadth", "中点"), ("turnover_concentration", "取整")):
        line = next(s for s in wire(proof(recipe), tmp_path).splitlines() if s.startswith("alternatives "))
        assert feature in line


def test_single_member_amount_change_is_identifiable():
    from test_daily_story import DAYS, A, B
    for names in ((A,), (A, B)):
        days = {d: {code: [10, 10, amount] for code in names} for amount, d in enumerate(DAYS[:4], 1)}
        task = c.story(proof("volume_breadth", days)).sections[0].tasks[2]
        assert ("唯一" in task) == (len(names) == 1)


def test_streak_changing_the_sample_does_not_require_an_overlap_explanation(tmp_path):
    for n in (0, 3):
        e = proof("breadth_streak", batch(dict(last=[4, 6], new=n, extra=n))["days"])
        p = wire(e, tmp_path)
        assert ("交集谈数量" in p) == (n == 0)
        assert ("末期逐日与共同" in p) == bool(n)


def test_changed_members_do_not_create_an_unassigned_cross_date_claim(tmp_path):
    e = proof("breadth_streak", batch(dict(last=[4, 6], new=3, extra=3))["days"])
    for scope in (None, {"context": {2}}):
        p = wire(e, tmp_path, scope)
        assert "只在名单对照处谈重合" not in p and "末期逐日与共同" in p


def test_no_above_group_checks_missing_status_instead_of_netting_counts(tmp_path):
    e = proof("ma20_breadth", batch(dict(last=[0], new=3, extra=3))["days"])
    p = wire(e, tmp_path)
    assert "站上与收涨的家数差" not in p
    assert "缺历史" in next(line for line in p.splitlines() if line.startswith("context分工"))


def test_changed_list_does_not_presume_a_changed_ratio(tmp_path):
    e = proof("volume_breadth", batch(dict(last=[0, 0], new=3, cash=[2]))["days"])
    assert "是否改变" in next(s for s in wire(e, tmp_path).splitlines() if s.startswith("alternatives "))
