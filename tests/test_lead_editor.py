from test_research_drafts import setup
from test_research import batch
from quantpact import market, followup as follow


def test_frozen_tail_question(tmp_path):
    d = batch(tmp_path)
    a, b, c = sorted(d["days"])[-3:]
    d.pop("digest")
    for day, vals in [(a, [4, 4, 4]), (b, [8, 3, 3]), (c, [12, 2, 2])]:
        for row, x in zip(d["days"][day].values(), vals):
            row[2] = str(100000 * x)
    initial = market.publish(tmp_path, dict(d, days={k: v for k, v in d["days"].items() if k < c}))
    pinned = follow.pin_question(tmp_path, initial, b, "turnover_tail_v1")
    assert follow.resolve_question(tmp_path, pinned, initial, b)["status"] == "waiting"
    latest = market.publish(tmp_path, d)
    result = follow.resolve_question(tmp_path, pinned, latest, c)
    assert result["live"] and result["outcome"] == "repeat"
    past = follow.pin_question(tmp_path, latest, b, "turnover_tail_v1")
    assert not follow.resolve_question(tmp_path, past, latest, c)["live"]
    assert (
        follow.resolve_question(tmp_path, pinned, dict(latest, days={c: d["days"][c]}), c)["status"]
        == "review"
    )
    d["days"][c]["000001.SZ"][2] = "0"
    changed = market.publish(tmp_path, d)
    assert follow.resolve_question(tmp_path, pinned, changed, c)["status"] == "review"
    (tmp_path / "followups" / (past + ".json")).chmod(0o644)
    assert "outcome" not in follow.resolve_question(tmp_path, past, latest, c)


def test_old_review_cannot_export(tmp_path):
    c, q, d = setup(tmp_path)
    q.update(series=True, topic="board")

    def post(k, **kw):
        return c.post("/api/market/" + k, json=dict(q, **kw))

    assert post("save").status_code == 200
    q.update(lead=True, mode="deep", notes="新稿")
    assert post("restore").json()["current"] is None
    preview = post("preview").json()
    assert "看参与面" not in preview["text"]
    q.update(checks=[True] * 3, review=preview["review"])
    assert post("export", angle="other").status_code == 409
    assert post("export", topic="breadth").status_code == 409
    assert post("export").status_code == 200
    assert post("save", angle="other").status_code == 200
    assert post("save").status_code == 409
    assert post("restore").json()["current"]["edits"]["angle"] == "other"
    assert post("export").status_code == 409
