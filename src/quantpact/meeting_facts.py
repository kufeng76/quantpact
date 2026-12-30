"""Cutoff-bound aggregates. Check set arithmetic by an independent per-name recount."""
from collections import Counter
from decimal import Decimal
from fractions import Fraction

from .market_rules import rising


def count(days, end):
    dates = sorted(d for d in days if d <= end)[-20:]
    if not dates or dates[-1] != end:
        raise ValueError("请核对截止日")
    rows = [days[d] for d in dates]
    flags = [rising(r) for r in rows]
    facts = dict(dates=dates, quiet=False)
    today = rows[-1]
    if len(rows) >= 2:
        common = today.keys() & rows[-2].keys()
        a, b = (s & common for s in flags[-2:])
        facts["pair"] = dict(n=len(common), before=len(a), after=len(b), held=len(a & b),
                             entered=len(b-a), left=len(a-b), excluded=len(today.keys() ^ rows[-2].keys()))
        facts["quiet"] = bool(common) and a == b and not facts["pair"]["excluded"]
    if len(rows) >= 5:
        same = set.intersection(*(set(r) for r in rows[-5:]))
        daily = [len(s & same) for s in flags[-5:]]
        hist = Counter(sum(c in s for s in flags[-5:]) for c in same)
        facts["week"] = dict(n=len(same), daily=daily, bins=[hist[i] for i in range(6)])
    if len(rows) == 20:
        complete = set.intersection(*(set(r) for r in rows))
        above = {c for c in complete if 20*Decimal(today[c][0]) > sum(Decimal(r[c][0]) for r in rows)}
        up = len(above & flags[-1])
        flat = sum(Decimal(today[c][0]) == Decimal(today[c][1]) for c in above)
        facts["ma"] = dict(n=len(complete), missing=len(today)-len(complete), above=len(above),
                           up=up, flat=flat, down=len(above)-up-flat)
    if facts != recount(dates, rows):
        raise ValueError("逐股复核不一致，停稿")
    return facts


def recount(dates, rows):
    result = dict(dates=dates, quiet=False)
    n = len(rows)
    pairs = Counter()
    missing = 0
    daily = [0]*5
    bins = [0]*6
    trends = Counter()
    for name in rows[-1]:
        values = [r.get(name) for r in rows]
        diffs = [None if v is None else Decimal(v[0])-Decimal(v[1]) for v in values[-5:]]
        if n >= 2 and diffs[-2] is not None:
            pairs[diffs[-2] > 0, diffs[-1] > 0] += 1
        if n >= 5 and None not in diffs:
            wins = [int(d > 0) for d in diffs]
            bins[sum(wins)] += 1
            for i, v in enumerate(wins):
                daily[i] += v
        if n == 20:
            if None in values:
                missing += 1
            elif sum(Fraction(v[0]) - Fraction(values[-1][0]) for v in values[:-1]) < 0:
                trends["up" if diffs[-1] > 0 else "down" if diffs[-1] < 0 else "flat"] += 1
    if n >= 2:
        excluded = len(rows[-1])+len(rows[-2])-2*pairs.total()
        held, left, entered = pairs[1, 1], pairs[1, 0], pairs[0, 1]
        result["pair"] = dict(n=pairs.total(), before=held+left, after=held+entered,
                              held=held, entered=entered, left=left, excluded=excluded)
        result["quiet"] = bool(pairs.total()) and not (excluded or entered or left)
    if n >= 5:
        result["week"] = dict(n=sum(bins), daily=daily, bins=bins)
    if n == 20:
        result["ma"] = dict(n=len(rows[-1])-missing, missing=missing, above=trends.total(),
                            up=trends["up"], flat=trends["flat"], down=trends["down"])
    return result


def check_figures(facts, cards, archives):
    """Check actual plot slots, not just the upstream aggregate or its checksum."""
    pair = facts.get("pair", {})
    n, before, after = (pair.get(k) for k in ("n", "before", "after"))
    expected = {}
    if pair:
        totals = (facts["dates"][-2:], [before, after], "只")
        held = before - pair["left"]
        expected["turn"] = [(["新进", "留下", "退出"], [after-held, held, before-held], "只"), totals]
        if 0 < before < n:
            expected["rate"] = [(["上期涨", "上期未涨"], [100*held/before, 100*(after-held)/(n-before)], "%"), totals]
            expected["draw"] = [(["照抄名单", "抽签期望"], [held, after*before/n], "只"), totals]
    if "ma" in facts:
        ma = facts["ma"]
        expected["ma"] = [(["上涨", "平盘", "下跌"], [ma["up"], ma["flat"], ma["down"]], "只"),
                          (["站上", "未站上", "历史不齐"], [ma["above"], ma["n"]-ma["above"], ma["missing"]], "只")]
    if "week" in facts:
        week = facts["week"]
        expected["reach"] = [([f"{i} 次" for i in range(6)], week["bins"], "只"),
                             (facts["dates"][-5:], week["daily"], "只")]
    for item in archives:
        points = item["chart"]
        expected["history-"+item["ref"]] = [([p["label"] for p in points], [p["value"] for p in points], "次")]
    for key, card in cards.items():
        if card["suggest"] == "写":
            actual = [(p["labels"], p["values"], p["unit"]) for p in card["figures"]]
            if actual != expected.get(key):
                raise ValueError("图位、单位或数字与证据不符，停稿")
