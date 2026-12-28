import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
import pytest
from editorial_replay import overlap, shared_blocks


def test_shared():
    assert shared_blocks(["A\n\nB", "A\n\nC", "A\n\nD"]) == 1
    assert overlap("# a\n\nA B\n\n## 数据范围与复核\n\nD", "A  B\n\nC") == 1
    assert overlap("# same\n\nA\n\n|E|", "# same\n\nB\n\n|E|") == 0
    with pytest.raises(ValueError):
        overlap("# empty", "C")


def test_gate_five_corruptions(tmp_path):
    from copy import deepcopy

    from editorial_replay import audit
    from test_research import batch

    from quantpact import market
    from quantpact.market_editorial import compose
    from quantpact.stories import rank_stories

    s = market.analyze(batch(tmp_path))
    drafts = {item["key"]: compose(item, s["facts"], {}) for item in rank_stories(s)}
    audit(s, drafts)
    for change in ("duplicate", "denominator", "chart", "permission", "stale"):
        bad = deepcopy(drafts)
        item = bad["breadth"]
        if change == "duplicate":
            bad["board"]["text"] = item["text"]
        elif change == "denominator":
            item["text"] = item["text"].replace("1/3", "1/4")
        elif change == "chart":
            item["chart"]["rows"][0][1] = "88只"
        elif change == "permission":
            item["sections"][0]["refs"].append("watch-private")
        else:
            item["text"] = item["text"].replace(s["digest"], "old")
        with pytest.raises(ValueError):
            audit(s, bad)


def test_round_only_after_comparing_and_validate_counts(tmp_path):
    from dataclasses import replace
    from quantpact import research, market
    from test_research import batch
    from quantpact.stories import rank_stories
    from quantpact.market_editorial import compose
    from editorial_replay import audit

    data = batch(tmp_path)
    d = max(data["days"])
    data["days"][d]["300001.SZ"][0] = "12"
    s = market.analyze(data)
    assert "+33.33 个百分点" in research.answer(s, "overview")
    f = s["facts"]
    f["new"] = replace(f["new"], denominator=444)
    with pytest.raises(ValueError):
        audit(s, {story["key"]: compose(story, f, {}) for story in rank_stories(s)})
