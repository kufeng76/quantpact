"""Synthetic hand-checkable exploratory research batch, independent of live data."""
from datetime import date, timedelta

from quantpact import market

# (observations, advances, turnover in 100 million yuan). The last day is an event.
SAMPLES = [
    (5, 3, 10), (5, 2, 11), (5, 4, 12), (5, 3, 12), (4, 2, 13),
    (4, 2, 12), (5, 4, 14), (5, 2, 15), (5, 1, 14), (5, 3, 16),
    (5, 2, 18), (5, 2, 19), (5, 4, 15), (5, 3, 16), (5, 2, 17),
    (5, 3, 18), (5, 3, 19), (5, 4, 18), (5, 3, 20), (6, 3, 21),
]


def publish(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    start = date(2026, 11, 24)
    missing = "2026-12-09"
    dates = [str(start+timedelta(days=i)) for i in range(29) if (start+timedelta(days=i)).weekday() < 5]
    dates.remove(missing)
    codes = [f"60000{i}.SH" for i in range(6)]
    days = {}
    for day, (n, up, amount) in zip(dates, SAMPLES, strict=True):
        per = amount * 100000 // n
        days[day] = {c: ["11" if i < up else "9", "10", str(per + (amount*100000 % n if i == 0 else 0))]
                     for i, c in enumerate(codes[:n])}
    return market.publish(root, dict(days=days, reference=codes, empty=[missing],
                                    indices={}, sectors={}, industries={}, limits=None,
                                    source="tushare.daily", fetched="2026-12-22T16:31:00+08:00"))
