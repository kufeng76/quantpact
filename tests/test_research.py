import asyncio
from datetime import date, timedelta
import httpx
import pytest
from quantpact import quotes, market

def test_entry(tmp_path):
    async def run():
        app = quotes.create_app(None, watch_root=tmp_path/'watch', market_root=tmp_path/'market')
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as web:
            home = await web.get('/')
            assert '市场研究' in home.text and '更新市场' in home.text
            assert '添加自选股' in (await web.get('/?pool=watch')).text
            assert (await web.post('/api/market/update',json={})).status_code == 403
    asyncio.run(run())


def test_equal_counts_do_not_mean_same_universe():
    from quantpact.market_rules import compare_members
    result = compare_members(["600000.SH", "000001.SZ"], ["600000.SH", "000002.SZ"])
    assert result.extra == result.missing == 1 and not result.exact


class Feed:
    def __init__(self, day):
        self.day = day
        self.dates = [(day - timedelta(days=i)).strftime("%Y%m%d") for i in range(24)]

    def rows(self, name, params):
        if name == "daily":
            return [dict(ts_code=c,trade_date=params["trade_date"], close=price,pre_close=10,amount=100000)
                    for c,price in [("000001.SZ",11),("600001.SH",9),("300001.SZ",10),("920001.BJ",20)]]
        if name == "stock_basic":
            return [dict(ts_code="000001.SZ",industry="银行")]
        raise market.ProviderError("无权限")


def test_capture(tmp_path):
    sample = Feed(date(2026, 1, 6))
    ref = ["000001.SZ","600001.SH","300001.SZ"]
    data = market.capture(sample,sample.day,ref)
    assert len(data["days"]) == 24 and len(data["days"]["2026-01-06"]) == 3
    assert data["limits"] is None
    with pytest.raises(ValueError):
        market.capture(sample,sample.day,ref+["600002.SH"])
    orig = sample.rows
    sample.rows = lambda name, p: orig(name,p)*2 if name=="daily" else orig(name,p)
    with pytest.raises(ValueError):
        market.capture(sample,sample.day,ref)


def batch(root):
    data = market.capture(Feed(date(2026,1,6)),date(2026,1,6),["000001.SZ","600001.SH","300001.SZ"])
    data["indices"]={"000001.SH":{"2026-01-06":["110","100"]}}
    data.update(source="tushare.daily", fetched="2026-01-06T16:31:00+08:00")
    return market.publish(root,data)


def test_summary(tmp_path):
    data=batch(tmp_path)
    last=market.analyze(data)
    assert (last["up"],last["down"],last["flat"],last["amount"]) == (1,1,1,"3.00")
    assert last["ma"] == 0 and last["eligible"]==3 and last["limits"] is None
    assert market.analyze(data,min(data["days"]))["ma"] is None
    assert sum(g["n"] for g in last["boards"]) == 3
    assert last["indices"][0]["change"] == "+10.00%"
    path=tmp_path/"latest.json"
    path.write_bytes(path.read_bytes().replace(b"000001",b"000002"))
    with pytest.raises(ValueError):
        market.load(tmp_path)


def test_research_and_review(tmp_path):
    from quantpact import research
    d = batch(tmp_path)
    s = market.analyze(d)
    assert "33.33%" in research.answer(s,"overview")
    assert "未取得" in research.answer(s,"limits")
    assert "无" in research.answer(s,"industry") or "银行" in research.answer(s,"industry")
    assert "未复权" in research.answer(s,"ma20")
    assert len(research.topics(s)) == 3
    for key in research.topics(s):
        text = research.article(s,key,"作者补充","待核实")
        assert "2026-01-06" in text and "仅供本机" in text and "待核实" in text
        assert s["digest"] in text and "自选" not in text


def test_review_bound_to_batch(tmp_path):
    import re
    d=batch(tmp_path)
    async def run():
        app = quotes.create_app(None, watch_root=tmp_path/'watch', market_root=tmp_path)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as web:
            home=await web.get('/')
            web.headers['X-QuantPact']=re.search('name="market-token" content="([^"]+)"',home.text)[1]
            req=dict(day=max(d['days']),digest=d['digest'],topic='board',notes='观察记录',title='')
            assert (await web.post('/api/market/export',json=req)).status_code==409
            result=(await web.post('/api/market/preview',json=req)).json()
            assert "观察记录" in result["text"]
            req.update(review=result["review"],checks=[True]*3)
            assert (await web.post('/api/market/export',json=dict(req,title='已修改'))).status_code==409
            assert (await web.post('/api/market/export',json=dict(req,checks=[1]*3))).status_code==409
            assert (await web.post('/api/market/export',json=req)).text==result["text"]
            assert (await web.post('/api/market/ask',json=dict(req,preset="trend"))).status_code==200
            assert (await web.post('/api/market/ask',json=dict(req,question="明天买入哪些个股"))).status_code==422
            d.pop("digest")
            d['fetched']="2026-01-06T17:33:00+08:00"
            market.publish(tmp_path,d)
            assert (await web.post('/api/market/export',json=req)).status_code==409
            assert len(list((tmp_path/'editions').glob('*.md')))==1
    asyncio.run(run())


def test_public_indices_do_not_mix_dates_or_credentials():
    def response(request):
        code = request.url.params["indexCode"]
        assert "token" not in str(request.url) and not request.content
        return httpx.Response(200,json={"code":"200","data":[
            dict(indexCode=code,indexNameCn="沪深300",tradeDate="20260106", close=110, change=10),
            dict(indexCode=code,indexNameCn="沪深300",tradeDate="20260107", close=120, change=10)]})
    with httpx.Client(transport=httpx.MockTransport(response)) as c:
        indices = market.benchmarks(["2026-01-06"],c)
    assert indices == {"000300.SH":{"2026-01-06":["110","100"]}}


def test_industry_distinct_from_board_and_equal_weight(tmp_path):
    from quantpact import research
    data=batch(tmp_path)
    data["sectors"]={"000928.SH":{"2026-01-06":["11","10"]}}
    data["industries"]={}
    s=market.analyze(data)
    assert s["sectors"][0]["change"]=="+10.00%"
    assert "中证能源指数" in research.answer(s,"industry")
    assert "等权" not in research.answer(s,"industry")
    assert not market.analyze(data,min(data["days"]))["sectors"]


def test_scheduled_market_skips_disabled_and_same_slot(tmp_path, monkeypatch):
    from datetime import datetime
    calls=[]
    now = datetime(2026,1,6,16,30,tzinfo=quotes.ZONE)
    monkeypatch.setattr(market.stock_names,"refresh", lambda *args: calls.append(1))
    assert market.update(tmp_path,scheduled=True,now=now) is None
    market._write_json(tmp_path/"status.json",dict(automatic=True))
    assert market.update(tmp_path,scheduled=True,now=now)["message"].startswith("更新未完成")
    assert market.update(tmp_path,scheduled=True,now=now) is None
    assert len(calls)==1
    market.update(tmp_path,scheduled=True,now=now+timedelta(hours=1))
    assert len(calls)==2


def test_question_scope_and_offline(tmp_path,monkeypatch):
    from quantpact import research
    monkeypatch.setenv("QUANTPACT_OFFLINE","1")
    s=market.analyze(batch(tmp_path))
    def classify(text):
        return asyncio.run(research.classify(text,s))[0]
    assert classify("推荐三个公众号选题")=="topics"
    assert classify("今天的成交额") is None
    assert classify("所选日的涨跌分布")=="overview"
    assert classify("给我推荐明天买入的股票") is None
    assert classify("近五日上涨比例")=="trend"
    assert classify("上周行业排名") is None
    assert classify("复盘行业")=="industry"
    assert "中证" not in research.answer(s,"industry")


def test_reject_unverified_review_and_incomplete_prices(tmp_path):
    s=market.analyze(batch(tmp_path))
    assert sum(v for _, v in s["bins"]) == s["n"]
    bad=dict(ts_code="000001.SZ", trade_date="20260106",close=9,pre_close=0,amount=1)
    for row in [bad,dict(bad,pre_close=10,amount=-1),dict(bad,pre_close=10,trade_date="20260105")]:
        with pytest.raises(ValueError):
            market.daily_rows([row],date(2026,1,6),["000001.SZ"])


def test_cloud_disclosure_and_shortcuts(tmp_path, monkeypatch):
    import re
    from unittest.mock import AsyncMock
    from quantpact.model import Intent

    d = batch(tmp_path)
    config = tmp_path / "llm.yaml"
    config.write_text("""llm:
  default: hosted
  allow_cloud: true
  models:
    hosted:
      model: openai/gpt-4o-mini
      api_key_env: TEST_LLM_KEY
""")
    monkeypatch.delenv("QUANTPACT_OFFLINE", raising=False)
    monkeypatch.setenv("QUANTPACT_LLM_CONFIG", str(config))
    monkeypatch.setenv("TEST_LLM_KEY", "fake-test-key")
    mock = AsyncMock(return_value=Intent(intent="up"))
    monkeypatch.setattr("quantpact.model.LLMService.classify", mock)

    async def run():
        app = quotes.create_app(None, watch_root=tmp_path / 'watch', market_root=tmp_path)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as web:
            home = await web.get('/')
            assert "云端模型 openai/gpt-4o-mini" in home.text and "fake-test-key" not in home.text
            web.headers['X-QuantPact'] = re.search('name="market-token" content="([^"]+)"', home.text)[1]
            req = dict(day=max(d['days']), digest=d['digest'])
            assert (await web.post('/api/market/ask', json=dict(req, preset="trend"))).status_code == 200
            mock.assert_not_called()
            reply = await web.post('/api/market/ask', json=dict(req, question="上涨占比是多少？"))
            assert "云端模型" in reply.json()["source"]
            mock.assert_awaited_once()
    asyncio.run(run())
