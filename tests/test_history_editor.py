import re

from fastapi.testclient import TestClient
from test_cross_editor import publish
from test_history_groups import rows
from test_research import batch

from quantpact import drafts, followup, quotes


def make(root):
    data = batch(root)
    block = rows(*(["0000010"] * 3 + ["1000001"] * 11 + ["1100010"] * 15))
    return publish(root, dict(data, days=block))


def test_same_members_next_day(tmp_path):
    d = make(tmp_path)
    token = followup.pin_question(tmp_path, d, "6", "history_fixed_v1", "low")
    assert followup.resolve_question(tmp_path, token, d, "6")["status"] == "waiting"
    other = publish(tmp_path, dict(d, days={**d["days"], "7": rows(*(["0000001"] * 29))["6"]}))
    r = followup.resolve_question(tmp_path, token, other, "7")
    assert (
        r["status"] == "resolved"
        and r["fixed"]["n"] == 14
        and r["fixed"]["net"] == 3
        and r["outcome"] == "same"
    )
    followup.preserve_results(tmp_path, other)
    other["days"]["7"]["1"][0] = "9"
    assert followup.resolve_question(tmp_path, token, other, "7")["status"] == "review"


def test_followup_gaps(tmp_path):
    d = make(tmp_path)
    token = followup.pin_question(tmp_path, d, "6", "history_fixed_v1", "low")

    def check(days):
        return followup.resolve_question(tmp_path, token, dict(d, days=days), "7")

    days = {**d["days"], "7": {"15": ["11", "10", "1"]}}
    assert check(days)["outcome"] == "uncertain"
    assert check(dict(days, **{"3a": days["4"]}))["status"] == "review"
    assert check({k: v for k, v in days.items() if k != "0"})["status"] == "review"
    (tmp_path / "followups" / (token + ".json")).chmod(0o644)
    assert check(days)["status"] == "review"


def test_draft_slots(tmp_path):
    d = batch(tmp_path)
    c = TestClient(
        quotes.create_app(None, watch_root=tmp_path / "w", market_root=tmp_path),
        base_url="http://127.0.0.1",
    )
    html = c.get("/").text
    c.headers["X-QuantPact"] = re.search('name="market-token" content="([^"]+)"', html)[1]
    b = dict(
        day=max(d["days"]), digest=d["digest"], topic="history", mode="deep", issue15=True, band="low"
    )

    def call(k, **x):
        return c.post("/api/market/" + k, json=dict(b, **x))

    assert call("preview", feature=True).status_code == 422
    assert call("save").status_code == 200
    assert call("save").status_code == 409
    b.update(version=1)
    r = call("preview").json()
    assert r["chart"]["kind"] == "history"
    assert call("export", review=r["review"], checks=[True] * 3, band="high").status_code == 409
    assert call("ask", preset="history_flow", question="多出的8家从哪来").status_code == 422
    assert call("ask", preset="history_flow", digest="wrong").status_code == 409
    assert drafts.working_copy(tmp_path, b) != drafts.working_copy(
        tmp_path, dict(b, issue15=False, feature=True)
    )


def test_scope_survives(tmp_path):
    d = batch(tmp_path)
    c = TestClient(
        quotes.create_app(None, watch_root=tmp_path / "w", market_root=tmp_path),
        base_url="http://127.0.0.1",
    )
    html = c.get("/").text
    c.headers["X-QuantPact"] = re.search('name="market-token" content="([^"]+)"', html)[1]
    b = dict(day=max(d["days"]), digest=d["digest"], topic="history", issue15=True)

    def call(k, **x):
        return c.post("/api/market/" + k, json=dict(b, **x))

    assert call("ask", preset="history_bounds").status_code == 422
    value = call("ask", preset="history_bounds", band="high").json()
    assert "末两期" in value["text"] and "只股票中，末两期" not in value["text"]
    assert "history.pair.net" in [f["metric"] for f in value["facts"]]
    assert "4–5" in call("feature-options", band="high").json()["comparison"]
