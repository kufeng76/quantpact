import pytest
from test_history_groups import rows

from quantpact.facts import Facts
from quantpact.history_groups import add_history, verify_window, window


def make(d):
    f = Facts(dict(days=d, digest="d", source="tushare.daily"), "6")
    return f, add_history(f, d)


def test_split_reversal():
    d = rows(*(["0000010"] * 3 + ["1000001"] * 11 + ["1100010"] * 15))
    f, v = make(d)
    assert v["bands"]["low"]["split_conflict"] and f["history.low.net"].raw == 8
    assert f["history.high.rate"].reason
    assert f["history.low.net"].display == "+8家"
    assert v["signature"] == ("low", 1)


def test_missing_bounds():
    d = rows("0000001", "1100010", "1100010", "1100010")
    del d["1"]["3"]
    f, v = make(d)
    assert v["bands"]["low"]["bounds"] == [0, 1] and not v["bands"]["low"]["robust"]
    assert f["history.excluded.exited"].raw == 1
    assert f["history.low.rate"].denominator == 1


def test_slots_replay():
    d = rows("0000001")
    w = window(d, "6", "x")
    for bad in [w[::-1], w[:-1], window(d, "6", "y"), None]:
        with pytest.raises(ValueError):
            verify_window(d, "6", "x", bad)
    verify_window(d, "6", "x", w)
