"""Quote acquisition without web or scheduler dependencies."""

from datetime import timedelta
from decimal import Decimal

from .local_io import BASKET
from .providers.pro import ProviderError
from .providers.tushare import _date, _number


def normalize(rows, start, end, codes=BASKET):
    grouped = {}
    for row in rows:
        day = _date(row["trade_date"])
        code = row["ts_code"]
        if code not in codes or not start <= day <= end:
            raise ProviderError("日线代码或日期超出范围")
        part = grouped.setdefault(day.isoformat(), {})
        if code in part:
            raise ProviderError("日线日期和证券重复")
        part[code] = [code, _number(row["close"]), _number(row["pre_close"])]
    if not grouped or any(len(part) != len(codes) for part in grouped.values()):
        raise ProviderError("日线覆盖不足，不能将缺失记录视作停牌")
    return {day: [part[c] for c in codes] for day, part in sorted(grouped.items())}


def validate_cache(record, codes, start, end):
    """Replay cached rows through the same coverage and price checks as fresh quotes."""
    days = record["days"]
    if record["source"] != "tushare.daily" or (end - start).days != 44 or not 20 <= len(days) <= 45:
        raise ValueError
    rows = (
        dict(trade_date=day.replace("-", ""), ts_code=code, close=Decimal(price), pre_close=Decimal(ref))
        for day, part in days.items()
        for code, price, ref in part
    )
    if normalize(rows, start, end, codes) != days:
        raise ValueError


def fetch(client, codes, end, fetched):
    if not client.live:
        raise ProviderError("真实日线视图不能使用模拟响应")
    start = end - timedelta(days=44)
    rows = []
    for code in codes:
        series = client.rows(
            "daily",
            dict(ts_code=code, start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d")),
        )
        if not series or any(row["ts_code"] != code for row in series):
            raise ProviderError(f"{code} 日线为空或与请求不符")
        rows.extend(series)
    data = normalize(rows, start, end, codes)
    if len(data) < 20:
        raise ProviderError("整池完整日线不足 20 个日期")
    return dict(
        source="tushare.daily",
        start=start.isoformat(),
        end=end.isoformat(),
        fetched=fetched.isoformat(),
        days=data,
    )


def missing_observations(previous: dict | None, candidate: dict) -> tuple[str, ...]:
    """Protect previously observed dates, including both ends of the request overlap."""
    if not previous:
        return ()
    start = max(previous["start"], candidate["start"])
    end = min(previous["end"], candidate["end"])
    return tuple(
        sorted(day for day in previous["days"] if start <= day <= end and day not in candidate["days"])
    )
