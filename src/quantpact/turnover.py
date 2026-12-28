"""Same-member turnover changes. Only aggregates may leave this module."""

from decimal import Decimal
from .facts import Facts

from .turnover_rules import CUTS, amount, transition_totals


def tail(ranked, n, divisor, net, total):
    k = (n + divisor - 1) // divisor
    direction = 1 if net > 0 else -1
    i = min(k, len(ranked))
    while 0 < i < len(ranked) and ranked[i] == ranked[i - 1]:
        i += 1
    taken = sum(ranked[:i], Decimal(0))
    rest = net - direction * taken if net and i < n else None
    state = "na" if rest is None else "zero" if not rest else "reverse" if rest * net < 0 else "same"
    return dict(
        k=k,
        removed=i,
        boundary=ranked[i - 1] if i else None,
        short=i < k,
        taken=taken * direction if net else None,
        rest=rest,
        share=100 * taken / total if total and net else None,
        state=state,
    )


def turnover_pair(before: dict, after: dict) -> dict:
    if (
        not isinstance(before, dict)
        or not isinstance(after, dict)
        or not (codes := before.keys() & after.keys())
    ):
        raise ValueError("两期无可比数据")
    changes = {c: (amount(after[c]) - amount(before[c])) / 100000 for c in codes}
    return _summarize(changes)


def _history_pairs(days, dates):
    """Reuse the shared day's validated decimals, never its prior membership."""
    prior = {}
    for a, b in zip(dates, dates[1:]):
        left, right = days[a], days[b]
        codes = left.keys() & right.keys()
        if not codes:
            prior = {}
            yield a, b, None
            continue
        current = {}
        changes = {}
        for c in codes:
            value = current[c] = amount(right[c])
            before = prior[c] if c in prior else amount(left[c])
            changes[c] = (value - before) / 100000
        prior = current
        yield a, b, _summarize(changes)


def _summarize(changes):
    pos = [x for x in changes.values() if x > 0]
    neg = [-x for x in changes.values() if x < 0]
    p, m = sum(pos, Decimal(0)), sum(neg, Decimal(0))
    net = p - m
    ranked = sorted(pos if net > 0 else neg if net < 0 else [], reverse=True)
    n = len(changes)
    return dict(
        changes=changes,
        net=net,
        p=p,
        m=m,
        n=n,
        up=len(pos),
        down=len(neg),
        flat=n - len(pos) - len(neg),
        tails=[tail(ranked, n, d, net, p if net > 0 else m) for _, d, _ in CUTS],
    )


def add_turnover(facts: Facts, pair: dict) -> dict:
    if (
        facts["amount.diff"].raw != pair["net"]
        or facts["common2"].raw != pair["n"]
        or any(facts["cash." + key].raw != pair[key] for key in ("up", "down", "flat"))
    ):
        raise ValueError("成交拆分与既有口径不一致")
    dates = facts.dates[-2:]
    n = pair["n"]
    keys = [
        "common2",
        "amount.diff",
        "cash.up",
        "cash.down",
        "cash.flat",
        "cash.share",
        "cash.median",
        "delta",
    ]

    def add(key, value, unit, scope, formula, **kwargs):
        facts.add(key, value, unit, dates, scope, formula, **kwargs)
        keys.append(key)

    for metric, label in (("p", "增加额合计"), ("m", "减少额绝对值合计")):
        add("flow." + metric, pair[metric], "亿元", "共同样本", label, den=n)
    rows = []
    direction = "增额" if pair["net"] > 0 else "减额" if pair["net"] < 0 else "无净变化"
    for (code, _, label), t in zip(CUTS, pair["tails"]):
        scope = f"同向{direction}前 {label}（按共同样本向上取整，并列全取）"
        prefix = "tail." + code + "."
        absent = "净额为零，不指定方向" if not pair["net"] else ""
        add(prefix + "k", t["k"], "只", scope, "预设家数", den=n, digits=0)
        add(prefix + "removed", t["removed"], "只", scope, "实际剔除", den=n, digits=0, reason=absent)
        add(prefix + "taken", t["taken"], "亿元", scope, "剔除部分净变化", signed=True, reason=absent)
        add(prefix + "share", t["share"], "%", scope, "占全部" + direction + "的比例", reason=absent)
        add(
            prefix + "rest",
            t["rest"],
            "亿元",
            scope,
            "其余样本净变化",
            den=n - t["removed"],
            signed=True,
            reason=absent or ("无剩余样本" if t["removed"] == n else ""),
        )
        rows.append(dict(code=code, label=label, state=t["state"], short=t["short"] and not absent))
    return dict(keys=keys, tails=rows, direction=direction, reason="", ready=True)


def pattern(pair, cells):
    peak = max(abs(g["net"]) for g in cells.values())
    return dict(
        direction=(pair["net"] > 0) - (pair["net"] < 0),
        states=[t["state"] for t in pair["tails"]],
        leaders=[k for k, g in cells.items() if peak and abs(g["net"]) == peak],
    )


def turnover_context(data: dict, day: str, facts: Facts, cross=None) -> dict:
    from .cross_section import checked_split, add_cross, signature
    from .lenses import STATES

    if (data["digest"], day) != (facts.digest, facts.day):
        raise ValueError("成交批次或日期不匹配")
    dates = facts.dates
    days = data["days"]
    if not facts["common2"].raw:
        return dict(ready=False, reason="缺少两期共同样本", keys=[], prior=[])
    left, right = (days[d] for d in dates[-2:])
    pair = turnover_pair(left, right)
    out = add_turnover(facts, pair)
    if cross is not None:
        split, cells, boards = checked_split(left, right, pair)
    else:
        cells, boards = transition_totals(pair, left, right)
    if any(facts["money." + k].raw != v for k, v in boards.items()):
        raise ValueError("板块金额与逐只结果不符")
    keys = out["keys"]
    for key, group in cells.items():
        n = sum(group[v] for v in ("up", "down", "flat"))
        if facts[key].raw != n:
            raise ValueError("交叉分组不一致")
        keys.append(key)
        for field, label in (("up", "增加"), ("down", "减少"), ("flat", "持平"), ("net", "净变化")):
            k = "cell." + key + "." + field
            money = field == "net"
            facts.add(
                k,
                group[field],
                "亿元" if money else "只",
                dates[-2:],
                STATES[key],
                "成交额" + label,
                den=n,
                digits=2 if money else 0,
                signed=money,
            )
            keys.append(k)
    for field in ("up", "down", "flat", "net"):
        if sum(g[field] for g in cells.values()) != pair[field]:
            raise ValueError("交叉汇总不一致")
    if cross is not None:
        cross.update(add_cross(facts, split), prior=[])
    out.update(cells=list(cells), pattern=pattern(pair, cells), history={}, prior=[])
    records = []
    window = dates[-22:-1]
    for a, b, prev in _history_pairs(days, window):
        if prev is None:
            records.append(None)
            continue
        state = prev["tails"][1]["state"]
        records.append((prev["net"], state))
        if b in dates[-6:-1]:
            if cross is not None:
                split, groups, _ = checked_split(days[a], days[b], prev)
                cross["prior"].append(dict(day=b, signature=signature(split)))
            else:
                groups, _ = transition_totals(prev, days[a], days[b])
            out["prior"].append(dict(day=b, pattern=pattern(prev, groups)))
    for w in (5, 20):
        seq = records[-w:]
        valid = [r[1] for r in seq if r and pair["net"] * r[0] > 0 and r[1] != "na"]
        n = len(valid)
        hit = valid.count("reverse")
        reason = (
            "当前净额为零"
            if not pair["net"]
            else "历史窗口不足或不完整"
            if len(seq) < w or None in seq
            else "同方向有效窗口少于三个"
            if n < 3
            else ""
        )
        key = f"tail.history{w}"
        scope = f"此前 {w} 个变化窗口，不含本期"
        facts.add(key + ".count", n, "期", dates[-w - 2 : -1], scope, "同方向可比期数", digits=0)
        facts.add(
            key,
            Decimal(100 * hit) / n if not reason else None,
            "%",
            dates[-w - 2 : -1],
            scope,
            "同方向剔除前 1% 后反向的频次",
            num=hit if not reason else None,
            den=n,
            reason=reason,
        )
        keys.extend([key + ".count", key])
        out["history"][w] = key
    return out
