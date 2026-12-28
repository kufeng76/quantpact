from test_research_drafts import setup
from quantpact import drafts, market
import pytest


@pytest.mark.parametrize("topic", ["board", "history", "volume", "breadth"])
def test_restore_preserves_newer_draft(tmp_path, topic):
    client, q, data = setup(tmp_path)
    q.update(issue15=True, topic=topic)

    def post(action, **kw):
        return client.post("/api/market/" + action, json=dict(q, **kw))

    for i in range(3):
        q["notes"] = f"观点{chr(97 + i)}"
        q["version"] = post("save").json()["version"]
        if i == 1:
            q["checkpoint_id"] = post("checkpoints/create").json()["checkpoint_id"]
    before = post("preview").json()
    cmp = post("checkpoints/compare").json()
    assert cmp["edits"]["notes"] == "观点b"
    assert post("checkpoints/restore").json()["version"] == 4
    assert post("checkpoints/restore").status_code == 409
    assert drafts.restore(tmp_path, q)["current"]["edits"]["notes"] == "观点b"
    points = post("checkpoints/list").json()["versions"]
    assert any(p["version"] == 3 and p["reason"] == "restore" for p in points)
    assert post("export", review=before["review"], checks=[True] * 3).status_code == 409
    assert not list(tmp_path.rglob("conflict-*.json"))


def test_stale_compare_cannot_apply(tmp_path):
    c, q, d = setup(tmp_path)
    q.update(issue15=True)

    def post(action, **kw):
        return c.post("/api/market/" + action, json=dict(q, **kw))

    q["version"] = post("save").json()["version"]
    q["checkpoint_id"] = post("checkpoints/create").json()["checkpoint_id"]
    assert post("checkpoints/compare", topic="board").status_code == 409
    d = market.publish(tmp_path, dict(d, fetched="2026-01-06T18:08:00+08:00"))
    assert post("checkpoints/restore").status_code == 409
    q.update(digest=d["digest"], version=0)
    assert post("checkpoints/compare").json()["other_batch"]
    assert post("checkpoints/restore").status_code == 409
    assert post("checkpoints/compare", checkpoint_id="../latest").status_code == 409
