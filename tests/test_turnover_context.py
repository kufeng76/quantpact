from test_research import batch
from quantpact.market import analyze


def test_transitions_conserve_amount_and_members(tmp_path):
    data = batch(tmp_path)
    a, b = sorted(data["days"])[-2:]
    codes = ["600001.SH", "000001.SZ", "300001.SZ", "688001.SH"]
    data["days"][a] = {c: [v, 10, 1000000] for c, v in zip(codes, [9, 11, 11, 10])}
    data["days"][b] = {
        c: [v, 10, n * 100000] for c, v, n in zip(codes, [11, 11, 10, 9], [15, 12, 6, 10])
    }
    s = analyze(data)
    cells = s["turnover"]["cells"]
    f = s["facts"]
    assert sum(f[k].raw for k in cells) == 4
    assert [f["cell." + k + ".net"].raw for k in cells] == [5, 2, -4, 0]
    assert f["amount.diff"].raw == 3 and f["lost"].raw == 1 and f["cash.flat"].raw == 1
    assert not analyze(data, min(data["days"]))["turnover"]["ready"]
    before = analyze(data, a)["turnover"]
    data["days"][b][codes[1]][0] = 9
    assert analyze(data, a)["turnover"] == before
