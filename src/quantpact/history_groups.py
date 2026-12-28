"""Partition by five earlier observations. Neither comparison day enters the label."""

from decimal import Decimal

from .common import checksum
from .facts import Facts
from .market_rules import rising

BANDS = {"low": "0–1 次", "mid": "2–3 次", "high": "4–5 次"}
COUNTS = ("n", "before", "after", "entered", "exited", "held", "neither", "net")


def dates_for(days, as_of):
    return sorted(t for t in days if t <= as_of)[-7:]


def window(days, as_of, digest):
    dates = dates_for(days, as_of)
    if not digest or len(dates) != 7 or dates[-1] != as_of or not all(days[t] for t in dates):
        raise ValueError("缺少完整七期")
    return [
        [i, t, role, digest, checksum(days[t])]
        for i, (t, role) in enumerate(zip(dates, ["base"] * 5 + ["before", "after"]))
    ]


def verify_window(days, as_of, digest, supplied):
    if checksum(window(days, as_of, digest)) != checksum(supplied):
        raise ValueError("分组日期、用途或版本已改变")


def classify(days, dates, *, advances=None):
    a, b = dates[-2:]
    pair = days[a].keys() & days[b].keys()
    members = pair.intersection(*(days[t] for t in dates[:5]))
    buckets = [set() for _ in range(6)]
    ups = [advances[t] if advances is not None else rising(days[t]) for t in dates[:5]]
    for code in members:
        buckets[sum(code in u for u in ups)].add(code)
    return pair, members, buckets


def group_counts(group, left, right):
    before = group & left
    after = group & right
    return dict(
        n=len(group),
        before=len(before),
        after=len(after),
        entered=len(after - before),
        exited=len(before - after),
        held=len(before & after),
        neither=len(group - before - after),
        net=len(after) - len(before),
        members=checksum(sorted(group)),
    )


def history_groups(days: dict, as_of: str, *, advances=None) -> dict:
    dates = dates_for(days, as_of)
    if len(dates) < 7 or dates[-1] != as_of or not all(days[t] for t in dates):
        return dict(ready=False, reason="需要截至所选日的七个非空观测日")
    pair, members, buckets = classify(days, dates, advances=advances)
    if not members:
        return dict(ready=False, reason="七期没有共同样本")
    a, b = (advances[t] if advances is not None else rising(days[t]) for t in dates[-2:])

    def count(g):
        return group_counts(g, a, b)

    bands = {k: count(buckets[i * 2] | buckets[i * 2 + 1]) for i, k in enumerate(BANDS)}
    total, excluded, both = map(count, (members, pair - members, pair))
    for field in COUNTS:
        if (
            sum(g[field] for g in bands.values()) != total[field]
            or total[field] + excluded[field] != both[field]
        ):
            raise ValueError("分组汇总不一致")
    return dict(
        ready=True,
        reason="",
        dates=dates,
        total=total,
        excluded=excluded,
        pair=both,
        missing=[len(pair - days[t].keys()) for t in dates[:5]],
        bands=bands,
        buckets=list(map(count, buckets)),
    )


def describe(v):
    if not v["ready"]:
        return None
    e = v["excluded"]
    opposite = []
    for i, (k, g) in enumerate(v["bands"].items()):
        x, y = v["buckets"][2 * i : 2 * i + 2]
        g["split_conflict"] = x["net"] * y["net"] < 0
        n = g["net"]
        lo, hi = g["bounds"] = [n - e["exited"], n + e["entered"]]
        g["robust"] = lo * hi > 0
        if n * v["total"]["net"] < 0:
            opposite.append(k)
    v["opposite"] = opposite
    v["default"] = (
        opposite[0]
        if len(opposite) == 1
        else max(BANDS, key=lambda k: (abs(v["bands"][k]["net"]), v["bands"][k]["n"]))
    )
    if len(opposite) == 1:
        k = opposite[0]
        return (k, 1 if v["bands"][k]["net"] > 0 else -1)
    return ()


def add_history(facts: Facts, days: dict, *, advances=None) -> dict:
    v = history_groups(days, facts.day, advances=advances)
    if not v["ready"]:
        return v
    dates = v["dates"]
    v["slots"] = window(days, facts.day, facts.digest)
    v["signature"] = describe(v)
    prior = history_groups(days, dates[-2], advances=advances)
    v["previous"] = describe(prior)
    v["prior_opposites"] = [
        (k, 1 if prior["bands"][k]["net"] > 0 else -1) for k in prior.get("opposite", ())
    ]
    labels = dict(
        n="样本数",
        before="前期上涨",
        after="本期上涨",
        entered="转涨",
        exited="退出上涨",
        held="连续上涨",
        neither="两期均未涨",
        net="上涨家数净变动",
    )

    def emit(k, name, g):
        scope = "前五期分组 v1 · " + name
        for field, label in labels.items():
            facts.add(
                f"history.{k}.{field}",
                g[field],
                "家",
                dates,
                scope,
                label,
                den=g["n"],
                digits=0,
                signed=field == "net" and g[field] != 0,
            )
        n = g["n"]
        rate = Decimal(100) * g["net"] / n if n else None
        facts.add(
            f"history.{k}.rate",
            rate,
            "个百分点",
            dates,
            scope,
            "上涨家数净变动 ÷ 样本数",
            num=g["net"],
            den=n,
            reason="" if n else "无样本",
            digits=5 if rate and abs(rate) < Decimal(".005") else 2,
            signed=bool(rate),
        )

    for k, name in [
        ("total", "七期共同"),
        ("excluded", "两期共同但前五期有缺失"),
        ("pair", "末两期共同"),
    ]:
        emit(k, name, v[k])
    for k, label in BANDS.items():
        emit(k, "上涨 " + label, v["bands"][k])
    for i, g in enumerate(v["buckets"]):
        emit(str(i), f"上涨 {i} 次", g)
    v["keys"] = [k for k in facts if k.startswith("history.")]
    v["binding"] = binding(v, facts)
    return v


def binding(view, facts):
    """Make a view and its display evidence inseparable after aggregation."""
    parts = {k: v for k, v in view.items() if k not in ("binding", "previous", "prior_opposites")}
    records = [(k, repr(facts[k])) for k in view["keys"]]
    return checksum([parts, records])


def check_binding(summary):
    v = summary["history_groups"]
    if not v["ready"] or v["binding"] != binding(v, summary["facts"]):
        raise ValueError("分组与引用不一致，请刷新后复核")
