import pytest
from copy import deepcopy
from test_cross_evidence import cross_batch
from quantpact import market
from quantpact.cross_stories import choose_focus
from quantpact.cross_article import build_feature, validate_feature


def sample(tmp_path):
    s = market.analyze(cross_batch(tmp_path))
    focus = choose_focus(s, s["cross"]["prior"], [])
    edits = dict(topic="volume", mode="deep")
    return s, focus, edits, build_feature(s, focus, edits)


def test_article_contract(tmp_path):
    s, focus, e, r = sample(tmp_path)
    assert r["chart"]["kind"] == "cross" and r["claim"] and r["counter"] and r["next_check"]
    assert "+5.00亿元" in r["reader"] and "批次摘要" not in r["reader"]
    assert "成交额净变化为 -3.00亿元" in r["claim"] and "成交额合计 -" not in r["claim"]
    for kind in ("title", "sum", "chart", "majority", "limit", "price", "cause"):
        bad = deepcopy(r)
        if kind == "title":
            bad["titles"][0] = "全市场转向"
        if kind == "chart":
            bad["chart"]["caption"] = "改看转涨"
        if kind == "limit":
            bad["sections"].pop(2)
        if kind in ("sum", "majority", "price", "cause"):
            bad["text"] += dict(sum="相加", majority="多数", price="未涨即下跌", cause="导致")[kind]
        with pytest.raises(ValueError):
            validate_feature(s, focus, e, bad)
    assert build_feature(s, focus, dict(e, title="全市场多数下跌"))["pending"]
    assert build_feature(s, focus, dict(e, notes="资金流入导致上涨"))["pending"]
    alt = build_feature(s, focus, dict(e, group="lost", cut="half"))
    assert alt["titles"] != r["titles"] and "0.5%" in alt["chart"]["caption"]
    with pytest.raises(ValueError):
        build_feature(s, focus, dict(e, group="new"))
    for key in ("volume", "board", "breadth"):
        assert build_feature(s, focus, dict(topic=key, mode="brief"))["reader"]


def test_consistent_exact_amounts(tmp_path):
    d = cross_batch(tmp_path)
    for row, n in zip(d["days"][max(d["days"])].values(), (1900000, 1000001, 1000000)):
        row[2] = str(n)
    s = market.analyze(d)
    focus = choose_focus(s, s["cross"]["prior"], [])
    result = build_feature(s, focus, dict(topic="volume", mode="deep"))
    assert "+0.00亿元" not in result["reader"]
    assert "0.00001" in result["text"] and "未舍入" in result["text"]
    assert s["facts"]["tail.main.rest"].display == "+0.00亿元"


def test_empty_selected_group_keeps_cut(tmp_path):
    d = cross_batch(tmp_path)
    rows = list(d["days"][max(d["days"])].values())
    rows[1][0] = "9"
    for row, n in zip(rows, (1900000, 800000, 800000)):
        row[2] = str(n)
    s = market.analyze(d)
    r = build_feature(
        s,
        choose_focus(s, s["cross"]["prior"], []),
        dict(topic="volume", mode="deep", group="held", cut="half"),
    )
    assert r["mode"] == "brief" and "0.5%" in r["claim"] and "无剩余" in r["claim"]
    assert "1%" not in r["reader"]
