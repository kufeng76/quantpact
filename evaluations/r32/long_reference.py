"""Separate stock-by-stock and independent lot accounting for the frozen G exercise.

No imports from the implementation. The only shared inputs are the canonical rows,
the agreed seed and Python's deterministic sampling primitive.
"""
from decimal import Decimal
from fractions import Fraction
from math import ceil, prod
from random import Random


def paths(rows):
    days = [d for d in rows if d["session"] == "open"]
    dates = [d["date"] for d in days]
    assets = list(zip(*(d["assets"] for d in days), strict=True))
    series = []
    for stock in assets:
        actions = []
        levels = []
        for b in stock:
            if b[6] != 1 or b[7]:
                actions.append((b[6], b[7]))
            if b[2] is None:
                levels.append(None)
                continue
            # Value a claim on one original share by folding actions backwards.
            value = b[2]
            for split, income in reversed(actions):
                value = value*split + income
            levels.append(value)
        series.append(levels)
    return dates, assets, series


def events(dates, assets, series):
    details = []
    for j, levels in enumerate(series):
        next_allowed = 0
        for i, anchor in enumerate(levels):
            past = levels[max(0, i-5):i]
            if (not assets[j][i][1] or anchor is None or len(past) < 5 or
                    None in past or anchor <= max(past)):
                continue
            later = levels[i+1:i+11]
            extra = i < next_allowed
            if not extra:
                next_allowed = i+11
            loss = back = None
            if None in later:
                state = "delisted" if assets[j][i+1+later.index(None)][0] == "exit" else "gap"
            elif len(later) != 10:
                state = "partial"
            else:
                loss = max(0, int(10000*(1-Fraction(min(later), anchor))))
                hits = [t for t, price in enumerate(later) if price < anchor]
                if not hits:
                    state = "no_drop"
                else:
                    back = next((t+1 for t in range(hits[0]+1, 10) if later[t] >= anchor), None)
                    state = "recovered" if back else "unrecovered"
            details.append((dates[i], j, extra, state, loss, back))
    details.sort()

    def summarize(items):
        results = [x[3] for x in items]
        losses = [x[4] for x in items if x[4] is not None]
        return dict(events=len(items), complete=len(losses), worst_bp=max(losses, default=None),
                    total_bp=sum(losses), recovered=results.count("recovered"),
                    unrecovered=results.count("unrecovered"), no_drop=results.count("no_drop"),
                    delisted=results.count("delisted"), gap=results.count("gap"), partial=results.count("partial"))
    return dict(all=summarize(details), separated=summarize([x for x in details if not x[2]])), details


def tickets(dates, assets, series):
    orders = []
    for i in range(5, len(dates), 10):
        gains = {}
        for j, path in enumerate(series):
            if assets[j][i][1] and None not in path[i-5:i+1]:
                gains[j] = Decimal(path[i]-path[i-5])/path[i-5]
        selected = sorted(gains, key=gains.get, reverse=True)[:3]
        other = Random(i+32).sample(sorted(gains), len(selected))
        orders.append((i, (selected, other)))
    return orders


def book(dates, assets, orders, side):
    # Expand each independent lot first, then merge the resulting cash flows.
    journal, carrying, pending = [], [], 0
    busy_until = {}
    for signal, groups in orders:
        entry = signal+1
        if entry == len(dates):
            pending = len(groups[side])
            continue
        for j in groups[side]:
            stock = assets[j]
            bar = stock[entry]
            if not bar[1] or not bar[4] or busy_until.get(j, -1) > entry:
                journal.append((dates[entry], j, "miss", 10, 0, 0))
                continue
            price = bar[3]+1
            journal.append((dates[entry], j, "buy", 10, price, ceil(Fraction(price, 100))))
            terminal = next((t for t in range(entry+1, len(dates)) if stock[t][0]=="exit" or
                             (t-entry >= 5 and stock[t][5])), len(dates))
            busy_until[j] = terminal

            def shares(t, stock=stock, entry=entry):
                return 10*prod(row[6] for row in stock[entry+1:t])

            for t in range(entry+1, min(len(dates), terminal+1)):
                b = stock[t]
                if b[6] != 1 or b[7]:
                    journal.append((dates[t], j, "action", shares(t), b[7], b[6]))
                if t >= entry+5 and t < terminal:
                    journal.append((dates[t], j, "wait", shares(t+1), 0, 0))
            if terminal == len(dates):
                mark = next(b[2] for b in reversed(stock) if b[2] is not None)
                carrying.append((shares(terminal)*mark, stock[-1][0]=="halt"))
            elif stock[terminal][0] == "exit":
                journal.append((dates[terminal], j, "exit", shares(terminal), stock[terminal][8], 0))
            else:
                qty, price = shares(terminal+1), stock[terminal][3]-1
                journal.append((dates[terminal], j, "sell", qty, price, ceil(Fraction(qty*price, 1000))))
    order = {(dates[i+1], j): k for i, groups in orders if i+1 < len(dates)
             for k, j in enumerate(groups[side])}

    def priority(row):
        when, j, kind = row[:3]
        if kind in ("buy", "miss"):
            return when, 1, order[when, j], 0
        return when, 0, j, int(kind != "action")
    journal.sort(key=priority)
    cash = 1_000_000
    counts = [r[2] for r in journal]
    for _, _, op, n, p, cost in journal:
        if op == "buy":
            cash -= n*p+cost
        elif op == "sell":
            cash += n*p-cost
        elif op in ("exit", "action"):
            cash += n*p
        if cash < 0:
            raise ValueError("fixed exercise would require borrowing")
    marked = sum(value for value, stale in carrying)
    trades = [r for r in journal if r[2] in ("buy", "sell")]
    return dict(initial=1_000_000, cash=cash, marked=marked, ending=cash+marked, held=len(carrying),
                stale=sum(stale for _, stale in carrying), pending=pending, fills=len(trades),
                fees=sum(r[5] for r in trades), slippage=sum(r[3] for r in trades),
                blocked_buy=counts.count("miss"), blocked_sell=counts.count("wait"),
                settlements=counts.count("exit"), dividends=sum(r[3]*r[4] for r in journal if r[2]=="action")), journal


def recalculate(rows):
    data = paths(rows)
    signals = tickets(*data)
    books, audit = {}, dict(signals=signals)
    for i, name in enumerate(("leaders", "random")):
        books[name], audit[name] = book(*data[:2], signals, i)
    return dict(events=events(*data), portfolio=(books, audit))
