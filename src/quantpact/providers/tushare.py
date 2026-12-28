"""Convert a bounded Pro capture to the existing seven-table input contract."""
from collections import defaultdict
import csv
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

from ..inputs import Inputs, SCHEMAS, code, load_inputs
from .pro import ProClient, ProviderError

EXCHANGES = {"SH": "SSE", "SZ": "SZSE"}


@dataclass(frozen=True)
class Member:
    ts_code: str
    start: date
    end: date  # exclusive


@dataclass(frozen=True)
class Pool:
    name: str
    members: tuple[Member, ...]


def _symbol(ts):
    return ts[-2:] + ts[:6]


def _date(value):
    if isinstance(value, str) and re.fullmatch("[0-9]{8}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise ProviderError("日期无效")


def _number(value):
    if type(value) not in (int, Decimal):
        raise ProviderError("价格或因子类型错误")
    n = Decimal(value)
    if not n.is_finite() or n <= 0 or abs(n.adjusted()) > 50:
        raise ProviderError("价格或因子超出范围")
    raw = format(n, "f")
    return raw.rstrip("0").rstrip(".") if "." in raw else raw


def _session(row):
    if row is None:
        return "TRADE"
    timing = row["suspend_timing"]
    kind = row["suspend_type"]
    if timing in (None, "") and kind in ("S", "R"):
        return "SUSPENDED" if kind == "S" else "TRADE"
    if kind == "S" and isinstance(timing, str) and re.fullmatch(r"[0-2]\d:[0-5]\d-[0-2]\d:[0-5]\d", timing):
        begin, end = timing.split("-")
        if "09:30" <= begin < end <= "15:00" and (begin, end) != ("09:30", "15:00"):
            return "INTRADAY"
    raise ProviderError("停复牌记录含混")


def _members(pool, start, end):
    if start > end or end >= datetime.now(ZoneInfo("Asia/Shanghai")).date():
        raise ProviderError("仅支持已结束的历史区间")
    try:
        code(pool.name)
    except ValueError:
        raise ProviderError("股票池编号无效") from None
    groups = defaultdict(list)
    for member in pool.members:
        ts = member.ts_code
        if not re.fullmatch(r"[0-9]{6}\.(?:SH|SZ)", ts) or member.start >= member.end:
            raise ProviderError("证券代码或生效区间无效")
        if member.start <= end and start < member.end:
            groups[ts].append((member.start, member.end))
    for intervals in groups.values():
        intervals.sort()
        if any(a[1] > b[0] for a, b in zip(intervals, intervals[1:])):
            raise ProviderError("股票池成员区间重叠")
    if not groups:
        raise ProviderError("区间内没有成员")
    return groups


def replay(cache: Path, digest: str) -> Inputs:
    """Read only an explicitly pinned, intact capture. No fallback on network errors."""
    if not re.fullmatch("[0-9a-f]{64}", digest):
        raise ProviderError("无效缓存编号")
    root = cache / digest
    try:
        meta = json.loads((root / "source.json").read_bytes())
        inputs = load_inputs(root)
    except (ValueError, OSError):
        raise ProviderError("缓存缺失或损坏") from None
    if not isinstance(meta, dict) or meta.get("digest") != digest or inputs.digest != digest:
        raise ProviderError("缓存摘要不匹配")
    return inputs


def _save(cache, tables, meta):
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(dir=cache, prefix=".capture-") as directory:
        stage = Path(directory)
        for key, rows in tables.items():
            path = stage / f"{key}.csv"
            with path.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream, lineterminator="\n")
                writer.writerow(SCHEMAS[key][0].split(","))
                writer.writerows(sorted(rows))
            path.chmod(0o400)
        inputs = load_inputs(stage)
        record = stage / "source.json"
        record.write_text(json.dumps(dict(meta, digest=inputs.digest), indent=2) + "\n")
        record.chmod(0o400)
        target = cache / inputs.digest
        try:
            stage.rename(target)
        except OSError:
            if not target.is_dir():
                raise
            return replay(cache, inputs.digest)
        return inputs


class TusharePro:
    def __init__(self, client: ProClient, cache: Path):
        self.client = client
        self.cache = cache

    def _calendar(self, groups, dates, params):
        common = None
        for exchange in sorted({EXCHANGES[ts[-2:]] for ts in groups}):
            calendar = {}
            for row in self.client.rows("trade_cal", dict(params, exchange=exchange)):
                if row["exchange"] != exchange or str(row["is_open"]) not in ("0", "1"):
                    raise ProviderError("交易日历状态或市场不匹配")
                calendar[_date(row["cal_date"])] = "OPEN" if str(row["is_open"]) == "1" else "CLOSED"
            if calendar.keys() != dates or (common is not None and common != calendar):
                raise ProviderError("日历缺失或沪深市场日历冲突")
            common = calendar
        return common

    def _listing(self, ts):
        for status in ("L", "D", "P"):
            rows = self.client.rows("stock_basic", dict(ts_code=ts, list_status=status))
            if not rows:
                continue
            row = rows[0]
            if (len(rows) != 1 or row["ts_code"] != ts or row["exchange"] != EXCHANGES[ts[-2:]]
                    or row["list_status"] != status):
                raise ProviderError("上市主体信息冲突")
            if row["curr_type"] != "CNY" or row["market"] not in ("主板", "创业板", "科创板"):
                raise ProviderError("仅支持沪深普通人民币股票")
            listed = _date(row["list_date"])
            raw = row["delist_date"]
            delisted = None if raw in ("", None) else _date(raw)
            if (status == "D" and not delisted) or (delisted and delisted <= listed):
                raise ProviderError("上市或退市边界不明")
            return listed, delisted
        raise ProviderError("未找到股票上市记录")

    def _series(self, name, ts, params, opened):
        result = {}
        for row in self.client.rows(name, dict(params, ts_code=ts)):
            d = _date(row["trade_date"])
            if row["ts_code"] != ts or d not in opened:
                raise ProviderError(f"{name} 超出请求范围")
            result[d] = row
        return result

    def fetch(self, pool: Pool, start: date, end: date) -> Inputs:
        """Inclusive range. Callers include the warm-up history in start."""
        groups = _members(pool, start, end)
        params = dict(start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d"))
        dates = {start + timedelta(days=i) for i in range((end-start).days + 1)}
        before = self.client.requests, self.client.pages, self.client.duplicates
        started = datetime.now(timezone.utc)
        calendar = self._calendar(groups, dates, params)
        opened = {d for d in calendar if calendar[d] == "OPEN"}
        if not opened:
            raise ProviderError("区间内没有开市日")
        tables = {name: [] for name in SCHEMAS}
        tables["calendar"] = list(calendar.items())
        evidence = defaultdict(list)
        for ts, periods in sorted(groups.items()):
            sym = _symbol(ts)
            listed, delisted = self._listing(ts)
            tables["listings"].append((sym, listed, delisted))
            for first, last in periods:
                tables["members"].append((pool.name, sym, first, last))
            eligible = {d for d in opened if listed <= d and (delisted is None or d < delisted)}
            active = {d for d in eligible if any(a <= d < b for a, b in periods)}
            if not active:
                continue
            # Before first entry retain quotes for MA20 only. Never count them in the pool.
            required = active | {d for d in eligible if d < periods[0][0]}
            events = self._series("suspend_d", ts, params, opened)
            sessions = {d: _session(events.get(d)) for d in required}
            expected = {d for d in required if sessions[d] != "SUSPENDED"}
            bars = self._series("daily", ts, params, opened)
            factors = self._series("adj_factor", ts, params, opened)
            if bars.keys() - eligible or bars.keys() & required != expected:
                raise ProviderError("日线与交易状态不符，可能缺页或停复牌冲突")
            if not expected <= factors.keys():
                raise ProviderError("复权因子缺失")
            for d, state in sessions.items():
                tables["sessions"].append((d, sym, state))
                values = ()
                if d in expected:
                    close, ref = _number(bars[d]["close"]), _number(bars[d]["pre_close"])
                    factor = _number(factors[d]["adj_factor"])
                    tables["bars"].append((d, sym, close, ref))
                    tables["factors"].append((d, sym, factor))
                    values = close, ref, factor
                evidence[d].append((sym, d in active, state, listed.isoformat(), *values))

        # Cumulative, deterministic input revisions propagate historical corrections
        # to later windows without changing any earlier day's source revision.
        revision = sha256(f"pro-v1/{pool.name}/{self.client.live}".encode())
        for d in sorted(opened):
            records = evidence[d]
            if not any(row[1] for row in records):
                raise ProviderError("开市日没有有效成员")
            count = sum(row[1] and row[2] != "SUSPENDED" for row in records)
            revision.update(json.dumps([d.isoformat(), records]).encode())
            tables["manifest"].append((d, pool.name, "READY", count, revision.hexdigest()))
        meta = dict(provider="tushare-pro", simulated=not self.client.live,
                    started_at=started.isoformat(), fetched_at=datetime.now(timezone.utc).isoformat(),
                    requests=self.client.requests-before[0], pages=self.client.pages-before[1],
                    duplicates=self.client.duplicates-before[2], **params)
        return _save(self.cache, tables, meta)
