"""Independent lenses on follow-through, breadth contribution and turnover dispersion."""

from collections import defaultdict
from decimal import Decimal
from statistics import median

from .market_rules import rising


def _gap(left_num, left_den, right_num, right_den):
    # Cross-multiply the observed counts, then do exactly one decimal division.
    return Decimal(100 * (left_num * right_den - right_num * left_den)) / (left_den * right_den)


def sign(x):
    return (x > 0) - (x < 0)


def changes(a, b, up_a, up_b):
    from .market_rules import board

    counts = defaultdict(int)
    net = defaultdict(int)
    cash = defaultdict(Decimal)
    diffs = []
    for code in sorted(a.keys() & b.keys()):
        name = board(code)
        counts[name] += 1
        net[name] += (code in up_b) - (code in up_a)
        diff = (Decimal(b[code][2]) - Decimal(a[code][2])) / 100000
        cash[name] += diff
        diffs.append(diff)
    return dict(counts=dict(counts), net=dict(net), cash=dict(cash), diffs=diffs)


def signature(stats, rate, baseline):
    net = stats["net"]
    diffs = stats["diffs"]
    if not diffs:
        return {}
    lead = max(map(abs, net.values()))
    names = sorted(k for k in net if abs(net[k]) == lead)
    balance = int(sum(x > 0 for x in diffs) * 2 > len(diffs)) - int(
        sum(x < 0 for x in diffs) * 2 > len(diffs)
    )
    internal = {k: abs(Decimal(net[k]) / stats["counts"][k]) for k in net}
    peak = max(internal.values())
    result = {
        "inside": tuple(sorted(k for k in net if internal[k] == peak)),
        "board": (sign(sum(net.values())), tuple((k, sign(net[k])) for k in names)),
        "volume": (sign(sum(diffs)), sign(balance), sign(sum(net.values()))),
    }
    if rate is not None:
        result["breadth"] = (sign(rate - 50), sign(rate - baseline) if baseline is not None else None)
    return result


def analyze_depth(data, day, facts, *, advances=None):
    if (data["digest"], day) != (facts.digest, facts.day):
        raise ValueError("批次或日期不匹配")
    dates = facts.dates
    days = data["days"]
    out = {k: dict(ready=False, reason="缺少可比样本", keys=[]) for k in ("breadth", "board", "volume")}
    out["prior"] = []
    if not facts["common2"].raw:
        return out
    # Only prior, completed three-observation windows enter the median.
    up = advances if advances is not None else {d: rising(days[d]) for d in dates}
    rates = {}
    for a, b, c in zip(dates, dates[1:], dates[2:]):
        cohort = (up[b] - up[a]) & days[a].keys() & days[c].keys()
        rates[c] = Decimal(100 * len(cohort & up[c])) / len(cohort) if cohort else None

    def history(end, n):
        vals = [rates.get(d) for d in dates[max(0, end - n) : end]]
        return median(vals) if len(vals) == n and None not in vals else None

    for i in range(max(1, len(dates) - 6), len(dates)):
        a, b = dates[i - 1 : i + 1]
        stats = changes(days[a], days[b], up[a], up[b])
        sig = signature(stats, rates.get(b), history(i, 5))
        if b != day:
            out["prior"].append(dict(day=b, signature=sig))
    out["signature"] = sig
    pair = dates[-2:]
    n = int(facts["common2"].raw)
    net = stats["net"]
    names = sorted(net, key=lambda name: (-abs(net[name]), name))
    if sum(net.values()) != facts["net"].raw or sum(stats["cash"].values()) != facts["amount.diff"].raw:
        raise ValueError("贡献拆解与共同样本不符")
    for name in names:
        count = stats["counts"][name]
        value = net[name]
        facts.add("net." + name, value, "只", pair, name, "上涨净增", den=count, digits=0, signed=True)
        for prefix, base, formula in (
            ("impact.", n, "净增 ÷ 全体共同样本 × 100"),
            ("internal.", count, "净增 ÷ 板块共同样本 × 100"),
        ):
            facts.add(
                prefix + name,
                Decimal(100 * value) / base,
                "个百分点",
                pair,
                name,
                formula,
                num=value,
                den=base,
                signed=True,
            )
        facts.add(
            "money." + name,
            stats["cash"][name],
            "亿元",
            pair,
            name,
            "共同样本成交额变化",
            den=count,
            signed=True,
        )
    out["board"] = dict(
        ready=len(names) >= 2,
        reason="至少需要两个可比板块" if len(names) < 2 else "",
        names=names,
        leaders=[x for x in names if abs(net[x]) == abs(net[names[0]])],
        keys=["net", "common2", "delta"]
        + [p + k for k in names for p in ("net.", "impact.", "internal.")],
    )
    diff = stats["diffs"]
    for key, label, direction in (("up", "增加", 1), ("down", "减少", -1), ("flat", "持平", 0)):
        value = sum(sign(v) == direction for v in diff)
        facts.add("cash." + key, value, "只", pair, "共同样本", "成交额" + label, den=n, digits=0)
    more = int(facts["cash.up"].raw)
    facts.add(
        "cash.share",
        Decimal(100 * more) / n,
        "%",
        pair,
        "共同样本",
        "成交额增加家数 ÷ 共同样本",
        num=more,
        den=n,
    )
    facts.add(
        "cash.median",
        median(diff),
        "亿元",
        pair,
        "共同样本",
        "个股成交额变化中位数",
        den=n,
        signed=True,
        digits=4,
    )
    out["volume"] = dict(
        ready=True,
        names=sorted(names, key=lambda k: (-abs(stats["cash"][k]), k)),
        divergent=sig["volume"][0] * sig["volume"][1] < 0,
        keys=[
            "common2",
            "amount.diff",
            "delta",
            "cash.up",
            "cash.down",
            "cash.flat",
            "cash.share",
            "cash.median",
        ]
        + ["money." + x for x in names],
    )
    if len(dates) < 3:
        out["breadth"]["reason"] = "不足三个观测日"
        return out
    for window in (5, 20):
        value = history(len(dates) - 1, window)
        facts.add(
            "prior" + str(window),
            value,
            "%",
            dates[-(window + 3) : -1],
            "前期新转涨",
            f"此前{window}个三期窗口续涨比例中位数，不含当前",
            reason="" if value is not None else f"此前{window}个窗口不足或含无效分母",
        )
    previous = rates.get(dates[-2])
    facts.add(
        "cohort.previous",
        previous,
        "%",
        dates[-4:-1],
        "上一窗口新转涨组",
        "上个三期窗口续涨率",
        reason="" if previous is not None else "缺少上一完整窗口",
    )
    last_gap = None
    if previous is not None and len(dates) >= 4:
        a, b, c = dates[-4:-1]
        held_previous = up[a] & up[b] & days[c].keys()
        if held_previous:
            new_previous = (up[b] - up[a]) & days[a].keys() & days[c].keys()
            last_gap = _gap(
                len(new_previous & up[c]), len(new_previous), len(held_previous & up[c]), len(held_previous)
            )
    facts.add(
        "previous.gap",
        last_gap,
        "个百分点",
        dates[-4:-1],
        "前一窗口",
        "新转涨与连续上涨两组续涨率差",
        signed=True,
        reason="缺少可比上期分组" if last_gap is None else "",
    )
    x, y = (facts["cohort." + k + ".rate"] for k in ("new", "held"))
    ready = x.raw is not None and y.raw is not None
    facts.add(
        "cohort.gap",
        _gap(x.numerator, x.denominator, y.numerator, y.denominator) if ready else None,
        "个百分点",
        dates[-3:],
        "可观察组",
        "新转涨续涨率减连续上涨续涨率",
        reason="" if ready else "至少一组没有有效分母",
        signed=True,
    )
    uncertain = False
    if ready:
        lo = facts["cohort.new.low"].raw - facts["cohort.held.high"].raw
        hi = facts["cohort.new.high"].raw - facts["cohort.held.low"].raw
        uncertain = lo <= 0 <= hi and lo != hi
    out["breadth"] = dict(
        ready=ready,
        reason=facts["cohort.gap"].reason,
        uncertain=uncertain,
        keys=[k for k in facts if k.startswith("cohort.")] + ["prior5", "prior20"],
    )
    return out
