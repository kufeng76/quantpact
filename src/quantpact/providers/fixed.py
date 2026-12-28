"""Bounded, explicit one-shot collection. Credentials go only to the existing Pro client."""
from datetime import datetime
from decimal import Decimal
import json
import os
import re
import time

import httpx

from ..common import ZONE
from ..fixed_history import START, END, INDEXES, ensure, normalize
from ..local_io import BASKET, read_token
from ..participants import unique_fields as _unique
from .pro import ProClient, ProviderError


class PriceClient(ProClient):
    fields = {"daily": (*ProClient.fields["daily"], "vol", "amount")}


def public_data(client, delay=time.sleep):
    def get(url):
        delay(0.7)
        with client.stream("GET",url) as reply:
            ensure(reply.status_code == 200, "公开历史数据源不可用")
            data = bytearray()
            for block in reply.iter_bytes():
                ensure(len(data)+len(block) < 1024*1024, "公开数据响应过大")
                data.extend(block)
            return bytes(data)

    def bars(name):
        body = get(f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={name},day,{START},{END},62,")
        obj = json.loads(body, object_pairs_hook=_unique)
        ensure(obj["code"] == 0)
        # Keep date, prices and volume only. Never store provider scripts or auxiliary quotes.
        return [row[:6] for row in obj["data"][name]["day"]]

    output = {name:bars(name) for name in INDEXES}
    for i, code in enumerate(BASKET):
        name = code[-2:].lower()+code[:6]
        output[f"bars-{i}"] = bars(name)
        script = get(f"https://finance.sina.com.cn/realstock/company/{name}/hfq.js")
        first = script.splitlines()[0].decode("ascii")
        prefix = "var " + name + "hfq="
        ensure(first.startswith(prefix), "复权证券代码不匹配")
        factors = json.loads(first[len(prefix):].rstrip(";"), object_pairs_hook=_unique)
        ensure(factors["total"] == len(factors["data"]), "复权序列不完整")
        output[f"hfq-{i}"] = factors["data"]
        html = get("https://vip.stock.finance.sina.com.cn/corp/go.php/vISSUE_NewStock/stockid/"
                   + code[:6] + ".phtml").decode("gb18030", "replace")
        text = re.sub("<[^>]+>", " ", html)
        ensure(code[:6] in text, "上市证券代码不匹配")
        output[f"listing-{i}"] = re.findall(r"上市日期\s+(\d{4}-\d{2}-\d{2})", text)
    return output


def capture(out, *, token_file=None):
    ensure(END < datetime.now(ZONE).date(), "不能查询尚未结束的日期")
    ensure(os.environ.get("QUANTPACT_OFFLINE") != "1", "离线环境拒绝采集")
    out.mkdir(parents=True, mode=0o700, exist_ok=True)
    ensure(not out.is_symlink() and not out.stat().st_mode & 0o077, "请使用独立的私有采集目录")
    raw = {}
    with PriceClient(read_token(token_file), live=True) as client:
        for i, code in enumerate(BASKET):
            rows = client.rows("daily", dict(ts_code=code, start_date=START.strftime("%Y%m%d"),
                                              end_date=END.strftime("%Y%m%d")))
            ensure(not client.duplicates, "日线重复")
            raw[f"daily-{i}"] = [{k:format(v,"f") if isinstance(v,Decimal) else v for k,v in r.items()}
                                 for r in rows]
    try:
        with httpx.Client(trust_env=False,follow_redirects=False,timeout=15) as client:
            raw.update(public_data(client))
    except (httpx.HTTPError, KeyError, ValueError, TypeError, IndexError, RecursionError):
        raise ProviderError("公开行情、上市信息或后复权序列读取失败，未发布新批次") from None
    return normalize(raw, out / "captures")
