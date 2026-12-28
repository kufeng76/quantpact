import re
from fastapi.testclient import TestClient
from quantpact import followup, market, quotes
from test_cross_evidence import cross_batch


def publish(root, data):
    return market.publish(root, {k: v for k, v in data.items() if k != "digest"})


def test_fixed_group_review(tmp_path):
    d = publish(tmp_path, cross_batch(tmp_path))
    day = max(d["days"])
    token = followup.pin_question(tmp_path, d, day, "cross_group_v1")

    def resolve(data, x):
        return followup.resolve_question(tmp_path, token, data, x)

    assert resolve(d, day)["status"] == "waiting"
    later = "2027-01-01"
    rows = {
        c: [p, ref, str(int(val) + x * 100000)]
        for (c, (p, ref, val)), x in zip(d["days"][day].items(), [9, 1, -2])
    }
    other = publish(tmp_path, dict(d, days=dict(d["days"], **{later: rows})))
    actual = resolve(other, later)
    assert actual["group"] == "held" and actual["live"] and actual["outcome"] == "repeat"
    historic = followup.pin_question(tmp_path, other, day, "cross_group_v1")
    assert not followup.resolve_question(tmp_path, historic, other, later)["live"]
    assert resolve(dict(other, days={later: rows}), later)["status"] == "review"
    revised = publish(tmp_path, dict(other, days=dict(other["days"], **{"2026-12-29": rows})))
    assert resolve(revised, later)["status"] == "review"
    (tmp_path / "followups" / (token + ".json")).chmod(0o644)
    assert resolve(other, later)["status"] == "review"


def test_feature_isolation(tmp_path):
    d = publish(tmp_path, cross_batch(tmp_path))
    c = TestClient(
        quotes.create_app(None, watch_root=tmp_path / "w", market_root=tmp_path),
        base_url="http://127.0.0.1",
    )
    html = c.get("/").text
    c.headers["X-QuantPact"] = re.search('name="market-token" content="([^"]+)"', html)[1]
    q = dict(day=max(d["days"]), digest=d["digest"], lead=True, series=True, topic="volume", mode="deep")

    def call(k, **extra):
        return c.post("/api/market/" + k, json=dict(q, **extra))

    assert call("save").status_code == 200
    q.update(feature=True, group="held", cut="main")
    assert call("restore").json()["current"] is None
    assert call("save").status_code == 200
    assert call("save").status_code == 409
    q["version"] = 1
    preview = call("preview").json()
    assert preview["group"] == "held" and "读者预览" in html
    q.update(review=preview["review"], checks=[True] * 3)
    assert call("export", group="lost").status_code == 409
    assert call("export", cut="half").status_code == 409
    assert call("export").text == preview["text"]
    assert call("restore").json()["current"]["edits"]["cut"] == "main"
    assert call("ask", preset="cross_rest", digest="wrong").status_code == 409
    assert call("ask", preset="cross_rest", cut="half").json()["cut"] == "half"
