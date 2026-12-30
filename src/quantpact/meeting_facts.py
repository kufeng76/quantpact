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
