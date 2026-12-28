import re

from fastapi.testclient import TestClient
from test_research import batch

from quantpact import market, quotes


def setup(root):
    d = batch(root)
    c = TestClient(
        quotes.create_app(None, watch_root=root / "w", market_root=root), base_url="http://127.0.0.1"
    )
    c.headers["X-QuantPact"] = re.search('name="market-token" content="([^"]+)"', c.get("/").text)[1]
    req = dict(day=max(d["days"]), digest=d["digest"], topic="breadth", notes="看参与面", version=0)
    return c, req, d


def test_conflict_and_restore(tmp_path):
    c, q, d = setup(tmp_path)

    def post(path, **kw):
        return c.post("/api/market/" + path, json=dict(q, **kw))

    assert post("save").json()["version"] == 1
    assert post("save", notes="另一稿").status_code == 409
    saved = post("restore").json()
    assert saved["current"]["edits"]["notes"] == q["notes"]
    assert saved["history"][0]["edits"]["notes"] == "另一稿"
    assert post("restore", topic="board").json()["current"] is None
    assert post("restore", day=min(d["days"])).json()["current"] is None
    old = post("preview", version=1).json()
    assert post("save", version=1, title="改稿").json()["version"] == 2
    assert post("export", version=1, review=old["review"], checks=[True] * 3).status_code == 409
    del d["digest"]
    d["fetched"] = "changed"
    new = market.publish(tmp_path, d)
    assert post("save", version=2).status_code == 409
    previous = post("restore", digest=new["digest"]).json()
    assert previous["current"] is None and previous["history"]
    assert not (tmp_path / "editions").exists()


def test_editing_and_numeric_policy(tmp_path):
    c, q, d = setup(tmp_path)
    del q["version"]

    def post(path, **kw):
        return c.post("/api/market/" + path, json=dict(q, **kw))

    old = post("preview", intro="上涨999%", notes="<img src=x> [点](https://test)").json()
    assert old["pending"] and "<img" not in old["text"] and "[点](" not in old["text"]
    assert (
        post(
            "export",
            intro="上涨999%",
            notes="<img src=x> [点](https://test)",
            review=old["review"],
            checks=[True] * 3,
        ).status_code
        == 409
    )
    assert post("preview", intro="{{bad}}").status_code == 422
    ok = post("preview", intro="转涨 {{new}}", order="check", extra="net", ending="后续再看").json()
    assert not ok["pending"] and "转涨 0只" in ok["text"] and "后续再看" in ok["text"]
    assert ok["text"].index("换一个分母") < ok["text"].index("谁在转涨")
    assert post("preview", extra="amount.growth").status_code == 422
    assert post("preview", notes=["bad"]).status_code == 422
    assert post("preview", topic=[]).status_code == 422


def test_fact_selection_includes_dates(tmp_path):
    import html
    import json

    c, q, d = setup(tmp_path)
    page = c.get("/").text
    options = dict(
        pair
        for group in re.findall("data-refs='([^']+)'", page)
        for pair in json.loads(html.unescape(group))
    )
    assert all(k.split(".")[1] in label for k, label in options.items() if k.startswith("ratio.2"))
    assert "2026-01-06" in options["amount.2026-01-06"]
    assert (
        c.post("/api/market/preview", json={**q, "intro": "{{new}}", "extra": "new"}).json()["pending"]
        == []
    )


def test_update_failure_leaves_private_editions_and_market_unchanged(tmp_path, monkeypatch):
    c, q, d = setup(tmp_path)
    original = (tmp_path / "latest.json").read_bytes()
    archive = tmp_path / "editions"
    archive.mkdir()
    previous = archive / "previous.md"
    previous.write_text("历史归档")

    def fail(*args):
        raise market.ProviderError("更新失败")

    monkeypatch.setattr(market.stock_names, "refresh", fail)
    result = c.post("/api/market/update", json={})
    assert "更新未完成" in result.json()["message"]
    assert (tmp_path / "latest.json").read_bytes() == original
    assert previous.read_text() == "历史归档"


def test_unverified_chinese_amounts(tmp_path):
    c, q, d = setup(tmp_path)
    for text in ["成交额达五亿", "上涨一千余只", "上涨百分之八", "成交额数百万元"]:
        preview = c.post("/api/market/preview", json={**q, "notes": text}).json()
        assert preview["pending"] == ["观察"]


def test_explicit_save_outcome(tmp_path, monkeypatch):
    from quantpact import drafts
    from quantpact.local_io import refresh_lock
    c, req, _ = setup(tmp_path)
    def save(**kw):
        return c.post('/api/market/save',json=dict(req,issue15=True,**kw))
    with refresh_lock(tmp_path):
        assert save().json()['code']=='MARKET_BUSY'
    assert save(digest='other').json()['code']=='BATCH_CHANGED'
    assert save().json()['version']==1
    assert save(notes='second').json()['code']=='DRAFT_CONFLICT'
    assert len(list(tmp_path.rglob('conflict-*.json')))==1
    def fail(*args):
        raise OSError()
    monkeypatch.setattr(drafts,'_write_json',fail)
    assert save(notes='third').json()['code']=='SAVE_UNCONFIRMED'
    assert len(list(tmp_path.rglob('conflict-*.json')))==1
