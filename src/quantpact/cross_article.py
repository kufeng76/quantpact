"""A single reader question with a matched countercheck and a private audit appendix."""

import re
from .cross_stories import LABELS, scope, precise_view
from .lenses import STATES
from .outline import claim
from .lead_article import board, breadth, build_lead, author_checks
from .stories import rank_updates
from .market_editorial import render_outline


def direction(value):
    return "净增" if value > 0 else "净减" if value < 0 else "净额为零"


def group_chart(f, cut, label, group):
    keys, rows, values = [], [], []
    for k, name in STATES.items():
        p = f"cross.{cut}.{k}."
        metrics = ["cell." + k + ".net", p + "rest.net", k, p + "head.n", p + "rest.n"]
        keys.extend(metrics)
        rows.append(
            [name]
            + [
                f[m].display if i >= 2 or f[metrics[2 if not i else 4]].raw else "—"
                for i, m in enumerate(metrics)
            ]
        )
        values.append([float(f[m].raw) for m in metrics[:2]])
    return dict(
        kind="cross",
        deep=True,
        headers=["涨跌状态", "原组净变化", "剩余净变化", "原组", "入选", "剩余"],
        rows=rows,
        values=values,
        keys=keys,
        refs=[f[k].fact_id for k in keys],
        caption=f"统一剔除{label}前 {LABELS[cut]}，对照四组。成交额净变化以亿元计，同一零轴，空组用横线表示。"
        if group is None
        else f"统一剔除{label}前 {LABELS[cut]}，对照{STATES[group]}与其余三组。成交额净变化以亿元计，同一零轴，空组用横线表示。",
    )


def volume(s, cut, g):
    f = s["facts"]
    view = s["cross"]
    t = view["views"][cut]
    prefix = f"cross.{cut}.{g}."

    def v(k):
        return f[prefix + k].display

    label = view["direction"]
    fraction = LABELS[cut]
    name = STATES[g]
    part = f[prefix + "rest.net"].raw
    net = t["net"]
    head = f[prefix + "head.n"].raw
    original = f["cell." + g + ".net"]
    removed = f["tail." + cut + ".removed"].display
    remaining = f["tail." + cut + ".rest"].display
    instruction = f"剔除{label}前 {fraction}"
    movement = direction(net)
    local = direction(part)
    opposite = t["opposite"][g]
    title = f"{instruction} 后，整体{movement}，{name}组{local}"
    question = f"{instruction} 后，{name}组与剩余整体同向吗？"
    if not part or not net:
        question = f"{instruction} 后，哪一项成交额净变化归零？"
    answer = (
        f"在两期共同样本中，{instruction} 后，剩余股票的成交额净变化为 {remaining}。{name}组余下股票的成交额净变化为 {v('rest.net')}，"
        + (
            "两者方向相反。"
            if opposite
            else "至少一项为零，无法比较方向。"
            if not part or not net
            else "两者方向一致。"
        )
    )
    if opposite and t["total"] == "reverse":
        title = (
            f"成交额{direction(f['amount.diff'].raw)}，{instruction} 后整体转为{movement}，{name}组仍{local}"
            if original.raw * part > 0
            else title
        )
    support = f"回到剔除前，{f['common2'].display}股票的成交额净变化为 {f['amount.diff'].display}，其中{name}组 {f[g].display}，净变化 {original.display}。"
    if head:
        support += f"按全体样本确定的 {removed}中，{v('head.n')}也属于该组，合计变化 {v('head.net')}。这部分已包含在原组，直接相加会算两次。"
    else:
        support += f"统一选出的 {removed}与{name}组没有重合，组内金额因此保持原值。"
    check = f"{name}组剩余 {v('rest.n')}中，成交额增加 {v('rest.up')}、减少 {v('rest.down')}、持平 {v('rest.flat')}。"
    if f[prefix + "other.n"].raw:
        check += f"另外三组余下 {v('other.n')}，成交额净变化为 {v('other.net')}。"
        if opposite:
            check += f"这一部分与{name}组方向相反，绝对值更大，抵消后整体{movement}。"
    else:
        check += "其余三组没有剩余样本，无法形成组间对照。"
    if t["changed"] and len(t["remaining"]) == 1:
        peak = t["remaining"][0]
        check += f"剔除后，净变化绝对值最大的是{STATES[peak]}组，净变化为 {f['cross.' + cut + '.' + peak + '.rest.net'].display}。"
    elif t["changed"] is False and t["leaders"] == [g]:
        check += f"按净变化绝对值排序，{name}组仍居首。"
    states = []
    samples = []
    for c, cut_label in LABELS.items():
        w = view["views"][c]
        if not w["n"]:
            continue
        states.append(direction(w["net"]))
        if c != cut:
            samples.append(f"前 {cut_label} 后为 {f['tail.' + c + '.rest'].display}")
    limit = "改为剔除" + "，剔除".join(samples) + "。" if samples else ""
    if len(set(states)) > 1:
        limit += "整体结论随剔除范围而变。"
    elif len(states) == 3:
        limit += f"三档下整体均为{movement}。"
    limit += f"名单按本期{label}选出，仅作敏感性检验，不能推断资金流向。"
    next_q = (
        f"下一期若成交额继续{direction(f['amount.diff'].raw)}，重新按{label}排序并去掉前 {fraction}，{name}组与剩余整体还会方向相反吗？"
        if opposite
        else f"下一期重新按成交额变化选样，去掉前 {fraction} 后，{name}组和剩余整体的方向会有分歧吗？"
    )
    keys = [k for k in view["keys"] if k.startswith(prefix)]
    base = [
        "common2",
        "amount.diff",
        g,
        "cell." + g + ".net",
        "tail." + cut + ".removed",
        "tail." + cut + ".rest",
    ]
    refs = (
        base
        + keys
        + ["cross." + cut + "." + k + ".rest.net" for k in STATES]
        + ["cell." + k + ".net" for k in STATES]
    )
    claims = [
        claim(f, "answer", answer, refs),
        claim(f, "support", support, refs),
        claim(f, "check", check, refs),
        claim(f, "limit", limit, base + ["tail." + k + ".rest" for k in LABELS]),
        claim(f, "next", next_q, refs),
    ]
    return (
        [title, question],
        claims,
        group_chart(f, cut, label, g),
        ("先找出重叠的股票", "把剩余样本拆开看"),
    )


def other_topic(s, item, alt):
    f = s["facts"]
    if item["key"] == "board":
        titles, cs, chart, heads = board(s, item, alt)
        sig = s["depth"]["signature"]
        leaders = "、".join(item["view"]["leaders"])
        inside = "、".join(sig["inside"])
        movement = "扩大" if f["net"].raw > 0 else "收窄" if f["net"].raw < 0 else "持平"
        text = f"共同样本的上涨面{movement}，{leaders}对整体变化的贡献幅度居前。换成板块自身的上涨占比，变化幅度居前的是{inside}。"
        cs[1]["text"] += f"以上用同一个分母，即两期均有记录的 {f['common2'].display}股票。"
        cs[1] = claim(f, "support", cs[1]["text"], item["keys"])
        cs[0] = claim(f, "answer", text, item["keys"])
        return titles, cs, chart, heads
    titles, cs, chart, heads = breadth(s, item, alt)
    rate = f["cohort.new.rate"].display
    held = f["cohort.held.rate"].display
    gap = f["cohort.gap"].display
    text = f"按后一期有记录的样本，新转涨组续涨率为 {rate}，连续上涨组为 {held}。"
    if item["view"]["uncertain"]:
        titles[0] = "缺失记录下，两组续涨率的次序尚不稳固"
        text += "把缺失情况计入后，两组可能范围相交。"
    else:
        prev = f["cohort.previous"].raw
        x = f["cohort.new.rate"].raw
        relation = "高于" if f["cohort.gap"].raw > 0 else "低于" if f["cohort.gap"].raw < 0 else "等于"
        change = (
            ("比上一期回升" if x > prev else "比上一期回落" if x < prev else "与上期相同")
            if prev is not None
            else "按本期可观察样本计算"
        )
        half = "超过半数" if x > 50 else "不足半数" if x < 50 else "恰好一半"
        text = f"在有后续日线的新转涨股票中，{half}继续上涨，续涨率为 {rate}。这一比例{change}，{relation}连续上涨组的 {held}，两组相差 {gap}。"
        if "中位数" in titles[0]:
            text = f"新转涨组续涨率{change}至 {rate}，仍低于此前五个窗口的中位数 {f['prior5'].display}。同一观察期内，连续上涨组的续涨率为 {held}。"
    cs[0] = claim(f, "answer", text, item["keys"])
    return titles, cs, chart, heads


def build_feature(summary: dict, focus: dict, edits: dict, *, issue15=False) -> dict:
    s = precise_view(summary)
    f = s["facts"]
    key = edits.get("topic") or focus["primary"]
    if f.digest != s["digest"] or f.day != s["day"]:
        raise ValueError("日期或批次不一致")
    item = next(
        (i for i in rank_updates(s, s["depth"]["prior"], s.get("tracked", [])) if i["key"] == key), None
    )
    if not item:
        raise ValueError("缺少选题")
    mode = edits.get("mode") or (focus["mode"] if focus["primary"] == key else "brief")
    rec = focus["record"] if focus["primary"] == key else None
    item["record"] = rec
    cut = g = None
    if key == "volume" and s["cross"]["ready"]:
        target = rec.get("group") if rec else None
        cut, g = scope(s, dict(edits, group=edits.get("group") or target))
        if target and (g != target or cut != "main"):
            rec = item["record"] = None
        if g and not f[g].raw and g != target:
            raise ValueError("观察组为空")
    capable = item["deep"] and (key != "volume" or g and f[f"cross.{cut}.{g}.rest.n"].raw)
    if not capable and cut:
        label = s["cross"]["direction"]
        name = STATES[g] + "组" if g else "观察组"
        prefix = f"剔除{label}前 {LABELS[cut]} 后"
        why = f"{name}无剩余样本" if g else "最大组并列，尚未指定观察组"
        refs = ["common2", "amount.diff", f"tail.{cut}.removed", f"tail.{cut}.rest"]
        if g:
            refs.extend([g, f"cross.{cut}.{g}.rest.n"])
        else:
            refs.extend(["cell." + k + ".net" for k in STATES])
        item["keys"] = list(dict.fromkeys(item["keys"] + s["turnover"]["keys"] + s["cross"]["keys"]))
        titles = [prefix + "，" + why, prefix + "，还能比较组内方向吗？"]
        claims = [
            claim(f, "answer", titles[0] + "，本期无法判断方向关系。", refs),
            claim(f, "limit", "空组不等于成交额持平，不推断未返回原因。", refs),
            claim(f, "next", "下期按相同范围重选，再检查是否有可比样本。", refs),
        ]
        out = dict(
            claims=claims,
            chart=group_chart(f, cut, label, g),
            mode="brief",
            titles=titles,
            refs=claims[0]["refs"],
        )
        result = author_checks(render_outline(item, f, edits, out), edits)
        result["blocks"].extend("两期输入 · " + d + " · " + h for d, h in s["cross"]["inputs"])
        if rec:
            result["blocks"].append("上期核对 · " + rec["label"])
    elif not capable:
        result = build_lead(s, focus, dict(edits, mode="brief", angle=""))
        result["mode"] = "brief"
        reason = "缺少可比组或剩余样本，沿用基础简报。"
        result["blocks"].insert(2, reason)
        if result["chart_index"] >= 2:
            result["chart_index"] += 1
        result["text"] = "\n\n".join(result["blocks"]) + "\n"
    else:
        if key == "volume":
            titles, cs, chart, headings = volume(s, cut, g)
            item["keys"] = list(dict.fromkeys(item["keys"] + s["turnover"]["keys"] + s["cross"]["keys"]))
        else:
            titles, cs, chart, headings = other_topic(s, item, edits.get("angle") == "other")
        if issue15:
            text=cs[0]["text"]
            if key=="volume":
                text=f"剔除前的成交额净变化为 {f['amount.diff'].display}。"+text
                if s['cross']['views'][cut]['opposite'][g]:
                    headings=("两份名单重合多少","其他组怎样抵消了这部分变化")
            elif key=="breadth":
                text+=("缺少记录的股票足以改变排序。" if item["view"]["uncertain"] else
                    "即便考虑缺失记录，排序也不变。" if f["cohort.new.missing"].raw or f["cohort.held.missing"].raw else "两组均有完整的后续记录。")
            else:
                text=text.replace("对整体变化的贡献幅度居前","对上涨家数净变化的贡献幅度居前")
                headings=("分开看各板块增减家数","换成组内比例，排序变了吗")
            cs[0]=claim(f,"answer",text,item["keys"])
        if mode == "brief":
            cs = [c for c in cs if c["role"] not in ("support", "check")]
        out = dict(
            claims=cs, chart=chart, mode=mode, titles=titles, headings=headings, refs=cs[0]["refs"]
        )
        result = render_outline(item, f, edits, out)
        if edits.get("title") in titles and "标题" in result["pending"]:
            result["pending"].remove("标题")
        author_checks(result, edits)
        if key == "volume":
            result["blocks"].append(
                f"交叉核对 v1 · 观察组为{STATES[g]}，统一剔除{s['cross']['direction']}前 {LABELS[cut]}。按共同样本数向上取整，临界并列全取，同向不足取全部。各金额先用原值计算再舍入。"
            )
        result["blocks"].extend(
            "两期输入 · " + d + " · " + digest for d, digest in s["turnover"].get("inputs", [])
        )
        if rec and rec.get("label"):
            result["blocks"].append("上期核对 · " + rec["label"])
        result["text"] = "\n\n".join(result["blocks"]) + "\n"
    if key == "volume" and s["cross"]["ready"]:
        lines = [
            "### 离线复算 · 未舍入金额（亿元）",
            "| 档位 | 分组 | 原组 | 入选 | 剩余 |",
            "|---|---|---:|---:|---:|",
        ]
        for c, cut_label in LABELS.items():
            for group, name in STATES.items():
                prefix = f"cross.{c}.{group}."
                lines.append(
                    f"| {cut_label} | {name} | {f['cell.' + group + '.net'].raw:f} | {f[prefix + 'head.net'].raw:f} | {f[prefix + 'rest.net'].raw:f} |"
                )
        result["blocks"].extend([lines[0], "\n".join(lines[1:])])
        result["text"] = "\n\n".join(result["blocks"]) + "\n"
    title = edits.get("title", "")
    if (
        title
        and title not in result["titles"]
        and re.search("全市场|多数|过半|必然|全都|引发|下跌|流入|流出", title)
    ):
        result["pending"].append("自拟标题范围或判断待核")
    sections = {c["role"]: c["text"] for c in result.get("sections", []) if "role" in c}
    if key == "volume" and s["cross"]["ready"] and title and title not in result["titles"]:
        if re.search(r"[%％]|(持续|转)(未)?涨|持续上涨|转未涨|[增减]额前", title):
            result["pending"].append("请重选与本次观察组和档位匹配的标题")
    result.update(
        claim=sections.get("answer", ""),
        counter=sections.get("check", sections.get("limit", "")),
        next_check=sections.get("next", ""),
        cut=cut,
        group=g,
        reader=result["text"].split("## 数据范围与复核")[0].strip(),
    )
    return result


def validate_feature(summary, focus, edits, result):
    if result != build_feature(summary, focus, edits):
        raise ValueError("稿件与证据不一致")
