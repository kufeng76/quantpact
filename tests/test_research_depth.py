from quantpact import market
from test_research import batch


def test_offsetting_boards_and_volume(tmp_path):
    data = batch(tmp_path)
    a, b = sorted(data["days"])[-2:]
    data["days"][a] = {"600001.SH": [11, 10, 100], "300001.SZ": [9, 10, 100], "300002.SZ": [9, 10, 100]}
    data["days"][b] = {"600001.SH": [10, 10, 0], "300001.SZ": [11, 10, 10000], "300002.SZ": [9, 10, 0]}
    s = market.analyze(data)
    f = s["facts"]
    assert f["delta"].raw == 0 and f["impact.创业板"].raw == -f["impact.沪市主板"].raw
    assert f["internal.创业板"].raw == 50 and f["internal.沪市主板"].raw == -100
    assert f["amount.diff"].raw > 0 and f["cash.median"].raw < 0
    assert f["cash.up"].raw == 1 and f["cash.down"].raw == 2
    assert s["depth"]["volume"]["divergent"]
    assert len(s["depth"]["board"]["leaders"]) == 2


def test_windows_exclude_current(tmp_path):
    data = batch(tmp_path)
    dates = sorted(data["days"])
    for i, day in enumerate(dates):
        data["days"][day]["600001.SH"][0] = 11 if i % 2 == 0 else 10
        data["days"][day]["300001.SZ"][0] = 11 if i % 2 else 10
    s = market.analyze(data, dates[22])
    assert s["facts"]["prior20"].raw == 0
    assert s["facts"]["prior20"].dates[-1] == dates[21]
    assert market.analyze(data, dates[21])["facts"]["prior20"].reason
    assert not market.analyze(data, dates[1])["depth"]["breadth"]["ready"]
    assert market.analyze(data, dates[1])["lenses"]["breadth"]["ready"]
    assert market.analyze(data, dates[0])["depth"]["board"]["ready"] is False
    data["days"][dates[-1]]["000001.SZ"][0] = 99
    assert s["depth"] == market.analyze(data, dates[22])["depth"]


def test_many_flat_is_not_a_majority(tmp_path):
    d = batch(tmp_path)
    a, b = sorted(d["days"])[-2:]
    common = {f"60000{i}.SH": [11, 10, 10] for i in range(6)}
    d["days"][a] = common
    d["days"][b] = {c: [11, 10, n] for c, n in zip(common, (100, 0, 0, 10, 10, 10))}
    s = market.analyze(d)
    assert not s["depth"]["volume"]["divergent"]
