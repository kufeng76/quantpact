"""Independent counts for the two editorial proposals. Never mark author acceptance."""
from fractions import Fraction
from itertools import combinations, product
from pathlib import Path

import pytest

from evaluations.r31.scenarios import sample
from evaluations.r32.fixtures import fixture
from evaluations.r32 import second_reading as second


def groups(data):
    days = data["days"]
    rows = [days[day] for day in sorted(days)]
    names = set.intersection(*(set(r) for r in rows))
    return names, [{name for name in names if Fraction(r[name][0]) > Fraction(r[name][1])} for r in rows]


def test_shortlist_keeps_rejected_names_as_control():
    source = sample("M2")
    names, (before, after) = groups(source)
    assert len(names) == 6 and len(before) == len(after) == 3
    assert len(before - after) == 2
    facts = second.counts(source)
    bars = second.shortlist(facts)["blocks"][3]["chart"]
    assert bars["values"] == [len(before & after), len((names-before) & after)] == [1, 2]
    facts["pair"]["held"] = 2
    with pytest.raises(ValueError):
        second.shortlist(facts)


def test_redraw_and_concentration():
    source = fixture("A01")
    names, up = groups(source)
    assert len(names) == 100 and [len(r) for r in up] == [60]*5
    assert len(set.intersection(*up)) == len(names-set.union(*up)) == 20
    facts = second.counts(source)
    bars = next(b["chart"] for b in second.missed(facts)["blocks"] if b["kind"]=="chart")
    assert bars["values"] == [20, 1.024]
    assert bars["rows"] == [["随机挑一只", "20%"], ["每天重抽名单", "1.024%"]]
    facts["week"]["bins"] = [1, 0, 0, 97, 1, 1]
    with pytest.raises(ValueError):
        second.missed(facts)


@pytest.mark.parametrize("daily",[[1,2,3], [0,0], [4,2], [2]*5])
def test_expected_misses_against_all_draws(daily):
    choices = [list(combinations(range(4), k)) for k in daily]
    misses = [4-len(set().union(*draw)) for draw in product(*choices)]
    assert second.redraw(4, daily) == Fraction(sum(misses),len(misses))


def test_review_page_separate_from_first_round():
    page = second.render()
    assert page == (Path(__file__).parents[1]/"evaluations/r32/second-reading.html").read_text()
    assert page.count("<article>") == 2 and "不可发布" in page and "没有实际抽签" in page
    assert not any(token in page for token in ("A01", "M2", "600001", "PRIVATE"))
