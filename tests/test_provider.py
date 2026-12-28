"""The provider tests never consult credentials or open a network connection."""
from datetime import date
from decimal import Decimal
import json
import subprocess

import httpx
import pytest

from quantpact.indicators import compute
from quantpact.inputs import load_inputs
from quantpact.providers.pro import ProClient, ProviderError
from quantpact.providers.tushare import Member, Pool, TusharePro, replay
from quantpact.providers.synthetic import Market
from quantpact.snapshot import publish


def client(handler, **kwargs):
    return ProClient("test-only-marker", transport=httpx.MockTransport(handler),
                     interval=0, page_size=7, **kwargs)


def test_pages_revision_and_replay(tmp_path):
    market = Market()
    start, end = market.days[0], market.days[-1]
    pool = market.pool
    with client(market) as pro:
        provider = TusharePro(pro, tmp_path)
        a = provider.fetch(pool, start, end)
        assert load_inputs(tmp_path / a.digest) == a
        assert len(a.manifest) == 42 and len(a.listings) == 20
        assert a.sessions[market.days[28], "SH699004"] == "SUSPENDED"
        assert a.sessions[market.days[29], "SZ099005"] == "INTRADAY"
        assert a.bars[market.days[30], "SH699006"][1] == Decimal("514.5")
        assert len(a.bars) == 20 * 42 - 32 - 1
        assert pro.pages > 20 * 10
        assert provider.fetch(pool, start, end).digest == a.digest
        market.revised = True
        b = provider.fetch(pool, start, end)
        assert b.digest != a.digest and a.bars == b.bars
        assert a.manifest[market.days[-4], pool.name] == b.manifest[market.days[-4], pool.name]
        assert a.manifest[end, pool.name] != b.manifest[end, pool.name]
        assert compute(a, end, pool.name).counts["above_ma20_count"] == 13
        assert compute(b, end, pool.name).counts["above_ma20_count"] == 12
        assert replay(tmp_path, a.digest) == a
        assert publish(a, tmp_path / "out") != publish(b, tmp_path / "out")
        metadata = (tmp_path / a.digest / "source.json").read_text()
        assert "test-only-marker" not in metadata and json.loads(metadata)["fetched_at"]
        assert len(list(tmp_path.glob("*/source.json"))) == 2


@pytest.mark.parametrize("failure", ["missing", "bad_fields", "conflict", "repeat", "ambiguous",
                                     "wrong_exchange", "closed_gap", "missing_factor", "wrong_code"])
def test_reject_incomplete_capture(tmp_path, failure):
    market = Market()

    def broken(req):
        payload = json.loads(req.content)
        api = payload["api_name"]
        if failure == "repeat" and api == "daily":
            payload["params"]["offset"] = 0
            req = httpx.Request("POST", req.url, json=payload)
        body = market(req).json()
        fields, rows = body["data"]["fields"], body["data"]["items"]
        if rows and payload["params"]["offset"] == 0:
            if failure == "missing" and api == "daily":
                rows.pop(0)
            if failure == "missing_factor" and api == "adj_factor":
                rows.pop(0)
            if failure == "bad_fields" and api == "daily":
                fields.remove("pre_close")
            if failure == "conflict" and api == "daily":
                rows[1] = list(rows[0])
                rows[1][fields.index("close")] = 1
            if failure == "ambiguous" and api == "suspend_d":
                rows[0][fields.index("suspend_timing")] = "unknown"
            if failure == "wrong_exchange" and api == "trade_cal":
                rows[0][fields.index("exchange")] = "BSE"
            if failure == "closed_gap" and api == "trade_cal":
                rows.pop(0)
            if failure == "wrong_code" and api == "daily":
                rows[0][fields.index("ts_code")] = "099999.SZ"
        return httpx.Response(200, json=body)

    with client(broken) as pro, pytest.raises(ProviderError):
        TusharePro(pro, tmp_path).fetch(market.pool, market.days[0], market.days[-1])
    assert not list(tmp_path.iterdir())


def test_throttle_retries_identical_page_and_exhaustion():
    market = Market()
    waits, offsets = [], []

    def busy(req):
        offsets.append(json.loads(req.content)["params"]["offset"])
        if len(offsets) == 2:
            return httpx.Response(429, headers={"retry-after": "4"})
        if len(offsets) == 3:
            raise httpx.ReadTimeout("test-only-marker")
        return market(req)

    params = dict(ts_code="699000.SH", start_date="20250106", end_date="20251231")
    with client(busy, sleep=waits.append) as pro:
        assert len(pro.rows("daily", params)) == 42
        assert waits == [4, 2]
        assert offsets[:5] == [0, 7, 7, 7, 14]
    waits.clear()
    with client(lambda req: httpx.Response(503), sleep=waits.append) as pro:
        with pytest.raises(ProviderError):
            pro.rows("daily", params)
        assert waits == [1, 2] and pro.requests == 3


@pytest.mark.parametrize("code,msg,attempts", [(40203,"每分钟最多访问50次",3),
                                              (40203,"没有访问权限",1), (40101,"错误token",1)])
def test_business_errors(code, msg, attempts):
    def error(req):
        return httpx.Response(200, json={"code": code, "msg": msg + " test-only-marker"})

    with client(error, sleep=lambda _: None) as pro:
        with pytest.raises(ProviderError) as exc:
            pro.rows("daily", {})
        assert "test-only-marker" not in str(exc.value)
        assert pro.requests == attempts


def test_short_page_and_overlap_are_recoverable():
    market = Market()
    offsets = []
    previous = None

    def overlap(req):
        nonlocal previous
        params = json.loads(req.content)["params"]
        offsets.append(params["offset"])
        body = market(req).json()
        data = body["data"]
        data["has_more"] = body.pop("has_more")
        if len(offsets) == 1:
            data["items"].pop()
            previous = data["items"][-1]
        elif len(offsets) == 2:
            # One exact repeat plus six new rows. Include the repeated record
            # in subsequent offsets, as it also occupies a slot in the source.
            data["items"] = [previous, *data["items"][:-1]]
        elif len(offsets) >= 3:
            original = json.loads(req.content)
            original["params"]["offset"] -= 1
            return market(httpx.Request("POST", req.url, json=original))
        return httpx.Response(200, json=body)

    with client(overlap) as pro:
        rows = pro.rows("daily", dict(ts_code="699000.SH", start_date="20250106", end_date="20251231"))
        assert len(rows) == 42 and pro.duplicates == 1
        assert offsets[:3] == [0, 6, 13]
        assert {row["trade_date"] for row in rows} == {d.strftime("%Y%m%d") for d in market.days}


def test_offset_probe_without_flag_and_page_cap():
    market = Market()

    def legacy(req):
        body = market(req).json()
        del body["has_more"]
        return httpx.Response(200, json=body)

    params = dict(ts_code="699000.SH", start_date="20250106", end_date="20251231")
    with client(legacy) as pro:
        assert len(pro.rows("daily", params)) == 42
        assert pro.requests == 7  # Six full pages followed by an empty probe.
    with client(legacy, max_pages=6) as pro, pytest.raises(ProviderError, match="分页上限"):
        pro.rows("daily", params)


@pytest.mark.parametrize("body", [
    {"code":0, "data":{"fields":["ts_code","trade_date","close","pre_close"],"items":[]}, "has_more":True},
    {"code":0, "data":{"fields":["ts_code","trade_date","close","pre_close"],"items":[]}, "has_more":"false"},
    {"code":0, "data":{"fields":["ts_code","trade_date","close","pre_close"],"items":[[]]}},
    {"code":0, "data":None}, {"code":False, "data":{}},
])
def test_malformed_success_is_not_retried(body):
    with client(lambda _: httpx.Response(200, json=body)) as pro:
        with pytest.raises(ProviderError):
            pro.rows("daily", {})
        assert pro.requests == 1


def test_rate_floor_and_late_retry_after():
    now = [0.0]
    times = []

    def request(req):
        times.append(now[0])
        return httpx.Response(429, headers={"Retry-After":"90"}) if len(times) == 3 else Market()(req)

    with ProClient("test", transport=httpx.MockTransport(request), interval=1.25, page_size=7,
                   clock=lambda: now[0], sleep=lambda seconds: now.__setitem__(0, now[0]+seconds)) as pro:
        with pytest.raises(ProviderError):
            pro.rows("daily", dict(ts_code="699000.SH", start_date="20250106", end_date="20251231"))
        assert times == [0, 1.25, 2.50]


def test_no_implicit_live_network_or_bad_scope(tmp_path):
    with pytest.raises(ProviderError):
        ProClient("not-a-credential")
    market = Market()
    start, end = market.days[0], market.days[-1]
    with client(market) as pro:
        provider = TusharePro(pro, tmp_path)
        invalid = [Pool("WATCH01", (Member("123456.BJ", start, end),)),
                   Pool("WATCH01", (market.pool.members[0],)*2)]
        for pool in invalid:
            with pytest.raises(ProviderError):
                provider.fetch(pool, start, end)
        with pytest.raises(ProviderError):
            provider.fetch(market.pool, start, date.max)
        assert pro.requests == 0


def test_pinned_replay_and_failed_refresh(tmp_path):
    market = Market()
    with client(market) as pro:
        result = TusharePro(pro, tmp_path).fetch(market.pool, market.days[0], market.days[-1])
    with client(lambda _: httpx.Response(403)) as pro, pytest.raises(ProviderError):
        TusharePro(pro, tmp_path).fetch(market.pool, market.days[0], market.days[-1])
    assert replay(tmp_path, result.digest) == result
    bar = tmp_path / result.digest / "bars.csv"
    bar.chmod(0o600)
    bar.write_bytes(bar.read_bytes().replace(b"1000", b"1001"))
    with pytest.raises(ProviderError):
        replay(tmp_path, result.digest)
    with pytest.raises(ProviderError):
        replay(tmp_path, "../outside")


def test_simulated_capture_and_revision(tmp_path, monkeypatch):
    monkeypatch.setenv("TUSHARE_TOKEN", "unused-marker")
    raw = subprocess.check_output(["quantpact", "tushare-demo"], cwd=tmp_path, text=True, timeout=40)
    assert "unused-marker" not in raw
    output = json.loads(raw)
    assert output["simulated"] and output["open_days"] == 42
    original, revised = output["versions"]
    assert output["corrected_factor_days"] == ["2025-02-28"]
    assert original["revision"] != revised["revision"]
    data = load_inputs(tmp_path / original["root"])
    dates = sorted(d for d, state in data.calendar.items() if state == "OPEN")
    # Independent counts using the fixture's slopes. Day 28 excludes one rising
    # stock, and day 32 adds an IPO without enough MA20 history.
    for n in range(22, 42):
        halted, young = int(n == 28), int(n < 32)
        expected = [20-young-halted, 14-young-halted, 3, 3, 19-halted, 13-halted]
        assert list(compute(data, dates[n], "WATCH01").counts.values()) == expected

    for version, above in [(original, 13), (revised, 12), (original, 13)]:
        replayed = load_inputs(tmp_path / version["root"])
        assert compute(replayed, dates[-1], "WATCH01").counts["above_ma20_count"] == above


def test_non_a_share_rejected_before_bars(tmp_path):
    market = Market()

    def foreign(req):
        payload = json.loads(req.content)
        body = market(req).json()
        fields = body["data"]["fields"]
        if payload["api_name"] == "stock_basic" and "curr_type" in fields:
            body["data"]["items"][0][fields.index("curr_type")] = "USD"
        return httpx.Response(200, json=body)

    with client(foreign) as pro, pytest.raises(ProviderError):
        TusharePro(pro, tmp_path).fetch(market.pool, market.days[0], market.days[-1])


def test_price_correction_and_input_order(tmp_path):
    market = Market()
    start, end = market.days[0], market.days[-1]
    with client(market) as pro:
        a = TusharePro(pro, tmp_path).fetch(market.pool, start, end)

    def corrected(req):
        body = market(req).json()
        data = body["data"]
        if json.loads(req.content)["api_name"] == "daily":
            for item in data["items"]:
                row = dict(zip(data["fields"], item))
                if row["ts_code"] == "699000.SH" and row["trade_date"] == "20250304":
                    item[data["fields"].index("pre_close")] = 1041
        return httpx.Response(200, json=body)

    pool = Pool(market.pool.name, market.pool.members[::-1])
    with client(corrected) as pro:
        b = TusharePro(pro, tmp_path).fetch(pool, start, end)
    assert a.factors == b.factors and a.digest != b.digest
    assert a.manifest[market.days[-2], pool.name] == b.manifest[market.days[-2], pool.name]
    assert list(compute(b, end, pool.name).counts.values()) == [20, 13, 3, 4, 19, 13]


def test_mismatched_exchange_calendars(tmp_path):
    market = Market()

    def disagreement(req):
        body = market(req).json()
        data = body["data"]
        if json.loads(req.content)["params"].get("exchange") == "SZSE":
            data["items"][0][data["fields"].index("is_open")] = 0
        return httpx.Response(200, json=body)

    with client(disagreement) as pro, pytest.raises(ProviderError, match="日历"):
        TusharePro(pro, tmp_path).fetch(market.pool, market.days[0], market.days[-1])


def test_decimal_parsing():
    def send(req):
        return httpx.Response(200, content=b'{"code":0,"data":{"fields":["ts_code","trade_date","close","pre_close"],"items":[["699000.SH","20250106",10.000000000000000001,10]]}}')
    with client(send) as pro:
        assert pro.rows("daily", {})[0]["close"] == Decimal("10.000000000000000001")
