"""Evidence projections for the three questions about the rising lists."""

from datetime import date
from decimal import Decimal

KINDS = ("composition", "flow", "continuation")


def _labels(days):
    dates = [date.fromisoformat(d) for d in days]
    if (dates[-1] - dates[0]).days < 7:
        return ["周" + "一二三四五六日"[d.weekday()] for d in dates]
    fmt = "%m/%d" if dates[0].year == dates[-1].year else "%Y/%m/%d"
    return [d.strftime(fmt) for d in dates]


def _chart(kind, refs, days, digest, source):
    window = days[-3:] if kind == "continuation" else days[-2:]
    keys = []

    def fact(key):
        r = refs[key]
        if (r["digest"], r["source"], r["day"], tuple(r["dates"])) != (
            digest,
            source,
            days[-1],
            tuple(window),
        ):
            raise ValueError("叙事图的来源、日期或批次不一致")
        keys.append(key)
        return r

    def count(key):
        r = fact(key)
        n = int(r["raw"])
        if n < 0 or r["display"] != f"{n}只":
            raise ValueError("图表家数与引用不符")
        return n

    def percent(key, part, total):
        r = fact(key)
        if not 0 <= part <= total or not total:
            raise ValueError("图表比例缺少有效分母")
        raw = Decimal(100 * part) / total
        if (r["numerator"], r["denominator"], Decimal(r["raw"]), r["display"]) != (
            part,
            total,
            raw,
            f"{raw:.2f}%",
        ):
            raise ValueError("图表比例与引用不符")
        return r["display"]

    labels = _labels(window)
    a, b = labels[-2:]
    if kind == "continuation":
        title = f"同样是{a}收涨，谁走得更远？"
        headers = ["前两期表现", "本期有记录", "续涨", "续涨率", "缺记录"]
        rows = []
        counts = []
        for group, label in (("new", a + "刚转涨"), ("held", labels[0] + "、" + a + "连涨")):
            prefix = "cohort." + group + "."
            seen, up, missing = (count(prefix + k) for k in ("observed", "continued", "missing"))
            rate = percent(prefix + "rate", up, seen)
            counts.append([up, seen])
            rows.append([label, f"{seen}只", f"{up}只", rate, f"{missing}只"])
        caption = f"{b}续涨率以当期有记录者为分母。白线为 50%，全长为 100%。"
    else:
        new, held, total = (count(k) for k in ("new", "held", "breadth.after"))
        if new + held != total:
            raise ValueError("本期名单家数与图表不符")
        if kind == "composition":
            title = f"{b}收涨的 {total:,} 只股票里"
            headers = ["此前表现", "家数", "占本期收涨股"]
            rows = [
                [a + "没涨", f"{new}只", percent("breadth.new_share", new, total)],
                [a + "也涨", f"{held}只", percent("breadth.held_share", held, total)],
            ]
            counts = [new, held]
            caption = f"两期共同样本中，{b}收涨{total}只。新转涨和连续收涨合计为整条。"
        else:
            lost, prior = count("lost"), count("breadth.before")
            if lost + held != prior or not total + lost:
                raise ValueError("流向家数与引用不符")
            counts = [lost, held, new]
            title = f"从{a}到{b}，名单怎么变了？"
            headers = [a, b, "家数"]
            rows = [
                ["收涨", "未涨", f"{lost}只"],
                ["收涨", "收涨", f"{held}只"],
                ["未涨", "收涨", f"{new}只"],
            ]
            caption = (
                f"{a}收涨{prior}只，{b}收涨{total}只。带宽按家数，仅含两期都有记录且至少一期收涨的股票。"
            )
    return dict(
        kind=kind,
        story=True,
        dates=list(window),
        labels=labels,
        keys=keys,
        counts=counts,
        title=title,
        caption=caption,
        headers=headers,
        rows=rows,
    )


def catalog(refs, days, digest, source):
    if "breadth.after" not in refs:
        return {}
    available = []
    if "breadth.new_share" in refs:
        available.append("composition")
    if any(int(refs[k]["raw"]) for k in ("held", "new", "lost")):
        available.append("flow")
    if "cohort.gap" in refs:
        available.append("continuation")
    return {k: _chart(k, refs, days, digest, source) for k in available}


def verify(chart, refs, day):
    """Rebuild from the current server references, never imported chart values."""
    base = refs["ratio." + day]
    dates = [refs[f"date.{i}"]["display"] for i in (3, 2, 1) if f"date.{i}" in refs]
    if dates[-1] != day or chart != _chart(chart["kind"], refs, dates, base["digest"], base["source"]):
        raise ValueError("图表和当前引用不一致，请重新生成")


def cover(doc, illustrated):
    """Only use an illustrated statistic when the title still cites that exact measure."""
    for b in doc["blocks"]:
        if b["kind"] == "chart" and b["chart"]["kind"] == "composition":
            c = b["chart"]
            rate = c["rows"][0][2]
            if illustrated:
                return dict(title="上涨名单里的新面孔", share=rate, counts=c["counts"], keys=c["keys"])
    return dict(title=doc["title"], keys=[])


def inspection(doc):
    """Human-readable arithmetic, kept outside the reader edition."""
    cover = doc["cover"]
    notes = ["封面　" + cover["title"]]
    if cover.get("share"):
        a, b = cover["counts"]
        notes.append(f"新面孔占比　{a} ÷ {a + b} = {cover['share']}。百点图按最接近的整点示意。")
    number = 0
    for block in doc["blocks"]:
        if block["kind"] != "chart":
            continue
        chart = block["chart"]
        number += 1
        notes.append(f"图 {number:02}　" + chart["title"])
        if not chart.get("story"):
            notes.append(chart["caption"])
            continue
        notes.append("、".join(chart["dates"]) + "　·　Tushare Pro daily")
        if chart["kind"] == "composition":
            total = sum(chart["counts"])
            for row, n in zip(chart["rows"], chart["counts"], strict=True):
                notes.append(f"{row[0]}　{n} ÷ {total} = {row[2]}")
        elif chart["kind"] == "flow":
            lost, held, new = chart["counts"]
            notes.extend(
                [
                    f"上期收涨　退出 {lost} + 留下 {held} = {lost + held} 只",
                    f"本期收涨　留下 {held} + 转涨 {new} = {held + new} 只",
                    f"三条带宽按家数分配，合计 {lost + held + new} 只。",
                ]
            )
        else:
            for row, (up, n) in zip(chart["rows"], chart["counts"], strict=True):
                notes.append(f"{row[0]}　{up} ÷ {n} = {row[3]}，未见 {row[4]}。")
            notes.append("两条均为 0% 到 100%，白线为 50%。")
    notes.append("请逐图核对标题、分母和正文解释是否一致。")
    return "\n\n".join(notes)
