import pytest

from quantpact.facts import build_facts
from quantpact.lenses import analyze_lenses


def sample(past, now, amounts=(10, 20)):
    codes = ["688001.SH", "688002.SH", "688003.SH", "300001.SZ", "300002.SZ"]
    data = dict(
        days={
            str(i): {c: [p, 10, amt] for c, p in zip(codes, prices)}
            for i, (prices, amt) in enumerate(zip([past, now], amounts))
            if prices
        },
        digest="abc",
        source="tushare.daily",
    )
    f = build_facts(data, "1")
    return f, analyze_lenses(data, "1", f)


def test_four_states_and_divergence():
    f, lenses = sample([10, 12, 10, 11, 9], [14, 9, 9, 10.1, 10.1])
    assert [f[k].raw for k in ("new", "held", "lost", "neither")] == [2, 1, 1, 1]
    assert f["net"].raw == 1
    assert lenses["board"]["leaders"] == {"mean": ["科创板"], "median": ["创业板"], "share": ["创业板"]}
    assert lenses["volume"]["direction"] == "同向"
    assert f["amount.median20"].reason and f["common5"].reason


def test_tie_and_missing_or_zero():
    f, lenses = sample([], [10] * 5)
    assert not lenses["breadth"]["ready"] and not lenses["volume"]["ready"]
    assert len(lenses["board"]["leaders"]["mean"]) == 2
    f, lenses = sample([10] * 5, [10] * 5, (0, 0))
    assert f["amount.growth"].reason and lenses["volume"]["direction"] == "持平"
    assert f["new"].raw == 0


def test_precision_and_scope():
    f, lenses = sample([11] * 5, [10] * 5, ("1", "1.1"))
    assert f["cash2.0"].display == f["cash2.1"].display
    assert lenses["volume"]["direction"] == "反向"
    with pytest.raises(ValueError):
        analyze_lenses(dict(days={}, digest="other"), "1", f)
