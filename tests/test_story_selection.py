import asyncio

import pytest
from test_research import batch

from quantpact import market, research
from quantpact.stories import evidence, rank_stories


def test_routine_and_no_future(tmp_path):
    data = batch(tmp_path)
    s = market.analyze(data)
    assert all(not item["signal"] for item in rank_stories(s))
    assert "常规" in research.answer(s, "topics")
    with pytest.raises(ValueError):
        evidence(s, ["unknown"])
    first = market.analyze(data, min(data["days"]))
    assert "volume" not in research.topics(first)
    assert "不足" in research.answer(first, "breadth")
    assert "未涨转涨" in research.answer(s, "breadth")


def test_offline_and_signals(tmp_path, monkeypatch):
    monkeypatch.setenv("QUANTPACT_OFFLINE", "1")
    data = batch(tmp_path)
    for row in data["days"][max(data["days"])].values():
        row[0] = "11"
        row[2] = "1"
    s = market.analyze(data)
    assert {x["key"] for x in rank_stories(s) if x["signal"]} == {"breadth", "volume"}
    for text, key in [
        ("有多少是刚转涨的", "breadth"),
        ("均值第一的板块上涨面也最广吗", "board"),
        ("放量时上涨家数占比也升了吗", "volume"),
        ("上周多少转涨", None),
    ]:
        assert asyncio.run(research.classify(text, s))[0] == key
    assert "反向" in research.answer(s, "volume")


def test_partial_date_must_not_select_wrong_window(tmp_path):
    s = market.analyze(batch(tmp_path))
    for text in (
        "1月5日多少转涨",
        "12月21日多少转涨",
        "01-05有多少新转涨",
        "上个月多少转涨",
        "前天几只转涨",
    ):
        assert asyncio.run(research.classify(text, s))[0] is None
