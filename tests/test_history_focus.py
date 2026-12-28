import pytest
from test_history_facts import make
from test_history_groups import rows

from quantpact.history_stories import choose_history, history_answer, history_item


def sample():
    f, v = make(rows(*(["0000001"] * 100 + ["1100010"] * 112)))
    v["previous"] = ()
    return dict(history_groups=v, day=f.day, digest=f.digest, facts=f)


def test_focus_order():
    s = sample()
    old = dict(primary="volume", record=None, reasons={"volume": "a"}, alternatives=[], mode="deep")
    v = s["history_groups"]
    assert choose_history(s, old, [])["primary"] == "history"
    assert choose_history(s, dict(old, record={"id": "test"}), [])["primary"] == "volume"
    for field, bad in [
        ("previous", v["signature"]),
        ("previous", None),
        ("signature", ()),
        ("signature", None),
    ]:
        assert (
            choose_history(dict(s, history_groups=dict(v, **{field: bad})), old, [])["primary"]
            == "volume"
        )
    v["bands"]["low"]["n"] = 99
    assert choose_history(s, old, [])["primary"] == "volume"
    assert choose_history(dict(s, history_groups={"ready": False}), old, []) == old


def test_history_ask():
    s = sample()
    assert "转涨" in history_answer(s, "history_flow", "low")["text"]
    assert "history" == history_item(s)["key"]
    for band in ["other", "high", []]:
        with pytest.raises(ValueError):
            history_answer(s, "history_split", band)
    with pytest.raises(ValueError):
        history_answer(dict(s, digest="bad"), "history_bounds", "low")


def test_repeat_even_if_two_opposite_last_time():
    from quantpact.facts import Facts
    from quantpact.history_groups import add_history

    bits = (
        ["00000010"] * 100
        + ["00000001"] * 200
        + ["01100101"] * 110
        + ["01100110"] * 220
        + ["11111011"] * 3
    )
    d = {
        str(i): {str(j): ["11" if b[i] == "1" else "10", "10", "1"] for j, b in enumerate(bits)}
        for i in range(8)
    }
    f = Facts(dict(days=d, digest="d", source="tushare.daily"), "7")
    v = add_history(f, d)
    assert v["signature"] == ("low", 1)
    old = dict(primary="volume", record=None, reasons={"volume": "a"}, alternatives=[], mode="deep")
    assert choose_history(dict(history_groups=v), old, [])["primary"] == "volume"
