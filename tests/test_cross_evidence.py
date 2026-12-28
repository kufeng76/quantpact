from test_cross_section import split
from test_research import batch
from quantpact import market
from quantpact.cross_section import verdict


def test_independent_verdicts():
    a = verdict(split([10, 6], [-5], [-4]), "main")
    assert a["total"] == "reverse" and not a["changed"]
    b = verdict(split([10, 1], [8]), "main")
    assert b["total"] == "same" and b["changed"]
    assert verdict(split([10, -8], [1]), "main")["groups"]["held"] == "reverse"
    assert verdict(split([9, 5], [-6, -4]), "main")["opposite"]["held"]
    assert verdict(split([9, 5], [-6, -4]), "main")["groups"]["new"] == "na"
    assert len(verdict(split([1], [1]), "main")["leaders"]) == 2
    assert verdict(split([1]), "main")["total"] == "na"


def cross_batch(tmp_path):
    data = batch(tmp_path)
    a, b = sorted(data["days"])[-2:]
    for d, values in [(a, [(11, 10), (11, 10), (11, 10)]), (b, [(11, 19), (11, 15), (9, 2)])]:
        for row, (close, cash) in zip(data["days"][d].values(), values):
            row[0] = str(close)
            row[2] = str(100000 * cash)
    return data


def test_no_false_zero(tmp_path):
    data = cross_batch(tmp_path)
    s = market.analyze(data)
    assert s["cross"]["default"] == "held"
    assert s["facts"]["cross.main.held.rest.net"].raw == 5
    assert s["facts"]["cross.main.held.other.net"].raw == -8
    assert not market.analyze(data, min(data["days"]))["cross"]["ready"]
    d = max(data["days"])
    for row, x in zip(data["days"][d].values(), [1900000, 1000001, 200000]):
        row[2] = str(x)
    s = market.analyze(data)
    assert s["facts"]["cross.main.held.rest.net"].display == "0＜净额≤0.005亿元"
    assert all(
        d not in v.dates for v in market.analyze(data, sorted(data["days"])[-2])["facts"].values()
    )
