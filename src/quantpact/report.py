"""Numerical decisions stay in Python. Never combine different days, pools or releases."""
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from .reference import COUNTS
from .snapshot import Release


@dataclass(frozen=True)
class Request:
    day: str
    pool: str
    product: str
    release: Release


@dataclass(frozen=True)
class Fact:
    request: Request
    status: str
    value: int | None


def percent(n, total):
    if n is None or not total:
        return None
    return float((Decimal(n) * 100 / total).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class Report:
    day: str
    pool: str
    facts: tuple[Fact, ...]
    advance: float | None
    ma20: float | None

    @property
    def counts(self):
        return [f.value for f in self.facts]

    @property
    def complete(self):
        return all(f.status == "OK" for f in self.facts)


def build_report(facts: list[Fact], release: Release) -> Report:
    by_product = {f.request.product: f for f in facts}
    if len(facts) != len(COUNTS) or by_product.keys() != set(COUNTS):
        raise ValueError("指标重复或缺失")
    first = facts[0].request
    for f in facts:
        r = f.request
        if (r.release != release or r.day != first.day or r.pool != first.pool
                or f.value is not None and (type(f.value) is not int or f.value < 0) or (f.status == "OK") != (f.value is not None)):
            raise ValueError("查询日期、范围、状态或数量不匹配")
    ordered = tuple(by_product[p] for p in COUNTS)
    total, up, down, flat, eligible, above = [f.value for f in ordered]
    if None not in (up, down, flat, total) and up + down + flat != total:
        raise ValueError("涨跌平合计与交易家数不符")
    if ((total is not None and eligible is not None and eligible > total)
            or (eligible is not None and above is not None and above > eligible)):
        raise ValueError("均线样本数量不符")
    return Report(first.day, first.pool, ordered, percent(up, total), percent(above, eligible))
