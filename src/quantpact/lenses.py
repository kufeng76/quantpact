"""Research views derived from one dated book of facts."""

from collections import Counter, defaultdict
from decimal import Decimal
from statistics import median

from .facts import common

STATES = {"new": "未涨转涨", "held": "持续上涨", "lost": "上涨转未涨", "neither": "持续未涨"}


def board_view(rows, day, facts):
    from .market_rules import board

    groups = defaultdict(list)
    for code, (p, r, _) in rows.items():
        groups[board(code)].append((Decimal(p) - Decimal(r)) * 100 / Decimal(r))
    leaders, keys = {}, []
    metrics = {"mean": "个股涨跌幅等权均值", "median": "个股涨跌幅中位数", "share": "上涨家数 ÷ 样本数"}
    for name, values in groups.items():
        n, up = len(values), sum(x > 0 for x in values)
        for metric, v in zip(metrics, (sum(values) / n, median(values), Decimal(100 * up) / n)):
            key = metric + "." + name
            facts.add(
                key,
                v,
                "%",
                (day,),
                name,
                metrics[metric],
                den=n,
                signed=metric != "share",
                num=up if metric == "share" else None,
            )
            keys.append(key)
    ranks = {}
    for metric in metrics:

        def value(name, metric=metric):
            return facts[metric + "." + name].raw

        ranks[metric] = {
            name: 1 + sum(value(other) > value(name) for other in groups) for name in groups
        }
        leaders[metric] = sorted(name for name, rank in ranks[metric].items() if rank == 1)
    names = sorted(groups, key=lambda name: (ranks["mean"][name], name))
    return dict(
        ready=len(names) >= 2,
        leaders=leaders,
        ranks=ranks,
        names=names,
        keys=keys,
        reason="" if len(names) >= 2 else "至少需要两个交易板块",
    )


def analyze_lenses(data, day, facts):
    if (day, data["digest"]) != (facts.day, facts.digest):
        raise ValueError("研究范围不一致")
    days, dates = data["days"], facts.dates
    board = board_view(days[day], day, facts)
    views = dict(board=board)
    for k in (5, 20):
        window = dates[-k:]
        for metric, unit in (("amount", "亿元"), ("ratio", "%")):
            vals = [facts[metric + "." + d].raw for d in window]
            facts.add(
                f"{metric}.median{k}",
                median(vals) if len(vals) == k else None,
                unit,
                window,
                "各期实际样本",
                f"含当期的{k}期中位数",
                reason="" if len(vals) == k else f"不足{k}期",
            )
    if not facts["common2"].raw:
        for key in ("breadth", "volume"):
            views[key] = dict(ready=False, reason=facts["common2"].reason or "两期无共同样本", keys=[])
        return views

    pair = dates[-2:]
    before, after = (days[d] for d in pair)
    cohort = common(pair, days)

    def up(row):
        return Decimal(row[0]) > Decimal(row[1])

    transitions = Counter((up(before[c]), up(after[c])) for c in cohort)
    scope = "两期均有记录"
    n = len(cohort)
    for key, state in zip(STATES, [(False, True), (True, True), (True, False), (False, False)]):
        facts.add(
            key, transitions[state], "只", pair, scope, STATES[key] + "（未涨含平盘）", den=n, digits=0
        )
    net = transitions[False, True] - transitions[True, False]
    facts.add("net", net, "只", pair, scope, "转涨减去退出上涨", digits=0, den=n, signed=True)
    delta = Decimal(100 * net) / n
    facts.add(
        "delta", delta, "个百分点", pair, scope, "上涨净增 ÷ 共同样本 × 100", num=net, den=n, signed=True
    )
    views["breadth"] = dict(
        ready=True,
        keys=[
            *STATES,
            "net",
            "common2",
            "delta",
            "fixed2.0",
            "fixed2.1",
            "excluded2.0",
            "excluded2.1",
            "common5",
        ]
        + [key for key in facts if key.startswith(("fixed5.", "excluded5."))],
    )
    prior = facts["cash2.0"].raw
    diff = facts["cash2.1"].raw - prior
    facts.add("amount.diff", diff, "亿元", pair, scope, "本期成交额减上期", signed=True, den=n)
    facts.add(
        "amount.growth",
        100 * diff / prior if prior else None,
        "%",
        pair,
        scope,
        "成交额差额 ÷ 上期成交额",
        signed=True,
        den=n,
        reason="" if prior else "上期成交额为零",
    )
    direction = "同向" if diff * net > 0 else "反向" if diff * net < 0 else "持平"
    views["volume"] = dict(
        ready=True,
        direction=direction,
        keys=[
            "common2",
            "cash2.0",
            "cash2.1",
            "amount.diff",
            "amount.growth",
            "delta",
            "amount.median5",
            "ratio.median5",
            "amount.median20",
            "ratio.median20",
        ],
    )
    return views
