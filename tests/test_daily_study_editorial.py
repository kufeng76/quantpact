"""Reproduce the study01 AUTO peak and S1 trailing deletion with the frozen input."""
import json

import pytest

from evaluations.r29 import run
from quantpact import daily_article as article, daily_composition as writing, daily_study as study
from test_daily_cross import joint
from test_daily_study_flow import draft


def evidence(key):
    case = next(c for c in [*run.PLAN["normal"], run.PLAN["auto"]] if c["id"] == key)
    return joint("breadth_streak", run.batch(case)["days"])


def test_auto_one_comparison_carries_the_peak_date_count_and_ranking():
    proof = evidence("AUTO")
    current = study.build(proof)[-1]
    assert len(list(article.reader_sentences(current.text))) == 1
    assert all(s in current.text for s in ("末期之前的23期", "20.00%", "1期", "2025-04-17", "低于末期", "未舍入"))
    with study.archived_layout():
        original = study.build(proof)[-1]
        assert len(list(article.reader_sentences(original.text))) == 2
        assert original.refs == current.refs
        old = writing.compose(proof, writing.editorial_outline(proof), draft())
    assert study.build(proof)[-1] == current
    new = writing.compose(proof, writing.editorial_outline(proof), draft())
    assert article.copy_digest(new) != article.copy_digest(old)
    with pytest.raises(ValueError):
        writing.editable(proof, draft(), source=old)


def delete(proof, prose, quotes):
    source = writing.compose(proof, writing.editorial_outline(proof), prose)
    slots = writing.editable(proof, prose, source=source)["context"]
    issues = [dict(block_id="context", sentence=next(s["sentence"] for s in slots if s["quote"] == q),
                   code="repeat") for q in quotes]
    critique = article.Critique.model_validate_json(json.dumps(dict(
        copy_digest=article.copy_digest(source), reviewed=["observation","comparison","context"], objections=issues)))
    edits = writing.Edits.model_validate_json(json.dumps(dict(
        edits=[dict(slot="context.1", quote=q, replacement="") for q in quotes])))
    return writing.redraft(proof, prose, critique, edits, source=source)


def test_s1_trailing_deletion_closes_the_paragraph_before_full_rereview():
    proof = evidence("S1")
    retained = ("从窗口移出最早的观测后，余下读数个数相对原先奇偶互换，须按读数大小重新排序："
                "个数为奇时取正中的读数，为偶时取中间相邻读数的均值")
    last = "若原先的中位落在被移出的最早观测上，更要据此重定位。"
    prose = draft().model_copy(update=dict(context=(retained+"；"+last,)))
    changed = delete(proof, prose, [last])
    assert changed == prose.model_copy(update=dict(context=(retained+"。",)))
    with study.archived_layout():
        previous = delete(proof, prose, [last])
        assert previous.context == (retained+"；",)
        writing.compose(proof, writing.editorial_outline(proof), previous)
    with pytest.raises(writing.WriterError):
        writing.compose(proof, writing.editorial_outline(proof), previous)
    reviewed = writing.compose(proof, writing.editorial_outline(proof), changed)
    assert writing.editable(proof, changed, source=reviewed)["context"][0]["quote"] == retained+"。"


def test_middle_deletion_preserves_other_sentences_and_terminal_deletions_close_once():
    proof = evidence("S1")
    a, b, c = "先标出末期；", "再核对此前读数；", "回看窗口的边界。"
    prose = draft().model_copy(update=dict(context=(a+b+c,)))
    assert delete(proof, prose, [b]).context == (a+c,)
    assert delete(proof, prose, [c,b]).context == ("先标出末期。",)
    with pytest.raises(ValueError):
        delete(proof, prose, [a,b,c])


@pytest.mark.parametrize(("rises", "expected"), [
    ((1, 2, 2, 2), ["66.67%", "与末期持平", "共有2期", "2025-01-03"]),
    ((1, 2, 1, 1), ["高于末期的有1期", "与末期相等的有2期", "66.67%", "2025-01-02"]),
])
def test_prior_peak_preserves_all_rank_information_if_tied_or_surpassed(rises, expected):
    from test_daily_story import A, B, C, DAYS

    days = {day: {key: [11 if n < count else 10, 10, 1] for n, key in enumerate((A, B, C))}
            for day, count in zip(DAYS, rises)}
    last = study.build(joint("breadth_streak", days))[-1]
    assert all(x in last.text for x in expected)
