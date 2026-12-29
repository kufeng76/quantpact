"""Independent arithmetic over the frozen, integer-valued simulations."""

from decimal import Decimal
from fractions import Fraction
from statistics import median


def expected(data):
    dates = sorted(data["days"])
    days = [data["days"][d] for d in dates]
    left, right = days[-2:]
    both = left.keys() & right.keys()
    n = len(both)
    out = {}

    def up(rows):
        return {c for c, (p, q, _) in rows.items() if int(p) > int(q)}

    def cash(rows, members):
        return Fraction(sum(int(rows[c][2]) for c in members), 100000)

    def pct(a, b):
        return Fraction(100 * a, b) if b else None

    for i, d in enumerate(reversed(dates), 1):
        rows = data["days"][d]
        out[f"date.{i}"] = d
        out[f"ratio.{d}"] = pct(len(up(rows)), len(rows))
        out[f"amount.{d}"] = cash(rows, rows)

    a, b = up(left) & both, up(right) & both
    groups = dict(new=b - a, held=a & b, lost=a - b, neither=both - (a | b))
    net = len(b) - len(a)
    out.update({k: len(g) for k, g in groups.items()})
    out.update(common2=n, net=net, delta=pct(net, n))
    out.update(
        {
            "fixed2.0": pct(len(a), n),
            "fixed2.1": pct(len(b), n),
            "breadth.before": len(a),
            "breadth.after": len(b),
            "breadth.changed": len(a ^ b),
            "breadth.new_share": pct(len(b - a), len(b)),
            "breadth.held_share": pct(len(a & b), len(b)),
            "breadth.retention": pct(len(a & b), len(a)),
            "breadth.changed_share": pct(len(a ^ b), n),
            "breadth.held_ceiling": pct(min(len(a), len(b)), len(b)),
        }
    )

    for prefix, name in [("600", "沪市主板"), ("000", "深市主板"), ("300", "创业板")]:
        members = {c for c in right if c.startswith(prefix)}
        if not members:
            continue
        moves = [pct(int(right[c][0]) - int(right[c][1]), int(right[c][1])) for c in members]
        change = len(b & members) - len(a & members)
        out.update(
            {
                "mean." + name: sum(moves) / len(moves),
                "median." + name: median(moves),
                "share." + name: pct(len(up(right) & members), len(members)),
                "net." + name: change,
                "impact." + name: pct(change, n),
                "internal." + name: pct(change, len(both & members)),
                "money." + name: cash(right, both & members) - cash(left, both & members),
            }
        )

    if len(days) == 2:
        out["tail.history5.count"] = out["tail.history20.count"] = 0
    diff = {c: cash(right, [c]) - cash(left, [c]) for c in both}
    total = sum(diff.values())

    def describe(prefix, members):
        values = [diff[c] for c in members]
        for key, value in dict(
            n=len(values),
            net=sum(values),
            up=sum(v > 0 for v in values),
            down=sum(v < 0 for v in values),
            flat=values.count(0),
        ).items():
            out[prefix + "." + key] = value

    describe("cash", both)
    for key, g in groups.items():
        describe("cell." + key, g)
    out.update(
        {
            "cash2.0": cash(left, both),
            "cash2.1": cash(right, both),
            "amount.diff": total,
            "cash.median": median(diff.values()),
            "cash.share": pct(out["cash.up"], n),
            "flow.p": sum(max(v, 0) for v in diff.values()),
            "flow.m": -sum(min(v, 0) for v in diff.values()),
        }
    )
    if total:
        positive = sorted([abs(v) for v in diff.values() if v * total > 0], reverse=True)
        for cut, divisor in [("half", 200), ("main", 100), ("double", 50)]:
            k = (n + divisor - 1) // divisor
            boundary = positive[min(k, len(positive)) - 1]
            head = {c for c, v in diff.items() if v * total > 0 and abs(v) >= boundary}
            taken = sum(diff[c] for c in head)
            for name, v in dict(
                k=k,
                removed=len(head),
                taken=taken,
                rest=total - taken if n > len(head) else None,
                share=pct(abs(taken), sum(positive)),
            ).items():
                out[f"tail.{cut}.{name}"] = v
            for key, g in groups.items():
                for side, members in [("head", g & head), ("rest", g - head), ("other", both - g - head)]:
                    describe(f"cross.{cut}.{key}.{side}", members)

    if len(days) >= 3:
        early = days[-3]
        prev = up(left)
        out["cohort.unclassified"] = len(prev - early.keys())
        for label, group in [("new", prev & early.keys() - up(early)), ("held", prev & up(early))]:
            obs = len(group & both)
            hit = len(group & b)
            for key, v in dict(
                total=len(group),
                observed=obs,
                continued=hit,
                other=obs - hit,
                missing=len(group) - obs,
                rate=pct(hit, obs),
                low=pct(hit, len(group)),
                high=pct(hit + len(group) - obs, len(group)),
            ).items():
                out[f"cohort.{label}.{key}"] = v
        x, y = out["cohort.new.rate"], out["cohort.held.rate"]
        if x is not None and y is not None:
            out["cohort.gap"] = x - y
            out["cohort.distance"] = abs(x - y)
    if len(days) >= 7:
        full = set.intersection(*(set(d) for d in days[-7:]))
        counts = {c: sum(c in up(d) for d in days[-7:-2]) for c in full}
        parts = {str(i): {c for c in full if counts[c] == i} for i in range(6)}
        for i, band in enumerate(("low", "mid", "high")):
            parts[band] = parts[str(2 * i)] | parts[str(2 * i + 1)]
        parts.update(total=full, pair=both, excluded=both - full)
        for name, m in parts.items():
            change = len(m & b) - len(m & a)
            for field, v in dict(
                n=len(m),
                before=len(m & a),
                after=len(m & b),
                entered=len(m & (b - a)),
                exited=len(m & (a - b)),
                held=len(m & a & b),
                neither=len(m - a - b),
                net=change,
                rate=pct(change, len(m)),
            ).items():
                out[f"history.{name}.{field}"] = v
    return out


def inspect(draft, data):
    if "error" in draft:
        return dict(issues=[draft["error"]], checked=0, other=[])
    exp = expected(data)
    issues = list(draft["pending"])
    if draft["warning"]:
        issues.append(draft["warning"])
    if not draft["refs"] or draft["html"].count("data:image/png;base64,") != draft["charts"]:
        issues.append("缺引用或图片数不符")
    other = []
    checked = 0
    for key, ref in draft["refs"].items():
        if (
            ref["digest"] != draft["batch"]
            or not ref["fact_id"]
            or not ref["formula"]
            or not ref["dates"]
            or not set(ref["dates"]) <= data["days"].keys()
        ):
            issues.append("引用异常 " + key)
        if key not in exp:
            other.append(key)
            continue
        checked += 1
        value = exp[key]
        if isinstance(value, str):
            ok = ref["display"] == value
        elif value is None or ref.get("raw") is None:
            ok = False
        else:
            exact = Fraction(value)
            shown = ref["display"].removesuffix(ref["unit"])
            digits = len(shown.partition(".")[2])
            ok = abs(Fraction(ref["raw"]) - exact) < Fraction(1, 10**20) and Decimal(shown) == round(
                Decimal(exact.numerator) / exact.denominator, digits
            )
        if not ok:
            issues.append(key)
    return dict(issues=issues, checked=checked, other=other)
