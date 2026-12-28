"""Deterministic HTTP fixture. No token lookup, socket or provider data."""
from datetime import date, timedelta
import json
from pathlib import Path

import httpx

from ..indicators import compute
from ..snapshot import publish
from .pro import ProClient
from .tushare import Member, Pool, TusharePro


class Market:
    def __init__(self):
        start = date(2025, 1, 6)
        self.dates = [start + timedelta(days=i) for i in range(58)]
        self.days = [d for d in self.dates if d.weekday() < 5]
        self.symbols = [f"099{i:03d}.SZ" if i % 2 else f"699{i:03d}.SH" for i in range(20)]
        self.pool = Pool("WATCH01", tuple(Member(ts, start, date(2026, 1, 1)) for ts in self.symbols))
        self.revised = False
        self.swap_suspension = False

    def series(self, api, params):
        if api == "trade_cal":
            for d in self.dates:
                yield dict(exchange=params["exchange"], cal_date=d.strftime("%Y%m%d"),
                           is_open=int(d.weekday() < 5))
            return
        ts = params["ts_code"]
        i = self.symbols.index(ts)
        first = 32 if i == 3 else 0
        if api == "stock_basic":
            if params["list_status"] == "L":
                yield dict(ts_code=ts, exchange="SZSE" if i % 2 else "SSE", list_status="L",
                           curr_type="CNY", market="主板",
                           list_date=self.days[first].strftime("%Y%m%d"), delist_date=None)
            return
        suspended = 0 if self.swap_suspension else 4
        for n, d in enumerate(self.days):
            if n < first:
                continue
            key = dict(ts_code=ts, trade_date=d.strftime("%Y%m%d"))
            if api == "suspend_d":
                if (i, n) == (suspended, 28):
                    yield dict(key, suspend_type="S", suspend_timing=None)
                if (i, n) == (5, 29):
                    yield dict(key, suspend_type="S", suspend_timing="09:30-10:00")
                continue
            if (i, n) == (suspended, 28):
                continue
            split = 2 if i == 6 and n >= 30 else 1
            if api == "daily":
                delta = 1 if i % 3 != 2 else (0 if i % 2 else -1)
                prev = n - 2 if (i, n) == (suspended, 29) else n - 1
                yield dict(key, close=(1000 + n * delta) / split, pre_close=(1000 + prev * delta) / split)
            elif api == "adj_factor":
                yield dict(key, adj_factor=2 if self.revised and (i, n) == (0, 39) else split)
            else:
                raise AssertionError(api)

    def __call__(self, req):
        assert req.method == "POST" and req.url.host == "api.tushare.pro"
        payload = json.loads(req.content)
        params, api = payload["params"], payload["api_name"]
        rows = list(self.series(api, params))
        if api != "stock_basic":
            field = "cal_date" if api == "trade_cal" else "trade_date"
            rows = [r for r in rows if params["start_date"] <= r[field] <= params["end_date"]]
        start = params["offset"]
        stop = start + params["limit"]
        fields = payload["fields"].split(",")[::-1]
        items = [[row[f] for f in fields] for row in rows[start:stop]]
        return httpx.Response(200, json=dict(code=0, data=dict(fields=fields, items=items),
                                             has_more=stop < len(rows)))


def demo(out: Path):
    market = Market()
    start, end = market.days[0], market.days[-1]
    results = []
    with ProClient("synthetic", transport=httpx.MockTransport(market), interval=0, page_size=7) as client:
        provider = TusharePro(client, out / "captures")
        for revised in (False, True):
            market.revised = revised
            inputs = provider.fetch(market.pool, start, end)
            if not revised:
                baseline = inputs.factors
            else:
                changed = sorted({day.isoformat() for day, symbol in baseline.keys() | inputs.factors.keys()
                                  if baseline.get((day, symbol)) != inputs.factors.get((day, symbol))})
            release = publish(inputs, out / "releases")
            results.append(dict(revised=market.revised, root=str(out / "captures" / inputs.digest),
                                revision=inputs.manifest[end, market.pool.name][2],
                                snapshot=release.digest, counts=compute(inputs, end, market.pool.name).counts))
        return dict(simulated=True, pool=market.pool.name, stocks=len(market.symbols),
                    open_days=len(market.days), day=end.isoformat(), pages=client.pages,
                    corrected_factor_days=changed, versions=results)
