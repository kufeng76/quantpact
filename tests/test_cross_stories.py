import asyncio
from test_cross_evidence import cross_batch
from quantpact import research, market
from quantpact.cross_stories import choose_focus, query
import pytest


def test_no_repeated_claim(tmp_path):
    d = cross_batch(tmp_path)
    s = market.analyze(d)
    assert choose_focus(s, [], [])["mode"] == "brief"
    assert choose_focus(market.analyze(d, min(d["days"])), [], [])["mode"] == "hold"
    prior = [
        dict(day=k, signature=dict(s["cross"]["signature"], group="new"))
        for k in s["facts"].dates[-6:-1]
    ]
    for p in s["depth"]["prior"]:
        p["signature"] = s["depth"]["signature"]
    assert choose_focus(s, prior, [])["mode"] == "brief"
    record = dict(
        live=True, current=s["digest"], target=s["day"], status="resolved", question="turnover_tail_v1"
    )
    assert choose_focus(s, prior, [record])["mode"] == "deep"
    assert not choose_focus(s, prior, [dict(record, status="review")])["record"]


def test_ask_scope(tmp_path):
    s = market.analyze(cross_batch(tmp_path))
    for q, k in [
        ("两个数字能相加吗", "cross_overlap"),
        ("去掉前 1% 后哪组还在增加", "cross_rest"),
        ("换成 0.5% 呢", "cross_threshold"),
    ]:
        assert asyncio.run(research.classify(q, s))[0] == k
        ans = query(s, k, dict(question=q))
        assert ans["facts"] and ans["topic"] == "volume"
    assert ans["cut"] == "half"
    assert asyncio.run(research.classify("12月21日两个数字能相加吗", s))[0] is None
    for body in [
        dict(question="去掉减额前 1% 后"),
        dict(cut="z"),
        dict(question="换成 5%"),
        dict(group="z"),
    ]:
        with pytest.raises(ValueError):
            query(s, "cross_rest", body)


def test_flat_cross_is_not_a_breadth_record(tmp_path):
    d = cross_batch(tmp_path)
    for row in d["days"][max(d["days"])].values():
        row[2] = "1000000"
    s = market.analyze(d)
    rec = dict(
        live=True,
        current=s["digest"],
        target=s["day"],
        status="resolved",
        question="cross_group_v1",
        group="held",
        outcome="flat",
    )
    decision = choose_focus(s, s["cross"]["prior"], [rec])
    assert not decision["record"]
