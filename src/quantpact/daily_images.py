"""Daily edition graphics. Only the controller supplies bound Evidence and the synthetic flag.

The mapping is a private audit record, never a PNG chunk or part of the reader bundle.
"""
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from io import BytesIO

from PIL import Image, ImageDraw

from . import daily_chart_scope as scope
from . import daily_flow as flow
from . import figures
from .daily_article import TOKEN, fact_number, fact_text, reference_id, resolve_text, validate_copy
from .daily_evidence import _facts, _series
from .daily_measures import _BOARDS, _board_rows, dated
from .daily_types import Article29, ChartSpec, Evidence

# Pair cash and breadth for the same observation dates, including the matched-list comparison.
_VOLUME = (("daily_cash", "daily_breadth"), ("common_turnover", "common_breadth"))
_MA = ("ma_and_daily", "eligibility_partition", "denominators", "ma_history",
       "coverage_history", "daily_breadth")
_ALLOWED = {
    "volume_breadth": (*_VOLUME, "historical_pairs", "sample_changes"),
    "turnover_concentration": ("tail_sizes", "tail_sensitivity", "historical_net"),
    "board_rank": ("board_returns", "board_up_shares", "board_spread"),
    "breadth_streak": ("daily_breadth", "first_half_comparison", "breadth_range", "membership_contrast"),
    "ma20_breadth": _MA, "indicator_explainer": _MA,
}
_REQUIRED = {
    "volume_breadth": {"daily_cash", "common_turnover", "historical_pairs"},
    "ma20_breadth": {"ma_and_daily", "eligibility_partition"},
    "indicator_explainer": {"ma_and_daily", "eligibility_partition"},
    "breadth_streak": {"daily_breadth", "first_half_comparison"},
}
_CUTS = ("half", "one", "two")
_THRESHOLDS = ("0.5%", "1%", "2%")
# Explicit contracts keep a substitution of two same-unit facts from changing a label.
_ROWS = {
    "tail_sizes": ("实际剔除家数", "只", tuple("removed_"+k for k in _CUTS), _THRESHOLDS),
    "tail_sensitivity": ("成交额净变化", "亿元", ("common_net", "rest_half", "rest_one", "rest_two"),
                         ("剔除前", *_THRESHOLDS)),
    "historical_pairs": ("逐日样本放量时", "对", ("both_up", "breadth_flat", "events"),
                         ("上涨面扩大", "上涨面不变", "上涨面收窄")),
    "sample_changes": ("相邻观测的样本数", "对", ("sample_increased", "sample_decreased", "sample_unchanged"),
                       ("增加", "减少", "不变")),
    "eligibility_partition": ("当日沪深样本", "只", ("ma_above", "ma_not_above", "ma_missing"),
                              ("站上均线", "合格未站上", "历史不足")),
    "denominators": ("两项占比的分母", "只", ("ma_eligible", "stock_count"), ("均线合格", "当日全部")),
    "ma_and_daily": ("两项占比", "%", ("ma_share", "up_share"), ("站上均线", "当日上涨")),
    "first_half_comparison": ("上涨家数过半的频率", "%", ("first_half_share", "last_half_share"),
                              ("窗口前段", "窗口后段")),
    "breadth_range": ("逐日上涨占比", "%", ("window_min", "window_median", "window_max"),
                      ("最低", "中位", "最高")),
    "membership_contrast": ("当日上涨占比", "%", ("up_share", "common_up_share"), ("当日全部", "两期共同")),
}
_LINES = {
    "daily_cash": ("turnover", "逐日成交额", "亿元"),
    "daily_breadth": ("up_share", "逐日上涨占比", "%"),
    "common_turnover": ("common_cash", "共同样本成交额", "亿元"),
    "common_breadth": ("common_up_share", "共同样本上涨占比", "%"),
    "historical_net": ("common_net", "共同样本成交额净变化", "亿元"),
    "board_spread": ("spread", "同组板块等权涨跌幅极差", "个百分点"),
    "ma_history": ("ma_share", "合格样本站上均线占比", "%"),
    "coverage_history": ("coverage", "均线历史合格率", "%"),
}
_MA_NOTE = "均线按未复权收盘价计算，须满20期。"
_NOTES = {
    "tail_sizes": "预设只数向上取整。并列全取，同向不足取全部。",
    "tail_sensitivity": "每档从原样本剔除同向变化最大的成员，并列全取。",
    "historical_net": "各点按相邻两期重新配对，日期标在后一期。",
    "board_returns": "按未舍入值排名。板内等权涨跌幅不代表指数贡献。",
    "board_up_shares": "按未舍入值排名。板内平盘也计入分母。",
    "board_spread": "仅列板块集合与末期相同的观测，最高减最低。",
    "first_half_comparison": "单数时前段少一期，恰好一半不计入过半。",
    "breadth_range": "每期上涨家数除以当期有记录的家数。",
    "membership_contrast": "共同样本只计相邻两期都有记录的成员。",
    "historical_pairs": "逐日样本名单可能变化。每对都与上一期比较成交额。",
    "sample_changes": "家数不变，样本成员也可能更替。",
    "daily_cash": "上下两图按观测日期对齐。各期名单可能变化。",
    "common_turnover": "只比较两期都有记录的成员，平盘也计入分母。",
    "daily_breadth": "横线标出一半。平盘计入分母。",
    "ma_and_daily": "均线只看历史合格成员，上涨占比看当日全部。",
    "eligibility_partition": "收盘价等于均线，计入合格未站上。历史不足另列。",
}


def _check_line(key, rows, cutoff):
    prefix, _, unit = _LINES[key]
    dates = [f.as_of for f in rows]
    if (dates != sorted(set(dates)) or dates[-1] != cutoff or len(rows) > 24
            or rows[-1].status != "verified"
            or sum(f.status == "verified" for f in rows) < 2):
        raise ValueError("趋势须有至少两个有效观测并按日期排列，请重新选题")
    if key.startswith("common_"):
        ids = ("common_prior_cash" if key == "common_turnover" else "common_prior_share", prefix)
        if [f.comparison for f in rows] != dates[::-1]:
            raise ValueError("共同样本比较日期不符")
    else:
        ids = tuple("previous_ma_share" if key == "ma_history" and i == len(rows)-2
                    else dated(prefix, day, cutoff) for i, day in enumerate(dates))
    if key == "historical_net" and (not rows[0].comparison or rows[0].comparison >= dates[0]
                                   or [f.comparison for f in rows[1:]] != dates[:-1]):
        raise ValueError("相邻配对日期不符")
    return ids, unit


def _check_chart(spec, evidence, lines, facts):
    keys = spec.series_ids
    role = keys[0] if len(keys) == 1 else keys
    kind = "trend" if keys[0] in _LINES else "diverging" if role == "tail_sensitivity" else "ranking"
    if flow.active(spec):
        kind = "ranking"
    if role not in _ALLOWED[evidence.topic.recipe] or spec.kind != kind:
        raise ValueError("配方、图位或图型不匹配")
    dates = None
    for key in keys:
        rows = [facts[k] for k in lines[key]]
        if key in _LINES:
            ids, unit = _check_line(key, rows, evidence.issue.as_of)
            if dates and [r.as_of for r in rows] != dates:
                raise ValueError("趋势分面日期未对齐")
            dates = [r.as_of for r in rows]
        elif key in _BOARDS:
            ids, _ = _board_rows(key, facts)
            unit = "%"
        else:
            _, unit, ids, _ = _ROWS[key]
        if (ids != lines[key] or any(f.unit != unit for f in rows)
                or (key not in _LINES and any(f.status != "verified" for f in rows))):
            raise ValueError("序列口径、单位或状态不符")
    if scope.active(spec):
        scope.footer(spec, facts, lines)
    if role in ("tail_sizes", "tail_sensitivity"):
        count = facts["common_count"]
        n = int(count.value)
        if not count.comparison or count.comparison >= count.as_of or count.unit != "只" or n <= 0:
            raise ValueError("共同样本或日期不符")
        for cut, divisor in zip(_CUTS, (200, 100, 50), strict=True):
            share, removed, target, rest = (facts[prefix+cut] for prefix in
                                            ("removed_share_", "removed_", "target_", "rest_"))
            if (target.unit != "只" or target.value != str((n+divisor-1)//divisor)
                    or share.numerator != removed.value or share.denominator != count.value
                    or any(f.comparison != count.comparison for f in (share, removed, target, rest, facts["common_net"]))):
                raise ValueError("剔除口径不符")
    if role in (_VOLUME[1], "membership_contrast"):
        count = facts["common_count"]
        if (not count.comparison or facts["common_up_share"].comparison != count.comparison
                or any(facts[k].denominator != count.value for k in lines[keys[-1]] if k.startswith("common_"))):
            raise ValueError("共同样本分母或日期不符")
    if flow.active(spec):
        flow.labels(facts, lines)
    if role == "first_half_comparison":
        if not (rows[0].comparison <= rows[0].as_of < rows[1].comparison <= rows[1].as_of):
            raise ValueError("前后半段日期不符")
    if role in ("historical_pairs", "breadth_range", "sample_changes"):
        if not rows[0].comparison or len({f.comparison for f in rows}) != 1:
            raise ValueError("统计窗口不符")


def check_chart_specs(specs: tuple[ChartSpec, ...], e: Evidence):
    """Shared preflight for trusted outlines and the completed article."""
    raw = {f.id: f.model_dump() for f in e.facts}
    if len(raw) != len(e.facts):
        raise ValueError("事实编号重复")
    facts = _facts(e.issue, e.topic, raw)
    series = _series([s.model_dump(mode="json") for s in e.series], facts)
    lines = {s.id: s.fact_ids for s in series}
    used = set()
    try:
        for spec in specs:
            if spec.id == "cover" or used.intersection(spec.series_ids):
                raise ValueError("图位或系列重复")
            _check_chart(spec, e, lines, facts)
            used.update(spec.series_ids)
        if not _REQUIRED.get(e.topic.recipe, set()) <= used:
            raise ValueError("缺少主要图位，请补齐证据或重新选题")
    except (KeyError, TypeError, IndexError) as error:
        raise ValueError("制图证据不完整，请重新选题") from error


@dataclass(frozen=True)
class ImageTheme:
    article: Article29
    evidence: Evidence
    synthetic: bool
    theme: str = "plain"

    def __post_init__(self):
        if type(self.synthetic) is not bool or self.theme not in ("plain", "简洁"):
            raise ValueError("须明确演练状态并使用简洁主题")
        article = Article29.model_validate(self.article.model_dump())
        e = Evidence.model_validate(self.evidence.model_dump())
        if issues := validate_copy(article, e):
            raise ValueError(issues[0].basis)
        check_chart_specs(article.chart_specs, e)

    @property
    def facts(self):
        return {f.id: f for f in self.evidence.facts}

    @property
    def lines(self):
        return {s.id: s.fact_ids for s in self.evidence.series}

    @property
    def source(self):
        return "合成演练数据" if self.synthetic else "Tushare 沪深日线"


# A single print palette. The sign, baseline and explicit labels remain readable in greyscale.
PAPER, INK, MUTED, RULE = "#FCFBF7", "#102F38", "#465E64", "#CFDBD8"
TEAL, AMBER, MINT, GOLD = "#007766", "#B54B1C", "#6CE4BC", "#FFB66E"
LEFT, RIGHT = 84, 1516


@lru_cache(maxsize=48)
def _font(size):
    return figures._font(size)


@lru_cache(maxsize=2048)
def _has_glyph(char):
    face = _font(40)
    return bytes(face.getmask(char)) != bytes(face.getmask("\U0010ffff"))


class _Page:
    def __init__(self, width, height, paper=PAPER):
        self.image = Image.new("RGB", (width, height), paper)
        self.pen = ImageDraw.Draw(self.image)

    def text(self, x, y, label, size, width, color=INK, *, align="l", bold=0):
        font = _font(size)
        if any(not _has_glyph(c) for c in label if not c.isspace()):
            raise ValueError("当前中文字体缺少所需字形")
        anchor = align+"m"
        box = self.pen.textbbox((x, y), label, font=font, anchor=anchor, stroke_width=bold)
        if (box[2]-box[0] > width or box[0] < 0 or box[1] < 0
                or box[2] > self.image.width or box[3] > self.image.height):
            raise ValueError("标签过长，请精简文字或重新选题")
        self.pen.text((x, y), label, font=font, anchor=anchor, fill=color, stroke_width=bold)
        return box

    def png(self):
        out = BytesIO()
        self.image.save(out, "PNG")
        return out.getvalue()


def _wrap(text, size, width, limit=2):
    lines = figures._lines(text, _font(size), width-12)
    if not 1 <= len(lines) <= limit:
        raise ValueError("标题或说明过长，请精简")
    return lines


def _cover_pair(theme):
    facts = theme.facts
    recipe = theme.evidence.topic.recipe
    if recipe == "turnover_concentration":
        count = facts["common_count"]
        return [(label, facts[key], count.value) for label, key in (
            ("预设剔除", "target_one"), ("实际剔除", "removed_one"))]
    if recipe == "volume_breadth":
        pairs = (("共同样本上涨占比", "common_up_share"), ("当日上涨占比", "up_share"))
    elif recipe == "board_rank":
        a, b = theme.lines["board_up_shares"][:2]
        pairs = [(facts[k].scope.removesuffix("板内上涨占比")+"上涨占比", k) for k in (a, b)]
    elif recipe == "breadth_streak":
        pairs = (("前段过半频率", "first_half_share"), ("后段过半频率", "last_half_share"))
    else:
        pairs = (("合格样本站上均线", "ma_share"), ("当日上涨占比", "up_share"))
    return [(label, facts[key], "100") for label, key in pairs]


def _cover(theme):
    page = _Page(2256, 960, INK)
    cover, e = theme.article.cover, theme.evidence
    title = resolve_text(cover.title, e)
    subtitle = resolve_text(cover.subtitle, e)
    pair = _cover_pair(theme)
    center = 1128
    for (label, f, total), x, color in zip(pair, (355, 1901), (GOLD, MINT), strict=True):
        ring = (x-288, 192, x+288, 768)
        page.pen.ellipse(ring, outline="#28515A", width=68)
        portion = Decimal(f.value)/Decimal(total)
        if portion:
            page.pen.arc(ring, -90, float(360*portion-90), color, 68)
        is_count = f.unit == "只"
        page.text(x, 396 if is_count else 429, label, 47, 420, PAPER, align="m")
        page.text(x, 486 if is_count else 535, fact_text(f), 74, 426, color, align="m", bold=2)
        if is_count:
            page.text(x, 577, "共 "+total+" 只", 44, 351, PAPER, align="m")
    flag = "合成演练" if theme.synthetic else "市场观察"
    page.text(center, 131, flag+"   /   "+e.issue.as_of.replace("-", "."), 56, 852, MINT, align="m", bold=1)
    page.pen.line((744, 223, 1512, 223), "#52817F", 3)
    for size in (155, 130, 106, 90):
        lines = figures._lines(title, _font(size), 836)
        if len(lines) <= 2:
            break
    else:
        raise ValueError("封面标题过长")
    boxes = [page.text(center, 446+round((i-(len(lines)-1)/2)*size*1.18),
                       line, size, 860, PAPER, align="m", bold=4) for i, line in enumerate(lines)]
    bounds = (min(b[0] for b in boxes), boxes[0][1], max(b[2] for b in boxes), boxes[-1][3])
    for i, line in enumerate(_wrap(subtitle, 54, 858)):
        page.text(center, 705+74*i, line, 54, 864, GOLD, align="m")
    page.text(center, 886, "每日市场观察   /   "+theme.source, 43, 890, PAPER, align="m")
    keys = [f.id for _, f, _ in pair]
    facts = theme.facts
    for ref in TOKEN.findall(cover.title + " " + cover.subtitle):
        key = reference_id(ref)
        if key in facts:
            keys.append(key)
        elif key == "net_direction":
            keys.append("common_net")
        elif key == "tail_direction":
            keys.extend(("common_net", "rest_one"))
    if e.topic.recipe == "turnover_concentration":
        keys.append("common_count")
    alt = title+"。"+subtitle+"。"+"，".join(label+fact_text(f) for label, f, _ in pair)
    if e.topic.recipe == "turnover_concentration":
        alt += "，共同样本"+fact_text(theme.facts["common_count"])+"。"
    return page, {**_mapping(theme, keys, alt), "title_box": bounds}


def _mapping(theme, keys, alt):
    facts = theme.facts
    return {"facts": {k: facts[k].model_dump(mode="json") for k in dict.fromkeys(keys)},
            "alt": f"{theme.source}，截至{theme.evidence.issue.as_of}。{alt}",
            "evidence_digest": theme.article.evidence_digest}


def _size_labels(facts, rows):
    return dict(common="两期共同样本  "+fact_text(facts["common_count"]), axis="同向剔除",
                columns=["预设门槛", "预设（只）", "实际剔除（只）"],
                rows=[[label, facts["target_"+cut].value, f.value]
                      for label, cut, f in zip(_THRESHOLDS, _CUTS, rows, strict=True)])


def _sizes(page, y, theme, rows):
    facts = theme.facts
    count = facts["common_count"]
    display = _size_labels(facts, rows)
    page.text(LEFT, y, display["common"], 60, 910, bold=1)
    page.text(RIGHT, y, display["axis"], 56, 480, MUTED, align="r")
    y += 122
    keys = [count.id]
    for (x, align), title in zip([(LEFT, "l"), (813, "r"), (RIGHT, "r")], display["columns"], strict=True):
        page.text(x, y, title, 54, 570, MUTED, align=align)
    for i, ((label, target_text, actual), cut, f) in enumerate(zip(display["rows"], _CUTS, rows, strict=True)):
        target = facts["target_"+cut]
        keys.append(target.id)
        line = y+137+224*i
        page.text(LEFT, line, label, 77, 350, bold=1)
        page.text(785, line, target_text, 79, 424, AMBER, align="r", bold=2)
        page.text(1490, line, actual, 88, 505, TEAL, align="r", bold=2)
        def pos(member):
            return LEFT+round((RIGHT-LEFT)*Decimal(member.value)/Decimal(count.value))
        page.pen.rectangle((LEFT, line+81, RIGHT, line+126), "#E0E8E4")
        if pos(f) > LEFT:
            page.pen.rectangle((LEFT, line+81, pos(f), line+126), TEAL)
        x = pos(target)
        page.pen.line((x, line+66, x, line+141), PAPER, 21)
        page.pen.line((x, line+66, x, line+141), AMBER, 13)
    page.text(LEFT, y+825, "竖线为预设，横条为实际，满格为共同样本。", 54, 1432, MUTED)
    return keys


def _bar(page, y, left, right, value, lo, hi, height=58):
    def point(n):
        return left + round((right-left)*(n-lo)/(hi-lo or Decimal(1)))
    zero, end = point(0), point(value)
    page.pen.line((left, y, right, y), RULE, 4)
    if end != zero:
        page.pen.rectangle((min(zero, end), y-height//2, max(zero, end), y+height//2),
                           AMBER if value < 0 else TEAL)
    page.pen.line((zero, y-height//2-15, zero, y+height//2+15), INK, 5)
    return zero


def _net_labels(facts, rows):
    return dict(common="共同样本  "+fact_text(facts["common_count"]), axis="净变化 / 亿元",
                callout=["剔除前", fact_number(rows[0], signed=True)], columns=["预设门槛", "净变化"],
                rows=[[label, fact_number(f, signed=True)]
                      for label, f in zip(("原样本", *_THRESHOLDS), rows, strict=True)])


def _net(page, y, theme, rows):
    values = [Decimal(f.value) for f in rows]
    lo, hi = min(0, *values), max(0, *values)
    count = theme.facts["common_count"]
    display = _net_labels(theme.facts, rows)
    page.text(LEFT, y, display["common"], 58, 849, MUTED)
    page.text(RIGHT, y, display["axis"], 56, 560, MUTED, align="r")
    # The callout is a number, never a magnified bar on the shared scale.
    color = AMBER if values[0] < 0 else TEAL
    page.pen.rectangle((LEFT, y+86, RIGHT, y+302), "#F8E8DD" if values[0] < 0 else "#E0F1E9")
    page.text(LEFT+44, y+190, display["callout"][0], 62, 248, color, bold=1)
    page.text(RIGHT-44, y+190, display["callout"][1], 105, 875, color, align="r", bold=3)
    page.text(LEFT, y+365, display["columns"][0], 51, 276, MUTED)
    page.text(RIGHT, y+365, display["columns"][1], 51, 275, MUTED, align="r")
    for i, ((label, number), val) in enumerate(zip(display["rows"], values, strict=True)):
        line = y+474+i*151
        page.text(LEFT, line, label, 65, 262, bold=1)
        x = _bar(page, line, 409, 1123, val, lo, hi, 66)
        page.text(RIGHT, line, number, 69, 366, AMBER if val < 0 else TEAL, align="r", bold=2)
    page.pen.line((x, y+406, x, y+992), INK, 5)
    page.text(x, y+359, "0", 52, 105, align="m")
    page.text(LEFT, y+1080, "百分数为预设门槛。各档显示剔除后的剩余净额。", 55, 1432, MUTED)
    return [count.id]


def _rank_labels(key, facts, rows):
    ranks = {}
    if key in _BOARDS:
        _, ranks = _board_rows(key, facts)
        metric, unit = _BOARDS[key][1], "%"
        labels = [r.scope.removesuffix(metric) for r in rows]
    else:
        metric, unit, _, labels = _ROWS[key]
    cells = []
    for label, f in zip(labels, rows, strict=True):
        line = [(ranks[label].value+"    " if ranks else "") + label]
        if f.denominator:
            line.append(f.denominator+"只" if key == "board_returns" else f.numerator+" / "+f.denominator)
        line.append(fact_number(f, signed=key=="board_returns"))
        cells.append(line)
    return dict(axis=metric+"  /  "+unit, rows=cells), [f.id for f in ranks.values()]


def _rank(page, y, key, theme, rows):
    display, keys = _rank_labels(key, theme.facts, rows)
    unit = rows[0].unit
    values = [Decimal(f.value) for f in rows]
    lo = min(0, *values)
    hi = 100 if unit == "%" and key != "board_returns" else max(0, *values)
    page.text(LEFT, y, display["axis"], 62, 1410, MUTED)
    for i, (cells, val) in enumerate(zip(display["rows"], values, strict=True)):
        line = y+148+i*231
        page.text(LEFT, line, cells[0], 66, 490, bold=1)
        if len(cells) == 3:
            page.text(813, line, cells[1], 53, 460, MUTED, align="m")
        page.text(RIGHT, line, cells[-1], 79, 450,
                  AMBER if val < 0 else TEAL, align="r", bold=2)
        _bar(page, line+91, LEFT, RIGHT, val, lo, hi)
    return keys


def _axis(values, unit):
    """Three equally spaced ticks. Choose a readable decimal interval without clipping."""
    if unit == "%":
        return Decimal(0), Decimal(50), Decimal(100)
    low, high = min(0, *values), max(0, *values)
    distance = (max(-low, high) if low < 0 < high else (high-low)/2) or Decimal(1)
    power = Decimal(10) ** distance.adjusted()
    step = next(s*power for s in (1, 2, 3, 4, 5, 6, 8, 10) if s*power >= distance)
    base = -step if low < 0 < high else -2*step if low < 0 else Decimal(0)
    return base, base+step, base+2*step


def _trend_labels(key, rows):
    _, label, unit = _LINES[key]
    data = [Decimal(f.value) if f.status == "verified" else None for f in rows]
    ticks = _axis([v for v in data if v is not None], unit)
    dates = {i: f.as_of[5:].replace("-", "/") if f.as_of else None for i, f in enumerate(rows)
             if i in (0, len(rows)-1) or (len(rows) >= 5 and i in (len(rows)//3, len(rows)*2//3))}
    display = dict(axis=label+" / "+unit, end="末期  "+fact_number(rows[-1], signed=key=="historical_net"),
                   ticks=[format(tick.normalize(), "f") for tick in ticks], dates=list(dates.values()),
                   gaps=[i+1 for i, n in enumerate(data) if n is None])
    return display, data, ticks, dates


def _trend(page, y, key, rows):
    display, data, ticks, dates = _trend_labels(key, rows)
    unit = _LINES[key][2]
    left, right, top, bottom = 353, 1406, y+139, y+594
    page.text(LEFT, y, display["axis"], 55, 894, MUTED)
    page.text(RIGHT, y, display["end"], 64, 540,
              AMBER if data[-1] < 0 else TEAL, align="r", bold=2)

    def height(n):
        return bottom-round((bottom-top)*(n-ticks[0])/(ticks[-1]-ticks[0]))

    for tick, text in zip(ticks, display["ticks"], strict=True):
        line = height(tick)
        reference = tick == (50 if unit == "%" else 0)
        page.pen.line((left, line, right, line), MUTED if reference else RULE, 5 if reference else 3)
        page.text(left-47, line, text, 53, 267, MUTED, align="r")
    points = []
    for i, n in enumerate(data):
        x = left+round((right-left)*i/(len(rows)-1))
        if i in dates:
            page.text(x, bottom+89, dates[i], 53, 210, MUTED, align="m")
        if n is None:
            page.text(x, top+110, "缺", 48, 59, MUTED, align="m")
            points.append(None)
        else:
            dot = (x, height(n))
            if points and points[-1] is not None:
                page.pen.line((points[-1], dot), INK, 10)
            points.append(dot)
    for i, (p, n) in enumerate(zip(points, data, strict=True)):
        if p:
            x, h = p
            r = 27 if i == len(rows)-1 else 19
            page.pen.ellipse((x-r, h-r, x+r, h+r), AMBER if n < 0 else TEAL, PAPER, 5)


def _period(key, rows, e):
    if key in _LINES:
        start = rows[0].comparison if key == "historical_net" else rows[0].as_of
    elif key in ("tail_sizes", "tail_sensitivity", "first_half_comparison", "historical_pairs",
                 "membership_contrast", "sample_changes", "breadth_range"):
        start = next(f.comparison for f in rows if f.comparison)
    else:
        start = None
    return (start+" 至 " if start else "") + e.issue.as_of


def _cross_table(page, y, display, size):
    page.text(LEFT, y, display["common"], 55, 548, MUTED)
    page.text(LEFT, y+94, display["change"], 62, 1432, bold=1)
    y += 217
    for (x, align), title in zip([(LEFT, "l"), (592, "m"), (RIGHT, "r")], display["columns"], strict=True):
        page.text(x, y, title, 54, 430, MUTED, align=align)
    for i, (old, new, n) in enumerate(display["rows"]):
        line = y+121+i*210
        page.text(LEFT, line, old, 65, 280, bold=1)
        page.text(592, line, new, 65, 280, align="m", bold=1)
        page.text(RIGHT, line, n, 78, 450, TEAL, align="r", bold=2)
        _bar(page, line+89, LEFT, RIGHT, Decimal(n), 0, size)


def _chart(spec, theme):
    e, facts, lines = theme.evidence, theme.facts, theme.lines
    position = theme.article.chart_specs.index(spec)+1
    key = spec.series_ids[0]
    keys = [k for s in spec.series_ids for k in lines[s]]
    rows = [facts[k] for k in lines[key]]
    title = resolve_text(spec.title, e)
    caption = resolve_text(spec.caption, e)
    cross = flow.labels(facts, lines) if flow.active(spec) else None
    heading = _wrap(title, 86, 1432)
    if scope.active(spec):
        foot = scope.footer(spec, facts, lines)
        note = "".join(foot)
    else:
        note = flow.NOTE if cross else _NOTES.get(key, _MA_NOTE)
        foot = _wrap(note, 55, 1432)
    y = 290+119*(len(heading)-1)
    if cross:
        height = 1150
    elif key == "tail_sizes":
        height = 1050
    elif key == "tail_sensitivity":
        height = 1180
    elif key in _LINES:
        height = 805*len(spec.series_ids)
    else:
        height = 113+231*len(rows)
    base = y+height
    page = _Page(1600, base+240+79*len(foot))
    period = _period(key, rows, e)
    page.pen.rectangle((LEFT, 61, LEFT+15, 117), TEAL)
    tag = "   合成演练" if theme.synthetic else ""
    page.text(LEFT+46, 86, f"图 {position:02d}"+tag, 52, 458, TEAL, bold=1)
    page.text(RIGHT, 86, period, 50, 912, MUTED, align="r")
    for j, text in enumerate(heading):
        page.text(LEFT, 181+119*j, text, 86, 1432, bold=3)
    if cross:
        keys.extend(flow.SUPPORT)
        _cross_table(page, y, cross, int(facts["joint_size"].value))
    elif key == "tail_sizes":
        keys.extend(_sizes(page, y, theme, rows))
    elif key == "tail_sensitivity":
        keys.extend(_net(page, y, theme, rows))
    elif key in _LINES:
        for j, series in enumerate(spec.series_ids):
            _trend(page, y+805*j, series, [facts[k] for k in lines[series]])
    else:
        keys.extend(_rank(page, y, key, theme, rows))
    page.pen.line((LEFT, base, RIGHT, base), RULE, 4)
    for j, text in enumerate(foot):
        page.text(LEFT, base+83+j*79, text, 55, 1432, INK)
    page.text(LEFT, page.image.height-77, "来源  /  "+theme.source, 49, 928, MUTED)
    page.text(RIGHT, page.image.height-77, "每日市场观察", 49, 490, MUTED, align="r")
    alt = f"{title}。{caption} {note}"
    if cross:
        alt += f"{period}，{cross['common']}，{cross['change']}。" + "".join(
            f"前期{old}、末期{new}的有{n}只。" for old, new, n in cross["rows"])
    elif key == "tail_sizes":
        alt += " ".join(f"预设门槛{label}，预设{fact_text(facts['target_'+cut])}，实际剔除{fact_text(f)}。"
                        for label, cut, f in zip(_THRESHOLDS, _CUTS, rows, strict=True))
    elif key == "tail_sensitivity":
        alt += f"剔除前{fact_text(rows[0], signed=True)}。" + "".join(
            f"预设门槛{label}，剩余净变化{fact_text(f, signed=True)}。" for label, f in zip(_THRESHOLDS, rows[1:], strict=True))
    elif key in _LINES:
        alt += " ".join(f"末期{_LINES[s][1]}为{fact_text(facts[lines[s][-1]], signed=s == 'historical_net')}。"
                        for s in spec.series_ids)
    else:
        alt += " ".join(f"{f.scope}为{fact_text(f, signed=key == 'board_returns')}。" for f in rows)
    return page, {**_mapping(theme, keys, alt), "series": {s: lines[s] for s in spec.series_ids},
                  "period": period, "title": title, "caption": caption}


def draw_cover(article: Article29, theme: ImageTheme) -> bytes:
    if article != theme.article:
        raise ValueError("封面与当前文章不符")
    return _cover(theme)[0].png()


def draw_chart(spec: ChartSpec, evidence: Evidence, theme: ImageTheme) -> bytes:
    if evidence != theme.evidence or spec not in theme.article.chart_specs:
        raise ValueError("图位或批次不符")
    return _chart(spec, theme)[0].png()


def draw_assets(article: Article29, evidence: Evidence, *, synthetic: bool, theme="plain") -> dict[str, bytes]:
    style = ImageTheme(article, evidence, synthetic, theme)
    return {"cover": draw_cover(article, style),
            **{spec.id: draw_chart(spec, evidence, style) for spec in article.chart_specs}}


def image_map(article: Article29, evidence: Evidence, *, synthetic: bool, theme="plain") -> dict[str, dict]:
    style = ImageTheme(article, evidence, synthetic, theme)
    return {"cover": _cover(style)[1], **{spec.id: _chart(spec, style)[1] for spec in article.chart_specs}}
