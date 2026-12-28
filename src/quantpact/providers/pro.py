"""Small, synchronous Tushare Pro HTTP client for one serial collection job."""
from datetime import datetime, timezone
from decimal import Decimal
from email.utils import parsedate_to_datetime
import math
import re
import time

import httpx


FIELDS = {
    "stock_basic": ("ts_code", "exchange", "market", "curr_type", "list_date", "delist_date", "list_status"),
    "trade_cal": ("exchange", "cal_date", "is_open"),
    "suspend_d": ("ts_code", "trade_date", "suspend_type", "suspend_timing"),
    "daily": ("ts_code", "trade_date", "close", "pre_close"),
    "adj_factor": ("ts_code", "trade_date", "adj_factor"),
}


class ProviderError(ValueError):
    """Safe to display. Do not include server text, response bodies or tokens."""


def retry_after(header):
    if header is None:
        return 0
    try:
        if header.isascii() and header.isdigit():
            return int(header)
        return (parsedate_to_datetime(header) - datetime.now(timezone.utc)).total_seconds()
    except (TypeError, ValueError, OverflowError):
        raise ProviderError("Retry-After 无效") from None


class ProClient:
    fields = FIELDS
    max_size = 1000
    def __init__(self, token: str, *, transport=None, live=False, page_size=500,
                 max_pages=100, retries=2, interval=1.25, sleep=time.sleep, clock=time.monotonic):
        if (not isinstance(token, str) or not token.strip() or type(live) is not bool
                or (live and transport is not None)
                or (not live and not isinstance(transport, httpx.MockTransport))):
            raise ProviderError("需要模拟传输，或明确启用已授权的线上访问")
        if not (all(type(n) is int for n in (page_size, max_pages, retries))
                and 1 <= page_size <= self.max_size and 1 <= max_pages <= 1000 and 0 <= retries <= 5
                and math.isfinite(interval) and interval >= 0 and (not live or interval > 0)):
            raise ProviderError("分页、重试或频率设置无效")
        self._token = token
        self._http = httpx.Client(transport=transport, trust_env=False, follow_redirects=False,
                                  timeout=httpx.Timeout(20, connect=5))
        self.limit, self.max_pages, self.retries = page_size, max_pages, retries
        self.interval, self.sleep, self.clock = interval, sleep, clock
        self.next_request = 0.0
        self.retry_count = self.requests = self.pages = self.duplicates = 0
        self.live = live

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self._http.close()

    recheck_allowed = None

    def _page(self, name, params, *, single=False):
        body = dict(api_name=name, token=self._token, params=params, fields=",".join(self.fields[name]))
        for attempt in range(self.retries + 1):
            wait = self.next_request - self.clock()
            if wait > 0:
                self.sleep(wait)
            if single and self.recheck_allowed and not self.recheck_allowed():
                raise ProviderError("已跨自然日，取消本轮历史回查")
            self.next_request = self.clock() + self.interval
            if attempt:
                self.retry_count += 1
            self.requests += 1
            delay = 2 ** attempt
            try:
                response = self._http.post("https://api.tushare.pro", json=body)
            except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError):
                pass
            except httpx.HTTPError:
                raise ProviderError(f"{name} 连接失败") from None
            else:
                status = response.status_code
                if status == 200:
                    try:
                        raw = response.json(parse_float=Decimal)
                    except (ValueError, UnicodeError):
                        raise ProviderError(f"{name} 非法 JSON") from None
                    if not isinstance(raw, dict) or type(raw.get("code")) is not int:
                        raise ProviderError(f"{name} 返回码无效")
                    code = raw["code"]
                    if code == 0:
                        return raw
                    msg = str(raw.get("msg", ""))
                    # 40203 also denotes missing permission. Never retry that case.
                    if (code != 40203 or re.search(r"权限|每小时|每天|每日", msg)
                            or not re.search(r"每分钟|每秒|频率超限|频次超限|限流", msg)):
                        raise ProviderError(f"{name} 业务拒绝，请核对权限与参数")
                    if "每分钟" in msg:
                        delay = 60
                elif status not in (408, 429, 500, 502, 503, 504):
                    raise ProviderError(f"{name} HTTP {status}")
                delay = max(delay, retry_after(response.headers.get("retry-after")))
            if attempt == self.retries or delay > 60:
                raise ProviderError(f"{name} 已达重试或等待上限")
            self.sleep(delay)

    def daily_page(self, day: str) -> list[dict]:
        """One request on the same rate limiter. Never return a partial page."""
        if self.retries or "amount" not in self.fields["daily"]:
            raise ProviderError("历史回查需要市场单次请求客户端")
        return self._rows("daily", {"trade_date": day.replace("-", "")}, single=True)

    def rows(self, name, params):
        return self._rows(name, params, single=False)

    def _rows(self, name, params, *, single):
        """Deduplicate exact overlaps, reject revisions within a single fetch."""
        columns = self.fields[name]
        keys = columns[:1] if name == "stock_basic" else columns[:2]
        unique = {}
        offset = 0
        for _ in range(self.max_pages):
            raw = self._page(name, dict(params, limit=self.limit, offset=offset), single=single)
            data = raw.get("data")
            if not isinstance(data, dict):
                raise ProviderError(f"{name} 缺少数据")
            fields, items = data.get("fields"), data.get("items")
            if (not isinstance(fields, list) or not all(isinstance(f, str) for f in fields)
                    or sorted(fields) != sorted(columns) or not isinstance(items, list)
                    or len(items) > self.limit):
                raise ProviderError(f"{name} 字段或页长异常")
            flags = [obj["has_more"] for obj in (raw, data) if "has_more" in obj]
            if any(type(flag) is not bool for flag in flags) or len(set(flags)) > 1:
                raise ProviderError(f"{name} 分页标志无效")
            more = flags[0] if flags else len(items) == self.limit
            if single and more:
                raise ProviderError("单页无法确认完整性")
            before = len(unique)
            for item in items:
                if not isinstance(item, list) or len(item) != len(fields):
                    raise ProviderError(f"{name} 行宽不一致")
                row = dict(zip(fields, item))
                if any(v is not None and type(v) not in (str, int, Decimal) for v in item):
                    raise ProviderError(f"{name} 字段类型无效")
                key = tuple(row[k] for k in keys)
                if not all(isinstance(v, str) and v for v in key):
                    raise ProviderError(f"{name} 主键无效")
                if key in unique:
                    if single or unique[key] != row:
                        raise ProviderError(f"{name} 重复记录冲突")
                    self.duplicates += 1
                unique[key] = row
            self.pages += 1
            if len(unique) == before and (items or more):
                raise ProviderError(f"{name} 分页无进展")
            if not more:
                return list(unique.values())
            offset += len(items)
        raise ProviderError(f"{name} 达到分页上限，无法确认取全")
