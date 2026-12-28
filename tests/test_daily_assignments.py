"""Exercise the full writer request, including the unanswered part of scoped repairs."""
import json

import pytest

from evaluations.r29 import run
from quantpact import daily_composition as c
from quantpact.daily_host import _prompt
from test_daily_story import proof, streak
from test_r29_archived_columns import REGRESSION


def wire(e, repair=None):
    _, panels, charts = c._prepare(e)
    material = c.brief(e, panels, charts, c.story(e), True, repair, ())
    return _prompt("repair" if repair else "copy", material)


def jobs(prompt):
    return prompt.split("只写以下位置", 1)[1].split("硬性限制", 1)[0]


def test_second_streak_review_topics_stay_with_the_fixed_sentences():
    from quantpact.daily_article import reader_sentences

    version = json.loads((REGRESSION/"arch01-failures.json").read_text())["S1"]["versions"][1]
    pairs = []
    for pair in version["pairs"]:
        objection = version["objections"][pair["objection"]-1]
        pairs.append(tuple(list(reader_sentences(version["fields"][p["block_id"]]))[p["sentence"]-1][0]
                           for p in (objection, pair)))
    assert "已知空日打断" in pairs[0][0] and "倒查" in pairs[0][1]
    assert "触发日记为" in pairs[1][0] and "取前一项达标日" in pairs[1][1]
    assert "压线" in pairs[2][0] and "严格过半" in pairs[2][1]

    case = next(row for row in run.PLAN["normal"] if row["id"] == "S1")
    e = proof(case["recipe"], run.batch(case)["days"])
    for scope in (None, {"observation": {1}}, {"context": {2}}):
        prompt = wire(e, scope)
        tasks = jobs(prompt)
        assert not any(s in tasks for s in ("倒查", "已知空日", "中断", "触发日", "压线", "后项"))
        assert all(s in prompt for s in ("连续中断条件", "触发日归属", "严格门槛", "贴线读图"))


def test_streak_order_test_requires_a_possible_swap_and_actual_weights():
    equal = jobs(wire(streak((0, 0, 0, 1))))
    unequal = jobs(wire(streak((1, 1, 1, 1, 1))))
    assert "段长相同" in equal and "对调" in equal
    assert "段长不同" in unequal and "对调" not in unequal


def test_repair_does_not_reassign_a_topic_because_other_slots_are_absent():
    e = streak((1, 0, 1, 0, 1))
    full = jobs(wire(e))
    prompt = wire(e, {"context": {2}})
    assert json.loads(prompt.splitlines()[-1]) == {"changes": {"context": {"2": ""}}}
    first, second = next(s for s in full.splitlines() if s.startswith("context "))[8:].split("。另段：")
    assert second in jobs(prompt) and first not in jobs(prompt)
    assert "其余段已分工" in prompt


@pytest.mark.parametrize("case", run.PLAN["normal"], ids=lambda row: row["id"])
def test_every_column_and_repair_use_the_same_global_allocation(case):
    from quantpact.daily_assignments import allocate
    from quantpact.daily_article import _unsafe

    e = proof(case["recipe"], run.batch(case)["days"])
    _, panels, _ = c._prepare(e)
    work = allocate(e, tuple(p.series[0] for p in panels))
    used = {topic for row in work.covered for topic in row.topics}
    full = wire(e)
    tasks = [t for pair in (*work.sections, work.ending) for t in pair]
    assert len(tasks) == len({task.topic for task in tasks}) == 8
    for task in tasks:
        assert task.topic not in used and jobs(full).count(task.guide) == 1
        assert not _unsafe(task.guide, {}, ())
    for section, pair in zip(c.story(e).sections, work.sections, strict=True):
        for i, task in enumerate(pair, 1):
            patch = wire(e, {section.role: {i}})
            assert [t for t in tasks if t.guide in jobs(patch)] == [task]
            assert all(t.topic in patch for t in tasks if t != task)
            assert all(t in patch and t not in jobs(patch) for t in section.tasks)


def test_falling_share_alone_does_not_supply_a_trigger_date():
    from test_daily_story import A, B, C, DAYS

    days = {d: {c: [10+(i<n), 10, 1] for i, c in enumerate((A, B, C))}
            for d, n in zip(DAYS, (3, 2, 2))}
    assert "触发日归属" not in wire(proof("breadth_streak", days))


def test_new_fixed_derivation_or_another_section_preempts_a_candidate(monkeypatch):
    from quantpact import daily_assignments as desk
    from dataclasses import replace

    e = streak((1, 0, 1, 1))
    original = desk._candidates

    def with_collisions(key, facts):
        if key == "breadth_range":
            yield desk.Task("严格门槛", "重问前节推论中的严格门槛")
            yield desk.Task("分段图的期数", "重问别处图注中的期数")
            yield desk.Task("连续中断条件", "重问中断的规则")
            yield desk.Task("同占比下的家数", "重问前节解读中的家数")
            yield desk.Task("新窗中的记录差", "重问留给结尾的新窗观察")
        yield from original(key, facts)

    monkeypatch.setattr(desk, "_candidates", with_collisions)
    assert "重问" not in jobs(wire(e))
    fixed = desk._FIXED["daily_breadth"]
    monkeypatch.setitem(desk._FIXED, "daily_breadth", replace(fixed, finding=(*fixed.finding, "全窗共同名单")))
    with pytest.raises(ValueError, match="独立"):
        wire(e)


def test_covered_conditions_are_not_reassigned_across_ma_or_volume():
    for missing in (0, 3):
        e = proof("ma20_breadth", run.batch({"new": missing, "last": [4]})["days"])
        active = jobs(wire(e))
        assert ("合格组内的收涨" in active) == bool(missing)
        assert "等于均线" not in active and "相等时" not in active
    from test_daily_story import A, DAYS
    e = proof("volume_breadth", {d: {A: [10, 10, n+1]} for n, d in enumerate(DAYS[:3])})
    active = jobs(wire(e))
    assert "共用" not in active and "未入选配对" not in active
    assert "收涨组的金额份额" not in active


def test_streak_lead_leaves_the_continuation_answer_to_the_summary():
    active = jobs(wire(streak((0, 1, 1))))
    lead = next(line for line in active.splitlines() if line.startswith("lead "))
    assert "家数" in lead and "追到" not in lead and "接续" not in lead


def test_ties_and_uniform_outcomes_do_not_force_the_same_example_twice():
    for case in run.PLAN["normal"]:
        if case["id"] not in {"B1", "B2", "T1", "T2"}:
            continue
        active = jobs(wire(proof(case["recipe"], run.batch(case)["days"])))
        if case["id"].startswith("B"):
            assert ("互换" in active) == (case["id"] == "B1")
        else:
            assert ("本期边界并列" in active) == (case["id"] == "T1")

    same = proof("volume_breadth", run.batch({"last": [0, 0], "cash": [4]})["days"])
    assert jobs(wire(same)).count("抵消") <= 1


def test_archived_and_active_orders_are_both_protected_from_literal_reuse():
    from test_daily_column import payload

    e = streak((0, 1, 1))
    active = next(s for s in jobs(wire(e)).splitlines() if s.startswith("context ")).split("。另段：")[1]
    old = "解释为什么中断记在触发日而判定要看后项，末期如何处理"
    for text in (old, active):
        with pytest.raises(c.WriterError) as err:
            c.compose(e, c.editorial_outline(e), c.parse_prose(payload() | {"summary": text+"。"}))
        assert any(row["field"] == "summary" and row["code"] == "meta" for row in err.value.feedback)


def test_cover_lead_and_summary_instructions_cannot_be_reader_copy():
    from test_daily_column import payload

    e = streak((0, 1, 1))
    task = jobs(wire(e))
    for key in ("lead", "summary", "cover_line", "title"):
        text = next(row[len(key)+1:] for row in task.splitlines() if row.startswith(key+" "))
        if key == "summary":
            text = "摘要只答本期能否接续此前记录，注明样本范围，不列判定规则"
        errors = list(c._prose_issues(c.parse_prose(payload() | {key:text+"。"}), e)) if key in ("lead","summary") else []
        if key in ("lead","summary"):
            assert any(f["field"] == key and f["code"] == "meta" for f in errors)
        else:
            with pytest.raises(c.WriterError):
                c.parse_prose(payload() | {key:text})


def test_single_member_boards_do_not_promise_a_rank_reversal():
    from test_daily_story import DAYS

    days = {d: {"600000.SH":[11,10,1], "300001.SZ":[9,10,1]} for d in DAYS[:2]}
    text = jobs(wire(proof("board_rank", days)))
    assert "次序仍有变化余地" not in text
    assert "等权排名还取决于什么" in text


def test_empty_complement_is_not_claimed_to_need_another_partition():
    from test_daily_story import A, DAYS
    days = {d: {A:[10+i,9+i,1]} for i,d in enumerate(DAYS[:20])}
    e = proof("ma20_breadth", days)
    assert int(next(row for row in e.facts if row.id=="ma_above").value) == 1
    active = jobs(wire(e))
    assert "未站上者的判定资格" not in active and "假设另有样本" in active


def test_opening_instruction_alone_is_not_reader_copy():
    from test_daily_column import payload
    e = streak((0, 1, 1))
    lead = "末期收涨家数与样本家数，不先问连续长度或能否延续。"
    issues = list(c._prose_issues(c.parse_prose(payload() | {"lead": lead}), e))
    assert any(f["field"] == "lead" and f["code"] == "meta" for f in issues)
