"""Independent checks for scoped arithmetic and actual swaps, not automatic verdicts."""
from itertools import combinations, product
import json

import pytest

from evaluations.r29.run import PLAN
from quantpact.daily_counterfacts import examples, _swap_counts
from test_daily_proof import frozen
from test_daily_story import A, B, C, DAYS, proof
from test_daily_study import research


@pytest.mark.parametrize("case", PLAN["normal"], ids=lambda case:case["id"])
def test_counterfacts_are_short_verified_aggregates(case):
    e = frozen(case["id"])
    rows = examples(e)
    assert rows == json.loads(json.dumps(rows)) and all(isinstance(s, str) for s in rows)
    text = "".join(rows)
    assert 0 < len(text) <= 400
    assert all(s not in text for s in (".SZ", ".SH", e.issue.batch_digest, e.issue.account_alias))
    assert "假设" in text or "假定" in text


def test_streak_choices_are_not_interchangeable():
    text = "".join(examples(frozen("S1")))
    assert "只改末期" in text and "8/10" in text and "减3只" in text
    assert "只改前期" in text and "6/10" in text and "减1只" in text
    assert "末尾仅剩1期" in text
    assert "66种交换" in text and "最后两期不动" in text
    assert "5/10" in "".join(examples(frozen("S2")))


@pytest.mark.parametrize("size", (1, 2, 3))
def test_majority_crossing_is_minimal(size):
    for up in range(size+1):
        days = {d:{k:[10+int(i<up),10,1] for i,k in enumerate((A,B,C)[:size])} for d in DAYS[:3]}
        text = "".join(examples(research("breadth_streak", days)))
        step = min(abs(i-up) for i in range(size+1) if (2*i>size)!=(2*up>size))
        expected = ("减" if 2*up > size else "增") + str(step) + "只"
        assert expected in text and "1种交换" in text and "触发日集合变化0种" in text


def test_unknown_gap_location_has_no_inferred_transition():
    days = {d:{A:[11,10,1]} for d in (DAYS[0], DAYS[1], DAYS[3])}
    text = "".join(examples(research("breadth_streak", days, [DAYS[2]])))
    assert "空日" in text and "种交换" not in text and "末尾仅剩" not in text


def test_enumeration_matches_all_short_binary_windows():
    def stats(x):
        end = x[::-1].index(False) if False in x else len(x)
        triggers = {i for i in range(len(x)-1) if x[i] and not x[i+1]}
        return end, triggers

    for n in range(3, 9):
        for x in product((False, True), repeat=n):
            start, triggers = stats(x)
            total = terminal = length = failures = 0
            for i,j in combinations(range(n//2,n),2):
                y=list(x)
                y[i],y[j]=x[j],x[i]
                count, after = stats(y)
                total += 1
                terminal += x[-1]!=y[-1]
                length += start!=count
                failures += triggers!=after
            assert _swap_counts(x)[:4] == (total, terminal, length, failures)


@pytest.mark.parametrize(("key","field"), [("S1","streak"),("S1","joint_both"),("V2","events"),
                                           ("T1","target_one"),("M3","ma_above"),("B1","board_up_rank_sh")])
def test_bad_bound_measures_must_not_produce_examples(key,field):
    e = frozen(key)
    facts = tuple(f.model_copy(update={"value":"999"}) if f.id==field else f for f in e.facts)
    with pytest.raises(ValueError):
        examples(e.model_copy(update={"facts":facts}))


@pytest.mark.parametrize("recipe", sorted({case["recipe"] for case in PLAN["normal"]}))
def test_no_witness_from_partial_legacy_input(recipe):
    with pytest.raises(ValueError):
        examples(proof(recipe))


def test_duplicate_dates_or_unverified_evidence_cannot_be_swapped():
    e = frozen("S1")
    for changed in ({"status": "missing"}, {"as_of": e.issue.as_of}):
        facts = tuple(f.model_copy(update=changed) if f.id=="up_share_2025-04-17" else f for f in e.facts)
        with pytest.raises(ValueError):
            examples(e.model_copy(update={"facts":facts}))
    with pytest.raises(ValueError):
        examples(e.model_copy(update={"checks": ()}))


def test_other_counterexamples_distinguish_joint_counts_from_scenarios():
    assert "收窄0对" in "".join(examples(frozen("V2")))
    assert "转后两比例可相等" in "".join(examples(frozen("V2")))
    assert "交叉相乘为40和40，比例相等" in "".join(examples(frozen("M3")))
    assert "目标1只，实取2只，余8只" in "".join(examples(frozen("T1")))
    assert "未舍入比例居首的共1个" in "".join(examples(frozen("B1")))


def test_earliest_observation_is_not_necessarily_a_sorted_endpoint():
    days = {d:{A:[10+int(i>=1),10,1], B:[10+int(i==2),10,1]}
            for d,i in zip(DAYS,(1,0,2))}
    rows = examples(research("breadth_streak", days))
    assert "所在名次为第2。" in rows[-1]
    assert "第1与第2项的均值" in rows[-1]
