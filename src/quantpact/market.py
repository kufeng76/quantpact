"""Local observations, separate from the watchlist."""
from datetime import datetime, timedelta
from decimal import Decimal
import httpx
import re

from .update_state import note, progress, target
from .common import ZONE, checksum
from .market_boards import add, ranked
from .market_rules import board, compare_members, daily_rows, eligible
from . import observations, market_refresh, market_store, stock_names, watchlist
from .local_io import HOME, TOKEN, read_token, refresh_lock, _write_json as _write_json
from .market_recheck import audit_capture, capture_audit, keep_format
from .providers.pro import ProClient, ProviderError
from .providers.tushare import _date, _number

ROOT = HOME.parent / "market"
INDICES = {"000001.SH":"上证指数", "000300.SH":"沪深300", "000905.SH":"中证500", "000852.SH":"中证1000"}


SECTORS = {
    "000928.SH":"中证能源指数", "000929.SH":"中证原材料指数", "000930.SH":"中证工业指数",
    "000931.SH":"中证可选消费指数", "000932.SH":"中证主要消费指数", "000933.SH":"中证医药卫生指数",
    "000934.SH":"中证金融地产指数", "000935.SH":"中证信息技术指数", "000936.SH":"中证通信服务指数",
    "000937.SH":"中证公用事业指数",
}


class MarketClient(ProClient):
    max_size = 6000
    fields = {
        "daily": ("ts_code","trade_date","close","pre_close","amount"),
        "stock_basic": ("ts_code","industry"),
        "stk_limit": ("ts_code","trade_date","up_limit","down_limit"),
    }


def benchmarks(dates, client, *, sector=False):
    series = {}
    for code, label in (SECTORS if sector else INDICES).items():
        try:
            params = dict(indexCode=code[:6],startDate=min(dates).replace("-",""),endDate=max(dates).replace("-",""))
            response = client.get("https://www.csindex.com.cn/csindex-home/perf/index-perf", params=params)
            payload = response.raise_for_status().json(parse_float=Decimal)
            if str(payload["code"]) != "200":
                continue
            values = {}
            for r in payload["data"]:
                key = _date(r["tradeDate"]).isoformat()
                if key not in dates:
                    continue
                if r["indexCode"] != code[:6] or r["indexNameCnAll" if sector else "indexNameCn"] != label or key in values:
                    raise ValueError
                values[key] = [_number(r["close"]),_number(r["close"]-r["change"])]
            if values:
                series[code] = values
        except (httpx.HTTPError,KeyError,ValueError,TypeError,ArithmeticError):
            continue
    return series


def capture(client, end, reference, previous=None):
    # Scan by date. An unavailable optional index must never choose the equity window.
    days, empty, reused = {}, [], set()
    for offset in range(60):
        day = end - timedelta(days=offset)
        if day.weekday() >= 5:
            continue
        key = day.isoformat()
        if previous and key in previous["days"] and len(days) >= 2:
            reused.add(key)
            days[key] = previous["days"][key]
        else:
            rows = client.rows("daily", {"trade_date":day.strftime("%Y%m%d")})
            if not rows:
                if previous and key in previous["days"]:
                    raise ProviderError("已有观测日返回空日线，保留原批次")
                empty.append(key)
                continue
            old = previous and previous["days"].get(key)
            days[key] = keep_format(old, daily_rows(rows, day, reference))
        if len(days) == 24:
            break
    if len(days) < 20 or getattr(client,"duplicates",0):
        raise ProviderError("日线不足 20 期或分页记录重复")
    dates = sorted(days)
    if previous and max(previous["days"]) > dates[-1]:
        raise ProviderError("上游日期回退，保留较新批次")
    last = dates[-1]
    indices, sectors = {}, {}
    if isinstance(client, MarketClient) and client.live:
        with httpx.Client(trust_env=False,timeout=3) as public:
            indices = benchmarks(dates, public)
            if indices:
                sectors = benchmarks(dates, public, sector=True)
    industries = {}
    try:
        for r in client.rows("stock_basic", {"list_status":"L"}):
            group = r["industry"]
            if eligible(r["ts_code"]) and isinstance(group,str) and re.fullmatch(r"[\w、&（）-]{1,24}",group):
                industries[r["ts_code"]] = group
    except ProviderError:
        industries = {}
    limits = None
    try:
        last = dates[-1]
        rows = client.rows("stk_limit", {"trade_date":last.replace("-","")})
        prices = {r["ts_code"]:[_number(r["up_limit"]),_number(r["down_limit"])] for r in rows
                  if r["ts_code"] in days[last] and _date(r["trade_date"]).isoformat() == last}
        if prices.keys() == days[last].keys():
            limits = prices
    except ProviderError:
        pass
    return dict(days=days, day_audit=capture_audit(days, reused, previous), empty=empty, indices=indices, sectors=sectors, industries=industries, limits=limits, reference=sorted(reference))


def load(root=ROOT):
    return market_store.load(root)


def status(root=ROOT):
    return market_refresh.status(root)


def publish(root, data):
    prior = load(root)
    with market_refresh.staged(root, data, prior) as (path, payload), refresh_lock(root):
        current = load(root)
        if (current and current["digest"]) != (prior and prior["digest"]):
            raise ProviderError("原行情批次已改变")
        market_refresh.commit(root, path, current)
    return payload


def _collect(root, now, end, prior, *, clock):
    note(stage="directory")
    stock_names.refresh(root, now.date())
    reference = [c for c in stock_names.load(root) if eligible(c)]
    if len(reference) < 4000:
        raise ProviderError("市场参考目录不完整")
    note(stage="daily")
    with MarketClient(read_token(TOKEN), live=True, page_size=6000, retries=0) as api:
        data = capture(api, end, reference, prior)
        note(stage="recheck")
        api.recheck_allowed = lambda: clock().date() == now.date()
        recheck = api.recheck_allowed() and market_refresh.reserve_recheck(root, now, end, data)
        audit_capture(api, data, now, recheck=recheck)
        note(audit_stats=observations.audit(data,recheck))
        return data


def update(root=ROOT, *, scheduled=False, now=None):
    from functools import partial
    fixed = now.astimezone(ZONE) if now else None
    def clock():
        return fixed or datetime.now(ZONE)
    now = clock()
    slot = watchlist._slot(now)
    if scheduled:
        state = status(root)
        if not slot or not state["automatic"]:
            note(skip="outside_slot" if not slot else "disabled")
            return
    token = progress.set({}) if progress.get() is None else None
    try:
        return market_refresh.run(root, now, target(now), slot, scheduled, partial(_collect, clock=clock))
    finally:
        trail = progress.get() or {}
        if trail.get("published") and trail.get("audit_stats"):
            observations.record("audit",trail["audit_stats"],now=now)
        if token is not None:
            progress.reset(token)


def analyze(data, day=None):
    from .facts import build_facts
    days = data["days"]
    target = day or max(days)
    if target not in days:
        raise ProviderError("该日期不在本批次中")
    dates = sorted(d for d in days if d <= target)
    rows = days[target]
    history = []
    # Reuse exact totals and memberships within this request only.
    totals, advances = {}, {}
    # Accumulate in date order while each close is already a Decimal. Only
    # members observed on all 20 dates qualify, exactly as in the direct sum.
    ma_start = dates[-20] if len(dates) >= 20 else None
    ma_sums, ma_counts = {}, {}
    for d in dates:
        source = days[d]
        up = down = 0
        total = Decimal(0)
        rising_codes = advances[d] = set()
        include_ma = ma_start is not None and d >= ma_start
        for code, (price, ref, amount) in source.items():
            close, previous = Decimal(price), Decimal(ref)
            if include_ma:
                ma_sums[code] = ma_sums.get(code, 0) + close
                ma_counts[code] = ma_counts.get(code, 0) + 1
            if close > previous:
                rising_codes.add(code)
            elif close < previous:
                down += 1
            total += Decimal(amount)
        up = len(rising_codes)
        totals[d] = up, total / 100000
        n = len(source)
        history.append(dict(day=d, n=n, up=up, down=down, flat=n-up-down,
                            ratio=float(round(Decimal(100*up)/n,2)),amount=f"{total/100000:.2f}"))
    boards, industries = {}, {}
    bins = [0] * 7
    qualified = above = 0
    for code,(p,r,_) in rows.items():
        move = (Decimal(p)-Decimal(r))*100/Decimal(r)
        bucket = 3 if not move else (2 if move < 0 else 4)
        if abs(move) >= 5:
            bucket = 0 if move < 0 else 6
        elif abs(move) >= 2:
            bucket = 1 if move < 0 else 5
        bins[bucket] += 1
        add(boards, board(code), move)
        add(industries, data["industries"].get(code), move)
        if ma_counts.get(code) == 20:
            qualified += 1
            above += Decimal(p)*20 > ma_sums[code]
    indices = []
    for code, name in INDICES.items():
        pair = data["indices"].get(code,{}).get(target)
        if pair:
            p,r = map(Decimal,pair)
            indices.append(dict(name=name,close=f"{p:.2f}",change=f"{(p-r)*100/r:+.2f}%"))
    sectors = []
    for code, label in SECTORS.items():
        pair = data.get("sectors",{}).get(code,{}).get(target)
        if pair:
            p,r = map(Decimal,pair)
            sectors.append(dict(name=label,close=f"{p:.2f}",change=f"{(p-r)*100/r:+.2f}%"))
    sectors.sort(key=lambda item: -Decimal(item["change"][:-1]))
    limits = None
    if target == max(days) and data["limits"]:
        limits = [sum(Decimal(rows[c][0])==Decimal(v[i]) for c,v in data["limits"].items()) for i in (0,1)]
    coverage = compare_members(data["reference"],rows)
    labels = ["跌 ≥5%","跌 2–5%","跌 <2%","平盘","涨 <2%","涨 2–5%","涨 ≥5%"]
    from .lenses import analyze_lenses
    facts = build_facts(data,target,totals=totals)
    from .followup import partition
    from .facts import add_groups
    if len(dates)>=3:
        add_groups(facts,partition(*(days[d] for d in dates[-3:])))
    lenses = analyze_lenses(data,target,facts)
    from .breadth_insights import build as breadth_insights
    from .depth import analyze_depth
    depth=analyze_depth(data,target,facts,advances=advances)
    insights = breadth_insights(facts, depth["breadth"])
    from .turnover import turnover_context
    cross=dict(ready=False,prior=[],reason="缺少共同样本")
    turnover=turnover_context(data,target,facts,cross)
    if turnover["ready"]:
        turnover["inputs"]=[(d,checksum(days[d])) for d in dates[-2:]]
        cross["inputs"]=turnover["inputs"]
    actual_delta = None
    if len(dates)>1:
        x,y=history[-2:]
        actual_delta=round(Decimal(100*(y["up"]*x["n"]-x["up"]*y["n"]))/(x["n"]*y["n"]),2)
    from .history_groups import add_history
    return dict(**history[-1], history_groups=add_history(facts,days,advances=advances), facts=facts, breadth_insights=insights, cross=cross, turnover=turnover, depth=depth, lenses=lenses, actual_delta=actual_delta, history=history, previous=history[-2] if len(history)>1 else None,
                ma=above if qualified else None,eligible=qualified,limits=limits,indices=indices,
                boards=ranked(boards), sectors=sectors, industries=ranked(industries), coverage=coverage,
                bins=list(zip(labels,bins)),peak=max(bins),digest=data["digest"], fetched=data["fetched"][:16].replace("T"," "),
                empty=[d for d in data["empty"] if d <= target], latest=max(days))
