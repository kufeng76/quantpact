"""Local standard recipes. Only research() opens published data on behalf of the controller.

The low-level functions take a complete already authorized batch. A report is a
candidate for binding, never an Evidence or an authorization to show its contents.
"""
from datetime import datetime, timezone
from decimal import Decimal, localcontext
from fractions import Fraction
import json
from statistics import median

from . import market_boards, market_revisions, market_store
from .daily_measures import Book, dated, window
from .daily_policy import allowed
from .daily_topics import TopicSnapshot
from .daily_types import IssueKey, Topic
from .facts import aggregate, common
from .market_rules import board
from .turnover import turnover_pair


class Primary(dict):
    """In-process origin marker. Lost on serialization, by design."""


def research(snapshot: TopicSnapshot, topic: Topic, *, study=False):
    """One trusted local operation. Bind both returned reports before using any facts."""
    from .daily_check import recheck

    issue = snapshot.issue
    root = snapshot.market_root

    def authorize():
        if not allowed(snapshot.policy, "local_research", issue, datetime.now(timezone.utc)):
            raise PermissionError("缺少本机研究许可")

    def check_revision():
        revision = market_revisions.latest_event(root, data)
        if revision and revision.get("missing"):
            raise ValueError("缺少修订依据")

    authorize()
    if issue.edition == "daily":
        if snapshot.calendar != "open" or issue.as_of != issue.issue_day:
            raise ValueError("交易日未经确认")
    elif snapshot.calendar != "closed" or not snapshot.weekends or issue.as_of >= issue.issue_day:
        raise ValueError("休市栏目未经确认")
    if issue.edition == "explain" and topic.recipe != "indicator_explainer":
        raise ValueError("解释栏目题型不符")
    locked = market_store.load_verified(root)
    if not locked:
        raise ValueError("无已发布批次")
    data, raw = locked
    check_revision()
    primary = compute(issue, topic, data, study=study)
    authorize()
    independent = recheck(issue, topic, json.loads(raw), study=study)
    check_revision()
    market_store.require_same_source(root, raw)
    authorize()
    return primary, independent


def _daily(days, dates):
    out = {}
    for d in dates:
        up, amount = aggregate(days[d], days[d])
        out[d] = up, len(days[d]), amount
    return out


def _volume(book, days, dates):
    daily = _daily(days, dates)
    book.daily(daily, volume=True)
    shares = [Fraction(u, n) for u, n, _ in daily.values()]
    opposite, events, common_events = [], [], []
    comparable = switched = widened = tied = 0
    for i, (a, b) in enumerate(zip(dates, dates[1:]), 1):
        move = shares[i] - shares[i-1]
        if daily[b][2] > daily[a][2]:
            widened += move > 0
            tied += move == 0
            if move < 0:
                events.append(i)
        codes = common([a, b], days)
        n = len(codes)
        book.membership(b, a, n, len(days[b]) - n, len(days[a]) - n)
        switched += daily[b][1] == daily[a][1] > n
        if not n:
            continue
        comparable += 1
        prev, before = aggregate(days[a], codes)
        now, after = aggregate(days[b], codes)
        book.common_pair(a, b, n, prev, now, before, after)
        if (now - prev) * move < 0:
            opposite.append(b)
        if now < prev and after > before:
            common_events.append(b)
    if "common_up_share" not in book.facts or daily[dates[-1]][2] <= daily[dates[-2]][2]:
        return False
    follow = [shares[i+1] - shares[i] for i in events if i+1 < len(dates)]
    book.follow(dates[0], len(events), len(follow), sum(v > 0 for v in follow),
                sum(v < 0 for v in follow), follow.count(0), "逐日放量且上涨面收窄")
    book.cases(dates[0], [dates[i] for i in events], "逐日放量但上涨面收窄")
    book.volume(dates[0], len(dates)-1, comparable, switched, opposite, common_events, widened, tied)
    return True


def _turnover(book, days, dates):
    ids, reversed_dates = [], []
    for a, b in zip(dates, dates[1:]):
        left, right = days[a], days[b]
        codes = common([a, b], days)
        if not codes:
            ids.append(book.add(dated("common_net", b, book.end), None, "亿元", "两期无交集", b, a))
            continue
        pair = turnover_pair(left, right)
        ids.append(book.add(dated("common_net", b, book.end), pair["net"], "亿元", "共同样本净变化", b, a))
        if pair["tails"][1]["state"] == "reverse":
            reversed_dates.append(b)
        if b == book.end:
            tails = [(t["k"], t["removed"], t["rest"], t["short"]) for t in pair["tails"]]
            if not aggregate(left, codes)[1] or any(t[2] is None for t in tails):
                return False
            book.membership(b, a, len(codes), len(right)-len(codes), len(left)-len(codes))
            book.turnover(a, len(codes), tails, dates[0], reversed_dates)
            book.line("historical_net", "逐对共同样本净变化", ids)
            return True
    return False


def _ma(book, days):
    dates = list(days)
    if len(dates) < 20:
        return False
    daily = _daily(days, dates[-20:])
    records, contrasts = {}, []
    totals, counts = {}, {}
    for i, day in enumerate(dates):
        for c, row in days[day].items():
            counts[c] = counts.get(c, 0) + 1
            totals[c] = totals.get(c, 0) + Decimal(row[0])
        if i >= 20:
            for c, row in days[dates[i-20]].items():
                counts[c] -= 1
                totals[c] -= Decimal(row[0])
        if i < 19:
            continue
        members = [c for c in days[day] if counts[c] == 20]
        n = len(members)
        above = sum(Decimal(days[day][c][0])*20 > totals[c] for c in members)
        up, total, _ = daily[day]
        records[day] = dates[i-19], above, n, n-above, total-n, total
        if n and (above*2 > n) != (up*2 > total):
            contrasts.append(day)
    if not n or (book.topic.recipe == "indicator_explainer" and n == total):
        return False
    book.daily(daily)
    book.ma(records, contrasts)
    return True


def _boards(book, days, dates):
    scores = {}
    for day in dates:
        groups, totals = {}, {}
        for c, (p, r, _) in days[day].items():
            label = board(c)
            move = (Fraction(p) / Fraction(r) - 1) * 100
            market_boards.add(groups, label, Decimal(p) - Decimal(r))
            totals[label] = totals.get(label, 0) + move
        scores[day] = {k: (totals[k] / g["n"], Fraction(100*g["up"], g["n"]),
                           totals[k]/100, g["up"], g["n"]) for k, g in groups.items()}
    current = scores[book.end]
    if len(current) < 2:
        return False

    def order(idx):
        ordered = sorted(current, key=lambda k: (-current[k][idx], k))
        return [(k, current[k][idx], current[k][idx+2], current[k][-1],
                 1 + sum(v[idx] > current[k][idx] for v in current.values())) for k in ordered]

    spreads, different = {}, []
    for d, values in scores.items():
        if values.keys() != current.keys():
            continue
        returns, breadth, *_ = zip(*values.values())
        spreads[d] = max(returns) - min(returns)
        if any((v[0] == max(returns)) != (v[1] == max(breadth)) for v in values.values()):
            different.append(d)
    book.boards(order(0), order(1), spreads, different)
    return True


def _streak(book, days, dates, empty):
    if len(dates) < 3 or not (codes := common(dates[-2:], days)):
        return False
    daily = _daily(days, dates)
    book.daily(daily)
    shares = [Fraction(u, n) for u, n, _ in daily.values()]
    flags = [s > Fraction(1, 2) for s in shares]
    length = 0
    changes, failures = [], []
    gaps = replacements = 0
    for i, d in enumerate(dates):
        if i:
            a = dates[i-1]
            replacements += len(days[a]) == len(days[d]) and days[a].keys() != days[d].keys()
            if any(a < g < d for g in empty):
                gaps += 1
                length = 0
            elif flags[i-1]:
                changes.append(shares[i] - shares[i-1])
                if not flags[i]:
                    failures.append(a)
        length = length+1 if flags[i] else 0
    a, b = dates[-2:]
    n = len(codes)
    book.membership(b, a, n, len(days[b])-n, len(days[a])-n)
    book.follow(dates[0], sum(flags), len(changes), sum(x > 0 for x in changes),
                sum(x < 0 for x in changes), changes.count(0), "严格过半")
    mid = len(dates)//2
    book.streak(dates[0], length, dates[-length] if length else None, gaps, replacements,
                (dates[0], dates[mid-1], sum(flags[:mid]), mid),
                (dates[mid], b, sum(flags[mid:]), len(flags)-mid),
                (100*min(shares), 100*median(shares), 100*max(shares)),
                (aggregate(days[b], codes)[0], n), failures)
    return True


def _cross(book, days):
    dates = list(days)
    today = days[dates[-1]]
    up = {c for c, (p,r,_) in today.items() if Decimal(p) > Decimal(r)}
    if book.topic.recipe in ("ma20_breadth", "indicator_explainer"):
        eligible = up.intersection(*(days[d] for d in dates[-20:]))
        above = sum(20*Decimal(today[c][0]) > sum(Decimal(days[d][c][0]) for d in dates[-20:])
                    for c in eligible)
        book.joint(dict(above=above, below=len(eligible)-above, missing=len(up-eligible)))
        return
    if book.topic.recipe == "board_rank":
        book.joint(dict(flat=sum(Decimal(p) == Decimal(r) for p,r,_ in today.values())))
    if len(dates) < 2:
        return
    previous = days[dates[-2]]
    common = previous.keys() & today.keys()
    first = {c for c in common if Decimal(previous[c][0]) > Decimal(previous[c][1])}
    last = up & common
    counts = dict(both=len(first & last), gain=len(last-first), loss=len(first-last), size=len(common))
    if book.topic.recipe == "turnover_concentration":
        pair = turnover_pair(previous, today)
        sign = 1 if pair["net"] > 0 else -1
        counts["cut_up"] = sum(pair["changes"][c]*sign >= pair["tails"][1]["boundary"] for c in last)
    book.joint(counts, dates[-2])


def compute(issue: IssueKey, topic: Topic, snapshot: dict, *, study=False) -> Primary:
    book = Book(issue, topic, lambda up, n: Fraction(100*up, n) if n else None)
    if not book.supported:
        return Primary(book.finish(False))
    days, empty = window(issue, snapshot)
    dates = list(days)[-20:]
    with localcontext() as ctx:
        ctx.prec = 180
        match topic.recipe:
            case "volume_breadth":
                ok = _volume(book, days, dates)
            case "turnover_concentration":
                ok = _turnover(book, days, dates)
            case "board_rank":
                ok = _boards(book, days, dates)
            case "ma20_breadth" | "indicator_explainer":
                ok = _ma(book, days)
            case "breadth_streak":
                ok = _streak(book, days, list(days), empty)
            case _:
                ok = False
        if study and ok:
            _cross(book, days)
        return Primary(book.finish(ok))
