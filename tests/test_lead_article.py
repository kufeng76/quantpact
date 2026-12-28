from copy import deepcopy
import pytest
from test_research import batch
from quantpact import market
from quantpact.stories import daily_lead, rank_updates
from quantpact.lead_article import build_lead, validate_lead


def sample(tmp_path):
    d = batch(tmp_path)
    for row, v in zip(d["days"][max(d["days"])].values(), (400000, 0, 0)):
        row[2] = str(v)
    s = market.analyze(d)
    return s, daily_lead(s, rank_updates(s, s["depth"]["prior"], []), s["turnover"]["prior"])


def test_claim_requires_matching_evidence(tmp_path):
    s, decision = sample(tmp_path)
    edits = dict(topic="volume", mode="deep")
    r = build_lead(s, decision, edits)
    assert "1%" in r["text"] and "反向" in r["text"]
    for field in ("title", "denominator", "chart", "counter", "cause"):
        bad = deepcopy(r)
        if field == "title":
            bad["titles"][0] = "全部转向"
        if field == "denominator":
            bad["sections"][0]["refs"] = []
        if field == "chart":
            bad["chart"]["caption"] = "同向"
        if field == "counter":
            bad["sections"].pop(2)
        if field == "cause":
            bad["text"] += "资金流入导致上涨"
        with pytest.raises(ValueError):
            validate_lead(s, decision, edits, bad)
    assert build_lead(s, decision, dict(edits, notes="资金流入导致上涨"))["pending"]
    assert build_lead(s, decision, dict(edits, mode="brief"))["mode"] == "brief"


def test_empty_group_no_replacement(tmp_path):
    d = batch(tmp_path)
    a, b = sorted(d["days"])[-2:]
    for day, vals in [(a, [10, 10, 10]), (b, [22, 16, 3])]:
        for row, x in zip(d["days"][day].values(), vals):
            row[0] = 11
            row[2] = 100000 * x
    s = market.analyze(d)
    decision = daily_lead(s, rank_updates(s, s["depth"]["prior"], []), s["turnover"]["prior"])
    with pytest.raises(ValueError, match="对照"):
        build_lead(s, decision, dict(topic="volume", mode="deep", angle="other"))


def test_brief_policy_and_fallback(tmp_path):
    s = market.analyze(batch(tmp_path))
    dec = daily_lead(s, rank_updates(s, s["depth"]["prior"], []), s["turnover"]["prior"])
    result = build_lead(s, dec, dict(topic="volume", mode="deep", notes="资金流入导致上涨"))
    assert result["pending"] and result["mode"] == "brief"
