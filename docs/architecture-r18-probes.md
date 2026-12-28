# R18 架构评审 · 离线复现

> 历史记录，适用于 R24 或更早版本。原命令、文件位置和部署方式请在相应历史提交中复核。当前版本见 [R25 使用与恢复](baseline-r25.md)。

[返回总体架构评审](architecture-r18.md)

以下为第二轮复测脚本。适用于两仓 `baseline/2026-12-23-r18` 与已安装的 QuantPact 虚拟环境。使用临时 HOME、临时行情目录和进程内 HTTP 请求，不连接外部提供方或正式端口。代码中的 `live=True` 仅满足模拟客户端接口，`rows` 直接构造固定行。

在 QuantPact 根目录执行下列命令，会提取本页的 Python 代码块并运行。合成数据仅在临时目录中存在。

```sh
(
  set -eu
  umask 077
  export HOME="$(mktemp -d)"
  unset QUANTPACT_LLM_CONFIG TUSHARE_TOKEN
  export QUANTPACT_OFFLINE=1
  sed -n '/^```python$/,/^```$/p' docs/architecture-r18-probes.md | sed '1d;$d' > "$HOME/probe.py"
  test -s "$HOME/probe.py"
  .venv/bin/python -IBu "$HOME/probe.py"
)
```

脚本检查两类冲突各五次，核对导出文本，再测六项耗时。计时行依次给出操作、含两次预热的分析调用次数、20 次正式测量的 P50 与 P95 毫秒值。最后三行是完整、缺一只、整日缺失时的自选状态，输出包括观测日数、目标中间日是否存在、最新日期。断言记录的是 R18 原状，后续修复应改写预期。

另可按[正式基线的复核查询决策步骤](baseline-r18.md)读取已核验的合成测量资料。判定器返回 `decision=keep` 且退出码 1，表示候选未达采用线。运行异常或缺失判定内容不会被视为通过。

```python
from pathlib import Path
import re, runpy, tempfile, threading, statistics, time
from unittest.mock import patch
from datetime import datetime, date, timedelta
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient
from quantpact import market, quotes, watchlist as wl, quote_data, model_settings
from quantpact.providers.pro import ProviderError

@contextmanager
def hold(obj, attr, fail=False):
    real = getattr(obj, attr)
    entered, resume = threading.Event(), threading.Event()
    def paused(*a, **kw):
        entered.set()
        assert resume.wait(20)
        if fail:
            raise ProviderError("synthetic")
        return real(*a, **kw)
    with patch.object(obj, attr, paused):
        try:
            yield entered
        finally:
            resume.set()

def probe(root):
    model_settings.SETTINGS = root / 'settings.json'
    w = root / "watch"
    b = runpy.run_path("tools/benchmark_research.py")["build_batch"](root)
    app = quotes.create_app(None, watch_root=w, market_root=root)
    with TestClient(app, base_url="http://127.0.0.1") as web, ThreadPoolExecutor(1) as pool:
        web.headers["X-QuantPact"] = re.search('name="market-token" content="([^"]+)"',web.get("/").text)[1]
        now = datetime(2026,1,6,16,30,tzinfo=quotes.ZONE)
        for i in range(5):
            state = wl.save(w, ["000001.SZ"], wl.read(w)["revision"], automatic=True)
            edit = dict(codes="600000", revision=state["revision"], automatic=False)
            with hold(quote_data,"fetch",True) as enter:
                job = pool.submit(wl.update,w,now=now,client=object(),scheduled=True)
                assert enter.wait(5)
                resp = web.post("/api/watchlist",json=edit)
                print("watch",resp.status_code,resp.json())
                assert resp.status_code == 409 and "正在刷新" in resp.json()["detail"]
            job.result()
            assert web.post("/api/watchlist",json=edit).status_code==200
        body = dict(digest=b["digest"], day=max(b["days"]), format="issue15", topic="board", version=0)

        def post(op, **extra):
            return web.post("/api/market/"+op,json=dict(body,**extra))

        def save():
            body["notes"]="观察记录"+("甲" if body["version"]%2 else "乙")
            body["version"]=post("save").raise_for_status().json()["version"]

        save()
        for i in range(5):
            proof=post("preview").raise_for_status().json()
            assert not proof["pending"]
            with hold(market,"analyze") as enter:
                job=pool.submit(post,"export",review=proof["review"],checks=[True]*3)
                assert enter.wait(5)
                r=post("save",notes="修改")
                print("save",r.status_code,r.json())
                assert r.status_code == 409 and r.json()["code"] == "MARKET_BUSY"
            assert job.result().raise_for_status().text==proof["text"]
            save()
        for op in ("load","analyze","boards","topics","invalid","export"):
            samples=[]
            if op=="export":
                proof=post("preview").raise_for_status().json()
            with patch.object(market,"analyze",wraps=market.analyze) as analyze:
                for i in range(22):
                    t=time.perf_counter()
                    if op=="load":
                        market.load(root)
                    elif op=="analyze":
                        market.analyze(b,body["day"])
                    elif op=="export":
                        assert post(op,review=proof["review"],checks=[True]*3).raise_for_status().text==proof["text"]
                    else:
                        r=post("ask",preset=op)
                        assert r.status_code==(422 if op=="invalid" else 200), r.text
                    if i>=2:
                        samples.append((time.perf_counter()-t)*1000)
                assert analyze.call_count == (0 if op == "load" else 22)
                print(op,analyze.call_count,round(statistics.median(samples),2),round(sorted(samples)[18],2))

with tempfile.TemporaryDirectory() as tmp:
    probe(Path(tmp))


class Feed:
    live = True
    omit = set()
    def rows(self, api, params):
        assert api == "daily"
        code = params["ts_code"]
        return [dict(ts_code=code, trade_date=d.strftime("%Y%m%d"),close=11,pre_close=10)
                for i in range(45) if (d:=now.date()-timedelta(days=i)).weekday()<5
                and (d,code) not in self.omit]

now=datetime(2026,1,6,16,30,tzinfo=quotes.ZONE)
codes=["000001.SZ","600000.SH"]
gap=date(2025,12,29)
with tempfile.TemporaryDirectory() as tmp:
    w=Path(tmp)
    feed=Feed()
    def update():
        s=wl.update(w,now=now,client=feed)
        days=s["record"]["days"]
        print("watch dates",s["status"],len(days),gap.isoformat() in days,max(days))
        return s["status"],len(days),gap.isoformat() in days
    wl.save(w,codes,wl.read(w)["revision"])
    assert update()==("ok",32,True)
    feed.omit={(gap,codes[0])}
    assert update()==("failed",32,True)
    feed.omit.add((gap,codes[1]))
    assert update()==("ok",31,False)
```
