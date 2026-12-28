"""Offline grouped edits on the real system01 V2 review. Replacements are synthetic."""
import json

import pytest

from evaluations.r29 import run
from quantpact import daily_article as article, daily_composition as writing
from test_daily_story import proof


# Historical objection numbers, authorized reader locations, and synthetic replacement sentences.
# The historical run never produced this redraft or a verdict on these edits.
SYNTHETIC_EDITS = (
    ([1], "alternative.1", 1, "收涨家数能推出收涨成员的成交额吗？"),
    ([2], "observation", 5, "平盘成员计入分母但不计入收涨家数。"),
    ([3], "observation", 9, "即便知道全体成员的每家均额，也得另查收涨组的每家均额或未收涨组的合计，才能还原收涨组的金额。"),
    ([4], "comparison", 3, "逐日口径若包含名单独有成员，计算逐日前后合计之差时还要计入后期独有组的合计，扣除前期独有组的合计。"),
    ([5], "comparison", 4, "本期没有这样的调整项，逐日与共同口径的数值重合无法提供独立印证。"),
    ([6, 7], "comparison", 9, "若后期收涨家数严格多于前期，至少有相差家数那么多的成员转为收涨，但仅凭净差无法判断是否同时有人退出收涨组。"),
    ([8], "context", 6, "限定在本次检索的相邻配对中，若剔除末期配对后再无符合金额条件的配对，则不能据余下配对估计该条件下上涨占比变小的频率。"),
    ([9], "context", 10, "若要判断同一配对在逐日与共同口径下的占比次序是否对调，应逐对核对各自前后端的收涨家数和样本家数。"),
    ([10], "context", 11, "共同名单为空的配对应单列，不能按占比相等计入。"),
)


@pytest.fixture
def historical_review(corpus):
    draft, = (d for d in corpus["replay"]() if (d["batch"], d["case"]) == ("system01", "V2"))
    case = next(c for c in run.PLAN["normal"] if c["id"] == draft["case"])
    evidence = proof(draft["recipe"], run.batch(case)["days"])
    fields = draft["fields"]
    obs, comp, context = (fields[k].splitlines() for k in ("observation", "comparison", "context"))
    prose = writing.parse_prose(dict(
        title=fields["title"], summary=fields["summary"], alternatives=[fields["alternative.0"], fields["alternative.1"]],
        lead=obs[0], observation=obs[2:], comparison=comp[1:], context=context[1:4],
        caution=context[-2], follow_up=context[-1]))
    source = writing.compose(evidence, writing.editorial_outline(evidence), prose)
    assert article._reader_fields(source, evidence) == fields
    critique = article.Critique.model_validate_json(json.dumps(dict(
        copy_digest=article.copy_digest(source), reviewed=[b.block_id for b in source.blocks],
        objections=draft["objections"])))
    targets = {(block, t["sentence"]): t for block, items in writing.editable(evidence, prose, source=source).items()
               for t in items}
    assert len(critique.objections) == 10 and "edits" not in draft
    assert draft["objections"][3] == dict(block_id="comparison", sentence=1, code="repeat")
    assert ("comparison", 1) not in targets and targets["comparison", 3]["slot"] == "comparison.1"
    changes = []
    lines = corpus["sentences"](fields)
    expected = fields.copy()
    for covers, block, number, replacement in SYNTHETIC_EDITS:
        target = targets[block, number]
        quote = lines[block][number-1]
        assert target["quote"] == quote and expected[block].count(quote) == 1
        expected[block] = expected[block].replace(quote, replacement)
        changes.append(dict(covers=covers, slot=target["slot"], quote=quote, replacement=replacement))
    return evidence, prose, source, critique, dict(changes=changes, pairs=draft["pairs"]), expected


def test_nine_edits_cover_ten_historical_objections(historical_review):
    evidence, prose, source, critique, data, expected = historical_review
    edits = writing.Edits.model_validate_json(json.dumps(dict(edits=data)))
    assert len(edits.edits.changes) == 9
    revised = writing.redraft(evidence, prose, critique, edits, source=source)
    replay = writing.Edits.model_validate_json(edits.model_dump_json())
    assert writing.redraft(evidence, prose, critique, replay, source=source) == revised
    result = writing.compose(evidence, writing.editorial_outline(evidence, source=source), revised, source=source)
    assert article._reader_fields(result, evidence) == expected


@pytest.mark.parametrize("fault,reason", [("omit_seven", "全部异议"), ("move_pair_four", "引用不符")])
def test_original_group_and_pair_authority_are_required(historical_review, fault, reason):
    evidence, prose, source, critique, data, _ = historical_review
    if fault == "omit_seven":
        group = next(c for c in data["changes"] if c["covers"] == [6, 7])
        group["covers"] = [6]
    else:
        pair = next(p for p in data["pairs"] if p["objection"] == 4)
        assert pair == dict(objection=4, block_id="comparison", sentence=3)
        pair["sentence"] = 5  # A real editable sentence, but it cannot authorize the proposed quote.
    edits = writing.Edits.model_validate_json(json.dumps(dict(edits=data)))
    with pytest.raises(ValueError, match=reason):
        writing.redraft(evidence, prose, critique, edits, source=source)
