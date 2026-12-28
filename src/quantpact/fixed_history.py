"""An explicit historical PILOT20 window, requiring positive independent trading evidence."""
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
import json
from hashlib import sha256
import re

from .inputs import SCHEMAS, day, positive
from .local_io import BASKET
from .reference import COUNTS, check
from .providers.pro import ProviderError
from .providers.tushare import _save
from .universe import universe

POOL = "PILOT20"
SOURCE = "pilot20-daily-qq-sina-v1"
# Closed window after the last scheduled SSE/SZSE holiday of 2026.
START, END = date(2026,10,23), date(2026,12,23)
DATES = tuple(START + timedelta(days=i) for i in range((END-START).days + 1))
OPEN = tuple(d for d in DATES if d.weekday() < 5)
INDEXES = ("sh000001", "sz399001")


def fingerprint(obj):
    return sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def ensure(ok, why="固定池历史依据未通过核验"):
    if not ok:
        raise ProviderError(why)


def number(value):
    text = str(value)
    ensure(len(text) <= 38 and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", text), "价格、成交或因子格式错误")
    result = positive(text)
    ensure(result.adjusted() <= 15)
    return result


def quotes(rows):
    result = {}
    for row in rows:
        ensure(isinstance(row, list) and len(row) >= 6)
        d = day(row[0])
        ensure(d not in result)
        result[d] = number(row[2]), number(row[5])
    ensure(set(result) == set(OPEN), "成交日与固定沪深日历不一致")
    return result


def series(raw, i, code):
    listed, = raw[f"listing-{i}"]
    listed = day(listed)
    ensure(listed <= START, "上市日期未覆盖完整历史窗口")
    events = {}
    for event in raw[f"hfq-{i}"]:
        d = day(event["d"])
        ensure(d not in events)
        if d >= listed:
            events[d] = number(event["f"])
        else:
            ensure(d == date(1900,1,1))
    ensure(listed in events and all(d in OPEN for d in events if START <= d <= END),
           "复权事件与上市日期或日历不符")
    independent = quotes(raw[f"bars-{i}"])
    primary = {}
    for row in raw[f"daily-{i}"]:
        d = date.fromisoformat(row["trade_date"])
        ensure(row["ts_code"] == code and d not in primary and d in independent, "日线越界或重复")
        close, ref, vol = (number(row[k]) for k in ("close","pre_close","vol"))
        number(row["amount"])
        price, volume = independent[d]
        ensure(price == close and abs(volume - vol) <= Decimal("0.5"), "两路收盘价或成交量冲突")
        primary[d] = close, ref, events[max(t for t in events if t <= d)]
    ensure(set(primary) == set(OPEN), "整池日线不完整，不能从缺行推断停牌")
    # Reference prices are quoted to one cent. A factor move must be evidenced on that date.
    for a,b in zip(OPEN, OPEN[1:]):
        previous, _, old = primary[a]
        _, ref, new = primary[b]
        theoretical = Fraction(previous) * Fraction(old) / Fraction(new)
        ensure(abs(theoretical - Fraction(ref)) <= Fraction(1,200)
               and (old != new or previous == ref), "参考昨收与复权因子冲突")
    return listed, primary


def normalize(raw, cache):
    try:
        return _normalize(raw, cache)
    except ProviderError:
        raise
    except (ValueError, KeyError, IndexError, TypeError, ArithmeticError) as exc:
        raise ProviderError("原始历史输入缺失或不合法") from exc


def _normalize(raw, cache):
    tables = {key:[] for key in SCHEMAS}
    for index in INDEXES:
        quotes(raw[index])
    tables["calendar"] = [(d, "OPEN" if d in OPEN else "CLOSED") for d in DATES]
    evidence = {d:[] for d in OPEN}
    for i, code in enumerate(BASKET):
        sym = code[-2:] + code[:6]
        listed, prices = series(raw, i, code)
        tables["listings"].append((sym,listed,None))
        tables["members"].append((POOL,sym,START,END+timedelta(days=1)))
        for d in OPEN:
            close, ref, factor = prices[d]
            tables["sessions"].append((d,sym,"TRADE"))
            tables["bars"].append((d,sym,format(close,"f"),format(ref,"f")))
            tables["factors"].append((d,sym,format(factor,"f")))
            evidence[d].append([sym,listed.isoformat(),str(close),str(ref),str(factor)])
    revision = fingerprint([SOURCE,POOL,BASKET])
    for d in OPEN:
        revision = fingerprint([revision,d.isoformat(),evidence[d]])
        tables["manifest"].append((d,POOL,"READY",len(BASKET),revision))
    inputs = _save(cache, tables, dict(provider=SOURCE))
    # Forward, exact Fraction calculation, independent of snapshot.DailyEngine's backward window.
    values = check(inputs, False)
    rows = []
    for d in OPEN[-20:]:
        counts = dict(zip(COUNTS,values[d.isoformat()],strict=True))
        rows.append(dict(day=d.isoformat(),members=universe(inputs,d,POOL).version,
                         revision=inputs.manifest[d,POOL][2],expected=len(BASKET),counts=counts))
    return inputs, rows
