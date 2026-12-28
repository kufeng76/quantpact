import pytest

from quantpact.daily_check import recheck
from quantpact.daily_evidence import bind
from quantpact.daily_recipes import compute
from quantpact.daily_topics import SPECS
from test_daily_recipes import batch, example, topic


def joint(recipe, days=None):
    issue, data = batch(days or example())
    q = topic(recipe)
    return bind(issue, q, compute(issue, q, data, study=True), recheck(issue, q, data, study=True))


@pytest.mark.parametrize("recipe", SPECS)
def test_real_joint_counts_respect_membership_history_and_ties(recipe):
    f = {row.id: int(row.value) for row in joint(recipe).facts if row.id.startswith("joint_")}
    if recipe in ("ma20_breadth", "indicator_explainer"):
        assert f == dict(joint_above=4, joint_below=0, joint_missing=2)
    else:
        assert (f.pop("joint_size"), f.pop("joint_both"), f.pop("joint_loss"), f.pop("joint_gain")) == (7,4,3,0)
        expected = {"board_rank":dict(joint_flat=4), "turnover_concentration":dict(joint_cut_up=2)}
        assert f == expected.get(recipe, {})


def test_two_calculations_disagree_when_one_omits_cross_counts():
    issue, data = batch(example())
    q = topic("ma20_breadth")
    with pytest.raises(ValueError):
        bind(issue, q, compute(issue, q, data, study=True), recheck(issue, q, data))
