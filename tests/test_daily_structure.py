"""Exercise dated comparisons, exact threshold changes and protected plan editions."""
from fractions import Fraction
import json
from pathlib import Path

import pytest

from evaluations.r29.run import batch
from quantpact import daily_composition as writing
from quantpact.daily_article import resolve_text, validate_copy
from quantpact.daily_renew import _sentences, renew
from quantpact.daily_structure import _range, references
from quantpact.daily_study import build
from test_daily_cross import joint
from test_daily_study import research
from test_daily_study_flow import draft
from test_daily_story import A, B, DAYS


DATA = json.loads((Path(__file__).parents[1] / "evaluations/r29/cases.json").read_text())
CASES = {v["id"]: v for v in DATA["normal"]} | {"AUTO": DATA["auto"]}


def proof(key):
    case = CASES[key]
    return joint(case.get("recipe", "breadth_streak"), batch(case)["days"])


@pytest.mark.parametrize("key", CASES)
def test_new_plan_uses_the_original_outline_and_cannot_reinterpret_old_copy(key):
    e = proof(key)
    outline, prose = writing.editorial_outline(e), draft()
    assert writing._prepare(e, planned=True)[0] == outline
    for planned in (False, True):
        article = writing.compose(e, outline, prose, planned=planned)
        assert writing.compose(e, outline, prose, source=article) == article
        assert not validate_copy(article, e)
        for block, result in zip(article.blocks, build(e, planned=planned), strict=True):
            assert result.text in resolve_text(block.text, e)
            if planned:
                assert "最近这对" not in result.text
            available = {f.id for f in e.facts} | {c.id for c in e.checks}
            assert len(set(result.refs)) == len(result.refs) and set(result.refs) <= available


@pytest.mark.parametrize("key,peak,end,relation", [
    ("V1", 80, 40, "小于"), ("V2", 30, 30, "等于"), ("V3", 50, 0, "小于")])
def test_dates_distinguish_the_included_last_pair_from_the_latest_excluded_peak(key, peak, end, relation):
    e = proof(key)
    last = build(e, planned=True)[-1].text
    assert f"最大为{peak}.00个百分点" in last and "2025-04-16和2025-04-17" in last
    assert "窗口最后两期（2025-04-17和2025-04-18）属于成交额增加组" in last
    assert f"{end}.00个百分点，{relation}未入选组的最大值" in last
    assert "最近这对" in build(e)[-1].text


def test_matched_changes_use_union_or_history_instead_of_the_same_retention_ratio():
    e = proof("V2")
    text = build(e, planned=True)[1].text
    assert "仍收涨的占" not in text and "共有6只" in text and "一天收涨的占50.00%" in text
    assert "10.00个百分点" in references(e)["read:plan:common_up_share"]
    stable = build(proof("V3"), planned=True)[1]
    assert "全窗" in stable.text and "18对" in stable.text and "没有股票改变收涨状态" in stable.text
    assert "up_share_2025-03-24" in stable.refs
    assert not references(proof("V4"))


def test_two_way_changes_use_gross_and_net_switches():
    e = research("volume_breadth", {DAYS[0]: {A: [11, 10, 1], B: [10, 10, 1]},
                                    DAYS[1]: {A: [10, 10, 2], B: [11, 10, 2]}})
    _, both, last = build(e, planned=True)
    assert "100.00%" in both.text and "配成1对" in both.text and "收涨家数不变" in both.text
    assert f"{DAYS[0]}至{DAYS[1]}" in last.text and "未入选组" not in last.text


def test_no_unqualified_claim_about_unobserved_followup():
    e = proof("AUTO")
    data = references(e)
    assert "往前数" in data["read:plan:streak"] and "只有末期这1期" in data["read:plan:streak"]
    assert "严格过半才算达标" in data["read:plan:streak"]
    assert "没有达标后的下一期" in data["read:plan:counterexamples"]
    assert "空日" not in data["read:plan:contrast"]
    article = writing.compose(e, writing.editorial_outline(e), draft(), planned=True)
    assert "纵轴中点的粗横线" in article.chart_specs[0].caption
    assert "各自的起止日期见正文" in article.chart_specs[1].caption


def test_protected_revision_changes_only_the_scoped_trial():
    e = proof("S1")
    article = writing.compose(e, writing.editorial_outline(e), draft(), planned=True)
    original = _sentences(e, article)
    key, = [loc for loc, text in original.items() if "只改末期的收涨状态" in text]
    assert "减少3只" in original[key] and "5只" in original[key]
    revised = renew(e, article, [key])
    changed = _sentences(e, revised)
    assert {k for k in original if original[k] != changed[k]} == {key}
    assert "仅改末期" in changed[key] and "改动3只时收涨5只" in changed[key]
    context = resolve_text(article.blocks[-1].text, e)
    assert "窗口最低值与中位数重合" in context and "最高值比中位数高80.00个百分点" in context
    assert "最低为0.00%" not in context and "恰有一半股票收涨" in context


def test_window_differences_use_exact_median_even_when_chart_labels_round_to_the_same_value():
    values = [Fraction(1, 2), Fraction(50001, 100000)]
    assert _range(values) == _range(values[::-1])
    assert all("不到0.01个百分点" in x for x in _range(values)[1:])
    assert "完全相同" in _range([Fraction(1, 2)]*4)[-1]


@pytest.mark.parametrize("last,expected", [(10, "找不到达标日"), (11, "没有达标后的下一期")])
def test_no_start_or_only_a_terminal_start(last, expected):
    e = research("breadth_streak", {day: {A: [last if i == 2 else 10, 10, 1]}
                                    for i, day in enumerate(DAYS[:3])})
    assert expected in references(e)["read:plan:counterexamples"]


def test_gaps_exclude_followup_without_assigning_unknown_dates():
    days = {DAYS[0]: {A: [11, 10, 1]}, DAYS[2]: {A: [10, 10, 1]}, DAYS[3]: {A: [11, 10, 1]}}
    e = research("breadth_streak", days, [DAYS[1]])
    note = references(e)["read:plan:counterexamples"]
    assert "1次达标与其下一期之间隔着已知空日" in note and "另1次达标落在末期" in note
    assert DAYS[1] not in note


@pytest.mark.parametrize("key,field", [("S1", "window_median"), ("V2", "common_cash")])
def test_invalid_proof_cannot_unlock_scoped_readings(key, field):
    e = proof(key)
    altered = tuple(f.model_copy(update={"value":"9999"}) if f.id == field else f for f in e.facts)
    assert not references(e.model_copy(update={"facts": altered}))
    assert not references(e.model_copy(update={"checks": tuple(c for c in e.checks if c.id != "contrast")}))
