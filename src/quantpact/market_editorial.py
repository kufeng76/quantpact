"""Local private articles. Render charts, narrative and Markdown from the same evidence."""

from .drafts import author_text
from .lenses import STATES
from .stories import describe


def section(text, *refs):
    return dict(text=text, refs=list(refs))


def graph(kind, caption, headers, rows, keys):
    return dict(kind=kind, caption=caption, headers=headers, rows=rows, keys=keys)


def breadth(story, f):
    a, b = f.dates[-2:]
    left, right = f["ratio." + a], f["ratio." + b]
    new, held, lost = (f[k].raw for k in ("new", "held", "lost"))
    total = new + held
    if f["net"].raw < 0:
        verdict = "退出上涨的股票多于新转涨的股票"
    elif total == 0:
        verdict = "两期都没有股票上涨"
    elif new == held:
        verdict = "转涨和持续上涨各占一半"
    else:
        verdict = "上涨股票中，" + ("新转涨的更多" if new > held else "连续上涨的更多")
    actual_move = right.raw - left.raw
    fixed_move = f["delta"].raw
    contrast = (
        "两个口径方向相反。"
        if actual_move * fixed_move < 0
        else "两个口径中只有一个发生变化。"
        if bool(actual_move) != bool(fixed_move)
        else ""
    )
    opening = (
        f"{a} 上涨占比为 {left.display}（{left.numerator}/{left.denominator}），"
        f"{b} 为 {right.display}（{right.numerator}/{right.denominator}）。"
        f"只看两期都有记录的股票，上涨占比从 {f['fixed2.0'].display} 变为 {f['fixed2.1'].display}。"
        f"{contrast}{verdict}。"
    )
    core = (
        f"把名单固定在 {f['common2'].display}，本期有 {new} 只从平盘或下跌转为上涨，"
        f"{held} 只连续上涨。另有 {lost} 只退出上涨行列。"
        f"相抵后，上涨家数变化 {f['net'].display}，上涨占比变化 {f['delta'].display}。"
    )
    check = (
        f"直接比较两期上涨家数，差额为 {right.numerator - left.numerator:+d} 只。"
        f"前后两期分别有 {f['excluded2.0'].display}、{f['excluded2.1'].display} 未进入共同样本。"
        "只看两个总数，无法区分新转涨和持续上涨。"
    )
    more = ["common5"]
    if f["common5"].raw:
        more += [f"fixed5.{i}" for i in range(5)]
        check += (
            f"再把范围收紧到五期均有记录的 {f['common5'].display}，上涨占比依次为 "
            + "、".join(f[k].display for k in more[1:])
            + "。"
        )
    else:
        check += "五期共同样本对照暂缺。"
    parts = [
        section(opening, "ratio." + a, "ratio." + b, *STATES, "net", "delta", "fixed2.0", "fixed2.1"),
        section(core, *STATES, "net", "delta", "common2"),
        section(check, "ratio." + a, "ratio." + b, "excluded2.0", "excluded2.1", *more),
    ]
    question = (
        f"下一期可追踪这 {new} 只新转涨股票，分别数出仍上涨、未上涨和缺记录的家数。"
        if new
        else "下一期可核对是否有新的股票加入上涨行列。"
    )
    chart = graph(
        "breadth",
        f"{a} 至 {b}，{verdict}。未涨包含平盘和下跌，共 {f['common2'].display}。",
        ["上期 → 本期", "家数"],
        [[name, f[k].display] for k, name in STATES.items()],
        list(STATES) + ["common2"],
    )
    return parts, chart, question, "从两期名单看上涨面的变化", ["谁在转涨", "换一个分母再看"]


def board(story, f):
    lens = story["lens"]
    names = lens["names"]
    leaders = lens["leaders"]
    mean = leaders["mean"][0]
    share = leaders["share"][0]
    spread = f["mean." + mean].raw - f["median." + mean].raw
    title = "领跑名单不同" if story["signal"] else "领跑名单相同"
    parts = [
        section(story["summary"], *lens["keys"]),
        section(
            f"看{mean}，等权均值为 {f['mean.' + mean].display}，中位数为 {f['median.' + mean].display}。"
            + (
                "均值高于中位数，直接用平均涨幅描述居中的股票会偏高。"
                if spread > 0
                else "均值低于中位数，居中股票的表现比均值更强。"
                if spread < 0
                else "两者相同，仍需检查上涨覆盖面。"
            ),
            "mean." + mean,
            "median." + mean,
        ),
    ]
    count = f["share." + share]
    parts.append(
        section(
            f"从参与面看，{share}有 {count.numerator} 只上涨，样本为 {count.denominator} 只。"
            "哪怕涨幅很小，也计入上涨家数。少数股票涨得多，未必意味着更多股票在涨。",
            "share." + share,
        )
    )
    rows = [
        [
            name,
            f["mean." + name].display,
            f["median." + name].display,
            f["share." + name].display,
            str(f["share." + name].denominator),
        ]
        for name in names
    ]
    chart = graph(
        "board",
        f"均值与上涨面{title}。各板块按当日有记录的股票统计。",
        ["板块", "均值", "中位数", "上涨占比", "样本数"],
        rows,
        lens["keys"],
    )
    return (
        parts,
        chart,
        "下一期继续对比均值与中位数的排名，观察领跑板块的上涨覆盖面是否同步变化。",
        "把板块涨幅拆成均值、中位数和上涨面",
        ["均值能代表中间那只股票吗", "再看有多少股票参与"],
    )


def volume(story, f):
    parts = [
        section(story["summary"], "amount.diff", "delta", "common2"),
        section(
            f"在同一份名单里，成交额从 {f['cash2.0'].display} 变为 {f['cash2.1'].display}。"
            + (
                "上期为零，增长率没有定义。"
                if f["amount.growth"].reason
                else f"变化率为 {f['amount.growth'].display}。"
            )
            + "成交规模与参与面是两个不同的问题，前者统计金额，后者给每只股票相同的一票。",
            "cash2.0",
            "cash2.1",
            "amount.growth",
        ),
    ]
    refs = ["amount." + f.day, "ratio." + f.day]
    position = [f"回到当期实际样本，成交额为 {f[refs[0]].display}，上涨占比为 {f[refs[1]].display}。"]
    for n in (5, 20):
        keys = [f"amount.median{n}", f"ratio.median{n}"]
        refs.extend(keys)
        if f[keys[0]].reason:
            position.append(f"{n}期中位数暂缺。")
        else:

            def relative(k, base):
                return "高于" if f[k].raw > f[base].raw else "低于" if f[k].raw < f[base].raw else "等于"

            position.append(
                f"对比含当期的近{n}期，成交额{relative(refs[0], keys[0])}其中位数 {f[keys[0]].display}，"
                f"上涨占比{relative(refs[1], keys[1])}其中位数 {f[keys[1]].display}。"
            )
    parts.append(section("".join(position), *refs))
    dates = f.dates[-20:]
    rows = [
        [d, f["amount." + d].display, f["ratio." + d].display, str(f["ratio." + d].denominator)]
        for d in dates
    ]
    chart = graph(
        "volume",
        "逐期实际样本的成交额和上涨占比。样本随日期变化，与两期固定名单分开阅读。",
        ["观测日", "成交额", "上涨占比", "样本数"],
        rows,
        [key + d for d in dates for key in ("amount.", "ratio.")],
    )
    return (
        parts,
        chart,
        "下一次成交额扩大时，检查共同样本中上涨股票的比例是否也提高。",
        "量价对照，成交规模与上涨覆盖面怎么走",
        ["只比较两期都有记录的股票", "回到近期成交水平"],
    )


def compose(story, facts, edits):
    key = story["key"]
    if story["day"] != facts.day or story["digest"] != facts.digest:
        raise ValueError("选题日期或批次不一致")
    source = dict(day=facts.day, digest=facts.digest, facts=facts, lenses={key: story["lens"]})
    checked = describe(source, key)
    if not checked or any(story[k] != v for k, v in checked.items()):
        raise ValueError("选题与当前证据不符")
    for k in story["keys"]:
        if k not in facts or facts[k].digest != facts.digest or facts[k].day != facts.day:
            raise ValueError("证据不一致")
    parts, chart, question, alternate, headings = WRITERS[key](story, facts)
    titles = [story["title"], alternate]
    author, pending, used = author_text(edits, story, facts)
    title = author["title"] or titles[0]
    rows = [chart["headers"], ["---"] * len(chart["headers"]), *chart["rows"]]
    table = "\n".join("| " + " | ".join(row) + " |" for row in rows)
    lines = [
        "# " + title,
        "仅供本机审校 · 未核实公开传播权 · 不构成投资建议",
        "每日市场观察｜" + facts.day + " · 沪深 A 股实际返回样本",
    ]
    if author["intro"]:
        lines.append("作者导语 · " + author["intro"])
    lines.append(parts[0]["text"])
    extra = edits.get("extra")
    if extra:
        if extra not in story["keys"] or facts[extra].reason:
            raise ValueError("补充证据不属于当前选题")
        fact = facts[extra]
        used.append(extra)
        lines.append(f"补充依据 · {fact.dates[-1]} {fact.scope}，{fact.formula}，{fact.display}。")
    for i in (2, 1) if edits.get("order") == "check" else (1, 2):
        lines.extend(["## " + headings[i - 1], parts[i]["text"]])
        if i == 1:
            lines.extend(["图注 · " + chart["caption"], table])
    lines.extend([story["limit"], question])
    if author["notes"]:
        lines += ["## 作者观察（人工填写）", author["notes"]]
    if author["ending"]:
        lines.append("作者结语 · " + author["ending"])
    lines += [
        "## 数据范围与复核",
        "来源为 Tushare Pro daily，按收盘与参考昨收比较。仅统计实际返回的沪深样本，"
        "未核验交易日历和停复牌。口径 v1，显示值按原始数据计算后舍入。",
        "批次摘要 " + facts.digest,
    ]
    for k in dict.fromkeys(used):
        fact = facts[k]
        lines.append(
            f"作者引用 · {fact.dates[0]} 至 {fact.dates[-1]} · {fact.scope} · {fact.formula} · {fact.display}"
        )
    for part in parts + [chart]:
        keys = part.get("refs", part.get("keys"))
        if not set(keys) <= set(story["keys"]):
            raise ValueError("引用越界")
        part["refs"] = [facts[k].fact_id for k in keys]
    return dict(
        text="\n\n".join(lines) + "\n",
        blocks=lines,
        chart_index=lines.index(table) - 1,
        titles=titles,
        sections=parts,
        chart=chart,
        pending=pending,
        author_refs=[facts[k].fact_id for k in used],
    )


WRITERS = {"board": board, "volume": volume, "breadth": breadth}


def compose_series(story, facts, edits):
    from .outline import build_outline

    if not story["deep"]:
        key = story["key"]
        legacy = describe(
            dict(day=facts.day, digest=facts.digest, facts=facts, lenses={key: story["lens"]}), key
        )
        return compose(legacy, facts, edits)
    mode = edits.get("mode") or ("deep" if story["signal"] else "brief")
    out = build_outline(story, facts, mode)
    return render_outline(story, facts, edits, out)


def render_outline(story, facts, edits, out):
    mode = out["mode"]
    claims = {c["role"]: c["text"] for c in out["claims"]}
    primary = story["keys"]
    if mode == "deep" and edits.get("order") == "check":
        out["claims"][1:3] = reversed(out["claims"][1:3])
    story = dict(story, keys=primary + story.get("optional", []))
    author, pending, used = author_text(edits, story, facts)
    key = story["key"]
    record = story.get("record")
    origin = (
        "上期留题 · " + record["anchor"] + " · 原批次 " + record["origin"] + " · 任务 " + record["id"]
        if record
        else "按当前批次回算"
    )
    chart = out["chart"]
    title = author["title"] or out["titles"][0]
    lines = [
        "# " + title,
        "仅供本机审校 · 未核实公开传播权 · 不构成投资建议",
        claims["answer"],
        "每日市场观察｜"
        + facts.day
        + " · 沪深 A 股实际返回样本 · "
        + ("深度稿" if mode == "deep" else "简报"),
    ]
    if author["intro"]:
        lines.append("作者导语 · " + author["intro"])
    extra = edits.get("extra")
    if extra:
        if extra not in story["keys"] or facts[extra].reason:
            raise ValueError("补充证据不可用")
        used.append(extra)
        f = facts[extra]
        lines.append(f"补充依据 · {f.dates[-1]} {f.scope}，{f.formula}，{f.display}。")
    index = -2
    if mode == "deep":
        headings = {
            "breadth": ("从转涨到续涨", "连续上涨组表现如何"),
            "board": ("变化来自哪些板块", "换个分母再看"),
            "volume": ("拆开板块看增减", "再看有多少股票参与"),
            "history": ("上涨家数的变化", "拆组对照"),
        }[key]
        headings = out.get("headings", headings)
        for role in ["check", "support"] if edits.get("order") else ["support", "check"]:
            lines.extend(["## " + headings[role == "check"], claims[role]])
            if role == "support":
                index = len(lines)
                lines.append("图注 · " + chart["caption"])
    lines.extend([claims["limit"], claims["next"]])
    if author["notes"]:
        lines.extend(["## 作者观察（人工填写）", author["notes"]])
    if author["ending"]:
        lines.append("作者结语 · " + author["ending"])
    lines.extend(
        [
            "## 数据范围与复核",
            origin,
            "批次摘要 " + facts.digest,
            "来源为 Tushare Pro daily，沪深实际日线，收盘价相对参考昨收。未核验交易日历与停复牌。口径 v1。",
        ]
    )
    rows = [chart["headers"], ["---"] * len(chart["headers"]), *chart["rows"]]
    lines.append("\n".join("| " + " | ".join(row) + " |" for row in rows))
    for k in dict.fromkeys(primary + used):
        f = facts[k]
        lines.append(
            ("作者引用" if k in used else "依据")
            + f" · {f.dates[0]} 至 {f.dates[-1]} · {f.scope} · {f.formula} · {f.reason or f.display}"
            + (f"（样本 {f.denominator}）" if f.denominator is not None else "")
            + " · "
            + f.fact_id
        )
    return dict(
        text="\n\n".join(lines) + "\n",
        blocks=lines,
        chart_index=index,
        chart=chart,
        titles=out["titles"],
        title_refs=out["refs"],
        sections=out["claims"],
        mode=mode,
        pending=pending,
        author_refs=[facts[k].fact_id for k in used],
    )
