"""Local short names and search initials, independent of quote records."""
from datetime import date
import json
import re

import httpx

from .market_rules import exchange
from .local_io import HOME, _write_json

ROOT = HOME.parent / "watchlist"
URL = "https://www.cninfo.com.cn/new/data/szse_stock.json"
# Offline labels for the fixed PILOT20, checked against SSE/SZSE on 2026-12-22.
PILOT_NAMES = {
    "600000.SH": "浦发银行", "600036.SH": "招商银行", "600276.SH": "恒瑞医药",
    "600309.SH": "万华化学", "600519.SH": "贵州茅台", "600900.SH": "长江电力",
    "601318.SH": "中国平安", "601398.SH": "工商银行", "601888.SH": "中国中免",
    "603259.SH": "药明康德", "000001.SZ": "平安银行", "000333.SZ": "美的集团",
    "000651.SZ": "格力电器", "000858.SZ": "五粮液", "002230.SZ": "科大讯飞",
    "002415.SZ": "海康威视", "002594.SZ": "比亚迪", "300059.SZ": "东方财富",
    "300750.SZ": "宁德时代", "300760.SZ": "迈瑞医疗",
}
PILOT_INITIALS = {
    "600000.SH": "PFYH", "600036.SH": "ZSYH", "600276.SH": "HRYY",
    "600309.SH": "WHHX", "600519.SH": "GZMT", "600900.SH": "CJDL",
    "601318.SH": "ZGPA", "601398.SH": "GSYH", "601888.SH": "ZGZM",
    "603259.SH": "YMKD", "000001.SZ": "PAYH", "000333.SZ": "MDJT",
    "000651.SZ": "GLDQ", "000858.SZ": "WLY", "002230.SZ": "KDXF",
    "002415.SZ": "HKWS", "002594.SZ": "BYD", "300059.SZ": "DFCF",
    "300750.SZ": "NDSD", "300760.SZ": "MRYL",
}


def _validate(names):
    if not isinstance(names, dict) or not names.keys() >= PILOT_NAMES.keys():
        raise ValueError("incomplete directory")
    for code, name in names.items():
        if (not re.fullmatch(r"[0-9]{6}\.(SH|SZ)", code) or code[-2:] != exchange(code[:6])
                or not isinstance(name, str) or not re.fullmatch(r"[^<>\x00-\x1f]{1,32}", name)
                or not name.strip()):
            raise ValueError("invalid stock label")
    return names


def _initials(names, values):
    result = {code: value for code, value in PILOT_INITIALS.items()
              if names.get(code) == PILOT_NAMES[code]}
    if isinstance(values, dict):
        for code, value in values.items():
            if code in names and isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9]{1,32}", value):
                result[code] = value.upper()
    return result


def _read(root):
    try:
        path = root / "names.json"
        if path.is_symlink():
            raise ValueError
        data = json.loads(path.read_bytes())
        names = _validate(data["names"])
        # A legacy names-only file remains usable and can be upgraded the same day.
        day = date.fromisoformat(data["date"]) if isinstance(data.get("initials"), dict) else None
        return day, names, _initials(names, data.get("initials"))
    except (ValueError, TypeError, OSError, KeyError):
        return None, PILOT_NAMES, PILOT_INITIALS


def load(root=ROOT):
    return _read(root)[1]


def directory(root=ROOT):
    _, names, initials = _read(root)
    return {"names": names, "initials": initials}


def refresh(root, today, *, client=None):
    """Called under the watchlist lock. Never send personal codes or credentials."""
    previous, cached, old_initials = _read(root)
    if previous == today:
        return
    try:
        response = (client.get(URL) if client else httpx.get(URL, timeout=5, trust_env=False))
        rows = response.raise_for_status().json()["stockList"]
        names, initials = {}, {}
        for row in rows:
            if row["category"] not in ("A股", "CDR"):
                continue
            number = row["code"]
            market = exchange(number)
            if not market:
                continue
            code = number + "." + market
            name = row["zwjc"].strip()
            if names.setdefault(code, name) != name:
                raise ValueError("conflicting stock labels")
            value = row.get("pinyin")
            if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9]{1,32}", value):
                initials[code] = value.upper()
            elif cached.get(code) == name and code in old_initials:
                initials[code] = old_initials[code]
        # A partial response must not replace a usable local directory.
        if len(names) < len(cached) * 0.95:
            return
        _write_json(root / "names.json", {"date": today.isoformat(), "names": _validate(names),
                                         "initials": initials})
    except (httpx.HTTPError, OSError, ValueError, KeyError, TypeError, AttributeError):
        return
