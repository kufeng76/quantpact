from test_research_drafts import setup
from quantpact import market


def test_series_history_and_conflict(tmp_path):
    c, q, d = setup(tmp_path)
    q.update(topic="board", notes="只在旧稿")

    def post(path, **opts):
        return c.post("/api/market/" + path, json={**q, **opts})

    assert post("save").status_code == 200
    q.update(
        series=True,
        notes="比较 {{net}}",
        mode="deep",
        rationale="私人理由",
        order="check",
        extra="delta",
    )
    assert post("restore").json()["current"] is None
    assert post("save").json()["version"] == 1
    assert post("save", notes="冲突").status_code == 409
    q.update(version=1)
    saved = post("restore").json()
    assert saved["current"]["edits"]["rationale"] == "私人理由"
    assert len(saved["history"]) == 2
    new = post("preview").json()
    assert "只在旧稿" not in str(new) and "私人理由" not in str(new)
    assert new["text"].index("换个分母") < new["text"].index("变化来自哪些")
    assert new["author_refs"] and new["chart"]["deep"]
    q.update(checks=[True] * 3, review=new["review"])
    assert post("export", order="").status_code == 409
    assert post("export", mode="brief").status_code == 409
    assert post("export").text == new["text"]
    assert (tmp_path / "editions" / (q["digest"] + ".json")).exists()
    assert post("save", version=1, notes="更新了").status_code == 200
    assert post("export").status_code == 409
    d.pop("digest")
    d["fetched"] = "revised"
    market.publish(tmp_path, d)
    assert post("export").status_code == 409
