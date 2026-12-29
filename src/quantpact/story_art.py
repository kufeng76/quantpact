"""Local, deterministic article artwork. Geometry always uses original counts."""

from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

from .figure_text import font as _font, lines as _lines

# paper, ink (continuing), new, exited, secondary, track, separators
PALETTES = {
    "clean": ("#F1F6F4", "#132F3E", "#007968", "#9D4927", "#435F67", "#D6E5E1", "#C4D9D4"),
    "light": ("#FCF7EC", "#233E44", "#087462", "#A04423", "#536360", "#E5E4D5", "#DAD7C9"),
    "ink": ("#102433", "#EFF6FE", "#70DFBD", "#FFB08B", "#C0D0D5", "#37515E", "#3F616E"),
}


class Canvas:
    """Draw at twice the layout resolution. Keep the full text inside its column."""

    def __init__(self, width, height, paper):
        self.image = Image.new("RGB", (width * 2, height * 2), paper)
        self.draw = ImageDraw.Draw(self.image, "RGBA")
        self.fonts = {}

    def font(self, size, numeric=False):
        key = (size, numeric)
        if key not in self.fonts:
            if numeric:
                for path in (
                    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                    "DejaVuSans-Bold.ttf",
                    "arialbd.ttf",
                ):
                    try:
                        self.fonts[key] = ImageFont.truetype(path, size * 2)
                        break
                    except OSError:
                        pass
            if key not in self.fonts:
                self.fonts[key] = _font(size * 2)
        return self.fonts[key]

    def text(self, x, y, value, size, color, width, anchor="lm", bold=False):
        numeric = value.isascii() and bold
        font = self.font(size, numeric)
        if font.getlength(value) > 2 * width:
            size = int(size * 2 * width / font.getlength(value))
            font = self.font(max(1, size), numeric)
        if size < 22 or font.getlength(value) > 2 * width + 1:
            raise ValueError("图表标签过长，请缩短标题或检查数据")
        self.draw.text(
            (2 * x, 2 * y),
            value,
            fill=color,
            font=font,
            anchor=anchor,
            stroke_width=max(1, size // 30) if bold and not numeric else 0,
            stroke_fill=color,
        )

    def rect(self, x, y, w, h, color):
        # Pillow includes both endpoints. A zero value must paint no pixels.
        x0, y0, x1, y1 = [round(v * 2) for v in (x, y, x + w, y + h)]
        if x1 > x0 and y1 > y0:
            self.draw.rectangle((x0, y0, x1 - 1, y1 - 1), fill=color)

    def png(self):
        output = BytesIO()
        self.image.save(output, "PNG")
        return output.getvalue()


def _composition(c, chart, colors):
    _, ink, new, _, muted, _, _ = colors
    a, b = chart["counts"]
    split = 908 * a / (a + b)
    for (label, _, rate), x, anchor, color in zip(
        chart["rows"], (46, 954), ("lm", "rm"), (new, ink), strict=True
    ):
        c.text(x, 176, label, 38, color, 430, anchor, True)
        c.text(x, 255, rate, 79, color, 433, anchor, True)
    c.rect(46, 319, split, 68, new)
    c.rect(46 + split, 319, 908 - split, 68, ink)
    c.text(46, 448, f"{a:,} 只新转涨", 36, new, 442, bold=True)
    c.text(954, 448, f"{b:,} 只连续上涨", 36, ink, 442, "rm", True)


def ribbons(counts):
    """Left and right boundaries use the same scale, with a gap between groups."""
    lost, held, new = counts
    scale = 386 / sum(counts)
    top, gap = 269, 52
    start = top + lost * scale
    return [
        (top, top, lost * scale),
        (start, start + gap, held * scale),
        (start + held * scale + gap, start + held * scale + gap, new * scale),
    ]


def _flow(c, chart, colors):
    _, ink, new, exit_color, muted, _, _ = colors
    lost, held, entered = chart["counts"]
    a, b = chart["labels"]
    c.text(46, 179, a, 38, muted, 211, bold=True)
    c.text(954, 179, b, 38, muted, 211, "rm", True)
    c.text(500, 179, "连续收涨", 33, ink, 404, "mm", True)
    c.text(500, 228, f"{held:,} 只", 42, ink, 404, "mm", True)
    for (y0, y1, h), color, alpha in zip(
        ribbons(chart["counts"]), (exit_color, ink, new), (108, 230, 183), strict=True
    ):
        if not round(2 * h):
            continue
        # Equal vertical thickness along a smooth S curve, with no minimum-width inflation.
        for px in range(580, 1420):
            t = (px - 580) / 840
            y = y0 + (y1 - y0) * t * t * (3 - 2 * t)
            lo, hi = round(2 * y), round(2 * (y + h))
            if hi > lo:
                c.draw.line((px, lo, px, hi - 1), fill=color + f"{alpha:02x}")
        c.rect(277, y0, 13, h, color)
        c.rect(710, y1, 13, h, color)

    def label(x, y, name, count, color, anchor):
        c.text(x, y - 25, name, 35, color, 215, anchor, True)
        c.text(x, y + 30, f"{count:,} 只", 45, color, 215, anchor, True)

    # Labels sit outside the bands. Clamp within each side even at 0% or 100%.
    for left, top, bottom in [(True, lost + held, entered), (False, lost, entered + held)]:
        boundary = 269 + 386 * top / (top + bottom)
        upper = min(490, max(304, (269 + boundary) / 2))
        lower = max(486, min(670, (boundary + 52 + 707) / 2))
        if left:
            label(46, upper, "收涨", top, ink, "lm")
            label(46, lower, "未涨转涨", bottom, new, "lm")
        else:
            label(954, upper, "退出上涨", top, exit_color, "rm")
            label(954, lower, "收涨", bottom, new, "rm")


def _continuation(c, chart, colors):
    _, ink, new, _, muted, track, _ = colors
    for i, (row, (up, seen), color) in enumerate(
        zip(chart["rows"], chart["counts"], (new, ink), strict=True)
    ):
        y = 187 + 235 * i
        c.text(46, y, row[0], 39, color, 531, bold=True)
        c.text(954, y, row[3], 64, color, 365, "rm", True)
        c.rect(46, y + 55, 908, 53, track)
        c.rect(46, y + 55, 908 * up / seen, 53, color)
        c.rect(497, y + 55, 6, 53, "#FFFFFF")
        c.text(46, y + 151, f"有记录的 {seen:,} 只里，{up:,} 只续涨", 34, muted, 900)


def png(chart, day, theme):
    if chart["dates"][-1] != day:
        raise ValueError("图表与观测日期不一致")
    colors = PALETTES[theme]
    paper, ink, new, _, muted, _, line = colors
    kind = chart["kind"]
    draw, height, legend = {
        "composition": (_composition, 570, "沪深 A 股  /  只看两期都有记录的股票"),
        "flow": (_flow, 815, "带宽按家数  /  仅看至少一期收涨的股票"),
        "continuation": (_continuation, 712, chart["labels"][-1] + "续涨率  /  白线 50%，全长 100%"),
    }[kind]
    c = Canvas(1000, height, paper)
    c.rect(46, 37, 59, 8, new)
    number = chart.get("number")
    if number:
        c.text(954, 94, f"{number:02d}", 35, new, 78, "rm", True)
    c.text(46, 94, chart["title"], 46, ink, 810, bold=True)
    draw(c, chart, colors)
    c.rect(46, height - 78, 908, 2, line)
    c.text(46, height - 39, legend, 29, muted, 615)
    c.text(954, height - 39, "Tushare · " + day[5:].replace("-", "/"), 29, muted, 276, "rm")
    return c.png()


def _headline(canvas, title):
    # Prefer a clause boundary over a ragged last line or splitting a word.
    breaks = [i + 1 for i, ch in enumerate(title[:-1]) if ch in "，。？！"]
    if breaks:
        cut = min(breaks, key=lambda i: abs(2 * i - len(title)))
        parts = [title[:cut], title[cut:].lstrip()]
        for size in range(83, 55, -2):
            if all(canvas.font(size).getlength(line) <= 1990 for line in parts):
                return parts, size
    for size in range(83, 29, -2):
        lines = _lines(title, canvas.font(size), 1990)
        if len(lines) * round(size * 1.28) <= 309:
            return lines, size
    raise ValueError("封面标题过长，请缩短后重试")


def cover(spec, day):
    c = Canvas(1128, 480, "#132F3E")
    mint, white = "#8DE5C9", "#FFFFFF"
    c.text(60, 75, "市场手记    /    " + day.replace("-", "."), 31, "#B2DFD4", 720, bold=True)
    if "counts" in spec:
        c.text(58, 209, "上涨名单里的", 82, white, 566, bold=True)
        c.text(58, 334, "新面孔", 104, mint, 550, bold=True)
        new, held = spec["counts"]
        # Each dot represents one percentage point, rounded only for the motif.
        filled = round(100 * new / (new + held))
        for i in range(100):
            x, y = 711 + 36 * (i % 10), 55 + 34 * (i // 10)
            c.draw.ellipse(
                (2 * x - 23, 2 * y - 23, 2 * x + 23, 2 * y + 23), fill=mint if i < filled else "#42606B"
            )
        c.text(874, 422, spec["share"], 46, mint, 380, "mm", True)
    else:
        c.rect(891, 63, 174, 13, "#385764")
        c.rect(891, 85, 174, 13, mint)
        lines, size = _headline(c, spec["title"])
        line_height = round(size * 1.28)
        for i, line in enumerate(lines):
            c.text(
                59,
                282 + (i - (len(lines) - 1) / 2) * line_height,
                line,
                size,
                mint if i and i == len(lines) - 1 else white,
                1005,
                bold=True,
            )
    return c.png()
