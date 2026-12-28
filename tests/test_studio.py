import io
import zipfile

import pytest
from test_research_drafts import setup


def start(path, topic="breadth"):
    c, q, d = setup(path)
    args = dict(day=q["day"], digest=q["digest"], topic=topic)

    def call(route, **kwargs):
        return c.post("/api/market/studio/" + route, json={**args, **kwargs})

    seed = call("open")
    assert seed.status_code == 200, seed.text[:120]
    return c, call, seed.json()


def saved(call, seed):
    r = call("save", doc=seed["doc"], version=0, id=seed["id"])
    assert r.status_code == 200, r.text
    return dict(id=seed["id"], version=r.json()["version"])


@pytest.mark.parametrize("topic", ["volume", "breadth", "board", "history"])
def test_edit_to_archive(tmp_path, topic):
    c, call, seed = start(tmp_path, topic)
    doc = seed["doc"]
    doc["title"] = "换个角度看收盘"
    doc["blocks"].insert(0, dict(kind="paragraph", text="先看样本变化。"))
    doc["memo"] = "取舍仅在本机"
    args = saved(call, seed)
    p = call("preview", **args).json()
    assert not p["pending"], p["pending"]
    assert p["reader"].index("先看样本变化") < p["reader"].index("来源")
    assert "取舍仅在本机" not in p["audit"] and "数据范围与复核" not in p["reader"]
    assert "数据范围与复核" in p["audit"] and "作者导语" not in p["reader"]
    assert call("export", **args, review=p["review"]).status_code == 409
    proof = dict(**args, review=p["review"], checks=[True] * 3)
    assert call("export", **{**proof, "checks": [1] * 3}).status_code == 409
    r = call("export", **proof)
    assert r.status_code == 200, r.text[:150]
    key = r.json()["archive"]

    def export(kind):
        return call("download", archive=key, kind=kind)

    assert export("reader").text == p["reader"]
    assert export("audit").text == p["audit"]
    assert "换个角度看收盘" in export("html").text
    assert p["html"] == export("html").text
    assert "批次摘要" in p["audit"] and "文章版本" in p["audit"]
    assert "未舍入" in p["audit"] and "文章版本" not in p["reader"]
    assert "取舍仅在本机" not in export("rich").text
    with zipfile.ZipFile(io.BytesIO(export("zip").content)) as z:
        assert z.read("读者稿.md").decode() == p["reader"]
        assert z.read("图表/01.png").startswith(b"\x89PNG")
        assert not any("取舍仅在本机".encode() in z.read(n) for n in z.namelist())
    assert call("export", **proof).json()["archive"] == key
    assert call("download", archive="../latest", kind="reader").status_code != 200
    previous = export("zip").content
    doc["title"] = "新版本"
    assert call("save", doc=doc, **args).status_code == 200
    assert call("export", **proof).status_code == 409
    assert export("zip").content == previous
    assert call("open", **args).json()["version"] == 2
    assert call("version", **args).json()["doc"]["title"] == "换个角度看收盘"


def test_manual_number_invalid_reference_and_conflict(tmp_path):
    c, call, seed = start(tmp_path)
    doc = seed["doc"]
    doc["blocks"].append(dict(kind="paragraph", text="上涨999家"))
    args = saved(call, seed)
    p = call("preview", **args).json()
    assert p["pending"]
    assert (
        call("export", **args, review=p["review"], checks=[True] * 3).status_code == 409
    )
    doc["blocks"][-1]["text"] = "{{missing.bad}}"
    assert call("save", **args, doc=doc).status_code == 200
    assert call("preview", id=args["id"], version=2).json()["pending"]
    conflict = call("save", **args, doc=doc)
    assert conflict.status_code == 409 and conflict.json()["copy"] != args["id"]
    assert len(call("library").json()["articles"]) == 2
    assert call("save", id="../news", version=0, doc=doc).status_code != 200
    c.headers.pop("X-QuantPact")
    assert call("library").status_code == 403


def test_legacy_conversion_keeps_original(tmp_path):
    c, call, seed = start(tmp_path)
    args = dict(
        day=seed["day"], digest=seed["digest"], topic="breadth", format="issue15"
    )
    assert (
        c.post(
            "/api/market/save",
            json=dict(args, notes="上次的观察", intro="上次导语", title="旧标题"),
        ).status_code
        == 200
    )
    old = call("open", legacy=True).json()
    assert old["current"]["title"] == "旧标题"
    assert old["current"]["blocks"][0]["text"] == "上次导语"
    old["doc"] = old["current"]
    old["doc"]["title"] = "转换后的文章"
    saved(call, old)
    assert (
        c.post("/api/market/restore", json=args).json()["current"]["edits"]["title"]
        == "旧标题"
    )
    assert call("open", id=old["id"], digest="abc").status_code == 409


def test_editor_assets_and_safe_inputs(tmp_path):
    c, call, seed = start(tmp_path)
    page = c.get("/").text
    assert 'id="studio"' in page and "我的文章" in page
    for name in ("studio.mjs", "studio-reader.mjs", "studio.css"):
        assert c.get("/static/" + name).status_code == 200
    assert (
        call("assist", text="样本", action="title", model_id="other").status_code == 409
    )
    seed["doc"]["blocks"].append(dict(kind="chart", chart="main", hide=[99]))
    assert call("preview", **saved(call, seed)).json()["pending"]


def test_restore_checks_frozen_article(tmp_path):
    import runpy
    from pathlib import Path

    from quantpact import studio_store

    root = tmp_path / "market"
    root.mkdir(mode=0o700)
    c, call, seed = start(root)
    args = saved(call, seed)
    p = call("preview", **args).json()
    key = call("export", **args, review=p["review"], checks=[True] * 3).json()[
        "archive"
    ]
    studio_store.verify(root)
    data = next((root / "editions").glob("article-*.json"))
    data.write_text("{}")
    assert call("download", archive=key, kind="zip").status_code != 200
    probe = Path(__file__).parents[1] / "tools/recovery_probe.py"
    with pytest.raises((ValueError, KeyError)):
        runpy.run_path(str(probe))["probe"](tmp_path)


@pytest.mark.parametrize("topic", ["volume", "board", "breadth", "history"])
@pytest.mark.parametrize("mode", ["brief", "deep"])
def test_outlines_can_be_reviewed(tmp_path, topic, mode):
    c, call, _ = start(tmp_path, topic)
    seed = call("open", mode=mode).json()
    p = call("preview", **saved(call, seed)).json()
    assert not p["pending"], p["pending"]
    assert seed["evidence"] and seed["current"]["blocks"][0]["role"] == "intro"
    assert "作者观察（人工填写）" not in p["reader"]
    assert all(f.get("digest") == seed["digest"] for f in p["used"].values())
    assert "{{" not in p["reader"]
