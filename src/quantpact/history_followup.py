"""Follow the original cohort, including bounds for unobserved outcomes."""

from .history_groups import (
    BANDS,
    classify,
    group_counts,
    history_groups,
    rising,
    verify_window,
    window,
)
from .history_stories import FIXED, change


def pin_history(data: dict, day: str, band: str) -> dict:
    days = data["days"]
    v = history_groups(days, day)
    if (
        data["source"] != "tushare.daily"
        or not v["ready"]
        or not isinstance(band, str)
        or band not in BANDS
        or not v["bands"][band]["n"]
    ):
        raise ValueError("无效原组")
    return dict(
        question=FIXED,
        version=1,
        origin=data["digest"],
        live=day == max(days),
        anchors=v["dates"],
        inputs={t: days[t] for t in v["dates"]},
        slots=window(days, day, data["digest"]),
        band=band,
        members=v["bands"][band]["members"],
        total=v["total"]["members"],
    )


def observed(group, days, b, c):
    seen = group & days[c].keys()
    left, right = rising(days[b]), rising(days[c])
    g = group_counts(seen, left, right)
    missing = group - seen
    low = g["net"] - len(missing & left)
    high = g["net"] + len(missing - left)
    direction = 1 if low > 0 else -1 if high < 0 else 0 if low == high == 0 else None
    return dict(**g, bounds=[low, high], direction=direction, missing=len(missing), original=len(group))


def resolve_history(pin: dict, data: dict, as_of: str) -> dict:
    days = data["days"]
    b = pin["anchors"][-1]
    if b > as_of:
        return dict(status="hidden")
    if pin["version"] != 1 or data["source"] != "tushare.daily" or pin["question"] != FIXED:
        return dict(status="review")
    try:
        verify_window(days, b, pin["origin"], pin["slots"])
        if pin["anchors"] != [r[1] for r in pin["slots"]] or any(
            days[t] != pin["inputs"][t] for t in pin["anchors"]
        ):
            return dict(status="review")
        v = history_groups(days, b)
        k = pin["band"]
        if v["bands"][k]["members"] != pin["members"] or v["total"]["members"] != pin["total"]:
            return dict(status="review")
    except (KeyError, ValueError, TypeError):
        return dict(status="review")
    c = min((t for t in days if b < t <= as_of), default=None)
    if not c:
        return dict(status="waiting")
    _, all_codes, buckets = classify(days, pin["anchors"])
    i = 2 * list(BANDS).index(k)
    fixed = observed(buckets[i] | buckets[i + 1], days, b, c)
    whole = observed(all_codes, days, b, c)
    x, y = fixed["direction"], whole["direction"]
    status = "uncertain" if None in (x, y) else "flat" if not x * y else "same" if x == y else "opposite"
    was = v["bands"][k]["net"] * v["total"]["net"] < 0
    outcome = {
        "uncertain": "缺失可能改变方向，尚不能判断",
        "flat": "至少一方持平",
        "same": "反向关系结束" if was else "两者同向",
        "opposite": "仍然反向" if was else "本期反向",
    }[status]

    def report(g):
        if not g["n"]:
            return f"原 {g['original']} 只均缺后续记录"
        return f"原 {g['original']} 只中可比较 {g['n']} 只，缺 {g['missing']} 只，上涨家数从 {g['before']} 变为 {g['after']}，{change(g['net'])}"

    label = f"{b} 的 {BANDS[k]}组{report(fixed)}。原整体{report(whole)}。{outcome}"
    return dict(
        status="resolved", target=c, band=k, fixed=fixed, whole=whole, outcome=status, label=label
    )
