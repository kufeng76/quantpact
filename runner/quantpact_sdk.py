"""Small observation-based primitives for the isolated research image."""
from datetime import date
from statistics import mean, median
from types import MappingProxyType
from typing import NamedTuple


def groups(values, key):
    """Preserve source order and omit empty groups."""
    buckets = {}
    for value in values:
        buckets.setdefault(key(value), []).append(value)
    return {k: tuple(v) for k, v in buckets.items()}


def _days(rows):
    days = groups((MappingProxyType(dict(row)) for row in rows), lambda row: row["date"])
    if list(days) != sorted(days) or any(date.fromisoformat(d).isoformat() != d for d in days):
        raise ValueError("expected ISO observation dates in ascending order")
    return days


def asof(rows, day, periods=None):
    """All members through an observed close, optionally limited to N observed dates."""
    days = _days(rows)
    if day not in days:
        raise ValueError("unknown observation")
    keys = [d for d in days if d <= day]
    if periods is not None:
        if type(periods) is not int or not 1 <= periods <= len(keys):
            raise ValueError("insufficient history")
        keys = keys[-periods:]
    return tuple(row for d in keys for row in days[d])


def distribution(values):
    """No implicit zero filling, rounding or weighting."""
    values = tuple(values)
    if not values:
        return {"n": 0}
    return dict(n=len(values), min=min(values), median=median(values), mean=mean(values), max=max(values))


class Window(NamedTuple):
    history: tuple
    event: bool
    future: tuple | None


def windows(rows, signal, *, lookback=1, horizon=1):
    """One row per close. Signal sees only history. Preserve censored events."""
    days = _days(rows)
    if any(len(day) != 1 for day in days.values()):
        raise ValueError("aggregate by day or split members first")
    series = tuple(day[0] for day in days.values())
    if (type(lookback) is not int or not 1 <= lookback <= len(series)
            or type(horizon) is not int or horizon < 0):
        raise ValueError("invalid window")
    result = []
    for end in range(lookback, len(series) + 1):
        history = series[end-lookback:end]
        event = signal(history)
        if type(event) is not bool:
            raise ValueError("signal must return bool")
        future = series[end:end+horizon] if end+horizon <= len(series) else None
        result.append(Window(history, event, future))
    return tuple(result)


def baseline(sample, outcome):
    """Compare events with non-events and all eligible windows on the same support."""
    all_values, events, others = [], [], []
    missing = 0
    for w in sample:
        if w.future is None:
            missing += 1
            continue
        value = outcome(w)
        all_values.append(value)
        (events if w.event else others).append(value)
    return dict(all=distribution(all_values), event=distribution(events),
                other=distribution(others), missing=missing)
