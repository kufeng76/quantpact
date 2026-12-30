"""A closed reader projection. Never serialize the journal, prompt or candidate."""
from html import escape
from typing import Literal

from pydantic import Field

from . import publication
from .daily_types import DailyModel


class Layout(DailyModel):
    claim: str = Field(min_length=1, max_length=500)
    lead: Literal["直说", "提问", "纠错"] = "直说"
    length: Literal["短稿", "深度"] = "短稿"
    tone: Literal["认真", "自嘲"] = "认真"
    charts: int = Field(default=1, ge=1, le=2)
    form: Literal["条形图", "表格"] = "条形图"


def chart_data(figure):
    unit = figure["unit"]
    labels, values = figure["labels"], figure["values"]
    if not values or min(values) < 0 or len(set(labels)) != len(values):
        raise ValueError("图表分组或数值异常")
    rows = [[k, f"{v:.6g}{unit}"] for k, v in zip(labels, values, strict=True)]
    return dict(title=figure["title"], caption=figure["caption"], headers=["分组", "占比" if unit == "%" else "数量"],
                rows=rows, values=values, scale=100 if unit == "%" else max(1, *values))


def compose(card, layout, day, synthetic):
    if (card["suggest"] != "写" or layout.claim not in card["claims"]
            or layout.charts > len(card["figures"]) or layout.lead == "纠错" and not card.get("corrects")
            or layout.tone == "自嘲" and not card["joke"]):
        raise ValueError("判断、叙事或图位缺少依据")
    blocks = []

    def add(text, kind="paragraph"):
        blocks.append(dict(kind=kind, text=text))

    def plot(i):
        blocks.append(dict(kind="chart" if layout.form == "条形图" else "table", chart=chart_data(card["figures"][i])))

    finding = card["finding"]
    first = {"提问": card["puzzle"], "纠错": "同一截止日的记录有更新，前稿里的数字需要更正。", "直说": ""}[layout.lead]
    add(first + finding)
    if layout.lead == "纠错":
        add(f"前稿原话是“{card['prior']}”这句话依据修订前的记录，现已撤回。下图只画更正后的数。")
    if layout.tone == "自嘲":
        add(card["joke"])
    if layout.claim != finding:
        add(layout.claim, "quote")
    plot(0)
    if layout.length == "深度":
        for text in card["deep"]:
            add(text)
    if layout.charts == 2:
        plot(1)
    add(card["counter"])
    if layout.claim == finding:
        add(card["reason"])
    add(card["takeaway"], "quote")
    add(card["limit"], "note")
    stamp = ("合成演练 · 不可发布" if synthetic else "本机审校") + " · 截至 " + card.get("as_of", day)
    if card.get("reference"):
        stamp += f" · 成果第 {card['reference']['version']} 版"
    source = ("合成日线" if synthetic else "本机日线") + " · 按有效观测依次比较，前一期未必是前一自然日。"
    return dict(title=card["title"], day=stamp, blocks=blocks, source=source)


CSS = """
*{box-sizing:border-box}body{margin:0;background:#f2f1eb;color:#152f35;font:17px/1.85 system-ui,sans-serif}
article,nav{max-width:660px;margin:18px auto;background:#fff;padding:clamp(16px,5vw,46px);overflow-wrap:anywhere}
header{border-top:4px solid #176455;padding-top:12px;font-size:14px;color:#176455;font-weight:650}
h1{font-size:clamp(25px,5vw,32px);line-height:1.4;text-wrap:balance}p{margin:1em 0}
figure{background:#f1f6f4;padding:18px 14px;margin:24px 0;border-radius:8px;font-size:14px}
figcaption{font-size:16px;font-weight:650;margin-bottom:12px}
.bar{display:grid;align-items:center;grid-template-columns:auto 1fr var(--value-width);gap:12px;font-variant-numeric:tabular-nums;margin:6px 0}
b{text-align:right}i{display:block;height:12px;background:#19695d;border-radius:0 4px 4px 0}
blockquote{font-size:18px;line-height:1.75;margin:20px 0;border-left:3px solid #bd7037;padding-left:16px;font-weight:600}
small,footer{display:block;color:#536663;line-height:1.7;font-size:14px;margin-top:16px}
table{border-collapse:collapse;width:100%}td,th{text-align:left;padding:5px;border-bottom:1px solid #cadcd6}
td:last-child,th:last-child{text-align:right}a{color:#176455}nav a{display:grid;grid-template-columns:6.5em 1fr;gap:8px;padding:8px 0;line-height:1.6}nav span{font-size:14px;color:#536663}
@media(max-width:480px){nav a{display:block;padding:8px 0;border-top:1px solid #e5eeeb;text-decoration:none}
nav span{display:block;font-size:13px}nav a:hover{text-decoration:underline}article,nav{margin:8px auto}}
@media print{article{break-after:page}nav{display:none}figure{break-inside:avoid}}
"""


def figure_html(chart, table):
    out = ["<figure><figcaption>"+escape(chart["title"])+"</figcaption>"]
    if table:
        out.append(publication._table(chart, "#e5eeeb"))
    else:
        width = max(len(row[0]) for row in chart["rows"])
        digits = max(len(row[1]) for row in chart["rows"])
        out.append(f'<div style="--value-width:{digits+1}ch">')
        for (label, value), v in zip(chart["rows"], chart["values"], strict=True):
            size = 100*v/chart["scale"]
            out.append(f'<div class="bar"><span style="width:{width if width < 8 else 6}em">{escape(label)}</span>'
                       f'<div><i style="width:{size:.6f}%"></i></div><b>{escape(value)}</b></div>')
        out.append("</div>")
    return "".join(out) + "<small>"+escape(chart["caption"])+"</small></figure>"


def render(doc):
    items = ["<article><header>"+escape(doc["day"])+"</header><h1>"+escape(doc["title"])+"</h1>"]
    for b in doc["blocks"]:
        if "chart" in b:
            items.append(figure_html(b["chart"], b["kind"] == "table"))
        else:
            tag = {"paragraph": "p", "quote": "blockquote", "note": "small"}[b["kind"]]
            items.append(f"<{tag}>"+escape(b["text"])+f"</{tag}>")
    return "".join(items)+"<footer>"+escape(doc["source"])+"<br>"+publication.NOTICE+"</footer></article>"


def page(content):
    return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" '
            'content="width=device-width,initial-scale=1"><link rel="icon" href="data:,"><title>每日选题会 · 审校稿</title><style>' +
            CSS+"</style><body>"+content+"</body></html>")
