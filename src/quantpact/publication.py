"""Offline editions of the same reviewed reader document. No file or network I/O."""

import base64
import csv
import io
import json
import re
import zipfile
from hashlib import sha256
from html import escape

NOTICE = "仅供本机审校 · 未核实公开传播权 · 不构成投资建议"
_THEMES = {
    # accent, text, tint, font
    "clean": ("#146451", "#213932", "#edf6f1", 'system-ui,"PingFang SC",sans-serif'),
    "ink": ("#303540", "#222935", "#f2f3f5", 'Georgia,"Songti SC",serif'),
    "light": ("#386790", "#354663", "#f1f6fb", 'system-ui,"PingFang SC",sans-serif'),
}


def literal(text: str) -> str:
    """Encode a plain value for a single Markdown line, including table cells."""
    value = escape(" ".join(text.split()), quote=False)
    value = re.sub(r"([\\`*_{}\[\]|!#~$])", r"\\\1", value)
    value = value.replace("](", r"]\(")
    value = re.sub(r"^([0-9]+)([.)])(?= |$)", r"\1\\\2", value)
    if re.match(r"^([-+](?: |$)|-{2,}|=)", value):
        value = "\\" + value
    # Disable automatic links while retaining the visible punctuation.
    value = re.sub(r"(?i)\bwww\.", lambda m: m[0][:-1] + "&#46;", value)
    return value.replace(":", "&#58;").replace("@", "&#64;")


def _md_row(values):
    return "| " + " | ".join(literal(v) for v in values) + " |"


def markdown(doc: dict) -> str:
    """Self-contained Markdown represents both charts and tables as data tables."""
    parts = ["# " + literal(doc["title"]), literal(doc["day"]), NOTICE]
    for block in doc["blocks"]:
        kind = block["kind"]
        if kind in ("chart", "table"):
            chart = block["chart"]
            table = [_md_row(chart["headers"]), "|" + " --- |" * len(chart["headers"])]
            table.extend(_md_row(row) for row in chart["rows"])
            parts.extend(
                [
                    "### " + literal(chart["title"]),
                    "\n".join(table),
                    literal(chart["caption"]),
                ]
            )
        elif kind == "heading":
            parts.append("## " + literal(block["text"]))
        elif kind in ("paragraph", "quote"):
            prefix = "> " if kind == "quote" else ""
            parts.append(
                "  \n".join(
                    prefix + literal(line) for line in block["text"].splitlines()
                )
            )
        else:
            raise ValueError("无法识别的正文段落")
    parts.extend(["---", literal(doc["source"])])
    return "\n\n".join(parts) + "\n"


def _table(chart, tint):
    cell = "padding:8px 6px;border-bottom:1px solid #dce3e7;vertical-align:top"
    headers = "".join(
        f'<th scope="col" style="{cell};background:{tint}">{escape(value)}</th>'
        for value in chart["headers"]
    )
    rows = []
    for row in chart["rows"]:
        cells = "".join(f'<td style="{cell}">{escape(value)}</td>' for value in row)
        rows.append(f"<tr>{cells}</tr>")
    return (
        '<section style="overflow-x:auto"><table style="width:100%;border-collapse:collapse;'
        'font-size:14px;text-align:left;white-space:nowrap;font-variant-numeric:tabular-nums">'
        f"<thead><tr>{headers}</tr></thead><tbody>{''.join(rows)}</tbody></table></section>"
    )


def _figure(chart, number, image, accent, tint, small):
    # The PNG already contains the title and caption. Keep the text accessible
    # without repeating it on screen or after replacing the clipboard prompt.
    title = escape(chart["title"])
    caption = escape(chart["caption"])
    if image is None:
        return (
            f'<p style="padding:12px;text-align:center;font-size:14px;'
            f'background:{tint};color:{accent}">请用 {number:02}.png 替换整段提示，'
            f"在此插入「{title}」。<br>{caption}</p>"
        )
    data = base64.b64encode(image).decode("ascii")
    return (
        f'<img style="display:block;width:100%;height:auto" alt="{title}" '
        f'src="data:image/png;base64,{data}">'
        f'<details style="margin-top:8px"><summary style="cursor:pointer;'
        f'font-size:14px;color:{accent}">查看图表数据</summary>'
        f'{_table(chart, tint)}<p style="{small}">{caption}</p></details>'
    )


_MEASURE = re.compile(r"(?<![\d.])[+−-]?\d{1,6}(?:\.\d{1,4})?(?:只|家|%|个百分点|亿元)[。！？]?")


def _measures(text):
    """Keep small numeric expressions with their units without rewriting the text."""
    return _MEASURE.sub(r'<span style="white-space:nowrap">\g<0></span>', escape(text))


def _headline(title):
    # Favor a clause boundary. A clause longer than the phone can still wrap.
    parts = re.split(r"(?<=[，。？！])", title)
    return "".join(
        f'<span style="display:inline-block;max-width:100%;vertical-align:top">{_measures(part)}</span>'
        for part in parts if part
    )


def _body(doc, images):
    accent, text, tint, font = _THEMES[doc["theme"]]
    small = "font-size:13px;line-height:1.7;color:#576670"
    parts = [
        f'<section lang="zh-CN" style="max-width:680px;margin:0 auto;padding:24px 18px;'
        f"font-family:{escape(font)};color:{text};background:white;overflow-wrap:anywhere;"
        'font-size:17px;line-height:1.9">',
        f'<h1 style="font-size:26px;line-height:1.4;margin:0">{escape(doc["title"])}</h1>',
        f'<p style="{small};margin:12px 0 28px">{escape(doc["day"])}<br>{NOTICE}</p>',
    ]
    feature = any(b.get("chart", {}).get("story") for b in doc["blocks"])
    if feature:
        parts[1:] = [
            f'<p style="font-size:14px;font-weight:650;letter-spacing:.06em;color:{accent};'
            f'border-bottom:1px solid #bdd4cb;padding-bottom:12px;margin:0">市场手记　/　{escape(doc["day"])}</p>',
            f'<h1 style="font-size:clamp(22px,6.5vw,34px);color:#132f3e;line-height:1.38;'
            f'letter-spacing:-.02em;text-wrap:pretty;margin:20px 0 10px">{_headline(doc["title"])}</h1>',
            f'<p style="{small};margin:0 0 24px">{NOTICE}</p>',
        ]
    notes = False
    number = 0
    for block in doc["blocks"]:
        kind = block["kind"]
        if kind == "heading":
            notes = feature and block["text"] == "数据说明"
            if notes:
                parts.append(f'<h2 style="{small};border-top:1px solid #cbd6d1;padding-top:18px;'
                             f'margin:38px 0 10px">{escape(block["text"])}</h2>')
                continue
            if feature:
                parts.append(f'<section style="width:30px;border-top:4px solid {accent};margin:35px 0 12px"></section>')
            margin = "0 0 14px" if feature else "32px 0 12px"
            parts.append(
                f'<h2 style="font-size:20px;color:{accent};margin:{margin}">'
                f"{escape(block['text'])}</h2>"
            )
        elif kind in ("paragraph", "quote"):
            inline = _measures if feature else escape
            lines = "<br>".join(inline(block["text"]).splitlines())
            if notes:
                parts.append(f'<p style="{small};margin:0 0 9px">{lines}</p>')
            elif feature and kind == "quote":
                parts.append(f'<blockquote style="margin:16px 0 20px;font-weight:650;color:{accent}">{lines}</blockquote>')
            elif kind == "quote":
                parts.append(
                    f'<blockquote style="margin:24px 0;padding:14px 18px;font-size:16px;'
                    f'border-left:3px solid {accent};background:{tint}">{lines}</blockquote>'
                )
            else:
                wrap = ";text-wrap:pretty" if feature else ""
                parts.append(f'<p style="margin:0 0 18px{wrap}">{lines}</p>')
        elif kind in ("chart", "table"):
            chart = block["chart"]
            margin = "24px -8px" if block["kind"]=="chart" and chart.get("story") else "28px 0"
            parts.append(f'<section style="margin:{margin};break-inside:avoid">')
            if kind == "table":
                parts.append(
                    f'<h3 style="font-size:16px;margin:0 0 10px">{escape(chart["title"])}</h3>'
                )
                parts.append(_table(chart, tint))
                parts.append(
                    f'<p style="{small};margin:10px 0 0">{escape(chart["caption"])}</p>'
                )
            else:
                image = None if images is None else images[number]
                number += 1
                parts.append(_figure(chart, number, image, accent, tint, small))
            parts.append("</section>")
        else:
            raise ValueError("无法识别的正文段落")
    parts.append(
        f'<p style="{small};margin:36px 0 0;border-top:1px solid #dce3e7;padding-top:14px">'
        f"{escape(doc['source'])}</p></section>"
    )
    return "\n".join(parts)


def rich(doc: dict) -> str:
    """Clipboard fragment. WeChat requires manual image insertion after paste."""
    return _body(doc, None)


def _check_pngs(images):
    if any(not img.startswith(b"\x89PNG\r\n\x1a\n") for img in images):
        raise ValueError("图表必须为 PNG 图片")


def html(doc: dict, images: list[bytes]) -> str:
    if len(images) != sum(b["kind"] == "chart" for b in doc["blocks"]):
        raise ValueError("图片数量与正文图表不一致")
    _check_pngs(images)
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(doc["title"])}</title>
<style>
body{{margin:0}}
h1,h2,h3{{break-after:avoid}}
@media print{{table{{white-space:normal!important}}}}
</style>
</head><body>
{_body(doc, images)}
</body></html>
"""


def _csv_cell(value: str) -> str:
    # Keep signed measurements useful while neutralizing spreadsheet formulas.
    if re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?%?", value):
        return value
    if value.lstrip().startswith(
        ("=", "+", "-", "@", "＝", "＋", "－", "＠")
    ) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def _chart_data(doc):
    # Long form keeps one rectangular CSV for tables with unrelated headers.
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, quoting=csv.QUOTE_ALL)
    writer.writerow(["顺序", "类型", "标题", "行号", "列号", "列名", "显示值"])
    figures = (b for b in doc["blocks"] if b["kind"] in ("chart", "table"))
    for index, block in enumerate(figures, 1):
        chart = block["chart"]
        label = "图" if block["kind"] == "chart" else "表"
        for row_num, row in enumerate(chart["rows"], 1):
            for col, (header, value) in enumerate(
                zip(chart["headers"], row, strict=True), 1
            ):
                writer.writerow(
                    [
                        index,
                        label,
                        _csv_cell(chart["title"]),
                        row_num,
                        col,
                        _csv_cell(header),
                        _csv_cell(value),
                    ]
                )
    return stream.getvalue().encode("utf-8-sig")


def _zip(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for path, content in files.items():
            entry = zipfile.ZipInfo(path)  # Fixed timestamp, no host paths.
            entry.create_system = 3
            entry.external_attr = 0o600 << 16
            archive.writestr(entry, content, compress_type=zipfile.ZIP_DEFLATED)
    return stream.getvalue()


def gallery(images: list[bytes]) -> bytes:
    _check_pngs(images)
    return _zip({f"{i:02}.png": data for i, data in enumerate(images, 1)})


def _json(data):
    return (
        json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        + "\n"
    ).encode()


def package(doc: dict, images: list[bytes], audit: str, metadata: dict, *, cover: bytes | None = None) -> bytes:
    """Bundle the reader views and the caller's already-rendered audit Markdown."""
    files = {
        "读者稿.md": markdown(doc).encode(),
        "读者稿.html": html(doc, images).encode(),
        **{f"图表/{i:02}.png": data for i, data in enumerate(images, 1)},
        "私人审校/完整审校稿.md": audit.encode(),
        "私人审校/引用依据.json": _json(metadata),
        "私人审校/图表数据.csv": _chart_data(doc),
    }
    if cover is not None:
        _check_pngs([cover])
        files["封面.png"] = cover
    checksums = {path: sha256(data).hexdigest() for path, data in files.items()}
    files["manifest.json"] = _json({"sha256": checksums})
    return _zip(files)
