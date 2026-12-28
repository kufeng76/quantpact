from datetime import date
from decimal import Decimal
import pytest
from quantpact import quotes
from quantpact.providers.pro import ProviderError

DAY = date(2025, 3, 4)


def sample():
    return [dict(ts_code=ts, trade_date="20250304", close=Decimal(10+i%3),
                 pre_close=Decimal(11)) for i,ts in enumerate(quotes.BASKET)]


def test_coverage():
    rows = sample()
    days = quotes.normalize(rows, DAY, DAY)
    assert days["2025-03-04"][0] == [quotes.BASKET[0], "10", "11"]
    assert quotes.counts(days["2025-03-04"]) == [20, 6, 7, 7]
    for invalid in (rows[:-1],rows+[rows[0]],rows[1:]+[dict(rows[0], close=0)],
                    rows[1:]+[dict(rows[0], trade_date="20250305")]):
        with pytest.raises(ProviderError):
            quotes.normalize(invalid, DAY, DAY)


def test_real_only_dashboard(tmp_path):
    import asyncio
    import json
    import httpx
    from datetime import timedelta

    class Daily:
        live = True
        def rows(self, name, params):
            assert name == "daily"
            end = date.fromisoformat(params["end_date"])
            return [dict(ts_code=params["ts_code"], trade_date=(end-timedelta(days=i)).strftime("%Y%m%d"),
                         close=11, pre_close=10) for i in range(25)]

    saved = quotes.capture(Daily(), tmp_path)
    assert quotes.load(tmp_path) == saved

    async def exercise():
        app = quotes.create_app(saved)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://127.0.0.1") as client:
            page = await client.get("/")
            assert page.status_code == 200 and "Tushare" in page.text
            assert all(s in page.text for s in quotes.BASKET)
            assert "未核验" in page.text and 'id="preview-draft"' not in page.text
            assert (await client.get("/?window=5&day="+min(saved["days"]))).status_code == 200
            assert (await client.get("/?day=1999-01-01")).status_code == 404
            assert (await client.get("/?window=3")).status_code == 422
            assert (await client.get("/export")).status_code == 404
    asyncio.run(exercise())
    path = tmp_path / "quotes.json"
    data = json.loads(path.read_text())
    data["days"].pop(max(data["days"]))
    path.write_text(json.dumps(data))
    with pytest.raises(ProviderError):
        quotes.load(tmp_path)
