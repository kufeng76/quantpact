from datetime import date, datetime, timedelta
import json

import pytest
from quantpact import quotes, watchlist as wl
from quantpact.providers.pro import ProviderError

AFTER = datetime(2026, 1, 6, 16, 30, tzinfo=quotes.ZONE)


class Daily:
    live = True
    def __init__(self, lag=0):
        self.lag = lag
        self.calls = []

    def rows(self, api, params):
        assert api == "daily"
        self.calls.append(params)
        end = date.fromisoformat(params["end_date"]) - timedelta(days=self.lag)
        return [dict(ts_code=params["ts_code"], trade_date=d.strftime("%Y%m%d"),
                     close=11, pre_close=10) for n in range((end - date.fromisoformat(params["start_date"])).days + 1)
                if (d := end - timedelta(days=n)).weekday() < 5]


def test_codes_and_conflicts(tmp_path):
    codes = wl.parse("600519, 000001.SZ\nSH600519；300750 688001.sh")
    assert codes == ["600519.SH", "000001.SZ", "300750.SZ", "688001.SH"]
    for bad in ("600519.SZ", "900001", "88888", "hello", "000001.SH", "000001/ABC"):
        with pytest.raises(ProviderError):
            wl.parse(bad)
    old = wl.read(tmp_path)
    saved = wl.save(tmp_path, codes, old["revision"])
    assert wl.read(tmp_path)["codes"] == codes
    with pytest.raises(ProviderError):
        wl.save(tmp_path, [], old["revision"])
    assert wl.save(tmp_path, [], saved["revision"])["codes"] == []


def test_after_close_and_retry(tmp_path):
    wl.save(tmp_path, wl.parse("000001,600000"), wl.read(tmp_path)["revision"])
    early = AFTER.replace(hour=14)
    assert wl.due(wl.read(tmp_path), early) is False
    assert wl.due(wl.read(tmp_path), AFTER)
    daily = Daily()
    state = wl.update(tmp_path, now=early, client=daily)
    assert daily.calls[0]["end_date"] == "20260105"
    before = state["record"]
    state = wl.update(tmp_path, now=AFTER, client=Daily(1), scheduled=True)
    assert state["record"] == before and state["status"] == "waiting"
    assert not wl.due(state, AFTER + timedelta(minutes=5))
    retry = AFTER + timedelta(hours=1)
    assert wl.due(state, retry)
    done = wl.update(tmp_path, now=retry, client=Daily(), scheduled=True)
    assert done["status"] == "ok" and max(done["record"]["days"]) == "2026-01-06"
    assert not wl.due(done, retry + timedelta(hours=2))
    assert not wl.due(done, retry + timedelta(days=4))
    assert wl.due(done, retry + timedelta(days=1))
    assert not wl.due(wl.read(tmp_path), AFTER)


def test_restore_and_membership(tmp_path):
    wl.save(tmp_path, wl.parse("600519 000001"), wl.read(tmp_path)["revision"])
    before = wl.update(tmp_path, now=AFTER, client=Daily())

    class Broken(Daily):
        def rows(self, *args):
            raise RuntimeError("private-marker")

    state = wl.update(tmp_path, now=AFTER, client=Broken())
    assert state["status"] == "failed" and state["record"] == before["record"]
    assert "private-marker" not in json.dumps(state)
    subset = wl.save(tmp_path, ["600519.SH"], state["revision"])
    assert all(len(rows) == 1 for rows in subset["record"]["days"].values())
    pending = wl.save(tmp_path, wl.parse("600519 300750"), subset["revision"])
    assert pending["record"] is None
    assert not wl.due(wl.save(tmp_path, [], pending["revision"]), AFTER)


def test_agent_schedule():
    from quantpact import schedule
    job = schedule.definition()
    assert job["ProgramArguments"][-1] == "quotes-update"
    assert job["RunAtLoad"] and job["StartInterval"] == 900
    assert {"Hour":16,"Minute":30} in job["StartCalendarInterval"]
    assert "TUSHARE" not in str(job)
    assert "token" not in str(job)


def test_cli_scheduled(tmp_path):
    import os
    import subprocess
    result = subprocess.run(["quantpact","quotes-update"], env=dict(os.environ, HOME=str(tmp_path)),
                            capture_output=True, text=True)
    assert result.returncode == 0 and "empty" in result.stdout


def test_live_view_reload_and_control(tmp_path):
    import asyncio
    import httpx
    import re

    async def check():
        sample = quotes.capture(Daily(), tmp_path / "sample")
        root = tmp_path / "watch"
        app = quotes.create_app(sample, watch_root=root)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://127.0.0.1") as web:
            page = await web.get("/")
            assert "添加自选股" in page.text
            token = re.search('name="watch-token" content="([^"]+)"', page.text)[1]
            payload = {"revision":"empty","codes":"600519 000001 600519","automatic":True}
            assert (await web.post("/api/watchlist", json=payload)).status_code == 403
            web.headers["X-QuantPact"] = token
            result = await web.post("/api/watchlist", json=payload)
            assert result.status_code == 200 and result.json()["size"] == 2
            assert (await web.post("/api/watchlist", json=payload)).status_code == 409
            current = (await web.get("/")).text
            assert 'data-size="2"' in current and 'id="series"' in current
            assert "600000.SH" not in current
            assert "600000.SH" in (await web.get("/?pool=sample")).text
            before = (await web.get("/api/watchlist/version")).json()
            wl.update(root, now=datetime.now(quotes.ZONE), client=Daily())
            assert (await web.get("/api/watchlist/version")).json() != before
            rev = result.json()["revision"]
            payload.update(revision=rev, codes="600519 300750 300001")
            assert (await web.post("/api/watchlist", json=payload)).json()["needs_refresh"]
            assert 'id="series"' not in (await web.get("/")).text
    asyncio.run(check())


def test_scheduled_check_skips_busy_worker(tmp_path):
    wl.save(tmp_path, ["600519.SH"], "empty")
    with wl.refresh_lock(tmp_path):
        daily = Daily()
        wl.update(tmp_path, now=AFTER, client=daily, scheduled=True)
        assert not daily.calls
        with pytest.raises(ProviderError):
            wl.update(tmp_path, now=AFTER, client=daily)
