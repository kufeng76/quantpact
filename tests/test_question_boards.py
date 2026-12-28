from unittest.mock import patch
from test_research_drafts import setup
from quantpact import market, research

ASK = "/api/market/ask"


def test_boards_exact_reply_without_full_analysis(tmp_path):
    c, req, b = setup(tmp_path)
    for day in [min(b["days"]), max(b["days"])]:
        expected = research.answer(market.analyze(b, day), "boards")
        with (
            patch.object(market, "analyze", wraps=market.analyze) as a,
            patch.object(research, "classify") as m,
        ):
            resp = c.post(
                ASK, json=dict(req, preset="boards", day=day, format="issue15")
            )
            assert resp.json() == dict(
                text=expected,
                topic=None,
                facts=[],
                source=f"{day} · 沪深日线样本 · 快捷问题 · 批次 {b['digest'][:12]}",
            )
            assert (a.call_count, m.call_count) == (0, 0)
    with patch.object(market, "analyze", wraps=market.analyze) as a:
        for key in ["board", "impact", "topics"]:
            c.post(ASK, json=dict(req, preset=key)).raise_for_status()
        assert a.call_count == 3


def test_history_and_ties(tmp_path):
    from quantpact.market_boards import rank_day

    c, req, b = setup(tmp_path)
    rows = {
        "600001.SH": ["11", "10", "0"],
        "300001.SZ": ["11", "10", "0"],
        "000001.SZ": ["10", "10", "0"],
    }
    assert [r["name"] for r in rank_day(rows)][:2] == sorted(
        [market.board(k) for k in list(rows)[:2]]
    )
    for day in b["days"]:
        assert rank_day(b["days"][day]) == market.analyze(b, day)["boards"]


def test_same_day_republish(tmp_path):
    c, req, b = setup(tmp_path)
    load = market.load
    for i in range(20):

        def replace(*args, i=i):
            nonlocal b
            old = load(*args)
            b["fetched"] = str(i)
            with patch.object(market, "load", load):
                b = market.publish(tmp_path, b)
            return old

        with patch.object(market, "load", side_effect=replace) as reads:
            resp = c.post(ASK, json=dict(req, preset="boards"))
            assert reads.call_count == 1
            assert req["digest"][:12] in resp.json()["source"]
        assert c.post(ASK, json=dict(req, preset="boards")).status_code == 409
        req["digest"] = b["digest"]
