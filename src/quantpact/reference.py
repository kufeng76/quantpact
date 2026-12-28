"""Independent forward calculation for fixed historical inputs and offline simulations."""
from datetime import datetime, timedelta
from fractions import Fraction
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

from .inputs import Inputs
from .local_io import BASKET, read_token
from .providers.pro import ProClient, ProviderError
from .providers.synthetic import Market
from .providers.tushare import Member, Pool, TusharePro

COUNTS = ("traded_count", "up_count", "down_count", "flat_count",
          "ma20_eligible_count", "above_ma20_count")


def _validate_scenario(revised, swap_suspension, rehearse, through, token_file):
    if revised and swap_suspension:
        raise ProviderError("请只选择一种演练情形")
    if (revised or swap_suspension) and (not rehearse or through is not None or token_file is not None):
        raise ProviderError("变体仅限 MOCK20 演练，不能指定日期或凭据")


def collect(home: Path, *, rehearse=False, through=None, token_file=None, revised: bool = False,
            swap_suspension: bool = False):
    _validate_scenario(revised, swap_suspension, rehearse, through, token_file)
    if rehearse:
        market = Market()
        if revised:
            market.revised = True
        if swap_suspension:
            market.swap_suspension = True
        start, end = market.days[0], market.days[-1]
        pool = Pool("MOCK20", market.pool.members)
        client = ProClient("offline", transport=httpx.MockTransport(market), interval=0)
    else:
        token = read_token(token_file)
        today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
        end = through or today - timedelta(days=1)
        if end >= today or end.toordinal() <= 119:
            raise ProviderError("采集截止日应为北京时间已结束的历史日期")
        start = end - timedelta(days=119)
        pool = Pool("PILOT20", tuple(Member(ts, start, end + timedelta(days=1)) for ts in BASKET))
        client = ProClient(token, live=True)
    with client:
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
        if home.stat().st_mode & 0o077:
            raise ProviderError("试点目录需仅当前账户可访问")
        return TusharePro(client, home / "captures").fetch(pool, start, end)


def check(data: Inputs, rehearse: bool) -> dict[str, list[int]]:
    """Independent chronological reference calculation using exact rational values."""
    pool = "MOCK20" if rehearse else "PILOT20"
    codes = Market().symbols if rehearse else BASKET
    symbols = {ts[-2:] + ts[:6] for ts in codes}
    days = sorted(data.calendar)
    opened = [d for d in days if data.calendar[d] == "OPEN"]
    if (len(opened) < 40 or (days[-1] - days[0]).days + 1 != len(days)
            or set(data.listings) != symbols or len(data.members) != 20
            or {s for (p,s,a), b in data.members.items()
                if p == pool and a <= days[0] and b > days[-1]} != symbols):
        raise ProviderError("股票池、交易日历或均线预热历史不足")
    history = {s: [] for s in symbols}
    results = {}
    for d in opened:
        traded = up = down = eligible = above = 0
        for s in symbols:
            listed, delisted = data.listings[s]
            key = d, s
            if not (listed <= d and (delisted is None or d < delisted)):
                if not rehearse or key in data.bars:
                    raise ProviderError("试点成员未覆盖完整区间")
                continue
            state = data.sessions.get(key)
            if state == "SUSPENDED" and key not in data.bars:
                continue
            if state not in ("TRADE", "INTRADAY") or key not in data.bars or key not in data.factors:
                raise ProviderError("停复牌、行情或复权证据不完整")
            close, ref = data.bars[key]
            traded += 1
            up += close > ref
            down += close < ref
            series = history[s]
            series.append(Fraction(close) * Fraction(data.factors[key]))
            if len(series) >= 20:
                eligible += 1
                above += series[-1] > sum(series[-20:]) / 20
            elif d >= opened[-20] and listed < days[0]:
                raise ProviderError("停牌或历史不足导致预热不完整")
        if data.manifest.get((d, pool), ())[:2] != ("READY", traded):
            raise ProviderError("独立交易家数与清单不一致")
        if d >= opened[-20]:
            results[d.isoformat()] = [traded, up, down, traded-up-down, eligible, above]
    return results
