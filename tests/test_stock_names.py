from datetime import date, timedelta
import asyncio
from html import unescape
import json
import re

import httpx

from quantpact import quotes, stock_names, watchlist


def test_directory_refresh_and_fallback(tmp_path):
    calls = []
    def download(request):
        assert str(request.url) == stock_names.URL and not request.content
        calls.append(request)
        return httpx.Response(200, json={"stockList": [
            {"category": "A股", "code": code[:6], "zwjc": name}
            for code, name in stock_names.PILOT_NAMES.items()] + [
                {"category": "A股", "code": "000002", "zwjc": "万科A"},
                {"category": "B股", "code": "200002", "zwjc": "其他"}]})

    assert set(stock_names.load(tmp_path)) == set(quotes.BASKET)
    today = date.today()
    with httpx.Client(transport=httpx.MockTransport(download)) as client:
        for _ in range(2):
            stock_names.refresh(tmp_path, today, client=client)
    assert len(calls) == 1
    cached = stock_names.load(tmp_path)
    assert cached["000002.SZ"] == "万科A" and len(cached) == 21
    for response in (httpx.Response(503), httpx.Response(200, json={"stockList":[]}),
                     httpx.Response(200, content=b"broken")):
        with httpx.Client(transport=httpx.MockTransport(lambda req, response=response: response)) as client:
            stock_names.refresh(tmp_path, today + timedelta(days=1), client=client)
        assert stock_names.load(tmp_path) == cached
    (tmp_path/"names.json").write_text("broken")
    assert stock_names.load(tmp_path) == stock_names.PILOT_NAMES


def test_name_first_in_personal_history_sample_and_editor(tmp_path):
    sample = dict(fetched="2025-03-04T16:33:00+08:00", end="2025-03-04",
                  days={"2025-03-04":[["002230.SZ","37.30","34.76"],["600519.SH","10","11"],
                                      ["600999.SH","11","11"]]})
    watchlist.save(tmp_path, ["002230.SZ"], "empty")
    async def exercise():
        app = quotes.create_app(sample, watch_root=tmp_path)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://127.0.0.1") as client:
            page = (await client.get("/?pool=sample&day=2025-03-04")).text
            table = page.split("<table>")[1]
            assert table.index("股票名称") < table.index("股票代码") < table.index("收盘价")
            assert table.index("科大讯飞") < table.index("002230.SZ") < table.index("贵州茅台")
            assert "名称待补" in table and "600999.SH" in table
            editor = re.search(r'data-names="([^"]+)"', (await client.get("/")).text)
            assert json.loads(unescape(editor[1])) == {"002230.SZ": "科大讯飞"}
            assert (await client.get("/api/stock-names")).json()["600519.SH"] == "贵州茅台"
    asyncio.run(exercise())


def test_upgrade_directory_and_preserve_initials(tmp_path):
    today = date.today()
    path = tmp_path / "names.json"
    old = {**stock_names.PILOT_NAMES, "000002.SZ": "万科A"}
    path.write_text(json.dumps({"date": today.isoformat(), "names": old}))
    directory = stock_names.directory(tmp_path)
    assert directory["names"] == old
    assert directory["initials"]["600519.SH"] == "GZMT"
    rows = [{"category": "A股", "code": code[:6], "zwjc": name}
            for code, name in old.items()]
    rows[-1]["pinyin"] = "wka"
    with httpx.Client(transport=httpx.MockTransport(
            lambda req: httpx.Response(200, json={"stockList": rows}))) as client:
        stock_names.refresh(tmp_path, today, client=client)
        assert stock_names.directory(tmp_path)["initials"]["000002.SZ"] == "WKA"
        rows[-1]["pinyin"] = "invalid!"
        stock_names.refresh(tmp_path, today + timedelta(days=1), client=client)
        assert stock_names.directory(tmp_path)["initials"]["000002.SZ"] == "WKA"
        rows[-1]["zwjc"] = "新的简称"
        stock_names.refresh(tmp_path, today + timedelta(days=2), client=client)
        assert "000002.SZ" not in stock_names.directory(tmp_path)["initials"]
    assert stock_names.load(tmp_path)["000002.SZ"] == "新的简称"


def test_search_directory_offline(tmp_path):
    async def exercise():
        app = quotes.create_app(None, watch_root=tmp_path)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://127.0.0.1") as client:
            response = await client.get("/api/stock-directory")
            assert response.status_code == 200
            data = response.json()
            assert data["names"] == stock_names.PILOT_NAMES
            assert data["initials"].keys() == data["names"].keys()
            assert data["initials"]["002230.SZ"] == "KDXF"
            assert 'id="watch-search"' in (await client.get("/")).text
    asyncio.run(exercise())
