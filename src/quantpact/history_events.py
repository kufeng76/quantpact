"""Windowed observation statistics. Never turn a censored path into a return."""
from collections import Counter

if __name__ != "__main__":
    from .history_panel import eligible, sessions, wealth


def high_events(rows, *, lookback=5, horizon=10):
    if any(type(x) is not int or x < 1 for x in (lookback, horizon)):
        raise ValueError("invalid window")
    panel = list(sessions(rows))
    values = wealth(panel)
    occupied = {}
    for i in range(lookback, len(panel)):
        for j in eligible(panel, values, i, lookback):
            anchor = values[i][j]
            if any(values[k][j] >= anchor for k in range(i-lookback, i)):
                continue
            overlap = i <= occupied.get(j, -1)
            if not overlap:
                occupied[j] = i+horizon
            status = "partial"
            lowest, recovery = anchor, None
            for k in range(i+1, min(i+horizon+1, len(panel))):
                point = values[k][j]
                if point is None:
                    status = "delisted" if panel[k][1][j].state == "exit" else "gap"
                    break
                lowest = min(lowest, point)
                if lowest < anchor <= point and recovery is None:
                    recovery = k-i
                if k == i+horizon:
                    status = "no_drop" if lowest == anchor else "recovered" if recovery else "unrecovered"
            # Integer basis points, rounded down. Censored paths have no final loss estimate.
            loss = (anchor-lowest)*10000//anchor if status in COMPLETE else None
            yield (panel[i][0], j, overlap, status, loss, recovery if loss is not None else None)


COMPLETE = ("recovered", "unrecovered", "no_drop")


def event_summary(records):
    records = list(records)
    result = {}
    for label, sample in (("all", records), ("separated", [r for r in records if not r[2]])):
        counts = Counter(r[3] for r in sample)
        losses = [r[4] for r in sample if r[4] is not None]
        result[label] = dict(events=len(sample), complete=len(losses),
                             **{k: counts[k] for k in (*COMPLETE, "partial", "gap", "delisted")},
                             worst_bp=max(losses, default=None), total_bp=sum(losses))
    return result
