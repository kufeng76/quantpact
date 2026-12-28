import io
import json
import sys

import pytest
from PIL import Image
from test_cross_evidence import cross_batch

from quantpact import figures, market
from quantpact.cross_stories import choose_focus
from quantpact.history_article import build_issue


def charts(data, topic="volume", day=None):
    s = market.analyze(data, day)
    focus = choose_focus(s, s["cross"]["prior"], [])
    result = build_issue(s, focus, dict(topic=topic))
    options = figures.catalog(s, result)
    assert (
        options["main"]["rows"] == result["chart"]["rows"] == options["table"]["rows"]
    )
    assert json.loads(json.dumps(options, allow_nan=False)) == options
    for chart in options.values():
        assert chart["keys"] and set(chart["keys"]) <= s["facts"].keys()
        assert chart["title"] and chart["caption"]
        assert all(len(row) == len(chart["headers"]) for row in chart["rows"])
        if "values" in chart:
            assert len(chart["values"]) == len(chart["rows"])
    return options


@pytest.mark.parametrize("topic", ["volume", "board", "breadth", "history"])
def test_article_and_options_use_selected_snapshot(tmp_path, topic):
    data = cross_batch(tmp_path)
    options = charts(data, topic)
    assert {
        "main",
        "threshold",
        "trend",
        "ranking",
        "card",
        "groups",
        "table",
    } <= options.keys()
    assert [r[0] for r in options["trend"]["rows"]] == sorted(data["days"])[-5:]
    assert [v[0] for v in options["ranking"]["values"]] == [100, 100, 0]
    if topic == "volume":
        assert options["main"]["values"] == [
            [None, None],
            [14, 5],
            [-8, -8],
            [None, None],
        ]
        assert options["threshold"]["rows"] == [
            [label, "-3.00亿元", "1只", "反向"] for label in ("0.5%", "1%", "2%")
        ]
    if topic == "history":
        assert options["main"]["values"][1] == [None]


def test_earlier_date_omits_short_trend_and_handles_flat_turnover(tmp_path):
    data = cross_batch(tmp_path)
    day = sorted(data["days"])[1]
    options = charts(data, "board", day)
    assert "trend" not in options
    assert "threshold" not in options
    assert options["ranking"]["values"] == [[100], [0], [0]]


def test_threshold_ties_no_remainder_and_tiny_reversal(tmp_path):
    data = cross_batch(tmp_path)
    end = data["days"][max(data["days"])]
    for row in end.values():
        row[2] = "100000"
    threshold = charts(data, "board")["threshold"]
    assert "减额" in threshold["caption"]
    assert threshold["rows"][1] == ["1%", "—", "3只", "不可比"]
    assert threshold["values"][1] == [None]
    for row, amount in zip(end.values(), (1, 1000001, 1000000)):
        row[2] = str(amount)
    tiny = charts(data)["threshold"]
    assert tiny["rows"][0][1] == "0＜净额≤0.005亿元"
    assert tiny["values"][0][0] > 0


@pytest.fixture
def chinese_font():
    try:
        figures._font(40)
    except ValueError:
        if sys.platform == "darwin":
            raise
        pytest.skip("Chinese font unavailable")


def test_local_pngs_are_distinct_and_edits_fit(tmp_path, chinese_font):
    options = charts(cross_batch(tmp_path))
    day = "2026-01-06"
    for chart in options.values():
        png = figures.png(chart, day, "clean")
        image = Image.open(io.BytesIO(png))
        assert image.format == "PNG" and image.width >= 1440 and image.height > 500
        image.verify()
    chart = options["threshold"]
    variants = {figures.png(chart, day, theme) for theme in ("clean", "ink", "light")}
    assert len(variants) == 3
    edited = dict(chart, title="涨" * 80, caption="减" * 150, color="green")
    large = figures.png(edited, day, "clean")
    assert Image.open(io.BytesIO(large)).height > max(
        Image.open(io.BytesIO(v)).height for v in variants
    )
    assert (
        len(
            {
                figures.png(dict(chart, color=c), day, "clean")
                for c in ("red", "green", "blue")
            }
        )
        == 3
    )


def test_no_font_gives_actionable_error(tmp_path, monkeypatch):
    chart = charts(cross_batch(tmp_path))["main"]
    monkeypatch.setattr(figures, "_FONTS", ())
    with pytest.raises(ValueError, match="中文字体"):
        figures.png(chart, "2026-01-06", "clean")


@pytest.mark.parametrize("topic", ["breadth", "board", "volume"])
def test_legacy_article_rows(tmp_path, topic):
    from quantpact.market_editorial import compose
    from quantpact.stories import describe

    s = market.analyze(cross_batch(tmp_path))
    article = compose(describe(s, topic), s["facts"], {})
    chart = figures.catalog(s, article)["main"]
    assert chart["rows"] == article["chart"]["rows"]
    assert len(chart["values"]) == len(chart["rows"])


def test_filtered_chart_label_bounds(tmp_path, monkeypatch, chinese_font):
    from PIL import ImageDraw

    chart = charts(cross_batch(tmp_path))["main"]
    chart = dict(
        chart,
        rows=chart["rows"][1:3],
        values=chart["values"][1:3],
        title="长标题" * 26,
        caption="长图注" * 50,
    )
    labels, boxes = [], []
    draw_text = ImageDraw.ImageDraw.text

    def measure(draw, xy, text, **style):
        labels.append(text)
        boxes.append(
            draw.textbbox(
                xy, text, **{k: style[k] for k in ("font", "anchor", "stroke_width")}
            )
        )
        draw_text(draw, xy, text, **style)

    monkeypatch.setattr(ImageDraw.ImageDraw, "text", measure)
    image = Image.open(io.BytesIO(figures.png(chart, "2026-01-06", "ink")))
    assert "未涨转涨" not in labels and "持续上涨" in labels
    assert "2026-01-06" in labels and any(
        "Tushare Pro daily" in line for line in labels
    )
    for i, (x, y, r, b) in enumerate(boxes):
        assert 0 <= x < r < image.width and 0 <= y < b < image.height
        for a, t, c, d in boxes[:i]:
            assert r <= a or x >= c or b <= t or y >= d
