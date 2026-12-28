"""Independent recount from the original rows. No primary aggregates or R28 result tables."""
from decimal import Decimal, localcontext
from fractions import Fraction
from math import ceil

from .daily_measures import Book, dated, window
from .daily_types import IssueKey, Topic


class Independent(dict):
    """In-process origin marker for the evidence binder."""


def _percentage(up, n):
    if not n:
        return None
    with localcontext() as ctx:
        ctx.prec = 48
        return Decimal(up).scaleb(2) / n


def _read(days, dates):
    out = {}
    for d in dates:
        rows = days[d]
        not_up = sum(Decimal(p) <= Decimal(r) for p, r, _ in rows.values())
        value = sum(Decimal(t) for _, _, t in rows.values())
        out[d] = len(rows)-not_up, len(rows), value.scaleb(-5)
    return out


def _compare(left, right):
    # Compare two breadth ratios without computing either decimal percentage.
    x = right[0]*left[1] - left[0]*right[1]
    return (x > 0) - (x < 0)


def _volume_check(book, days, dates):
    full = _read(days, dates)
    book.daily(full, volume=True)
    ups, flats, changed, comparable = 0, 0, 0, 0
    divergences, opposite, common_cases = [], [], []
    next_moves = {-1: 0, 0: 0, 1: 0}
    for i in range(1, len(dates)):
        a, b = dates[i-1:i+1]
        left, right = days[a], days[b]
        delta = _compare(full[a], full[b])
        if full[a][-1] < full[b][-1]:
            if delta < 0:
                divergences.append(b)
                if i < len(dates)-1:
                    next_moves[_compare(full[b], full[dates[i+1]])] += 1
            elif delta == 0:
                flats += 1
            else:
                ups += 1
        out = sum(c not in right for c in left)
        added = sum(c not in left for c in right)
        changed += out == added and out > 0
        n = len(left) - out
        book.membership(b, a, n, added, out)
        if n == 0:
            continue
        comparable += 1
        prior = current = 0
        before = after = Decimal(0)
        for c, (p, r, t) in left.items():
            if c not in right:
                continue
            q, s, u = right[c]
            prior += Decimal(p) > Decimal(r)
            current += Decimal(q) > Decimal(s)
            before += Decimal(t)
            after += Decimal(u)
        book.common_pair(a, b, n, prior, current, before.scaleb(-5), after.scaleb(-5))
        if (delta > 0 and prior > current) or (delta < 0 and prior < current):
            opposite.append(b)
        if before < after and prior > current:
            common_cases.append(b)
    if len(dates) < 2 or not n or full[a][-1] >= full[b][-1]:
        return False
    book.follow(dates[0], len(divergences), sum(next_moves.values()), next_moves[1],
                next_moves[-1], next_moves[0], "逐日放量且上涨面收窄")
    book.cases(dates[0], divergences, "逐日放量但上涨面收窄")
    book.volume(dates[0], len(dates)-1, comparable, changed, opposite, common_cases, ups, flats)
    return True


def _cash_check(book, days, dates):
    series, reversals = [], []
    for i in range(1, len(dates)):
        a, b = dates[i-1:i+1]
        left, right = days[a], days[b]
        diff = [Decimal(r[2])-Decimal(left[c][2]) for c, r in right.items() if c in left]
        n = len(diff)
        key = dated("common_net", b, book.end)
        if not n:
            series.append(book.add(key, None, "亿元", "两期无交集", b, a))
            continue
        net = sum(diff)
        series.append(book.add(key, net.scaleb(-5), "亿元", "共同样本净变化", b, a))
        direction = (net > 0) - (net < 0)
        candidates = sorted(x*direction for x in diff if x*direction > 0)
        if not candidates:
            continue
        cuts = []
        for per_mille in (5, 10, 20):
            k = ceil(Fraction(per_mille*n, 1000))
            boundary = candidates[-min(k, len(candidates))]
            remaining = [x for x in diff if direction*x < boundary]
            rest = sum(remaining).scaleb(-5) if remaining else None
            cuts.append((k, n-len(remaining), rest, len(candidates) < k))
            if per_mille == 10 and rest is not None and rest*direction < 0:
                reversals.append(b)
        if b == book.end:
            if not any(Decimal(left[c][2]) for c in right if c in left) or cuts[-1][2] is None:
                return False
            book.membership(b, a, n, len(right.keys()-left.keys()), len(left.keys()-right.keys()))
            book.turnover(a, n, cuts, dates[0], reversals)
            book.line("historical_net", "逐对共同样本净变化", series)
            return True
    return False


def _ma_check(book, days):
    dates = list(days)
    histories, different = {}, []
    for i in range(len(days)-19):
        window = dates[i:i+20]
        d = window[-1]
        rows = days[d]
        names = set.intersection(*(set(days[k]) for k in window))
        below = 0
        for c in names:
            price = Decimal(rows[c][0])
            below += sum(Decimal(days[k][c][0])-price for k in window[:-1]) >= 0
        incomplete = len(rows.keys() - names)
        above = len(names)-below
        histories[d] = window[0], above, len(names), below, incomplete, len(rows)
        advances = sum(Decimal(p) > Decimal(r) for p, r, _ in rows.values())
        if names and (above > below) != (advances > len(rows)-advances):
            different.append(d)
    if not histories or not names or (book.topic.recipe == "indicator_explainer" and not incomplete):
        return False
    book.daily(_read(days, dates[-20:]))
    book.ma(histories, different)
    return True


def _board_check(book, days, dates):
    def rank(values):
        output, previous = [], None
        for k in sorted(sorted(values), key=lambda k: values[k][0], reverse=True):
            score, total, count = values[k]
            if score != previous:
                place = len(output)+1
            output.append((k, score, total, count, place))
            previous = score
        return output

    spreads, different = {}, []
    for d in reversed(dates):
        groups = {}
        for code, (p, r, _) in days[d].items():
            if code[:3] in ("300", "301"):
                label = "创业板"
            elif code[:3] == "688":
                label = "科创板"
            elif code.endswith(".SZ"):
                label = "深市主板"
            else:
                label = "沪市主板"
            groups.setdefault(label, []).append(Fraction(Decimal(p)-Decimal(r))/Fraction(r))
        if d == book.end:
            if len(groups) < 2:
                return False
            target = set(groups)
        elif groups.keys() != target:
            continue
        returns, ups = {}, {}
        for name, changes in groups.items():
            n = len(changes)
            up = sum(x > 0 for x in changes)
            total = 100 * sum(changes)
            returns[name] = total/n, sum(changes), n
            ups[name] = Fraction(100*up, n), up, n
        ordered, breadth = rank(returns), rank(ups)
        if d == book.end:
            first, second = ordered, breadth
        spreads[d] = ordered[0][1] - ordered[-1][1]
        if {k for k, *_, r in ordered if r == 1} != {k for k, *_, r in breadth if r == 1}:
            different.append(d)
    book.boards(first, second, dict(sorted(spreads.items())), different[::-1])
    return True


def _streak_check(book, days, dates, empty):
    if len(dates) < 3:
        return False
    prior, end = dates[-2:]
    recent = [r for c, r in days[end].items() if c in days[prior]]
    if not recent:
        return False
    daily = _read(days, dates)
    book.daily(daily)
    active = {d for d, (u, n, _) in daily.items() if u > n-u}
    separated = {b for a, b in zip(dates, dates[1:]) if any(a < e < b for e in empty)}
    count = 0
    for d in reversed(dates):
        if d not in active:
            break
        count += 1
        if d in separated:
            break
    replaced, failures, follow = 0, [], []
    for a, b in zip(dates, dates[1:]):
        replaced += len(days[a]) == len(days[b]) and any(c not in days[b] for c in days[a])
        if a in active and b not in separated:
            follow.append(_compare(daily[a], daily[b]))
            if b not in active:
                failures.append(a)
    book.follow(dates[0], len(active), len(follow), follow.count(1), follow.count(-1),
                follow.count(0), "严格过半")
    book.membership(end, prior, len(recent), len(days[end])-len(recent), len(days[prior])-len(recent))
    sample = sorted(Fraction(u, n)*100 for u, n, _ in daily.values())
    cut = len(sample)//2
    mid = (sample[cut] + sample[-1-cut])/2
    def half(period):
        return period[0], period[-1], len(active.intersection(period)), len(period)

    book.streak(dates[0], count, dates[len(sample)-count] if count else None, len(separated), replaced,
                half(dates[:cut]), half(dates[cut:]), (sample[0], mid, sample[-1]),
                (sum(Decimal(p) > Decimal(r) for p, r, _ in recent), len(recent)), failures)
    return True


def _cross_check(book, days):
    dates = sorted(days)
    last = days[dates[-1]]
    if book.topic.recipe in ("ma20_breadth", "indicator_explainer"):
        groups = dict(above=0, below=0, missing=0)
        for c, (p,r,_) in last.items():
            price = Decimal(p)
            if price <= Decimal(r):
                continue
            previous = [Decimal(days[d][c][0])-price for d in dates[-20:-1] if c in days[d]]
            key = "missing" if len(previous) != 19 else "above" if sum(previous)<0 else "below"
            groups[key] += 1
        book.joint(groups)
        return
    if book.topic.recipe == "board_rank":
        book.joint(dict(flat=len(last)-sum(Decimal(p) != Decimal(r) for p,r,_ in last.values())))
    if len(dates) < 2:
        return
    changes = []
    groups = dict(size=0, gain=0, loss=0, both=0)
    for c, (p,r,t) in days[dates[-2]].items():
        if c not in last:
            continue
        groups["size"] += 1
        before = Decimal(p) > Decimal(r)
        after = Decimal(last[c][0]) > Decimal(last[c][1])
        if before or after:
            groups["both" if before and after else "loss" if before else "gain"] += 1
        changes.append((Decimal(last[c][2])-Decimal(t), after))
    if book.topic.recipe == "turnover_concentration":
        sign = 1 if sum(x for x,_ in changes) > 0 else -1
        ranked = sorted(x*sign for x,_ in changes if x*sign > 0)
        minimum = ranked[-min(ceil(Fraction(len(changes),100)), len(ranked))]
        groups["cut_up"] = sum(up for x,up in changes if x*sign >= minimum)
    book.joint(groups, dates[-2])


def recheck(issue: IssueKey, topic: Topic, rows: dict, *, study=False) -> Independent:
    book = Book(issue, topic, _percentage)
    if not book.supported:
        return Independent(book.finish(False))
    days, empty = window(issue, rows)
    dates = sorted(days)
    with localcontext() as ctx:
        ctx.prec = 180
        if topic.recipe == "breadth_streak":
            ready = _streak_check(book, days, dates, empty)
        elif topic.recipe in ("ma20_breadth", "indicator_explainer"):
            ready = _ma_check(book, days)
        else:
            checker = {"board_rank": _board_check, "volume_breadth": _volume_check,
                       "turnover_concentration": _cash_check}[topic.recipe]
            ready = checker(book, days, dates[-20:])
        if study and ready:
            _cross_check(book, days)
        return Independent(book.finish(ready))
