"""Arithmetic witnesses are scoped to the bound issue and never clear a verdict."""

import pytest

from evaluations.r29.run import PLAN, batch
from quantpact.daily_proof import verify
from test_daily_cross import joint
from test_daily_story import A, B, C, DAYS, proof
from test_daily_study import research


def frozen(key):
    case = next(row for row in PLAN["normal"] if row["id"] == key)
    return joint(case["recipe"], batch(case)["days"])


@pytest.mark.parametrize("case", PLAN["normal"], ids=lambda case: case["id"])
def test_all_frozen_witnesses_are_bounded_and_aggregate_only(case):
    e = frozen(case["id"])
    notes = verify(e)
    assert 1 <= len(notes) <= 3
    text = "".join(notes)
    assert 0 < len(text) < 320
    assert all(s not in text for s in (".SZ", ".SH", e.issue.account_alias, e.issue.batch_digest))


def test_streak_interruption_changes_current_day_only():
    text = "".join(verify(frozen("S1")))
    assert "8/10" in text and "8−2=6" in text and "8−3=5" in text
    assert "末尾连续2期" in text and "全窗3期" in text
    assert "5+1=6" in "".join(verify(frozen("S2")))


@pytest.mark.parametrize("size,up", [(1, 0), (1, 1), (3, 0), (3, 2), (3, 3)])
def test_odd_denominator_boundary(size, up):
    members = (A, B, C)[:size]
    days = {d: {k: [10 + int(i < up), 10, 1] for i, k in enumerate(members)} for d in DAYS[:3]}
    text = "".join(verify(joint("breadth_streak", days)))
    assert f"至少{size//2+1}只" in text
    assert (f"{up}−{up-size//2}={size//2}" if 2*up > size
            else f"{up}+{size//2+1-up}={size//2+1}") in text


def test_known_gap_is_not_assumed_to_have_a_known_location():
    days = {d: {A: [11, 10, 1]} for d in [DAYS[0], DAYS[1], DAYS[3]]}
    text = "".join(verify(research("breadth_streak", days, [DAYS[2]])))
    assert "末尾连续1期" in text and "空日" in text


def test_volume_partition_and_direction_are_distinct_from_joint_membership():
    text = "".join(verify(frozen("V2")))
    assert "19对" in text and "入选1对" in text and "排除18对" in text
    assert "扩大1" in text and "收窄0" in text and "两次收涨3" in text
    assert "转入3" in text and "转出0" in text


@pytest.mark.parametrize("new_up", [0, 1, 2])
def test_volume_followup_for_first_pair_not_last_pair(new_up):
    days = {DAYS[0]: {A:[11,10,1], B:[11,10,1]},
            DAYS[1]: {A:[11,10,2], B:[10,10,2]},
            DAYS[2]: {A:[10+int(new_up>=1),10,3], B:[10+int(new_up>=2),10,3]}}
    e = joint("volume_breadth", days)
    text = "".join(verify(e))
    assert "可观察后续1" in text
    assert ("回升1" in text) == (new_up == 2)


def test_board_single_day_and_all_flat_do_not_imply_any_rank_from_a_zero_denominator():
    e = joint("board_rank", {DAYS[0]:{A:[10,10,1],"300001.SZ":[10,10,1]}})
    assert "平盘2" in "".join(verify(e))


@pytest.mark.parametrize("key,field", [
    ("V2", "observed"), ("V2", "breadth_flat"), ("V2", "joint_both"),
    ("S1", "rebound_share"), ("S1", "streak"), ("S1", "joint_gain"),
    ("T1", "joint_cut_up"), ("M3", "joint_missing"), ("E1", "joint_above"),
    ("B1", "joint_flat"), ("B1", "board_up_rank_sh"),
])
def test_incompatible_bound_values_cannot_issue_witnesses(key, field):
    e = frozen(key)
    changed = tuple(f.model_copy(update={"value": "999"}) if f.id == field else f for f in e.facts)
    with pytest.raises(ValueError):
        verify(e.model_copy(update={"facts": changed}))


def test_legacy_incomplete_evidence_has_no_witnesses():
    with pytest.raises(ValueError):
        verify(proof("volume_breadth"))
