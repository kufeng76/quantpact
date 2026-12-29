"""Local publication graphics built from the selected article and its dated evidence."""

import re
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

from .cross_section import precise_view
from .history_groups import BANDS
from .lenses import STATES

_DIRECTIONS = dict(same="同向", reverse="反向", zero="归零", na="不可比")


def _article(chart, facts):
    """Pair display strings with the unrounded measurements that determine bar length."""
    kind, rows = chart["kind"], chart["rows"]
    names = [r[0] for r in rows]
    metric = chart["headers"][1]
    if kind == "cross":
        title = "剔除前后，各组成交额净变化"
        values = [
            [None if label == "—" else number for label, number in zip(row[1:3], pair)]
            for row, pair in zip(rows, chart["values"], strict=True)
        ]
    else:
        if kind == "history":
            title = "按此前上涨次数看上涨家数变化"
            keys = [f"history.{k}.net" for k in BANDS]
        elif kind == "breadth":
            if chart.get("deep"):
                title = "两组股票的后一期续涨比例"
                keys = ["cohort.new.rate", "cohort.held.rate"]
            else:
                title, keys = "两期涨跌状态分布", list(STATES)
        elif kind == "board":
            title = (
                "各交易板块对上涨面的贡献"
                if chart.get("deep")
                else "各交易板块的平均涨跌幅"
            )
            keys = [
                ("impact." if chart.get("deep") else "mean.") + name for name in names
            ]
        elif metric == "剩余净变化":
            title = "不同剔除比例下的成交额变化"
            keys = [k for k in chart["keys"] if k.endswith(".rest")]
        elif chart.get("deep"):
            title, keys = "各交易板块成交额变化", ["money." + name for name in names]
        else:
            title, keys = "近期成交额与上涨占比", ["amount." + day for day in names]
        values = [
            [None if row[1] == "—" else float(facts[k].raw)]
            for row, k in zip(rows, keys, strict=True)
        ]
    caption = chart["caption"].replace("括号内为样本数，", "")
    return dict(
        kind=kind,
        title=title,
        headers=chart["headers"],
        rows=rows,
        caption=caption,
        keys=chart["keys"],
        values=values,
    )


def catalog(summary: dict, result: dict) -> dict:
    f = precise_view(summary)["facts"]
    if (f.day, f.digest) != (summary["day"], summary["digest"]):
        raise ValueError("图表日期或批次不一致")
    main = _article(result["chart"], f)
    options = dict(main=main)
    turnover = summary.get("turnover", {})
    if turnover.get("ready") and f["amount.diff"].raw:
        rows, keys, values = [], ["common2", "amount.diff"], []
        for tail in turnover["tails"]:
            prefix = "tail." + tail["code"] + "."
            net, removed = prefix + "rest", prefix + "removed"
            keys.extend([net, removed])
            rows.append(
                [
                    tail["label"],
                    f[net].display,
                    f[removed].display,
                    _DIRECTIONS[tail["state"]],
                ]
            )
            values.append([float(f[net].raw) if f[net].raw is not None else None])
        options["threshold"] = dict(
            kind="threshold",
            title="三档剔除后的成交额净变化",
            headers=["预设比例", "剩余净变化", "实际剔除", "相对原方向"],
            rows=rows,
            values=values,
            keys=keys,
            caption=f"两期共同样本 {f['common2'].display}，原净变化 {f['amount.diff'].display}。"
            f"按{turnover['direction']}绝对值降序剔除，临界并列全取，同方向不足时取全部。"
            "无剩余样本时用横线表示。",
        )

    dates = f.dates[-5:]
    amount = main["kind"] in ("volume", "cross")
    metric = "成交额" if amount else "上涨占比"
    keys = [("amount." if amount else "ratio.") + d for d in dates]
    if len(dates) == 5 and all(k in f for k in keys):
        options["trend"] = dict(
            kind="trend",
            title="近五期" + metric + "走势",
            headers=["观测日", metric],
            rows=[[d, f[k].display] for d, k in zip(dates, keys)],
            values=[[float(f[k].raw)] for k in keys],
            keys=keys,
            caption="各期按当日有日线记录的沪深股票统计，样本名单可能变化。",
        )

    board = summary.get("lenses", {}).get("board", {})
    if board.get("ready"):
        keys = sorted(
            ("share." + name for name in board["names"]), key=lambda k: (-f[k].raw, k)
        )
        options["ranking"] = dict(
            kind="ranking",
            title="交易板块上涨占比排名",
            headers=["交易板块", "上涨占比", "上涨", "样本"],
            rows=[
                [
                    k.removeprefix("share."),
                    f[k].display,
                    f"{f[k].numerator}只",
                    f"{f[k].denominator}只",
                ]
                for k in keys
            ],
            values=[[float(f[k].raw)] for k in keys],
            keys=keys,
            caption="上涨占比为当日上涨家数除以板块内有记录的股票数，按未舍入值从高到低排列。",
        )

    ratio, cash = "ratio." + f.day, "amount." + f.day
    if ratio in f and cash in f:
        options["card"] = dict(
            kind="card",
            title="沪深市场当日概览",
            headers=["指标", "当日值"],
            rows=[
                ["上涨占比", f[ratio].display],
                ["成交额", f[cash].display],
                ["上涨家数", f"{f[ratio].numerator}只"],
                ["样本数", f"{f[ratio].denominator}只"],
            ],
            keys=[ratio, cash],
            caption="统计当日有日线记录的沪深股票。收盘价高于参考昨收计为上涨，平盘计入未涨。",
        )

    if main["kind"] == "history":
        keys = [f"history.{i}.{m}" for i in range(6) for m in ("net", "n")]
        options["groups"] = dict(
            kind="groups",
            title="前五期上涨次数与末两期上涨家数变化",
            headers=["前五期上涨", "上涨家数净变动", "样本数"],
            rows=[
                [
                    f"{i} 次",
                    f[k].display if f[k].denominator else "—",
                    f[f"history.{i}.n"].display,
                ]
                for i, k in enumerate(keys[::2])
            ],
            values=[[float(f[k].raw) if f[k].denominator else None] for k in keys[::2]],
            keys=keys,
            caption="按七期共同样本分组，末两期上涨家数相减得到净变动。空组用横线表示。",
        )
    elif all(k in f for k in STATES):
        options["groups"] = dict(
            kind="groups",
            title="两期涨跌状态分组对比",
            headers=["上期至本期", "家数"],
            rows=[[name, f[k].display] for k, name in STATES.items()],
            values=[[float(f[k].raw)] for k in STATES],
            keys=[*STATES, "common2"],
            caption=f"两期均有记录的 {f['common2'].display}股票按涨跌状态分组，平盘和下跌都计入未涨。",
        )
    options["table"] = dict(
        kind="table",
        title=main["title"] + "明细表",
        headers=main["headers"],
        rows=main["rows"],
        keys=main["keys"],
        caption=main["caption"]
        .replace("零轴两侧为净减与净增。", "")
        .replace("柱形表示剩余样本的净变化。", "")
        .replace("同一零轴，", ""),
    )
    return options


# Use installed Simplified Chinese faces only. A Latin fallback would silently
# replace most of an exported article with missing-glyph boxes.
_FONTS = (
    ("/System/Library/Fonts/STHeiti Medium.ttc", 1),
    ("/System/Library/Fonts/STHeiti Light.ttc", 1),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 2),
    ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", 0),
    ("C:/Windows/Fonts/msyh.ttc", 0),
)
_WIDTH, _LEFT, _RIGHT = 1600, 88, 1512
_SPAN = _RIGHT - _LEFT
# paper, text, secondary text, rules, tint, highlight
_THEMES = {
    "clean": ("#ffffff", "#11283d", "#486078", "#d6e1ea", "#f1f6fb", "#1763b1"),
    "ink": ("#102433", "#f9faf6", "#bbced9", "#395160", "#1c3647", "#79dbc8"),
    "light": ("#fdfaf2", "#283e35", "#526554", "#deded1", "#edf1e7", "#267052"),
}
_COLORS = {
    "red": ("#bb3840", "#ff948e"),
    "green": ("#087655", "#70db99"),
    "blue": ("#175bb9", "#82bfff"),
}


def _font(size):
    for path, index in _FONTS:
        try:
            return ImageFont.truetype(path, size, index=index)
        except OSError:
            continue
    raise ValueError("找不到中文字体，请安装黑体、Noto Sans CJK 或微软雅黑后重试")


def _lines(text, font, width):
    """Keep punctuation with the preceding word and preserve every character."""
    lines, line = [], ""
    # Do not split a date or a signed decimal across lines.
    for token in re.findall(r"[a-zA-Z0-9.+%≤＜−–-]+|.", " ".join(text.split())):
        chunks = token if font.getlength(token) > width else (token,)
        for chunk in chunks:
            if line and font.getlength(line + chunk) > width:
                split = len(line) - int(chunk in "。，、；！？：）】")
                lines.append(line[:split])
                line = line[split:]
            line += chunk
    if line:
        lines.append(line)
    return lines


class _Figure:
    def __init__(self, chart, theme):
        self.chart = chart
        self.rows, self.headers = chart["rows"], chart["headers"]
        self.paper, self.text, self.muted, self.rule, self.tint, accent = _THEMES[theme]
        color = chart.get("color", "auto")
        self.accent = accent if color == "auto" else _COLORS[color][theme == "ink"]
        self.fonts = {}

    def font(self, size):
        if size not in self.fonts:
            self.fonts[size] = _font(size)
        return self.fonts[size]

    def label(self, x, y, text, size, fill=None, anchor="lm", width=_SPAN, bold=False):
        font = self.font(size)
        length = font.getlength(text)
        if length > width:
            font = self.font(int(size * width / length))
        self.draw.text(
            (x, y),
            text,
            font=font,
            fill=fill or self.text,
            anchor=anchor,
            stroke_width=1 if bold else 0,
        )

    def line(self, y):
        self.draw.line((_LEFT, y, _RIGHT, y), fill=self.rule, width=2)

    def bar_height(self):
        if self.chart["kind"] == "cross":
            return 300
        return 195 if len(self.headers) > 2 else 134

    def bars(self, y):
        series = self.chart["values"]
        paired = len(series[0]) == 2
        numbers = [v for row in series for v in row if v is not None]
        scale = (
            100
            if self.headers[1] in ("上涨占比", "续涨比例")
            else max(map(abs, numbers), default=0) or 1
        )
        signed = any(v < 0 for v in numbers) or self.chart["kind"] in (
            "history",
            "cross",
            "threshold",
        )
        start, end = 455, 1065
        zero = (start + end) // 2 if signed else start
        self.label(_LEFT, y + 40, self.headers[0], 38, self.muted)
        self.label(zero, y + 40, "0", 36, self.muted, "mm")
        metric = "成交额净变化" if paired else self.headers[1]
        self.label(_RIGHT, y + 40, metric, 38, self.muted, "rm")
        y += 83
        for row, vals in zip(self.rows, series, strict=True):
            self.line(y)
            details = "     ".join(
                f"{k} {v}"
                for k, v in zip(self.headers[1 + len(vals) :], row[1 + len(vals) :])
            )
            offset = 95 if paired else 0
            self.label(_LEFT, y + 66, row[0], 52, bold=True, width=350)
            if paired:
                self.label(_RIGHT, y + 66, details, 38, self.muted, "rm", _SPAN - 385)
            elif details:
                self.label(_LEFT, y + 141, details, 39, self.muted)
            for i, value in enumerate(vals):
                cy = y + offset + 65 + i * 78
                color = self.muted if paired and not i else self.accent
                if paired:
                    self.label(_LEFT, cy, self.headers[i + 1], 40, color)
                self.draw.line((start, cy, end, cy), fill=self.tint, width=34)
                if value:
                    length = max(3, round((end - zero) * abs(value) / scale))
                    tip = zero + (length if value > 0 else -length)
                    self.draw.line((zero, cy, tip, cy), fill=color, width=34)
                self.label(
                    _RIGHT,
                    cy,
                    row[i + 1],
                    51,
                    color if value is not None else self.muted,
                    "rm",
                    413,
                    bold=True,
                )
            self.draw.line(
                (zero, y + offset + 23, zero, cy + 42), fill=self.muted, width=3
            )
            y += self.bar_height()

    def trend(self, y):
        vals = [pair[0] for pair in self.chart["values"]]
        top = 100 if self.headers[1] == "上涨占比" else max(vals) or 1
        base = y + 464
        step = _SPAN / len(vals)
        points = [
            (_LEFT + (i + 0.5) * step, base - 360 * value / top)
            for i, value in enumerate(vals)
        ]
        for level in range(5):
            self.line(base - level * 90)
        if len(points) > 1:
            self.draw.polygon(
                [(points[0][0], base), *points, (points[-1][0], base)], fill=self.tint
            )
            self.draw.line(points, fill=self.accent, width=10, joint="curve")
        for (day, value), (x, cy) in zip(self.rows, points, strict=True):
            self.draw.ellipse(
                (x - 16, cy - 16, x + 16, cy + 16), self.accent, self.paper, 4
            )
            self.label(x, base + 65, day, 37, self.muted, "mm", step - 15)
            self.label(
                x, base + 136, value, 44, self.accent, "mm", step - 16, bold=True
            )
        self.label(_LEFT, base - 32, "0", 33, self.muted)
        self.label(_LEFT, y + 45, self.headers[1], 38, self.muted)
        # Axis labels use the same precision policy as the evidence, including tiny amounts.
        ceiling = (
            "100%"
            if self.headers[1] == "上涨占比"
            else self.rows[vals.index(max(vals))][1]
        )
        if not max(vals):
            ceiling = ""
        self.label(_RIGHT, y + 45, ceiling, 38, self.muted, "rm")

    def card(self, y):
        for i, (label, value) in enumerate(self.rows):
            x = _LEFT + (i % 2) * 724
            cy = y + (i // 2) * 268 + 18
            width = _SPAN if i == len(self.rows) - 1 and i % 2 == 0 else 700
            self.draw.rounded_rectangle((x, cy, x + width, cy + 244), 22, self.tint)
            self.label(x + 40, cy + 65, label, 43, self.muted)
            self.label(
                x + 40, cy + 162, value, 84, self.accent, width=width - 80, bold=True
            )

    def table(self, y):
        data = [self.headers, *self.rows]
        widths = [
            max(self.font(40).getlength(t) for t in column) + 30
            for column in zip(*data)
        ]
        spacing = _SPAN / sum(widths)
        for i, row in enumerate(data):
            if i % 2 == 0:
                self.draw.rectangle((_LEFT, y, _RIGHT, y + 98), self.tint)
            x = _LEFT
            for j, (cell, w) in enumerate(zip(row, widths)):
                w *= spacing
                self.label(
                    x + 14 if not j else x + w - 14,
                    y + 49,
                    cell,
                    42,
                    self.accent if not i else self.text,
                    "lm" if not j else "rm",
                    w - 24,
                    bold=not i,
                )
                x += w
            y += 98

    def render(self, day, source_label):
        if len(self.chart["title"]) > 80 or len(self.chart["caption"]) > 150:
            raise ValueError("图题最多 80 字，图注最多 150 字")
        heading = _lines(self.chart["title"], self.font(72), _SPAN)
        note = _lines(self.chart["caption"], self.font(41), _SPAN)
        kind, n = self.chart["kind"], len(self.rows)
        if not n:
            raise ValueError("请至少保留一行图表数据")
        y = 165 + 98 * len(heading)
        if kind == "card":
            draw_body, height = self.card, 268 * ((n + 1) // 2) + 18
        elif kind == "trend":
            draw_body, height = self.trend, 656
        elif kind == "table":
            draw_body, height = self.table, 98 * (n + 1)
        else:
            draw_body = self.bars
            height = 83 + n * self.bar_height()
        footer = y + height + 78
        image = Image.new("RGB", (_WIDTH, footer + 61 * len(note) + 123), self.paper)
        self.draw = ImageDraw.Draw(image)
        self.draw.rectangle((_LEFT, 62, _LEFT + 10, 102), self.accent)
        self.label(
            _LEFT + 34, 82, "QuantPact   /   沪深市场观察", 38, self.accent, bold=True
        )
        self.label(_RIGHT, 82, day, 41, self.muted, "rm")
        for i, line in enumerate(heading):
            self.label(_LEFT, 188 + 98 * i, line, 72, bold=True)
        draw_body(y)
        self.line(y + height + 10)
        for i, line in enumerate(note):
            self.label(_LEFT, footer + i * 61, line, 41, self.muted)
        self.label(
            _LEFT, image.height - 72, source_label, 36, self.muted
        )
        buffer = BytesIO()
        image.save(buffer, "PNG")
        return buffer.getvalue()


def png(chart: dict, day: str, theme: str, *, source_label="数据来源  /  Tushare Pro daily") -> bytes:
    """Render a validated chart after the editor has applied any row selection."""
    if chart.get("story"):
        from .story_art import png as narrative_png

        return narrative_png(chart, day, theme)
    return _Figure(chart, theme).render(day, source_label)
