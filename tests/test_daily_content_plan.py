import re

import pytest

from evaluations.r29.run import PLAN, batch
from quantpact import daily_composition as writing
from quantpact.daily_content_plan import plan
from quantpact.daily_host import _prompt
from quantpact.daily_policy import DailyPolicy
from quantpact.daily_study_brief import archived_tasks, tasks
from test_daily_cross import joint
from test_daily_study_flow import draft


def _sample(case_id):
    case = next(c for c in PLAN["normal"] if c["id"] == case_id)
    return joint(case["recipe"], batch(case)["days"])


@pytest.mark.parametrize("case_id,answer", [
    ("V1", "上涨占比却较小"), ("V2", "上涨占比也较大"), ("V3", "上涨占比不变"),
    ("V4", "上涨占比相较前期更小"),
    ("T1", "多于目标家数"), ("T2", "等于目标家数"), ("T3", "没有跨过零线"),
    ("B1", "没有交集"), ("B2", "只有等权榜另有并列者"), ("B3", "只有收涨占比榜另有并列者"),
    ("M1", "大于当日"), ("M2", "小于当日"), ("M3", "等于当日"),
    ("S1", "此前另有达标期"), ("S2", "末期没有达标"), ("S3", "仅看共同成员，末期仍达标"),
    ("W1", "末期接续了前期"), ("W2", "收涨者全部具备均线资格"),
    ("E1", "收涨者全部具备均线资格"), ("E2", "收涨者中有历史不足者"),
])
def test_every_study_uses_its_own_verified_answer_and_scoped_job(tmp_path, case_id, answer):
    e = _sample(case_id)
    selected = plan(e)
    assert answer in selected.answer
    assert len(set(selected.work)) == 5
    assert not re.search("[a-zA-Z0-9%{}]|亿元|为何|为什么|原因|何以|成因", selected.focus + selected.answer)
    assert tasks(e.topic.recipe, e) == selected.work
    policy = DailyPolicy(tmp_path, e.issue.account_alias, None)
    for repair in (False, True):
        material = writing.writer_material(e, policy, synthetic=True, column=True,
                                           repair_scope={"comparison": {1}} if repair else None)
        prompt = _prompt("repair" if repair else "copy", material)
        assert all(token in prompt.splitlines()[0] for token in (selected.focus, selected.answer))
        for i, task in enumerate(selected.work):
            assert prompt.count(task) == int(not repair or i == 1)
        assert all(token not in prompt for token in
                   (e.issue.batch_digest, e.issue.as_of, "600001", "亿元", "%", "{{", "从未站上"))
        if case_id == "V2":
            assert "交叉分组" in prompt and "前期扣除独有成员" not in prompt


def test_prose_assignment_changes_when_the_comparison_changes():
    second = [plan(_sample(k)).work[1] for k in ("V2", "V3", "V4")]
    assert len(set(second)) == 3 and "加权" in second[2]
    assert "分子大小" in plan(_sample("M3")).work[2]
    assert "本期收盘未高于本期均线" in plan(_sample("M3")).work[-1]
    assert "原来缺历史的收涨者" not in plan(_sample("E1")).work[-1]
    assert "原来缺历史的收涨者" in plan(_sample("E2")).work[-1]
    assert "并列" in plan(_sample("T1")).work[1]
    assert "不足目标" in plan(_sample("T2")).work[1]
    assert "打破" not in plan(_sample("B1")).work[1]
    assert "打破" in plan(_sample("B3")).work[1]
    auto = plan(joint("breadth_streak", batch(PLAN["auto"])["days"]))
    assert "只含末期" in auto.answer
    assert "不再达标" in auto.work[1]
    assert "达到最低值的期数严格多于其余期数" in auto.work[2]
    assert "本期和下一期都收涨" in auto.work[-1]
    assert "为何能达标" in plan(_sample("S2")).work[1]


def test_unselected_or_mismatched_evidence_does_not_support_a_heading():
    sample = _sample("V2")
    with pytest.raises(ValueError, match="题材"):
        tasks("breadth_streak", sample)
    changed = tuple(row.model_copy(update={"value": "0"}) if row.id == "turnover" else row
                    for row in sample.facts)
    with pytest.raises(ValueError, match="成交总额"):
        plan(sample.model_copy(update={"facts": changed}))


def test_old_and_new_writing_guides_still_cannot_be_published_as_prose():
    e = _sample("V2")
    for task in (archived_tasks(e.topic.recipe)[3], plan(e).work[1]):
        prose = draft().model_copy(update={"comparison": (task,)})
        assert any(issue["code"] == "meta" and issue["field"] == "comparison"
                   for issue in writing._prose_issues(prose, e, planned=True))
