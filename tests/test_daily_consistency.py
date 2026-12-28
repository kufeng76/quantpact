"""Sentence locations refer to the rendered reader copy, including protected facts."""
import pytest

from quantpact.daily_article import _consistency_findings
from quantpact.daily_composition import compose, editorial_outline, parse_prose
from quantpact.daily_consistency import checks
from quantpact.daily_topics import SPECS
from daily_support import COPY
from test_daily_images import _edition
from test_daily_story import A, B, C, DAYS, proof, streak


def _draft(evidence, **changes):
    return compose(evidence, editorial_outline(evidence), parse_prose(COPY | changes))


@pytest.mark.parametrize("recipe", SPECS)
def test_generated_facts_and_charts_are_not_objections(recipe):
    evidence = _edition(recipe)[1] if recipe == "board_rank" else proof(recipe)
    assert _consistency_findings(_draft(evidence), evidence) == []


# Exact original sentences and edits from density01. Keep the tests independent
# of the temporary run directory and of any model calls.
@pytest.mark.parametrize("recipe,role,paragraph,number,code,original,revision", [
    ("volume_breadth", "observation", 1, 6, "unsupported",
     "逐日样本家数相同，成交额合计与平均每家成交额在本次对照中承担相同信息，合计之差同时也就是平均额之差，"
     "平均额并不提供独立于总额的新证据。",
     "逐日样本家数相同，成交额合计与平均每家成交额在本次对照中承载等价信息，合计差额按共同家数折算即得平均额差额，"
     "平均额并不提供独立于总额的新证据。"),
    ("ma20_breadth", "context", 0, 5, "scope",
     "缺历史者无法站上，扣去已站上者时其家数原样留在余下样本，改变的只是占比分母。",
     "缺历史者是否站上无法判定，扣去已站上者时其家数原样留在余下样本，改变的只是占比分母。"),
])
def test_density01_first_review_and_repair(recipe, role, paragraph, number, code, original, revision):
    evidence = proof(recipe)
    paragraphs = COPY[role].copy()
    changes = {role: paragraphs}
    if recipe == "volume_breadth":
        changes["lead"] = "本期逐日两端，成交额合计与上涨占比的对照结果是什么？"
    paragraphs[paragraph] = original
    issue, = _consistency_findings(_draft(evidence, **changes), evidence)
    assert (issue.block_id, issue.sentence, issue.code) == (role, number, code)
    assert issue.basis
    paragraphs[paragraph] = revision
    assert _consistency_findings(_draft(evidence, **changes), evidence) == []


def _volume(before, after):
    days = {day: {k: [10, 10, cash] for k, cash in zip((A, B, C), amounts)}
            for day, amounts in zip(DAYS, (before, after))}
    return proof("volume_breadth", days)


@pytest.mark.parametrize("before,after,sentence,wrong", [
    # Even when the displayed monetary amounts round to the same value.
    ((1, 1), (2, 2), "合计差额等于平均额差额。", True),
    ((1, 1), (2, 2), "逐日样本的家数相同，因此总额差就是均额差。", True),
    ((1, 1), (2, 2), "总额差与每家均额差数值相等。", True),
    ((1, 1), (2, 2), "成交总额之差与平均每家成交额之差相等。", True),
    ((1, 1), (3, 3, 3), "每家平均成交额差就是成交额合计差。", True),
    ((1, 1), (3, 3, 3), "总额差与均额差方向相同。", False),
    ((1,), (2,), "总额差即均额差。", False),
    # Unequal counts can give equal differences (8-6 == 8/2-6/3).
    ((2, 2, 2), (4, 4), "总额差与均额差相同。", False),
    ((1, 1), (1, 1, 2), "共同样本总额差就是均额差。", False),
    ((1, 1), (1, 1, 2), "逐日总额差就是均额差。", True),
    # Daily and common lists disagree. An unspecified scope cannot justify blocking.
    ((1, 1), (1, 1, 2), "总额差就是均额差。", False),
    ((1, 1), (1, 1, 2), "按逐日名单看，总额差就是均额差。", True),
    ((1,), (3, 2), "总额差就是均额差。", False),
    ((2, 2, 2), (4, 4), "共同名单总额差就是均额差。", True),
    ((2, 2, 2), (4, 4), "共同均额差就是总额差。", True),
    ((1, 1), (1, 1, 2), "共同均额差就是总额差。", False),
    ((1, 1), (1, 1, 2), "逐日金额另算，交集均额差就是总额差。", False),
    ((2, 2, 2), (4, 4), "逐日总额差就是均额差。", False),
    ((1, 1), (1, 1, 2), "逐日总额差就是均额差，共同名单另作判断。", True),
    ((1,), (3, 2), "共同名单合计之差就是平均额之差。", False),
    ((1,), (3, 2), "共同成交额差就是均额差。", False),
    ((1, 1), (2, 2), "按家数折算后，总额差就是均额差。", False),
    ((1, 1), (2, 2), "总额差就是均额差，不必再除以家数。", True),
    ((1, 1), (2, 2), "无需按家数折算，总额差就是均额差。", True),
    ((1, 1), (2, 2), "总额差就是均额差，这个结论并不准确。", False),
    ((1, 1), (2, 2), "总额差就是均额差，前提是样本只有一家。", False),
    ((1, 1), (2, 2), "在只有一家时，合计差就是平均额差。", False),
    ((1, 1), (2, 2), "前后总额相等时，合计差就是均额差。", False),
    ((1, 1), (2, 2), "总额差除以家数就是均额差。", False),
    ((1, 1), (2, 2), "总额之差等于均额之差乘以样本家数。", False),
    ((1, 1), (2, 2), "合计之差是每家均额之差的两倍。", False),
    ((1, 1), (2, 2), "合计之差并不等于平均额之差。", False),
    ((1, 1), (2, 2), "不能说总额差就是平均额差。", False),
    ((1, 1), (2, 2), "总额差就是均额差吗？", False),
    ((1, 1), (2, 2), "是否总额差就等于平均额差，仍须核对。", False),
])
def test_cash_equality_is_numeric_not_a_direction_or_a_ratio(before, after, sentence, wrong):
    evidence = _volume(before, after)
    issues = checks({"summary": ["先看两期家数；", sentence]}, evidence)
    assert all(i.keys() == {"block_id", "sentence", "code", "reason"} for i in issues)
    assert [(i["block_id"], i["sentence"], i["code"]) for i in issues] == (
        [("summary", 2, "unsupported")] if wrong else [])


@pytest.mark.parametrize("sentence", [
    "历史不足者都没站上均线。",
    "历史不足的股票均未站上均线。",
    "缺历史者一律按未站上处理。",
    "历史不足就代表未站上。",
    "历史不够的成员都算作未站上。",
    "缺历史组被归入合格未站上组。",
    "将历史不足者计入未站上组。",
    "缺历史者不能站上均线。",
    "缺历史者无法站上，是否收涨另作判断。",
    "是否收涨另作判断，缺历史者无法站上。",
])
def test_missing_history_is_not_a_negative_outcome(sentence):
    evidence = proof("indicator_explainer")
    issue, = checks({"summary": [sentence]}, evidence)
    assert issue["code"] == "scope"


@pytest.mark.parametrize("sentence", [
    "历史不足者不参与站上与否的判定。",
    "缺历史者无法判断是否站上。",
    "缺历史组与合格未站上组分开统计。",
    "缺历史组不能算作未站上。",
    "不能把缺历史者归入合格未站上组。",
    "历史不足者并非未站上，缺少的是判定所需的记录。",
    "缺历史者无法站上吗？",
    "历史不足者未站上均线的说法不成立。",
    "缺历史者无法站上，这个说法混淆了资格和结果。",
    "缺历史者无法站上，这种说法有误。",
    "缺历史者无法站上，这种说法并不准确。",
    "缺历史者无法站上，这句话并不严谨。",
    "缺历史者无法站上，不能这样理解。",
    "缺历史者无法站上，这样理解并不严谨。",
    "不能说，缺历史者无法站上。",
    "“缺历史者无法站上”，这种说法有误。",
    "若这样统计，缺历史者无法站上。",
    "历史不足者不计入站上组，合格未站上者也不计入。",
])
def test_missing_history_cautions_are_not_errors(sentence):
    evidence = proof("ma20_breadth")
    assert checks({"summary": [sentence]}, evidence) == []


def test_only_exact_body_sentence_recurrences_identify_the_original_location():
    evidence = streak((1, 1, 0, 1))
    article = _draft(evidence)
    assert "{{read:same:common_up_share}}" in article.blocks[-1].text
    assert _consistency_findings(article, evidence) == []
    phrase = "连续记录衡量最新一段的长度。"
    paragraphs = ["\n先看末期；\n" + phrase + "回看上图。\n" + phrase,
                  "回看上图。连续记录不衡量最新一段的长度。",
                  "连续记录衡量最新一段的长度吗？\n" + phrase]
    blocks = tuple(b.model_copy(update={"text": p, "heading": phrase}) for b, p in zip(article.blocks, paragraphs))
    charts = tuple(c.model_copy(update={"title": phrase, "caption": phrase}) for c in article.chart_specs)
    draft = article.model_copy(update={"blocks": blocks, "title": phrase, "summary": phrase, "chart_specs": charts})
    issues = _consistency_findings(draft, evidence)
    assert [(i.block_id, i.sentence, i.code) for i in issues] == [
        ("observation", 4, "repeat"), ("context", 2, "repeat")]
    assert all("observation" in i.basis and "2" in i.basis for i in issues)


def test_check_every_field_but_only_match_body_duplicates():
    evidence = proof("ma20_breadth")
    sentence = "缺历史者无法站上。"
    claims = ("title", "alternative.1", "observation.heading", "cover.subtitle", "chart.ma.caption")
    fields = {name: [sentence] for name in claims}
    repeated = "样本范围需要分别核对。"
    fields.update({"summary": [repeated], "chart.ma.title": [repeated],
                   "first": [repeated], "second": [repeated]})
    issues = checks(fields, evidence, bodies={"first", "second"})
    assert [(i["block_id"], i["code"]) for i in issues] == [
        *((name, "scope") for name in claims), ("second", "repeat")]
    assert "first" in issues[-1]["reason"]
    assert all(i["code"] == "scope" for i in checks(fields, evidence, bodies=set()))
