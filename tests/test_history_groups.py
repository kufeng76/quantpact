import pytest

from quantpact.history_groups import BANDS, history_groups, verify_window, window


def rows(*bits):
    return {
        str(i): {str(j): ["11" if b[i] == "1" else "10", "10", "1"] for j, b in enumerate(bits)}
        for i in range(7)
    }


def test_roles_and_counts():
    d = rows("0000001", "1000010", "1100011", "1111100")
    v = history_groups(d, "6")
    assert [v["bands"][k]["n"] for k in BANDS] == [2, 1, 1]
    g = v["bands"]["low"]
    assert g["entered"] == g["exited"] == 1 and g["net"] == 0
    d["5"], d["6"] = d["6"], d["5"]
    assert history_groups(d, "6")["bands"]["low"]["members"] == g["members"]


def test_wrong_slots():
    d = rows("0000001", "1000010")
    slots = window(d, "6", "a")
    verify_window(dict(reversed(list(d.items()))), "6", "a", slots)
    for i in [0, 4, 5]:
        bad = slots.copy()
        bad[i], bad[i + 1] = bad[i + 1], bad[i]
        with pytest.raises(ValueError):
            verify_window(d, "6", "a", bad)
    for bad in [slots[:-1], slots[:-1] + slots[:1], window(d, "6", "b")]:
        with pytest.raises(ValueError):
            verify_window(d, "6", "a", bad)
    d["4"]["0"][0] = "11"
    with pytest.raises(ValueError):
        verify_window(d, "6", "a", slots)


def test_missing_and_swap():
    d = rows("0000001", "1000010")
    del d["0"]["0"], d["2"]["0"]
    v = history_groups(d, "6")
    assert v["excluded"]["n"] == 1 and v["excluded"]["net"] == 1 and v["bands"]["high"]["n"] == 0
    assert not history_groups(d, "5")["ready"]
    del d["4"]["1"]
    assert not history_groups(d, "6")["ready"]
