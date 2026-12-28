"""Synthetic counterparts of rejected drafts. No historical account or provider is needed."""
import pytest

from quantpact.daily_consistency import checks
from test_daily_story import proof


@pytest.mark.parametrize("recipe,text,expected", [
    # The daily population has 10 risers on the prior day, 6 on the latest.
    ("volume_breadth", "本期上涨家数增加，为什么值得关注？", "unsupported"),
    ("volume_breadth", "本期上涨家数增加，如何看待这种变化。", "unsupported"),
    ("volume_breadth", "本期逐日收涨家数持平。", "unsupported"),
    ("volume_breadth", "本期上涨家数减少，为什么值得关注？", None),
    ("volume_breadth", "本期上涨家数增加了吗？", None),
    ("volume_breadth", "本期上涨家数增加，这一说法可靠吗？", None),
    ("volume_breadth", "若下期上涨家数增加，结论会怎样？", None),
    ("volume_breadth", "本期上涨家数增加，这种说法不对。", None),
    ("volume_breadth", "本期总额差等于均额差，为什么值得关注？", "unsupported"),
    ("volume_breadth", "总额差等于均额差吗？", None),
    ("ma20_breadth", "历史不足者未站上均线，为什么需要单列？", "scope"),
    ("ma20_breadth", "历史不足者未站上均线，这个判断成立吗？", None),
    ("ma20_breadth", "历史不足者是否站上均线仍无法判定。", None),
])
def test_claims_in_headlines(recipe, text, expected):
    findings = checks({"title": [text]}, proof(recipe))
    assert [f["code"] for f in findings] == ([expected] if expected else [])


def test_repeated_conclusion_is_located_without_flagging_the_chart_caption():
    claim = "样本比例无法说明个股涨跌幅。"
    result = checks({"first": [claim], "chart.breadth.caption": [claim],
                     "last": ["请回看上图。", claim]}, proof("volume_breadth"), bodies={"first", "last"})
    assert [(row["block_id"], row["sentence"], row["code"]) for row in result] == [("last", 2, "repeat")]


def test_changed_members_do_not_turn_a_daily_gain_into_a_common_gain():
    from test_daily_story import A, B, C, DAYS

    days = {DAYS[0]: {A: [10, 9, 1]},
            DAYS[1]: {A: [10, 10, 2], B: [10, 9, 2], C: [10, 9, 2]}}
    evidence = proof("volume_breadth", days)
    sentences = ["本期逐日上涨家数增加。", "本期共同样本收涨家数减少。", "本期共同样本收涨家数增加。"]
    issues = checks({"observation": sentences}, evidence)
    assert [(row["sentence"], row["code"]) for row in issues] == [(3, "unsupported")]
