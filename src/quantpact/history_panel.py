"""Closed synthetic calendar contract for the history rehearsal. All amounts in cents."""
from datetime import date, timedelta
from typing import NamedTuple


class Bar(NamedTuple):
    state: str
    member: bool  # Effective and known before this synthetic open, unchanged through close.
    mark: int | None
    opening: int | None
    buy: bool | None
    sell: bool | None
    split: int
    dividend: int
    settlement: int | None


def _money(x):
    return type(x) is int and 0 <= x <= 10**8


def _bar(raw, prior, execution):
    if not isinstance(raw, list) or len(raw) != 9:
        raise ValueError("incomplete record")
    b = Bar(*raw)
    if type(b.member) is not bool:
        raise ValueError("missing opening membership")
    for flag in (b.buy, b.sell):
        if type(flag) is not bool and (execution or flag is not None):
            raise ValueError("missing directional evidence")
    if b.state not in {"pre", "trade", "halt", "exit", "gone"}:
        raise ValueError("unknown listing state")
    if prior in ("exit", "gone"):
        valid = b.state == "gone"
    elif prior in ("trade", "halt"):
        valid = b.state in ("trade", "halt", "exit")
    else:
        valid = b.state in ("pre", "trade")
    if not valid:
        raise ValueError("invalid listing transition")
    if type(b.split) is not int or not 1 <= b.split <= 10 or not _money(b.dividend):
        raise ValueError("invalid distribution")
    if prior not in ("trade", "halt") and (b.split != 1 or b.dividend):
        raise ValueError("unanchored distribution")
    if b.state == "trade":
        if not _money(b.mark) or not b.mark or b.settlement is not None:
            raise ValueError("missing closing evidence")
        if (execution or b.opening is not None) and (not _money(b.opening) or b.opening <= 1):
            raise ValueError("missing opening evidence")
    else:
        if b.buy or b.sell or b.opening is not None or b.mark is not None:
            raise ValueError("price or execution on an unavailable session")
        if b.member and b.state != "halt" or b.split != 1 or b.dividend:
            raise ValueError("unsupported inactive record")
        if b.state == "exit":
            if (execution or b.settlement is not None) and not _money(b.settlement):
                raise ValueError("missing delisting settlement")
        elif b.settlement is not None:
            raise ValueError("unexpected delisting settlement")
    return b


def sessions(rows, *, execution=False):
    """Require explicit calendar days and stable slots, including before listing and after exit."""
    last = None
    prior = None
    for r in rows:
        if set(r) != {"date", "session", "assets"}:
            raise ValueError("unexpected calendar fields")
        day = date.fromisoformat(r["date"])
        if day.isoformat() != r["date"] or last is not None and day != last + timedelta(days=1):
            raise ValueError("missing or reordered calendar day")
        last = day
        raw = r["assets"]
        if r["session"] == "closed" and raw == []:
            continue
        if r["session"] != "open" or not isinstance(raw, list) or not raw:
            raise ValueError("invalid calendar state")
        if prior is None:
            prior = [None] * len(raw)
        bars = tuple(_bar(item, state, execution) for item, state in zip(raw, prior, strict=True))
        prior = [b.state for b in bars]
        yield r["date"], bars
    if prior is None or rows[-1]["session"] != "open":
        raise ValueError("cutoff must be an observed open session")


def wealth(panel):
    """Causal wealth of one original share with cash retained. No backfilled adjusted prices."""
    size = len(panel[0][1])
    units = [1]*size
    cash = [0]*size
    values = []
    for _, bars in panel:
        row = []
        for j, b in enumerate(bars):
            cash[j] += units[j]*b.dividend
            units[j] *= b.split
            row.append(None if b.mark is None else units[j]*b.mark + cash[j])
        values.append(row)
    return values


def eligible(panel, values, i, lookback):
    """Today's constituents with a complete observed price window, no future membership test."""
    return [j for j, b in enumerate(panel[i][1]) if b.member
            and all(values[t][j] is not None for t in range(i-lookback, i+1))]
