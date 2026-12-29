"""Local editorial desk. Rank questions before writing, with immutable fact keys."""

import re

from .cross_section import precise_view

HISTORY_LABEL = {"low": "此前五期最多涨过一回", "mid": "此前五期涨过两到三回", "high": "此前五期至少涨过四回"}

TOKEN = re.compile(r"\{\{([^{}]+)\}\}")


def _breadth(s):
    f = s["facts"]
    before, after = (f["breadth." + key].raw for key in ("before", "after"))
    changed = f["breadth.changed"].raw
    group = s["depth"]["breadth"]
    if not before or not after:
        missing = "两期都" if not (before or after) else "上期" if not before else "本期"
        return (
            65,
            "empty",
            "如果上涨名单为空，还能算续涨率吗？",
            "零家数和没有分母是两回事。",
            "共同样本中，上期收涨{{breadth.before}}，本期收涨{{breadth.after}}。",
            missing + "没有收涨股，以空名单为分母的比例无法计算。",
            "先数清名单有多长，再决定哪些比例有意义。",
        )
    if not changed:
        return (
            18,
            "steady",
            "上涨名单没换人，能推断涨幅也没变吗？",
            "把上涨方向和上涨幅度分开。",
            "共同样本中，连续收涨{{held}}，改变收涨状态的有{{breadth.changed}}。",
            "名单相同，只能说明收涨状态相同。",
            "判断涨得多不多，还要逐只看涨跌幅。",
        )
    if before == after:
        return (
            100,
            "rotation",
            "上涨家数没动，名单换了多少人？",
            "总数不变，进出却同时发生。",
            "两期各有{{breadth.after}}收涨，收涨状态改变的却有{{breadth.changed}}。",
            "转涨和退出各算一次，合计不能当成新增家数。",
            "看到总数持平，先找出进来和离开的两批股票。",
        )
    distance = abs(f["breadth.retention"].raw - f["breadth.held_share"].raw)
    if group["ready"] and not group["uncertain"] and distance < 10 and abs(f["cohort.gap"].raw) >= 5:
        return (
            88,
            "continuation",
            "已经连涨的股票，这次更容易延续吗？",
            "两组续涨率有可见差距，值得核对各自的分母。",
            "刚转涨组续涨率为{{cohort.new.rate}}，连续收涨组为{{cohort.held.rate}}。",
            "两组股票构成可能不同，不能把这次差异当作长期胜率。",
            "比较续涨率时，把每组实际看到了多少股票也列出来。",
        )
    if not f["held"].raw:
        return (
            94,
            "replace",
            "上涨名单完全换了一批，家数变了多少？",
            "两期都有上涨股，却没有重合。",
            "本期收涨{{breadth.after}}，其中新面孔占{{breadth.new_share}}。",
            "名单更替不等于资金从原来的股票流向了新成员。",
            "同时看名单长度和成员重合程度。",
        )
    return (
        98 if distance >= 20 else 77 if distance >= 10 else 45,
        "composition",
        "本期收涨股里有多少老面孔？上期又有多少留下？",
        "同一批连续收涨股，放进不同长度的名单，会得到不同占比。",
        "本期新面孔占{{breadth.new_share}}，老面孔占{{breadth.held_share}}。上期上涨股的续涨率为{{breadth.retention}}。",
        "名单大小的变化也会改变占比，不能只凭新面孔占比判断上期的上涨股是否掉队。",
        "看扩散，从本期名单往回找。看延续，从上期名单往后追。",
    )


def _volume(s):
    f = s["facts"]
    contrary = f["amount.diff"].raw * f["net"].raw < 0
    return (
        90 if contrary else 42,
        "participation",
        "成交额变化时，上涨的股票也跟着变多了吗？",
        "成交额和上涨家数走向相反。" if contrary else "把成交规模与上涨面放在同一批股票上比较。",
        "共同样本成交额变化为{{amount.diff}}，上涨家数净变化为{{net}}。",
        "少数股票也能改变成交总额，成交额看不出净流入。",
        "再看到放量，先问有多少股票成交更活跃，再问有多少股票涨了。",
    )


def _board(s):
    leaders = s["lenses"]["board"]["leaders"]
    mean, share = ("、".join(leaders[k]) for k in ("mean", "share"))

    def values(metric):
        return "、".join(name + " {{" + metric + "." + name + "}}" for name in leaders[metric])

    return (
        80 if mean != share else 35,
        "ranking",
        "哪个板块平均表现最好？哪个板块上涨最普遍？",
        "两份榜单的领先者不同。" if mean != share else "用另一种排名复核领先板块。",
        "等权平均涨跌幅居首的是" + values("mean") + "。上涨占比居首的是" + values("share") + "。",
        "板块内部上涨占比高，不代表贡献的上涨家数最多。",
        "关心平均涨幅看均值，关心多数股票的表现还要看上涨占比和中位数。",
    )


def _history(s):
    h = s["history_groups"]
    band = h["opposite"][0] if h["opposite"] else h["default"]
    return (
        86 if h["opposite"] else 38,
        "history",
        "过去涨得多和涨得少的股票，这次走向一样吗？",
        "有组别和整体方向相反。" if h["opposite"] else "先按历史分组，避免用结果倒推名单。",
        "七期都有记录的{{history.total.n}}股票中，最后两期上涨家数净变化为{{history.total.net}}。"
        + HISTORY_LABEL[band]
        + "的那组，净变化为{{history."
        + band
        + ".net}}。",
        "要求历史完整会排除部分成员，换用末两期共同名单时要重新核对。",
        "想知道常涨股能否延续，先用过去的记录圈出名单，再看后来的表现。",
    )


def _comparison(facts, topic):
    """Surface reversals and flat vs nonflat comparisons in the opening."""
    if topic not in ("breadth", "volume"):
        return ""
    metric, label, fixed = (
        ("ratio.", "上涨占比", "delta") if topic == "breadth" else ("amount.", "成交额", "amount.diff")
    )
    a, b = [metric + d for d in facts.dates[-2:]]
    daily = facts[b].raw - facts[a].raw
    common = facts[fixed].raw
    if daily * common > 0 or not (daily or common):
        return ""
    observation = "两种算法得出了相反的方向。" if common * daily < 0 else "只有一种算法看到了变化。"
    return (
        "按各期实际名单，"
        + label
        + "从{{"
        + a
        + "}}变为{{"
        + b
        + "}}。"
        + "固定在两期都有记录的{{common2}}，变化为{{"
        + fixed
        + "}}。"
        + observation
    )


def plans(s):
    """Only aggregate evidence is exposed. No generated prose authorizes a number."""

    f = precise_view(s)["facts"]
    result = []
    for topic, factory in (
        ("breadth", _breadth),
        ("volume", _volume),
        ("board", _board),
        ("history", _history),
    ):
        view = s["history_groups"] if topic == "history" else s["lenses"][topic]
        if not view["ready"]:
            continue
        score, angle, question, reason, text, counter, takeaway = factory(s)
        comparison = _comparison(f, topic)
        if comparison:
            score = 105
            question = "换一张名单，" + ("上涨面" if topic == "breadth" else "成交额") + "的变化还一样吗？"
            reason = "样本选择会改变判断，先交代影响结论的差别。"
            counter = "逐期看市场全貌和追踪同一批股票，回答的是不同问题。"
            takeaway = "比较两期表现，先看统计范围有没有换人，再看同一批股票变了多少。"
        keys = list(dict.fromkeys(TOKEN.findall(comparison + text)))
        if any(f[k].reason or f[k].day != s["day"] or f[k].digest != s["digest"] for k in keys):
            raise ValueError("选题依据已变，请重新核对。")
        evidence = [f[k].scope + " · " + f[k].formula + " " + f[k].display for k in keys]
        result.append(
            dict(
                evidence=evidence,
                comparison=comparison,
                topic=topic,
                angle=angle,
                priority=score,
                question=question,
                reason=reason,
                claim=TOKEN.sub(lambda m: f[m[1]].display, comparison or text),
                counter=counter,
                takeaway=takeaway,
                keys=keys,
            )
        )
    return sorted(result, key=lambda p: -p["priority"])


def editor_note(plan, titles):
    labels = ("数据发现", "读者疑问", "观察视角")
    choices = [label + "　" + title for label, title in zip(labels, titles)]
    lines = [
        "编辑审阅 · 初稿策划，改稿后请重新核对",
        "读者问题　" + plan["question"],
        "推荐理由　" + plan["reason"],
        "核心发现　" + plan["claim"],
        "证据　" + " · ".join(plan["evidence"]),
        "反向核对　" + plan["counter"],
        "阅读收获　" + plan["takeaway"],
        "备选标题",
        *choices,
    ]
    return "\n\n".join(lines)
