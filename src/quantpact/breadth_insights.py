"""Named, citable comparisons on the same two-day intersection as the four states."""

from decimal import Decimal

# Dependencies are fact keys, never security identifiers or rounded display strings.
INPUTS = {
    "breadth.before": ("held", "lost"),
    "breadth.after": ("held", "new"),
    "breadth.changed": ("new", "lost"),
    "breadth.changed_share": ("breadth.changed", "common2"),
    "breadth.new_share": ("new", "breadth.after"),
    "breadth.held_share": ("held", "breadth.after"),
    "breadth.retention": ("held", "breadth.before"),
    "breadth.exit_share": ("lost", "breadth.before"),
    "breadth.held_ceiling": ("breadth.before", "breadth.after"),
    "cohort.gap": ("cohort.new.rate", "cohort.held.rate"),
}


def _derive(facts):
    dates = facts.dates[-2:]
    scope = "两期共同样本"
    n = int(facts["common2"].raw)

    def count(key):
        return int(facts[key].raw)

    for key, formula in (
        ("breadth.before", "上期收涨家数 · 连涨加退出"),
        ("breadth.after", "本期收涨家数 · 连涨加转涨"),
        ("breadth.changed", "收涨状态改变合计 · 转涨加退出"),
    ):
        total = sum(count(k) for k in INPUTS[key])
        facts.add(key, total, "只", dates, scope, formula, digits=0, den=n)

    before, after = count("breadth.before"), count("breadth.after")
    if (before, after) != (facts["fixed2.0"].numerator, facts["fixed2.1"].numerator):
        raise ValueError("上涨名单与共同样本计数不符")
    if count("breadth.changed") + count("held") + count("neither") != n:
        raise ValueError("收涨状态分组与共同样本不符")

    for key, group, formula in (
        ("breadth.new_share", "本期收涨", "新面孔占比 · 转涨 ÷ 本期收涨"),
        ("breadth.held_share", "本期收涨", "老面孔占比 · 连涨 ÷ 本期收涨"),
        ("breadth.retention", "上期收涨", "上期名单续涨率 · 连涨 ÷ 上期收涨"),
        ("breadth.exit_share", "上期收涨", "退出比例 · 退出上涨 ÷ 上期收涨"),
        ("breadth.changed_share", "全部", "收涨状态改变占比 · 转涨与退出之和 ÷ 共同样本"),
        ("breadth.held_ceiling", "本期收涨", "老面孔占比理论上限 · 两期收涨家数较小值 ÷ 本期收涨"),
    ):
        num, den = map(count, INPUTS[key])
        if key == "breadth.held_ceiling":
            num = min(num, den)
        facts.add(
            key,
            Decimal(100 * num) / den if den else None,
            "%",
            dates,
            scope + " · " + group,
            formula,
            num=num,
            den=den,
            reason="" if den else ("上期" if group == "上期收涨" else "本期") + "没有收涨股票",
        )


def build(facts, depth):
    """Research and studio share the same text and subset of available citations."""
    if not facts["common2"].raw:
        return []
    _derive(facts)
    cards = []

    def add(title, text, *keys):
        cards.append(
            dict(role="insight", title=title, text=text, keys=[k for k in keys if not facts[k].reason])
        )

    def v(key):
        return facts[key].display

    after, before = "breadth.after", "breadth.before"
    current = (
        f"本期收涨的{v(after)}中，新转涨{v('new')}，占{v('breadth.new_share')}。"
        f"连续收涨{v('held')}，占{v('breadth.held_share')}。"
        if facts[after].raw
        else "本期没有收涨股票，新老面孔占比无法计算。"
    )
    if facts[after].raw > facts[before].raw:
        current += f"固定两期名单大小，老面孔占比的理论上限为{v('breadth.held_ceiling')}。"
    add(
        "本期上涨名单里，有多少老面孔？",
        current,
        after,
        "breadth.new_share",
        "breadth.held_share",
        "new",
        "held",
        "breadth.held_ceiling",
    )
    previous = (
        f"上期收涨的{v(before)}中，{v('held')}继续收涨，续涨率为{v('breadth.retention')}。"
        f"另有{v('lost')}退出，占{v('breadth.exit_share')}。"
        if facts[before].raw
        else "上期没有收涨股票，续涨率和退出比例无法计算。"
    )
    add(
        "上期的上涨股，留下多少？",
        previous,
        before,
        "breadth.retention",
        "breadth.exit_share",
        "held",
        "lost",
    )
    add(
        "净变化和名单进出",
        f"两期均有记录的{v('common2')}中，转涨{v('new')}，退出{v('lost')}。"
        f"净变化为{v('net')}，收涨状态改变的合计{v('breadth.changed')}，占{v('breadth.changed_share')}。"
        "未涨含平盘和下跌。",
        "breadth.changed",
        "breadth.changed_share",
        "net",
        "new",
        "lost",
        "common2",
    )
    if "cohort.gap" not in facts:
        add("再往前看一期", depth["reason"] + "，暂不能比较两组续涨率。")
        return cards
    keys = ["cohort.gap", "cohort.unclassified"]
    for group in ("new", "held"):
        keys.extend(f"cohort.{group}.{m}" for m in ("rate", "continued", "observed", "other", "missing"))
    if depth["ready"]:
        comparison = (
            f"上期刚转涨组续涨率{v('cohort.new.rate')}，连续收涨组{v('cohort.held.rate')}。"
            f"前者减后者为{v('cohort.gap')}，按未舍入比例计算。"
        )
        if (
            facts["cohort.new.other"].raw == facts["cohort.held.other"].raw
            and facts["cohort.new.observed"].raw != facts["cohort.held.observed"].raw
        ):
            comparison += (
                f"两组未续涨的都是{v('cohort.new.other')}，有记录的分别为"
                f"{v('cohort.new.observed')}和{v('cohort.held.observed')}。"
            )
        if depth["uncertain"]:
            comparison += "缺记录可能改变两组排序。"
    else:
        comparison = depth["reason"] + "，无法比较续涨率。"
    if facts["cohort.unclassified"].raw:
        comparison += f"上期收涨中{v('cohort.unclassified')}因首期无记录未分组。"
    if facts["cohort.new.missing"].raw or facts["cohort.held.missing"].raw:
        comparison += (
            f"刚转涨组和连续收涨组本期缺记录分别为{v('cohort.new.missing')}和"
            f"{v('cohort.held.missing')}，不计入续涨率。"
        )
    add("按前两期表现分组", comparison, *keys)
    return cards
