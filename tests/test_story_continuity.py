import asyncio
from test_research import batch
from test_research_drafts import setup
from quantpact import research, market
from quantpact.stories import rank_updates


def test_repeated_signals_and_no_change(tmp_path):
    s = market.analyze(batch(tmp_path))
    updates = rank_updates(s, s["depth"]["prior"], [])
    assert updates and all(not item["signal"] for item in updates)
    assert all(item["reason"] for item in updates)


def test_question_routes_offline(tmp_path, monkeypatch):
    monkeypatch.setenv("QUANTPACT_OFFLINE", "1")
    s = market.analyze(batch(tmp_path))
    for text, key in [
        ("上期转涨的股票现在还有多少在涨", "followup"),
        ("哪个板块拉低了上涨占比", "impact"),
        ("成交额增加是多数股票都放量了吗", "dispersion"),
        ("12月21日的续涨", None),
        ("明天哪个板块放量", None),
    ]:
        assert asyncio.run(research.classify(text, s))[0] == key


def test_pin_requires_token_and_matches_next_date(tmp_path):
    c, q, d = setup(tmp_path)
    b = sorted(d["days"])[-2]
    req = dict(q, day=b, question="continuation")
    assert c.post("/api/market/pin", json=dict(req, digest="other")).status_code == 409
    assert c.post("/api/market/pin", json=req, headers={"X-QuantPact": "bad"}).status_code == 403
    assert c.post("/api/market/pin", json=req).status_code == 200
    assert "历史留题" in c.get("/").text
    assert "等待下一期" in c.get("/?day=" + b).text
    assert c.post("/api/market/ask", json=dict(q, preset="impact")).json()["topic"] == "board"


def test_empty_and_missing_have_different_labels(tmp_path):
    c, q, data = setup(tmp_path)
    a, b, last = sorted(data["days"])[-3:]
    pin = dict(q, day=b, question="continuation")
    assert c.post("/api/market/pin", json=pin).status_code == 200
    assert "原组为空" in c.get("/").text
    data.pop("digest")
    data["days"][b]["600001.SH"][0] = "11"
    del data["days"][last]["600001.SH"]
    changed = market.publish(tmp_path, data)
    assert c.post("/api/market/pin", json=dict(pin, digest=changed["digest"])).status_code == 200
    assert "后一期记录全缺" in c.get("/").text
