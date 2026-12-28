import asyncio
from test_research import batch
from quantpact import market, research
from quantpact.stories import daily_lead, rank_updates


def test_one_lead_or_none(tmp_path):
    d = batch(tmp_path)
    s = market.analyze(d)

    def decide():
        return daily_lead(s, rank_updates(s, s["depth"]["prior"], []), s["turnover"]["prior"])

    assert decide()["mode"] == "brief"
    first = market.analyze(d, min(d["days"]))
    assert daily_lead(first, [], [])["mode"] == "hold"
    for i, v in enumerate(d["days"][s["day"]].values()):
        v[2] = str([400000, 50000, 50000][i])
    s = market.analyze(d)
    decision = decide()
    assert decision["primary"] == "volume" and decision["mode"] == "deep"
    assert len(decision["alternatives"]) == 2
    s["tracked"] = [dict(status="review", live=True, target=s["day"])]
    assert not decide()["record"]


def test_shortcuts(tmp_path):
    s = market.analyze(batch(tmp_path))
    for text, key in [
        ("去掉增额最大的股票后还放量吗", "tail"),
        ("连续上涨组贡献了多少成交变化", "cells"),
    ]:
        assert asyncio.run(research.classify(text, s))[0] == key
        assert "共同样本" in research.answer(s, key)


def test_leader_rotation_alone_is_not_a_contrast(tmp_path):
    s = market.analyze(batch(tmp_path))
    s["turnover"]["pattern"].update(leaders=["new"], states=["same"] * 3, direction=1)
    for i, v in enumerate(s["turnover"]["prior"]):
        v["pattern"].update(leaders=["lost"], states=["same"] * 3, direction=1)
    assert (
        daily_lead(s, rank_updates(s, s["depth"]["prior"], []), s["turnover"]["prior"])["mode"]
        == "brief"
    )


def test_explicit_side_does_not_silently_flip(tmp_path):
    s = market.analyze(batch(tmp_path))
    key, route = asyncio.run(research.classify("去掉增额最大的股票后还放量吗", s))
    assert "不适用" in research.answer(s, key)


def test_board_rotation_and_first_day(tmp_path):
    from quantpact.lead_article import build_lead

    d = batch(tmp_path)
    ds = sorted(d["days"])[-3:]
    d["days"] = {
        k: {"600001.SH": [a, 10, 100], "300003.SZ": [b, 10, 100]}
        for k, (a, b) in zip(ds, [(9, 9), (11, 9), (11, 11)])
    }
    s = market.analyze(d)
    assert (
        daily_lead(s, rank_updates(s, s["depth"]["prior"], []), s["turnover"]["prior"])["mode"]
        == "brief"
    )
    s = market.analyze(d, ds[0])
    dec = daily_lead(s, rank_updates(s, [], []), [])
    assert dec["mode"] == "hold" and build_lead(s, dec, dict(topic="board"))["mode"] == "brief"
