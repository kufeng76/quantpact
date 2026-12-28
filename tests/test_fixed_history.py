"""No live access. Fake payloads exercise only the arithmetic and completeness rules."""
from datetime import timedelta
import pytest

from quantpact.local_io import BASKET
from quantpact.fixed_history import normalize, START, END, SOURCE, POOL
from quantpact.providers.pro import ProviderError


def fixture():
    dates = [START + timedelta(days=i) for i in range((END-START).days+1)]
    opened = [d.isoformat() for d in dates if d.weekday()<5]
    def bars():
        return [[d, "10","10","10","10","7"] for d in opened]
    payload = {"sh000001":bars(), "sz399001":bars()}
    for i,ts in enumerate(BASKET):
        payload[f"listing-{i}"] = ["2019-01-01"]
        payload[f"daily-{i}"] = [dict(ts_code=ts,trade_date=d.replace("-",""),close="10",pre_close="10",
                                      vol="7",amount="21") for d in opened]
        payload[f"bars-{i}"] = bars()
        payload[f"hfq-{i}"] = [dict(d="2019-01-01",f="1"),dict(d="1900-01-01",f="1")]
    return payload


def test_history(tmp_path):
    raw = fixture()
    raw["hfq-0"].insert(0,dict(d=END.isoformat(), f="1.25"))
    raw["daily-0"][-1]["pre_close"] = "8"
    inputs, refs = normalize(raw,tmp_path)
    assert len(refs) == 20 and len(inputs.bars) == 880
    assert refs[-1]["counts"]["above_ma20_count"] == 1
    assert refs[0]["counts"]["above_ma20_count"] == 0
    assert refs[0]["counts"]["flat_count"] == 20
    assert POOL == "PILOT20" and SOURCE != "quantpact-synthetic"


@pytest.mark.parametrize("name,change", [
    ("sz399001",None), ("sh000001",None), ("listing-3",None), ("daily-1",dict(vol=0)),
    ("daily-1",dict(amount=-1)), ("daily-1",None), ("daily-1",dict(ts_code=BASKET[0])),
    ("daily-1",dict(close="11")), ("daily-1",dict(pre_close="9")), ("bars-1",None),
    ("hfq-2",None), ("hfq-2",dict(f=0)), ("hfq-2",dict(f=True)), ("hfq-2",dict(d="2026-11-11"))])
def test_incomplete(tmp_path,name,change):
    raw = fixture()
    if change is None:
        raw[name].pop(0)
    else:
        raw[name][1 if name.startswith("daily") else 0].update(change)
    with pytest.raises(ProviderError):
        normalize(raw,tmp_path)


def test_volume_and_unexpected_dates(tmp_path):
    raw = fixture()
    raw["bars-1"][0][5] = "7.51"
    with pytest.raises(ProviderError):
        normalize(raw,tmp_path)
    raw = fixture()
    raw["daily-0"].append(raw["daily-0"][0])
    with pytest.raises(ProviderError):
        normalize(raw,tmp_path)


def test_bad_volume_and_bad_calendar(tmp_path):
    raw = fixture()
    raw["sh000001"][0][5] = "0"
    with pytest.raises(ProviderError):
        normalize(raw,tmp_path)
    raw = fixture()
    raw["daily-1"][2]["close"] = "1e99999"
    with pytest.raises(ProviderError):
        normalize(raw,tmp_path)


def test_cross_check_refuses_factor_without_reference_change(tmp_path):
    raw = fixture()
    raw["hfq-0"].insert(0,dict(d=END.isoformat(), f="1.25"))
    with pytest.raises(ProviderError):
        normalize(raw,tmp_path)


def test_private_public_boundary(monkeypatch,tmp_path):
    from quantpact.providers.fixed import capture
    monkeypatch.setenv("QUANTPACT_OFFLINE","1")
    with pytest.raises(ProviderError,match="离线"):
        capture(tmp_path/"private")
    assert not (tmp_path/"private").exists()


def test_public_parser_and_code_boundary():
    import httpx
    import json
    from quantpact.providers.fixed import public_data
    seen = []
    def reply(req):
        assert req.method == "GET" and "authorization" not in req.headers
        seen.append(req.url.host)
        if req.url.host == "web.ifzq.gtimg.cn":
            code = req.url.params["param"].split(",")[0]
            return httpx.Response(200,json=dict(code=0,data={code:{"day":[["2026-12-23","1","1","1","1","1","drop"]]}}))
        if req.url.host == "finance.sina.com.cn":
            name = req.url.path.split("/")[-2]
            obj = dict(total=1,data=[dict(d="2019-01-01",f="1.32")])
            return httpx.Response(200,text=f"var {name}hfq={json.dumps(obj)}\n/* ignored */")
        assert req.url.host == "vip.stock.finance.sina.com.cn"
        code = req.url.path.split("/")[-1][:6]
        return httpx.Response(200,content=(code+" <td>上市日期</td> 2019-01-01").encode("gb18030"))
    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        data = public_data(client, delay=lambda _:None)
    assert len(seen) == len(data) == 62
    assert data["listing-1"] == ["2019-01-01"] and len(data["bars-0"][0]) == 6
    with httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(302,headers={"Location":"https://invalid"}))) as client:
        with pytest.raises(ProviderError):
            public_data(client,delay=lambda _:None)
