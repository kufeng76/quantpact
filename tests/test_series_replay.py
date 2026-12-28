import sys
from pathlib import Path
import pytest
from test_research import batch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from series_replay import masked_overlap, freeze_series, scores


def test_mask_and_freeze(tmp_path):
    assert masked_overlap("上涨 3 只", "上涨 7 只") == 1
    with pytest.raises(ValueError):
        masked_overlap("# empty", "A")
    root = tmp_path / "review"
    data = batch(tmp_path)
    base = freeze_series(root, data)
    stats = scores(base["group"])
    assert len(stats["cross"]) == 30
    assert sum(map(len, stats["masked"].values())) == 27
    assert len(base["pairs"]) == 6
    with pytest.raises(FileExistsError):
        freeze_series(root, data)


def test_detect_corruption(tmp_path):
    from series_replay import audit, verify_article, require_quality
    from quantpact import market
    from quantpact.market_editorial import compose_series
    from quantpact.stories import rank_updates
    from dataclasses import replace

    data = batch(tmp_path)
    s = market.analyze(data)
    audit(data, s)
    story = next(x for x in rank_updates(s, [], []) if x["key"] == "board")
    result = compose_series(story, s["facts"], {"mode": "deep"})
    verify_article(s, story, result)
    for key in ("cohort.held.missing", "cash.up", "net.沪市主板", "impact.沪市主板"):
        original = s["facts"][key]
        s["facts"][key] = replace(original, raw=original.raw + 1)
        with pytest.raises(ValueError):
            audit(data, s)
        s["facts"][key] = original
    result["chart"]["caption"] = "相反"
    with pytest.raises(ValueError):
        verify_article(s, story, result)
    single = {k: "# 复用\n\n正文" for k in ["board", "breadth", "volume"]}
    with pytest.raises(ValueError):
        require_quality({str(i): single for i in range(10)})
    with pytest.raises(ValueError):
        audit(dict(data, digest="revised"), s)


def test_equal_count_swap_is_detected(tmp_path, monkeypatch):
    from quantpact import market, followup
    from series_replay import audit

    d = batch(tmp_path)
    a, b, c = sorted(d["days"])[-3:]
    d["days"][a]["600001.SH"][0] = "11"
    d["days"][b]["600001.SH"][0] = "11"
    s = market.analyze(d)
    original = followup.members

    def swapped(first, second, third):
        sets = original(first, second, third)
        if first is d["days"][a]:
            held = sets["held"]
            assert len(held["continued"]) == len(held["other"]) == 1
            held["continued"], held["other"] = held["other"], held["continued"]
        return sets

    monkeypatch.setattr(followup, "members", swapped)
    with pytest.raises(ValueError, match="成员"):
        audit(d, s)


def test_misplaced_reference_is_rejected(tmp_path):
    from series_replay import verify_article
    from quantpact import market
    from quantpact.market_editorial import compose_series
    from quantpact.stories import rank_updates

    s = market.analyze(batch(tmp_path))
    item = next(x for x in rank_updates(s, [], []) if x["key"] == "board")
    result = compose_series(item, s["facts"], {"mode": "deep"})
    result["sections"][0]["refs"] = [s["facts"]["internal.沪市主板"].fact_id]
    with pytest.raises(ValueError):
        verify_article(s, item, result)
