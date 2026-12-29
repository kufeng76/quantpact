import base64
import csv
import hashlib
import io
import json
import zipfile
from html.parser import HTMLParser

import pytest

from quantpact import publication

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUB"
    "AScY42YAAAAASUVORK5CYII="
)

SECOND = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAIAAAABCAIAAAB7QOjdAAAAD0lEQVR4nGMUSQlkYGAA"
    "AAO+AMteKVapAAAAAElFTkSuQmCC"
)


@pytest.fixture
def doc():
    def figure(kind, title):
        return {
            "kind": kind,
            "chart": {
                "title": title,
                "caption": "仅比较两期均有日线的样本",
                "kind": "bars",
                "headers": ["日期", "涨幅"],
                "rows": [["12/23", "-2.40%"], ["12/24", "+0.01%"]],
                "keys": ["private_basis"],
            },
        }

    return {
        "title": "从上涨面看分化",
        "day": "2026-12-24",
        "theme": "clean",
        "blocks": [
            {"kind": "heading", "text": "先看对照"},
            {
                "kind": "paragraph",
                "text": "第一行。\n第二行。",
                "checks": "private_note",
            },
            figure("chart", "同组对比"),
            figure("table", "明细"),
            {"kind": "quote", "text": "样本覆盖有局限。"},
            figure("chart", "分布"),
        ],
        "source": "来源为 Tushare Pro daily。",
        "audit": "private_note",
    }


def test_reader_views_share_content_and_omit_review_fields(doc):
    md = publication.markdown(doc)
    page = publication.html(doc, [PNG, SECOND])
    rich = publication.rich(doc)
    for view in (md, page, rich):
        for value in (
            doc["title"],
            doc["day"],
            doc["source"],
            "仅供本机审校",
            "未核实公开传播权",
            "不构成投资建议",
            "第一行。",
            "第二行。",
            "-2.40%",
        ):
            assert value in view
        sections = [
            "先看对照",
            "第一行。",
            "同组对比",
            "明细",
            "样本覆盖有局限。",
            "分布",
        ]
        assert [view.index(s) for s in sections] == sorted(
            view.index(s) for s in sections
        )
        assert view.count("仅比较两期均有日线的样本") == 3
        assert "private_" not in view
    assert md.startswith("# 从上涨面看分化")
    assert "## 先看对照" in md and "> 样本覆盖有局限。" in md
    assert md.count("| 12/24 | +0.01% |") == 3
    assert "viewport" in page and "default-src 'none'" in page
    first = page.index("data:image/png;base64," + base64.b64encode(PNG).decode())
    second = page.index("data:image/png;base64," + base64.b64encode(SECOND).decode())
    assert first < page.index("明细") < second
    assert page.count("<h3") == 1 and rich.count("<h3") == 1
    assert page.count("<details") == 2 and page.count("查看图表数据") == 2
    assert page.count("<table") == 3 and page.count("-2.40%") == 3
    assert "<img" not in rich and "data:image" not in rich and "<style" not in rich
    assert (
        'style="' in rich and "插入" in rich and "01.png" in rich and "02.png" in rich
    )
    assert "03.png" not in rich and rich.count("<table") == 1
    assert (
        len({publication.rich(dict(doc, theme=t)) for t in ("clean", "ink", "light")})
        == 3
    )


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, attrs))


def test_freeform_fields_cannot_insert_markup_or_load_remote_content(doc):
    attack = (
        '"><img src=x onerror=alert(1)></title><script>1</script>\n'
        "![x](https://example.com/a) | [a](javascript:1) &lt; \n# extra"
    )
    doc.update(title=attack, source=attack)
    doc["blocks"][0]["text"] = attack
    doc["blocks"][2]["chart"]["title"] = attack
    doc["blocks"][3]["chart"].update(headers=[attack], rows=[[attack]], caption=attack)
    for view in (publication.html(doc, [PNG, PNG]), publication.rich(doc)):
        parsed = Tags()
        parsed.feed(view)
        for tag, attrs in parsed.tags:
            assert tag not in {"script", "a", "iframe"}
            assert not any(name.startswith("on") for name, _ in attrs)
            if tag == "img":
                assert dict(attrs)["src"].startswith("data:image/png;base64,")
        assert "&lt;script&gt;" in view and "&amp;lt;" in view
    md = publication.markdown(doc)
    for unsafe in ("<img", "![x]", "](javascript", "https://", "\n# extra"):
        assert unsafe not in md
    assert r"\|" in md and "&amp;lt;" in md


def test_package_is_reproducible_and_private_data_stays_separate(doc):
    audit = "# 私人审校\n\nprivate_note\n"
    metadata = {"version": 2, "references": ["private_basis"]}
    data = publication.package(doc, [PNG, SECOND], audit, metadata)
    assert data == publication.package(
        doc, [PNG, SECOND], audit, dict(reversed(metadata.items()))
    )
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert set(archive.namelist()) == {
            "读者稿.md",
            "读者稿.html",
            "图表/01.png",
            "图表/02.png",
            "manifest.json",
            "私人审校/完整审校稿.md",
            "私人审校/引用依据.json",
            "私人审校/图表数据.csv",
        }
        assert archive.read("读者稿.md").decode() == publication.markdown(doc)
        assert archive.read("读者稿.html").decode() == publication.html(
            doc, [PNG, SECOND]
        )
        assert archive.read("私人审校/完整审校稿.md").decode() == audit
        assert json.loads(archive.read("私人审校/引用依据.json")) == metadata
        assert json.loads(archive.read("manifest.json"))["sha256"] == {
            name: hashlib.sha256(archive.read(name)).hexdigest()
            for name in archive.namelist()
            if name != "manifest.json"
        }
        assert archive.read("图表/02.png") == SECOND
    with zipfile.ZipFile(io.BytesIO(publication.gallery([PNG, SECOND]))) as pictures:
        assert pictures.namelist() == ["01.png", "02.png"]
        assert pictures.read("01.png") == PNG and pictures.read("02.png") == SECOND


def test_csv_preserves_displayed_numbers_and_escapes_formula_cells(doc):
    doc["blocks"][3]["chart"].update(
        title="=1+1", headers=[" +SUM(A1)", "@cmd"], rows=[["\t=1", "-1+2"]]
    )
    with zipfile.ZipFile(
        io.BytesIO(publication.package(doc, [PNG, PNG], "", {}))
    ) as archive:
        data = archive.read("私人审校/图表数据.csv").decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(data)))
    assert all(len(row) == len(rows[0]) for row in rows)
    cells = [value for row in rows for value in row]
    assert {"同组对比", "分布", "-2.40%", "+0.01%"} <= set(cells)
    for formula in ("=1+1", " +SUM(A1)", "@cmd", "\t=1", "-1+2"):
        assert "'" + formula in cells and formula not in cells


def test_no_figure_required_for_prose_only_and_incomplete_images_rejected(doc):
    for images in ([], [PNG], [PNG, PNG, PNG], [PNG, b"<svg/>"]):
        with pytest.raises(ValueError):
            publication.html(doc, images)
        with pytest.raises(ValueError):
            publication.package(doc, images, "", {})
    doc["blocks"] = doc["blocks"][:2]
    assert "<img" not in publication.html(doc, [])
    assert ".png" not in publication.rich(doc)
    with zipfile.ZipFile(io.BytesIO(publication.package(doc, [], "", {}))) as archive:
        assert not any(path.endswith(".png") for path in archive.namelist())


def test_markdown_labels_do_not_change_the_surrounding_structure(doc):
    doc["blocks"] = [
        {"kind": "paragraph", "text": "1. test\n---\n===\n- list\nwww.example.com"},
        doc["blocks"][2],
    ]
    md = publication.markdown(doc)
    assert r"1\. test" in md and r"\- list" in md
    assert r"\---" in md and r"\===" in md and "www." not in md
    assert "| 日期 | 涨幅 |\n| --- | --- |" in md


def test_story_line_breaks_are_presentational(doc):
    doc["title"] = "周二收涨的 2345只股票里，新面孔占 67.89%"
    doc["blocks"][2]["chart"]["story"] = True
    doc["blocks"][1]["text"] = "观察到123只。相差1.23个百分点。<标记>"
    md = publication.markdown(doc)
    for html in (publication.html(doc,[PNG,SECOND]), publication.rich(doc)):
        assert '>123只。</span>' in html and '>1.23个百分点。</span>' in html
        assert "股票里，</span>" in html and "67.89%</span>" in html
        assert "&lt;标记&gt;" in html and "<标记>" not in html
    assert "观察到123只。" in md and "<span" not in md
