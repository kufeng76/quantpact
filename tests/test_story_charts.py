"""R31 D. Check real counts, geometry, evidence binding and the frozen edition."""

import base64
from io import BytesIO
from zipfile import ZipFile

import pytest
from PIL import Image, ImageColor
from test_breadth_insights import rows
from test_research import batch
from test_studio import saved, start

from quantpact import figures, market, research_context, story_art, studio_document


def draft(root, *patterns):
    data = batch(root)
    del data["digest"]
    for day, pattern in zip(sorted(data["days"]), patterns):
        data["days"][day] = rows(pattern)
    data = market.publish(root, data)
    s, item = research_context.context(
        root, dict(day=day, topic="breadth", digest=data["digest"], format="issue15")
    )
    seed = studio_document.basis(s, item, {})
    return seed, day


def render(seed, day):
    return studio_document.render(seed["doc"], seed, day)


def picture(chart, day, theme="clean"):
    return Image.open(BytesIO(figures.png(chart, day, theme)))


def test_same_members_different_denominators(tmp_path):
    seed, day = draft(tmp_path, "UFFFFFFF", "UUFFFFFF", "UFUUUUUU")
    p = render(seed, day)
    assert not p["pending"]
    doc = p["doc"]
    visuals = [b["chart"] for b in doc["blocks"] if b["kind"] == "chart"]
    assert [v["kind"] for v in visuals] == ["composition", "flow", "continuation"]
    assert [v["number"] for v in visuals] == [1, 2, 3]
    assert [v["counts"] for v in visuals] == [[6, 1], [1, 1, 6], [[0, 1], [1, 1]]]
    assert doc["cover"]["share"] == "85.71%"
    assert all(k in p["used"] for c in visuals for k in c["keys"])
    assert "6 ÷ 7 = 85.71%" in p["inspection"]
    assert "图表核验" in p["audit"] and "图表核验" not in p["reader"]
    seed["doc"]["title"] = seed["titles"][1]
    assert render(seed, day)["doc"]["cover"] == dict(title=seed["titles"][1], keys=[])


@pytest.mark.parametrize(
    "prior,now,available",
    [
        ("FF", "FF", set()),
        ("UU", "FF", {"flow"}),
        ("FF", "UU", {"composition", "flow"}),
        ("UU", "UU", {"composition", "flow"}),
    ],
)
def test_unobserved_or_empty_list(tmp_path, prior, now, available):
    seed, day = draft(tmp_path, prior, now)
    assert {k for k, v in seed["charts"].items() if v.get("story")} == available
    assert not render(seed, day)["pending"]
    if "composition" in available:
        c = seed["charts"]["composition"]
        image = picture(c, day)
        expected = story_art.PALETTES["clean"][1 if prior == "UU" else 2]
        assert {image.getpixel((x, 678)) for x in range(92, 1908)} == {ImageColor.getrgb(expected)}


@pytest.mark.parametrize("counts", [(1, 9999, 0), (0, 1, 4999), (0, 0, 1), (3, 1, 2), (1, 0, 1)])
def test_widths_use_full_union_without_minimum_inflation(counts):
    bands = story_art.ribbons(counts)
    assert sum(h for _, _, h in bands) == pytest.approx(386)
    for i, (left, right, height) in enumerate(bands):
        assert height == pytest.approx(386 * counts[i] / sum(counts))
        if i:
            a, b, h = bands[i - 1]
            assert a + h <= left + 1e-8 and b + h <= right + 1e-8


@pytest.mark.parametrize("theme", ["clean", "ink", "light"])
def test_complete_scale_and_no_missing_as_flat(tmp_path, theme):
    seed, day = draft(tmp_path, "UUUFFF", "UUUUUU", "U.FUUU")
    chart = seed["charts"]["continuation"]
    assert chart["counts"] == [[3, 3], [1, 2]]
    assert chart["rows"][1][-1] == "1只"
    im = picture(chart, day, theme)
    _, ink, new, _, _, track, _ = story_art.PALETTES[theme]
    assert im.getpixel((1860, 534)) == ImageColor.getrgb(new)
    assert im.getpixel((970, 990)) == ImageColor.getrgb(ink)
    assert im.getpixel((1030, 990)) == ImageColor.getrgb(track)
    assert im.getpixel((1000, 990)) == (255, 255, 255)


def test_reject_partial_or_changed_story(tmp_path):
    seed, day = draft(tmp_path, "UFFF", "UUFF", "UFUU")
    block = next(b for b in seed["doc"]["blocks"] if b.get("chart") == "composition")
    for key, value in [("hide", [0]), ("text", "改掉图题"), ("caption", "另一种解释"), ("color", "red")]:
        block[key] = value
        assert render(seed, day)["pending"]
        del block[key]
    seed["charts"]["composition"]["counts"][0] = 1000
    with pytest.raises(ValueError, match="引用"):
        render(seed, day)


@pytest.mark.parametrize(
    "key,value", [("digest", "other"), ("source", "other"), ("denominator", 199), ("display", "99%")]
)
def test_cross_batch_or_corrupted_rate(tmp_path, key, value):
    seed, day = draft(tmp_path, "UFFF", "UUFF", "UFUU")
    seed["refs"]["breadth.new_share"][key] = value
    with pytest.raises(ValueError):
        render(seed, day)


def test_cover_and_images_rechecked_at_export(tmp_path, monkeypatch):
    _, call, seed = start(tmp_path)
    args = saved(call, seed)
    result = call("preview", **args).json()
    cover = base64.b64decode(result["cover"].split(",")[1])
    assert Image.open(BytesIO(cover)).size == (2256, 960)
    publish = dict(**args, checks=[True] * 3, review=result["review"])
    with monkeypatch.context() as m:
        m.setattr(story_art, "cover", lambda *_: cover + b"changed")
        assert call("export", **publish).status_code == 409
    record = call("export", **publish).json()
    assert record["cover"]

    def download(kind):
        return call("download", kind=kind, archive=record["archive"]).content

    assert download("cover") == cover
    with ZipFile(BytesIO(download("zip"))) as packet:
        assert packet.read("封面.png") == cover
        assert base64.b64encode(packet.read("图表/01.png")).decode() in result["html"]
    with ZipFile(BytesIO(download("gallery"))) as gallery:
        assert "封面.png" not in gallery.namelist()
        assert len(gallery.namelist()) == record["images"]


def test_generic_cover_balances_clauses_and_handles_long_titles():
    canvas = story_art.Canvas(1128, 480, "#132F3E")
    lines, _ = story_art._headline(canvas, "收涨股都去哪了，为什么会这样？")
    assert lines == ["收涨股都去哪了，", "为什么会这样？"]
    title = "上涨" * 40
    assert "".join(story_art._headline(canvas, title)[0]) == title


def test_review_follows_image_order_and_excludes_table(tmp_path):
    seed, day = draft(tmp_path, "UFFF", "UUFF", "UFUU")
    blocks = seed["doc"]["blocks"]
    next(b for b in blocks if b.get("chart") == "composition")["kind"] = "table"
    p = render(seed, day)
    assert not p["pending"]
    assert [b["chart"]["number"] for b in p["doc"]["blocks"] if b["kind"] == "chart"] == [1, 2]
    assert "share" not in p["doc"]["cover"]
