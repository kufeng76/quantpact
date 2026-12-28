"""One question with a falsifiable comparison. Author input never supplies measured facts."""

import re
from .lenses import STATES
from .market_editorial import compose_series, render_outline
from .outline import build_outline, claim
from .stories import rank_updates

SIGNS = dict(reverse="反向", same="同向", zero="归零", na="不可比")


def flow_chart(s):
    f = s["facts"]
    view = s["turnover"]
    rows = []
    refs = []
    for t in view["tails"]:
        prefix = "tail." + t["code"] + "."
        cols = [prefix + k for k in ("rest", "removed", "taken", "share", "k")]
        refs.extend(cols)
        rows.append([t["label"], *(f[k].display for k in cols), SIGNS[t["state"]]])
    caption = (
        "按"
        + view["direction"]
        + "绝对值由大到小剔除，临界并列全取，同方向不足时取全部。柱形表示剩余样本的净变化。"
    )
    return dict(
        kind="volume",
        deep=True,
        headers=["预设比例", "剩余净变化", "实剔", "剔除净变化", "占同向变化", "预设家数", "相对原方向"],
        rows=rows,
        keys=refs,
        refs=[f[k].fact_id for k in refs],
        caption=caption,
    )


def alternate_group(s):
    leaders = s["turnover"]["pattern"]["leaders"]
    return next(
        (k for k in ("lost", "held", "new", "neither") if k not in leaders[:1] and s["facts"][k].raw),
        None,
    )


def volume(s, alt):
    f = s["facts"]
    view = s["turnover"]

    def v(k):
        return f[k].display

    states = view["pattern"]["states"]
    sign = view["pattern"]["direction"]
    main = states[1]
    direction = "增加" if sign > 0 else "减少"
    changed = "转为减少" if sign > 0 else "转为增加"
    label = view["direction"]
    opposite = "减少" if sign > 0 else "增加"
    minority = f["cash.down" if sign > 0 else "cash.up"].raw * 2 > f["common2"].raw
    heads = view["pattern"]["leaders"]
    name = heads[0]
    status = SIGNS[main]
    mixed = len(set(states)) > 1
    title = (
        f"成交额{direction}，过半股票的成交额却在{opposite}"
        if minority
        else f"成交额{direction}，剔除{label}前 1% 后"
        + (changed if main == "reverse" else "净变化归零" if main == "zero" else f"仍{direction}")
    )
    titles = [title, f"成交额{direction}，去掉{label}前 1% 后还会如此吗？"]
    answer = (
        f"两期共同样本 {v('common2')}中，成交额净变化 {v('amount.diff')}，增加 {v('cash.up')}、减少 {v('cash.down')}、持平 {v('cash.flat')}。"
        f"按{label}前 1% 剔除 {v('tail.main.removed')}后，余下股票合计 {v('tail.main.rest')}，"
        + ("结论随剔除范围改变。" if mixed else f"三档结果均为{status}。")
    )
    chart = flow_chart(s)
    support = (
        f"把增加与减少分开看，增加的部分合计 {v('flow.p')}，减少的部分合计 {v('flow.m')}。"
        f"单看剔除的 {v('tail.main.removed')}，其净变化为 {v('tail.main.taken')}，"
        f"占全部{label}的 {v('tail.main.share')}。"
    )
    if mixed:
        support += f"缩到 0.5% 时余下 {v('tail.half.rest')}，扩大到 2% 后余下 {v('tail.double.rest')}。"
    else:
        support += f"即使只去掉前 0.5%，剩余部分也{SIGNS[states[0]]}，合计 {v('tail.half.rest')}。"
    target = alternate_group(s) if alt else name
    if not target:
        raise ValueError("没有可替换的非空对照组")
    prefix = "cell." + target + "."
    check = (
        f"再按涨跌状态看，{STATES[target]}的 {v(target)}合计变化 {v(prefix + 'net')}，"
        f"其中成交额增加 {v(prefix + 'up')}、减少 {v(prefix + 'down')}。"
    )
    if not alt:
        check += "按净额变化幅度，" + "、".join(STATES[k] for k in heads) + "居前。"
    check += "这组的方向" + (
        "与总额相反。"
        if f[prefix + "net"].raw * sign < 0
        else "与总额一致。"
        if f[prefix + "net"].raw
        else "为持平。"
    )
    limit = (
        "不同剔除范围给出不同答案，不能概括为所有股票都在" + direction + "。"
        if mixed
        else f"{STATES[target]}组可能包含被剔除的股票，两项金额不能再相加。"
    )
    if mixed:
        limit += f"{STATES[target]}组和剔除名单可能重合，金额不能相加。"
    limit += "成交额不能说明资金流向。"
    next_q = f"下一期若成交额仍{direction}，按新名单剔除{label}前 1% 后，剩余净额会{changed}吗？"
    keys = view["keys"]
    tail = [k for k in keys if k.startswith("tail.") and not k.startswith("tail.history")]
    support_keys = tail + ["flow.p", "flow.m", "amount.diff"]
    historical = next((k for k in ("tail.history20", "tail.history5") if not f[k].reason), None)
    if historical:
        h = f[historical]
        support += f"{h.scope}，其中 {h.denominator} 期同向且可比，有 {h.numerator} 期在 1% 档反向。"
        support_keys.append(historical)
    claims = [
        claim(
            f, "answer", answer, tail + ["common2", "amount.diff", "cash.up", "cash.down", "cash.flat"]
        ),
        claim(f, "support", support, support_keys),
        claim(
            f,
            "check",
            check,
            [target, "amount.diff"]
            + [
                k for k in keys if k.startswith(prefix) or (k.startswith("cell.") and k.endswith(".net"))
            ],
        ),
        claim(f, "limit", limit, tail + [target]),
        claim(f, "next", next_q, ["amount.diff", "tail.main.k"]),
    ]
    return titles, claims, chart, ("把增加和减少分开", "换一种分组再核对")


def breadth(s, item, alt):
    f = s["facts"]
    out = build_outline(item, f, "deep")
    a, b, c = f.dates[-3:]

    def v(k):
        return f["cohort." + k].display

    prev = f["cohort.previous"].raw
    x = f["cohort.new.rate"].raw
    gap = f["cohort.gap"].raw
    uncertain = item["view"]["uncertain"]
    relation = "高于" if gap > 0 else "低于" if gap < 0 else "持平于"
    direction = "" if prev is None else ("回升" if x > prev else "回落" if x < prev else "持平")
    title = (
        "缺失记录会影响两组续涨排名"
        if uncertain
        else f"新转涨组续涨率{direction}，{relation}连续上涨组"
        if direction
        else out["titles"][0]
    )
    if x < 50 and not uncertain and gap > 0:
        title = "新转涨组续涨不足半数，仍高于连续上涨组"
    if (
        not uncertain
        and gap < 0
        and prev is not None
        and x > prev
        and f["prior5"].raw is not None
        and x < f["prior5"].raw
        and not alt
    ):
        title = "续涨率回升，仍低于此前五期中位数"
    lead = (
        f"{b} 新转涨的 {v('new.total')}股票中，{c} 有 {v('new.continued')}继续上涨，按有记录的 {v('new.observed')}计算，续涨率为 {v('new.rate')}。"
        + (
            "缺失可能改变排名。"
            if uncertain
            else f"连续上涨组为 {v('held.rate')}，两组相差 {v('gap')}。"
        )
    )
    if "中位数" in title:
        lead += f"此前五期的中位数为 {f['prior5'].display}。"
    if direction:
        lead += f"相较上一批的 {v('previous')}，本期续涨率{direction}。"
    support = out["claims"][1]["text"]
    window = "prior5"
    if alt:
        window = "cohort.previous"
    if not f[window].reason:
        relative = "低于" if x < f[window].raw else "高于" if x > f[window].raw else "等于"
        support = (
            f"在 {a} 未涨、{b} 转涨的股票中，后一期未涨 {v('new.other')}，未见记录 {v('new.missing')}。"
            f"本期续涨率{relative}"
            + ("上个窗口的续涨率 " if alt else "此前五个窗口的中位数 ")
            + f[window].display
            + "。"
        )
        if not f["prior20"].reason:
            support += "把对照拉长到此前二十个窗口，中位数为 " + f["prior20"].display + "。"
    check = out["claims"][2]["text"]
    if not uncertain:
        check += "本期新转涨组领先。" if gap > 0 else "本期连续上涨组领先。" if gap < 0 else "两组相同。"
    limit = out["claims"][3]["text"]
    if prev is not None and (x - prev) * gap < 0 and not uncertain:
        limit += f"与上一批相比的{direction}和这次两组的高低是两个问题。"
    follow = "下一期，新转涨组续涨率还会" + direction + "吗？" if direction else out["claims"][4]["text"]
    item["keys"] = item["keys"] + ["previous.gap"]
    ks = item["keys"]
    previous = f["previous.gap"]
    if not previous.reason and not uncertain:
        change = (
            "扩大"
            if abs(gap) > abs(previous.raw)
            else "缩小"
            if abs(gap) < abs(previous.raw)
            else "不变"
        )
        crossed = gap * previous.raw < 0
        check += f"上期两组差值为 {previous.display}，这次差距{change}。" + (
            "两组次序也发生了反转。" if crossed else ""
        )
        follow = "下一期两组的次序还会反转吗？" if crossed else f"下一期，两组差距还会{change}吗？"
        if change == "缩小":
            limit += "比较差距要看绝对值，差距收窄并不等于续涨率回升。"
    claims = [
        claim(f, "answer", lead, [k for k in ks if k.startswith("cohort.") or k == "prior5"]),
        claim(
            f,
            "support",
            support,
            [k for k in ks if k.startswith(("cohort.new.", "prior", "cohort.previous"))],
        ),
        claim(f, "check", check, ks),
        claim(f, "limit", limit, ks),
        claim(f, "next", follow, ["cohort.new.rate", "cohort.previous", "cohort.gap", "previous.gap"]),
    ]
    return (
        [title, "上期新转涨的股票，这一期有多少还在涨？"],
        claims,
        out["chart"],
        ("跟踪同一批股票", "连续上涨组表现如何"),
    )


def board(s, item, alt):
    f = s["facts"]
    view = item["view"]
    names = view["names"]
    leaders = view["leaders"]
    first = names[0]
    rank = sorted(names, key=lambda n: -abs(f["internal." + n].raw))
    inside = [k for k in rank if abs(f["internal." + k].raw) == abs(f["internal." + rank[0]].raw)]
    leader = "、".join(leaders)
    local = "、".join(inside)
    direction = "扩大" if f["net"].raw > 0 else "收窄" if f["net"].raw < 0 else "持平"
    title = f"上涨面{direction}，{leader}对整体的影响幅度居前"
    lead = (
        f"共同样本 {f['common2'].display}中，上涨家数变化 {f['net'].display}。"
        f"按对整体上涨面的影响幅度排序，{leader}居前，{first}贡献 {f['impact.' + first].display}。"
    )
    support = "按各板块净增家数拆开，" + "，".join(k + " " + f["net." + k].display for k in names) + "。"
    counter = [k for k in names if f["net." + k].raw * f["net." + first].raw < 0]
    support += (
        f"{'、'.join(counter)}与{first}方向相反，存在抵消。"
        if counter
        else f"相加后，整体上涨面{direction}，没有正负抵消。"
    )
    check = f"只看板块内部，变化幅度居前的是{local}，{rank[0]}内部上涨占比变化 {f['internal.' + rank[0]].display}。"
    other = rank[1] if first == rank[0] else first
    if alt:
        check += f"再看内部变化幅度最小的{rank[-1]}，为 {f['internal.' + rank[-1]].display}。"
        other = rank[-1]
    check += ("" if alt else f"对照{other}的 {f['internal.' + other].display}，") + (
        "两种口径的首位名单相同。" if set(leaders) == set(inside) else "换分母后首位名单发生变化。"
    )
    check += f"{rank[0]}内部上涨面" + (
        "扩大。"
        if f["internal." + rank[0]].raw > 0
        else "收窄。"
        if f["internal." + rank[0]].raw < 0
        else "持平。"
    )
    limit = f"{first}的共同样本数为 {f['net.' + first].denominator} 只。板块规模会影响整体贡献，家数变化不代表指数涨跌。"
    if set(leaders) != set(inside):
        limit += f"对{local}来说，内部变化更值得单独观察。"
    follow = (
        f"下一期若上涨面继续{direction}，{leader}的整体贡献幅度和内部变化幅度还会同时居前吗？"
        if set(leaders) == set(inside)
        else f"下一期若上涨面继续{direction}，{leader}与{local}还会分别排在整体贡献幅度和内部变化幅度前列吗？"
    )
    if not f["net." + first].raw:
        title = "各板块上涨家数都没有净变化"
        lead = f"两期共同样本 {f['common2'].display}中，各板块上涨家数均持平。"
    ks = item["keys"]
    claims = [
        claim(f, "answer", lead, [k for k in ks if not k.startswith("internal.")]),
        claim(f, "support", support, [k for k in ks if k.startswith("net")]),
        claim(f, "check", check, ks),
        claim(f, "limit", limit, ["net." + first, "common2"]),
        claim(f, "next", follow, ks),
    ]
    chart = build_outline(item, f, "deep")["chart"]
    return (
        [title, "贡献最大的板块，内部上涨面变化也最大吗？"],
        claims,
        chart,
        ("哪些板块在抵消", "把分母换成各板块样本"),
    )


def build_lead(summary: dict, decision: dict, edits: dict) -> dict:
    key = edits.get("topic") or decision["primary"]
    f = summary["facts"]
    if summary["digest"] != f.digest or summary["day"] != f.day:
        raise ValueError("缺少可比证据或批次不一致")
    items = rank_updates(summary, summary["depth"]["prior"], summary.get("tracked", []))
    item = next((x for x in items if x["key"] == key), None)
    if not item:
        raise ValueError("选题不可用")
    mode = edits.get("mode") or (decision["mode"] if key == decision["primary"] else "brief")
    alt = edits.get("angle") == "other"
    if not item["deep"] or (key == "volume" and "na" in summary["turnover"]["pattern"]["states"]):
        result = compose_series(item, f, dict(edits, mode="brief"))
        result["mode"] = "brief"
        return author_checks(result, edits)
    if key == "volume":
        titles, claims, chart, headings = volume(summary, alt)
        item["keys"] = list(dict.fromkeys(summary["turnover"]["keys"] + item["keys"]))
    else:
        titles, claims, chart, headings = (breadth if key == "breadth" else board)(summary, item, alt)
    item["record"] = decision["record"] if key == decision["primary"] else item.get("record")
    if mode == "brief":
        claims = [c for c in claims if c["role"] not in ("support", "check")]
    out = dict(
        mode=mode, titles=titles, claims=claims, chart=chart, headings=headings, refs=claims[0]["refs"]
    )
    result = render_outline(item, f, edits, out)
    if edits.get("title") in titles and "标题" in result["pending"]:
        result["pending"].remove("标题")
    source = ["两期输入 · " + d + " · " + digest for d, digest in summary["turnover"]["inputs"]]
    if key == "volume":
        source.append(
            "剔除规则 v1 · 各期按共同样本数向上取整，固定 0.5%、1%、2%，主档 1%。临界并列全取，同向不足取全部。"
        )
        if item.get("record"):
            source.append("上期问题 · " + item["record"]["label"] + "，下一期按新的共同名单重新排序。")
    result["blocks"].extend(source)
    result["text"] = "\n\n".join(result["blocks"]) + "\n"
    return author_checks(result, edits)


def author_checks(result, edits):
    if any(
        re.search("资金(净)?流[入出]|必涨|必跌|建议买入|建议卖出|导致|操纵", edits.get(k, ""))
        for k in ("notes", "intro", "ending", "title")
    ):
        result["pending"].append("未经核对的因果、资金流向或交易判断")
    return result


def validate_lead(summary, decision, edits, result):
    if result != build_lead(summary, decision, edits):
        raise ValueError("文章、证据或图表不一致")
