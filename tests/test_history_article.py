import pytest
from test_history_focus import sample

from quantpact.history_article import build_issue, validate_issue

focus = dict(primary="history", mode="deep", record=None)


def test_title_pays_off():
    s = sample()
    r = build_issue(s, focus, {})
    assert "净增 100 家" in r["claim"] and "净减 12 家" in r["claim"] and "0–1" in r["titles"][0]
    assert r["chart"]["kind"] == "history"
    assert not r["pending"]
    validate_issue(s, focus, {}, r)
    r["chart"]["rows"][0][1] = "错误"
    with pytest.raises(ValueError):
        validate_issue(s, focus, {}, r)


def test_counter_changes_copy():
    from test_history_facts import make
    from test_history_groups import rows

    f, v = make(rows(*(["0000010"] * 3 + ["1000001"] * 11 + ["1100010"] * 15)))
    s = dict(sample(), facts=f, history_groups=v)
    for mode in ["deep", "brief"]:
        r = build_issue(s, focus, dict(mode=mode))
        assert "净减 3 家" in r["reader"] and "净增 11 家" in r["reader"]
    assert build_issue(s, focus, dict(title="全部上涨"))["pending"]
    with pytest.raises(ValueError):
        build_issue(dict(s, day="7"), focus, {})
    with pytest.raises(ValueError):
        build_issue(s, focus, dict(band="high"))


def test_legacy_issue(tmp_path):
    from test_cross_evidence import cross_batch

    from quantpact.cross_stories import choose_focus
    from quantpact.market import analyze

    s = analyze(cross_batch(tmp_path))
    old = choose_focus(s, s["cross"]["prior"], [])
    r = build_issue(s, old, dict(topic="volume", mode="deep"))
    assert "剔除前的成交额" in r["claim"]


def test_majority_and_denominator():
    from test_history_facts import make
    from test_history_groups import rows

    f, v = make(rows(*(["0000010"] * 3 + ["1100010"] * 4 + ["1100000"] * 2)))
    r = build_issue(dict(sample(), facts=f, history_groups=v), focus, {})
    assert "半数" in r["claim"] and "半数" in r["titles"][0]


@pytest.mark.parametrize("change", ["count", "slots"])
def test_inconsistent_history_input(change):
    s = sample()
    if change == "count":
        s["history_groups"]["bands"]["low"]["net"] += 1
    else:
        s["history_groups"]["slots"].reverse()
    with pytest.raises(ValueError):
        build_issue(s, focus, {})
