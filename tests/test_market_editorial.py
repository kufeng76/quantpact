import pytest
from test_research import batch

from quantpact import market, research
from quantpact.market_editorial import compose
from quantpact.stories import rank_stories


def test_specific_graphs_and_sources(tmp_path):
    s = market.analyze(batch(tmp_path))
    seen = set()
    for story in rank_stories(s):
        key = story["key"]
        result = compose(story, s["facts"], {})
        assert result["titles"][0] in result["text"] and len(set(result["titles"])) == 2
        assert result["chart"]["kind"] == key
        assert result["chart"]["caption"] in result["text"]
        assert all(x["refs"] for x in result["sections"])
        assert {"breadth": "上涨", "volume": "成交", "board": "均值"}[key] in result["sections"][0][
            "text"
        ]
        assert result["text"] == research.article(s, key, "", "")
        seen.add(key)
        with pytest.raises(ValueError):
            compose(dict(story, keys=["unknown"]), s["facts"], {})
    assert len(seen) == 3


def test_missing_period_and_disjoint(tmp_path):
    data = batch(tmp_path)
    first = market.analyze(data, min(data["days"]))
    with pytest.raises(ValueError):
        research.article(first, "breadth", "", "")
    assert "暂缺" in research.article(market.analyze(data, sorted(data["days"])[1]), "volume", "", "")


def test_different_samples_opposite_trend(tmp_path):
    data = batch(tmp_path)
    a, b = sorted(data["days"])[-2:]
    data["days"][a] = {"000001.SZ": [10, 10, 1], "600001.SH": [11, 10, 1], "600002.SH": [11, 10, 1]}
    data["days"][b] = {"000001.SZ": [11, 10, 1], "000002.SZ": [10, 10, 1]}
    s = market.analyze(data)
    text = research.article(s, "breadth", "", "")
    assert "共同样本" in text.splitlines()[0]
    assert "方向相反" in text and "66.67%" in text and "50.00%" in text
    assert "0.00%" in text and "100.00%" in text


def test_compose_rejects_stale_or_corrupted_story(tmp_path):
    from quantpact.stories import describe

    data = batch(tmp_path)
    s = market.analyze(data)
    old = describe(s, "volume")
    with pytest.raises(ValueError):
        compose(old, market.analyze(dict(data, digest="next"))["facts"], {})
    with pytest.raises(ValueError):
        compose(dict(old, summary="上涨999只"), s["facts"], {})
    content = compose(old, s["facts"], dict(notes="图注 · 后续观察回落"))
    assert content["blocks"].count("图注 · 后续观察回落") == 1
    assert content["blocks"][content["chart_index"]].startswith("图注 · 逐期")
