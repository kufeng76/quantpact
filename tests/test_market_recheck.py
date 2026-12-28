from datetime import timedelta
from unittest.mock import patch

import httpx
import pytest

from quantpact import market
from quantpact.local_io import _write_json
from quantpact.providers.pro import ProviderError
from test_market_refresh import NOW

CODES = [f"60000{i}.SH" for i in range(10)]


class Feed:
    def __init__(self):
        self.extra = []
        self.revisions = {}
        self.failure = None

    def rows(self, name, params):
        if name != "daily":
            raise ProviderError("unavailable")
        key = params["trade_date"]
        rows = [
            dict(ts_code=c, trade_date=key, close=11, pre_close=10, amount=100000) for c in CODES
        ]
        rows[0].update(self.revisions.get(key, {}))
        return rows

    def daily_page(self, day):
        self.extra.append(day)
        rows = self.rows("daily", {"trade_date": day.replace("-", "")})
        if self.failure == "timeout":
            raise ProviderError("timeout")
        if self.failure == "empty":
            return []
        if self.failure == "coverage":
            return rows[:5]
        if self.failure == "duplicate":
            return rows + rows[:1]
        if self.failure == "date":
            rows[0]["trade_date"] = "20010101"
        return rows


def batch(api):
    return market.capture(api, NOW.date(), CODES)


def test_six_round_rotation():
    from quantpact.market_recheck import select_dates

    dates = {str(i).zfill(2) for i in range(22)}
    audit = {}
    seen = []
    for i in range(6):
        chosen = select_dates(dates, audit)
        assert len(chosen) <= 4
        seen.extend(chosen)
        for day in chosen:
            audit[day] = dict(last_attempt=(NOW + timedelta(days=i)).isoformat())
    assert sorted(seen[:22]) == sorted(dates)


def test_revision_at_3_7_20():
    api = Feed()
    d = batch(api)
    dates = sorted(d["days"], reverse=True)
    for i, change in [
        (3, dict(close=9)),
        (7, dict(amount=200000)),
        (20, dict(ts_code="600099.SH")),
    ]:
        api.revisions[dates[i - 1].replace("-", "")] = change
    for i in range(6):
        d = market.capture(api, NOW.date(), CODES, d)
        market.audit_capture(api, d, NOW + timedelta(days=i), recheck=True)
    assert d["days"] == batch(api)["days"]
    assert len(set(api.extra)) == 22
    d.update(digest="test", source="tushare.daily", fetched=NOW.isoformat())
    assert market.analyze(d, dates[2])["up"] == 9
    assert market.analyze(d, dates[6])["amount"] == "11.00"
    assert market.analyze(d)["eligible"] == 9
    assert market.analyze(d, dates[17])["history_groups"]["total"]["n"] == 9


@pytest.mark.parametrize("reason", ["empty", "coverage", "duplicate", "timeout", "date"])
def test_partial_or_invalid(reason):
    api = Feed()
    old = batch(api)
    api.failure = reason
    d = market.capture(api, NOW.date(), CODES, old)
    market.audit_capture(api, d, NOW, recheck=True)
    assert d["days"] == old["days"] and len(api.extra) == 4
    for day in api.extra:
        assert d["day_audit"][day]["outcome"] == "incomplete"
        assert not d["day_audit"][day]["last_verified"]
    nxt = market.capture(api, NOW.date(), CODES, d)
    market.audit_capture(api, nxt, NOW, recheck=False)
    assert all(nxt["day_audit"][k]["outcome"] == "incomplete" for k in api.extra)


def test_numeric_equivalence():
    from quantpact.market_recheck import day_digest

    before = {"a": ["10.0", "1", "-0.0"], "b": ["10", "1", "1E+3"]}
    same = {"b": ["10.00", "1", "1000"], "a": ["10", "1", "0"]}
    assert day_digest(before) == day_digest(same)
    same["a"][2] = "0.00000000000000000000000000001"
    assert day_digest(before) != day_digest(same)


@pytest.mark.parametrize("flag", [None, True, False])
def test_single_request_page(flag):
    items = [[c, "20260106", 10, 11, 12] for c in CODES]

    def serve(request):
        data = dict(fields=market.MarketClient.fields["daily"], items=items)
        if flag is not None:
            data["has_more"] = flag
        return httpx.Response(200, json=dict(code=0, data=data))

    with market.MarketClient(
        "test", transport=httpx.MockTransport(serve), page_size=10, interval=0, retries=0
    ) as api:
        if flag is False:
            assert len(api.daily_page("2026-01-06")) == 10
        else:
            with pytest.raises(ProviderError):
                api.daily_page("2026-01-06")
        assert api.requests == 1 and not api.duplicates


def test_budget_and_restart(tmp_path):
    calls = []

    class Local(market.MarketClient):
        def __init__(self, *a, **kw):
            self.live = False

        def __exit__(self, *a):
            pass

        def rows(self, name, params):
            if name != "daily":
                raise ProviderError("optional")
            return [
                dict(ts_code=c, trade_date=params["trade_date"], close=11, pre_close=10, amount=1)
                for c in codes
            ]

        def daily_page(self, day):
            calls.append(day)
            raise ProviderError("timeout")

    codes = [f"{p}{i:03}.SH" for p in ("600", "601", "603", "688") for i in range(1000)]
    with (
        patch.object(market.stock_names, "refresh"),
        patch.object(market.stock_names, "load", return_value=codes),
        patch.object(market, "read_token", return_value="offline"),
        patch.object(market, "MarketClient", Local),
    ):
        market.update(tmp_path, now=NOW)
        market.update(tmp_path, now=NOW)
        assert calls == []
        _write_json(tmp_path / "status.json", dict(market.status(tmp_path), recheck=True))
        market.update(tmp_path, now=NOW)
        assert len(calls) == 4
        assert market.status(tmp_path)["recheck_budget_day"] == str(NOW.date())
        market.update(tmp_path, now=NOW + timedelta(hours=1))
        assert len(calls) == 4
        market.update(tmp_path, now=NOW + timedelta(days=1))
        assert len(calls) == 8
    assert not (tmp_path / "watch.json").exists()


def test_rolling_and_skips():
    api = Feed()
    old = batch(api)
    market.audit_capture(api, old, NOW, recheck=True)
    assert not api.extra
    new = market.capture(api, NOW.date() + timedelta(days=1), CODES, old)
    market.audit_capture(api, new, NOW + timedelta(days=1), recheck=True)
    assert len(api.extra) == 4 and min(old["days"]) not in new["day_audit"]
    with patch.object(api, "rows", return_value=[]), pytest.raises(ProviderError):
        market.capture(api, NOW.date(), CODES, old)


def test_toggle_independent_of_automatic(tmp_path):
    from test_research_drafts import setup

    client, _, _ = setup(tmp_path)
    url = "/api/market/schedule"
    assert client.post(url, json={"automatic": True}).status_code == 200
    response = client.post(url, json={"recheck": True})
    assert response.status_code == 200 and response.json()["automatic"]
    assert client.post(url, json={"automatic": False}).json()["recheck"]
    assert client.post(url, json={"recheck": 1}).status_code == 422


def test_no_extra_request_after_midnight_wait():
    now = NOW.replace(hour=23, minute=59, second=59)
    requests = []

    def wait(seconds):
        nonlocal now
        now += timedelta(seconds=seconds)

    with market.MarketClient(
        "offline",
        transport=httpx.MockTransport(
            lambda req: requests.append(req) or httpx.Response(200, json={"code": 1})
        ),
        interval=1.25,
        retries=0,
        clock=lambda: 0,
        sleep=wait,
    ) as api:
        api.next_request = 1.25
        api.recheck_allowed = lambda: now.date() == NOW.date()
        with pytest.raises(ProviderError):
            api.daily_page("2026-01-05")
        assert not requests and api.requests == 0
