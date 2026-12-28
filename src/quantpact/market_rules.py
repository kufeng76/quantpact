"""Classification and validation shared by collection and research."""

from decimal import Decimal
import re

from dataclasses import dataclass
from .providers.pro import ProviderError
from .providers.tushare import _date, _number


@dataclass(frozen=True)
class Coverage:
    matched: int
    missing: int
    extra: int
    reference_duplicates: int
    actual_duplicates: int

    @property
    def exact(self):
        return self.matched > 0 and not any((
            self.missing, self.extra, self.reference_duplicates, self.actual_duplicates,
        ))


def compare_members(reference, actual):
    """Local sample screening only. Never establishes delivery or authorization."""
    def distinct(members):
        if isinstance(members, (str, bytes)):
            raise ValueError("股票集合格式无效")
        codes = set()
        total = 0
        for code in members:
            if not isinstance(code, str) or not code.strip():
                raise ValueError("股票标识无效")
            codes.add(code)
            total += 1
        return codes, total - len(codes)

    ref, ref_duplicates = distinct(reference)
    observed, duplicates = distinct(actual)
    matched = len(ref & observed)
    return Coverage(matched, len(ref) - matched, len(observed) - matched, ref_duplicates, duplicates)


def exchange(number):
    if number.startswith(("600", "601", "603", "605", "688", "689")):
        return "SH"
    if number.startswith(("000", "001", "002", "003", "300", "301")):
        return "SZ"
    return None


def eligible(code):
    return (
        bool(re.fullmatch(r"[0-9]{6}\.(SH|SZ)", code))
        and exchange(code[:6]) == code[-2:]
        and not code.startswith("689")
    )


def daily_rows(rows, day, reference):
    values = {}
    for r in rows:
        c = r["ts_code"]
        if _date(r["trade_date"]) != day or c in values:
            raise ProviderError("日线日期错位或代码重复")
        if not eligible(c):
            continue
        amount = r["amount"]
        if type(amount) not in (int, Decimal) or not 0 <= amount < 10**13:
            raise ProviderError("成交额异常")
        values[c] = [_number(r["close"]), _number(r["pre_close"]), str(amount)]
    coverage = compare_members(reference, values)
    if not reference or coverage.matched * 10 < len(reference) * 9:
        raise ProviderError("当日沪深样本与参考目录交集不足 90%，已停止替换")
    return values


def board(code):
    if code.startswith("688"):
        return "科创板"
    if code.startswith("30"):
        return "创业板"
    return "沪市主板" if code.endswith("SH") else "深市主板"


def rising(rows):
    if not isinstance(rows, dict):
        raise ValueError("日线应按代码唯一索引")
    return {c for c, (price, ref, _) in rows.items() if Decimal(price) > Decimal(ref)}
