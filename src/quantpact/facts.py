"""Date- and snapshot-bound local research evidence. No member IDs leave here."""

from dataclasses import dataclass
from decimal import Decimal

from .common import checksum


@dataclass(frozen=True)
class Fact:
    fact_id: str
    digest: str
    day: str
    source: str
    metric: str
    dates: tuple
    scope: str
    formula: str
    raw: Decimal | None
    unit: str
    display: str
    numerator: int | None
    denominator: int | None
    reason: str
    version: int = 1

    @property
    def status(self):
        return "缺失" if self.reason else "可复算"


def common(dates, days):
    if not dates or len(set(dates)) != len(dates):
        raise ValueError("日期重复或缺失")
    cohort = None
    for day in dates:
        members = days.get(day)
        if not members or len(set(members)) != len(members):
            raise ValueError("缺期或成员重复")
        cohort = set(members) if cohort is None else cohort.intersection(members)
    return cohort


class Facts(dict):
    def __init__(self, data, day):
        super().__init__()
        self.digest, self.day, self.source = data["digest"], day, data["source"]
        self.dates = tuple(sorted(d for d in data["days"] if d <= day))
        if day not in self.dates:
            raise ValueError("缺少所选日期")

    def add(
        self,
        key,
        value,
        unit,
        dates,
        scope,
        formula,
        *,
        num=None,
        den=None,
        reason="",
        digits=2,
        signed=False,
    ):
        if key in self or any(d not in self.dates for d in dates):
            raise ValueError("事实重复或越界")
        raw = None if reason else Decimal(value)
        fmt = ("+" if signed else "") + f".{digits}f"
        display = "—" if reason else format(raw, fmt) + unit
        fid = checksum([self.digest, self.day, self.source, key, dates, scope, formula, 1])
        self[key] = Fact(
            fid,
            self.digest,
            self.day,
            self.source,
            key,
            tuple(dates),
            scope,
            formula,
            raw,
            unit,
            display,
            num,
            den,
            reason,
        )
        return self[key]


def aggregate(rows, codes):
    up, total = 0, Decimal(0)
    for code in codes:
        p, r, amount = map(Decimal, rows[code])
        up += p > r
        total += amount
    return up, total / 100000


def build_facts(data, day, *, totals=None):
    facts = Facts(data, day)
    days = data["days"]
    for d in facts.dates[-20:]:
        rows = days[d]
        if not rows:
            raise ValueError("空观测日")
        up, amount = totals[d] if totals is not None else aggregate(rows, rows)
        n = len(rows)
        facts.add(
            "ratio." + d,
            Decimal(100 * up) / n,
            "%",
            (d,),
            "当期沪深样本",
            "收盘高于参考昨收家数 ÷ 有记录家数",
            num=up,
            den=n,
        )
        facts.add(
            "amount." + d, amount, "亿元", (d,), "当期沪深样本", "成交额合计（千元）÷ 100000", den=n
        )
    for k in (2, 5):
        dates = facts.dates[-k:]
        scope = f"{k}期均有记录"
        if len(dates) < k:
            facts.add(f"common{k}", None, "只", dates, scope, "代码交集", reason=f"不足{k}期")
            continue
        codes = common(dates, days)
        n = len(codes)
        facts.add(f"common{k}", n, "只", dates, scope, "代码交集", digits=0)
        for i, d in enumerate(dates):
            rows = days[d]
            up, amount = aggregate(rows, codes)
            facts.add(
                f"excluded{k}.{i}", len(rows) - n, "只", dates, scope, d + " 样本数减交集", digits=0
            )
            reason = "" if n else "无共同样本"
            facts.add(
                f"fixed{k}.{i}",
                Decimal(100 * up) / n if n else None,
                "%",
                dates,
                scope,
                d + " 上涨家数 ÷ 交集数",
                num=up,
                den=n,
                reason=reason,
            )
            facts.add(
                f"cash{k}.{i}",
                amount,
                "亿元",
                dates,
                scope,
                d + " 交集成交额（千元）÷ 100000",
                den=n,
                reason=reason,
            )
    return facts


def add_groups(facts,groups):
    dates=facts.dates[-3:]
    facts.add("cohort.unclassified",groups["unclassified"],"只",dates,"前期上涨",
              "首期无记录，无法分组",digits=0)
    for label,name in (("new","前期新转涨"),("held","前期连续上涨")):
        group=groups[label]
        total,seen,up=group["total"],group["observed"],group["continued"]
        if total!=seen+group["missing"] or seen!=up+group["other"]:
            raise ValueError("分组计数不一致")
        prefix="cohort."+label+"."
        for metric,formula in (("total","原始家数"),("observed","后一期有记录"),
                              ("continued","后一期上涨"),("other","后一期平盘或下跌"),("missing","后一期未见记录")):
            facts.add(prefix+metric,group[metric],"只",dates,name,formula,digits=0,den=total)
        for metric,num,den,formula in (("rate",up,seen,"后续上涨 ÷ 有记录"),
                                        ("low",up,total,"缺失全未涨的下界"),
                                        ("high",up+group["missing"],total,"缺失全上涨的上界")):
            facts.add(prefix+metric,Decimal(num*100)/den if den else None,"%",dates,name,formula,
                      num=num,den=den,reason="" if den else "没有有效分母")
