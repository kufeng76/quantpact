from itertools import combinations

import pytest
from quantpact.market_rules import compare_members

from quantpact.facts import build_facts, common


def test_pairs_hide_different_intersections():
    for rows, expected in [(("ab", "bc", "ac"), set()), (("ab", "ac", "ad"), {"a"})]:
        assert all(compare_members(list(a), list(b)).matched == 1 for a, b in combinations(rows, 2))
        assert common(("1", "2", "3"), dict(zip("123", map(list, rows)))) == expected


def test_invalid_window():
    for days in ({"1": ["a"]}, {"1": ["a", "a"], "2": ["a"]}, {"1": [], "2": ["b"]}):
        with pytest.raises(ValueError):
            common(("1", "2"), days)
    with pytest.raises(ValueError):
        common(("1", "1"), {"1": ["a"]})


def test_window_facts():
    rows = {"1": {"a": [11, 10, 1], "b": [9, 10, 0]}, "2": {"b": [10, 10, 0]}, "3": {"c": [12, 10, 2]}}

    def facts(day, digest="x"):
        return build_facts(dict(days=rows, digest=digest, source="tushare.daily"), day)

    assert facts("3")["common2"].raw == 0
    assert facts("3")["fixed2.1"].reason
    assert facts("1")["common2"].reason
    f = facts("2")
    assert f["fixed2.0"].denominator == 1 and f["excluded2.0"].raw == 1
    assert f["ratio.1"].numerator == 1 and f["ratio.1"].display == "50.00%"
    assert f["ratio.1"].fact_id != facts("2", "y")["ratio.1"].fact_id
    del rows["3"]
    assert facts("2") == f
