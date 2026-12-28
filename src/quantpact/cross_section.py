"""Intersect each global turnover cut with four disjoint price transitions."""

from decimal import Decimal
from .common import checksum
from .lenses import STATES
from .turnover_rules import CUTS, checked_transitions

FIELDS = ("n", "up", "down", "flat", "net")
SIDES = ("head", "rest")


def split_turnover(left: dict, right: dict, pair: dict) -> dict:
    return checked_split(left, right, pair)[0]


def checked_split(left, right, pair):
    totals, boards, membership = checked_transitions(pair,left,right)
    return _split(pair, totals, membership), totals, boards


def _split(pair, totals, membership):
    if not pair["net"]:
        return dict(ready=False, reason="净额为零，无统一剔除方向")
    sign = 1 if pair["net"] > 0 else -1
    prior = set()
    cuts, members = {}, {}
    for (key, divisor, _), tail in zip(CUTS, pair["tails"], strict=True):
        limit = tail["boundary"]
        if not limit or limit <= 0:
            raise ValueError("缺少剔除边界")
        cells = {g: {s: dict(n=0, up=0, down=0, flat=0, net=Decimal(0)) for s in SIDES} for g in STATES}
        k = (pair["n"] + divisor - 1) // divisor
        size = min(k, pair["up" if sign > 0 else "down"])
        strict = 0
        mapping = {}
        removed = set()
        for code, x in pair["changes"].items():
            group = membership[code]
            head = x * sign >= limit
            mapping[code] = (group, head)
            if head:
                if x * sign > limit:
                    strict += 1
                removed.add(code)
            cell = cells[group]["head" if head else "rest"]
            cell["n"] += 1
            cell["net"] += x
            cell["up" if x > 0 else "down" if x < 0 else "flat"] += 1
        if not prior <= removed or len(removed) != tail["removed"]:
            raise ValueError("剔除名单不一致")
        if tail["k"] != k or not strict < size <= len(removed) or tail["short"] != (size < k):
            raise ValueError("档位或临界并列不一致")
        members[key] = checksum(mapping)
        prior = removed
        verify_cut(cells, totals, pair, tail)
        cuts[key] = cells
    return dict(ready=True, cuts=cuts, members=members, net=pair["net"], totals=totals)


def verify_cut(cells, totals, pair, tail):
    if cells.keys() != STATES.keys() or any(set(row) != set(SIDES) for row in cells.values()):
        raise ValueError("分组缺报")
    for row in cells.values():
        for c in row.values():
            if (
                set(c) != set(FIELDS)
                or any(type(c[k]) is not int or c[k] < 0 for k in FIELDS[:-1])
                or c["n"] != c["up"] + c["down"] + c["flat"]
                or not isinstance(c["net"], Decimal)
                or not c["net"].is_finite()
                or (not c["n"] and c["net"])
            ):
                raise ValueError("分组明细不完整")
    if sum(r["head"]["n"] for r in cells.values()) != tail["removed"]:
        raise ValueError("剔除数不一致")
    for g, row in cells.items():
        if any(row["head"][k] + row["rest"][k] != v for k, v in totals[g].items()):
            raise ValueError("组内校验失败")
    for side, want in zip(SIDES, (tail["taken"], tail["rest"])):
        if sum(r[side]["net"] for r in cells.values()) != (want or 0):
            raise ValueError("列金额不符")
    if any(sum(c[k] for r in cells.values() for c in r.values()) != pair[k] for k in FIELDS):
        raise ValueError("共同样本校验失败")


def state(before, after, count):
    if not count:
        return "na"
    if after == 0:
        return "zero"
    if before == 0:
        return "from_zero"
    return "reverse" if before * after < 0 else "same"


def leaders(values):
    peak = max(map(abs, values.values()), default=0)
    return [k for k, v in values.items() if peak and abs(v) == peak]


def verdict(split, cut):
    rows = split["cuts"][cut]
    before = {k: v["net"] for k, v in split["totals"].items()}
    rest = {k: r["rest"]["net"] for k, r in rows.items()}
    n = sum(r["rest"]["n"] for r in rows.values())
    net = sum(rest.values())
    old, new = leaders(before), leaders(rest)
    return dict(
        total=state(split["net"], net, n),
        groups={g: state(before[g], rest[g], rows[g]["rest"]["n"]) for g in rows},
        opposite={g: net * rest[g] < 0 for g in rows},
        leaders=old,
        remaining=new,
        changed=old != new if old and new else None,
        net=net,
        n=n,
    )


def signature(split):
    if not split["ready"]:
        return None
    vs = [verdict(split, k) for k, _, _ in CUTS]
    first = vs[1]["leaders"]
    g = first[0] if len(first) == 1 else None
    return dict(
        direction=1 if split["net"] > 0 else -1,
        group=g,
        states=[v["total"] for v in vs],
        opposite=[v["opposite"][g] if g else None for v in vs],
        groups=[v["groups"][g] if g else None for v in vs],
    )


def add_cross(facts, split: dict) -> dict:
    if not split["ready"]:
        return split
    from dataclasses import replace

    labels = dict(n="样本数", up="增额家数", down="减额家数", flat="成交额持平家数", net="成交额净变化")
    direction = "增额" if split["net"] > 0 else "减额"
    keys = []
    views = {}
    for cut, _, label in CUTS:
        view = views[cut] = verdict(split, cut)
        for g, row in split["cuts"][cut].items():
            if row["head"]["n"] + row["rest"]["n"] != facts[g].raw:
                raise ValueError("两期分组不符")
            if split["totals"][g]["net"] != facts["cell." + g + ".net"].raw:
                raise ValueError("组内净额不符")
            other = dict(n=view["n"] - row["rest"]["n"], net=view["net"] - row["rest"]["net"])
            for side, desc, c in (
                ("head", "入选", row["head"]),
                ("rest", "余下", row["rest"]),
                ("other", "以外三组余下", other),
            ):
                for name, value in c.items():
                    k = f"cross.{cut}.{g}.{side}.{name}"
                    money = name == "net"
                    f = facts.add(
                        k,
                        value,
                        "亿元" if money else "只",
                        facts.dates[-2:],
                        f"共同样本 · {direction}前 {label} · {STATES[g]}{desc}",
                        labels[name],
                        den=c["n"],
                        digits=2 if money else 0,
                        signed=money,
                    )
                    if (
                        money
                        and 0 < abs(value) <= Decimal("0.005")
                        and Decimal(value).quantize(Decimal(".01")) == 0
                    ):
                        facts[k] = replace(
                            f, display="0＜净额≤0.005亿元" if value > 0 else "−0.005亿元≤净额＜0"
                        )
                    keys.append(k)
    sig = signature(split)
    return dict(
        ready=True,
        default=sig["group"],
        views=views,
        members=split["members"],
        signature=sig,
        keys=keys,
        direction=direction,
        version=1,
    )


def precise_view(s):
    """Round 14 only. Older controls keep their original display strings."""
    from dataclasses import replace
    from copy import copy

    facts = copy(s["facts"])
    for k, f in facts.items():
        if f.unit == "亿元" and f.raw == 0 and f.display.startswith(("+", "-")):
            facts[k] = replace(f, display=f.display[1:])
        if (
            f.unit == "亿元"
            and f.raw
            and abs(f.raw) <= Decimal(".005")
            and f.display in ("+0.00亿元", "-0.00亿元", "0.00亿元")
        ):
            facts[k] = replace(f, display="0＜净额≤0.005亿元" if f.raw > 0 else "−0.005亿元≤净额＜0")
    return dict(s, facts=facts)
