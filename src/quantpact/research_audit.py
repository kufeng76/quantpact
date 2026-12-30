"""Independent, bounded checks against the authorized daily summary.

No program text, result strings or model prose are copied to the reader view.
"""
from decimal import Decimal
from fractions import Fraction
from itertools import groupby
from statistics import median

from .research_datasets import SUMMARY
from .research_design import review


def audit(record):
    meta = record.snapshot["manifest"]
    rows = record.snapshot["rows"]
    if meta["dataset"] != SUMMARY or not rows:
        return {"status": "unsupported"}
    if record.request.get("design") is not None:
        # A novel experiment can accidentally match a standard fact. Never substitute it.
        return {"status": review(record)["status"]}
    result = record.result["result"]
    fields = set(meta["fields"])
    n = len(rows)
    dates = meta["dates"]
    if [r["date"] for r in rows] != dates or len(dates) != n:
        return {"status": "inconsistent"}
    candidates = []

    def add(topic, metrics, text, selected=None):
        expected = {"metrics": metrics}
        if selected is not None:
            expected["dates"] = [dates[i] for i in selected]
        candidates.append((topic, expected, text))

    if "turnover" in fields:
        volume = [Decimal(r["turnover"]) for r in rows]
        mid = median(volume)
        above = [i for i, amount in enumerate(volume) if amount > mid]
        add("turnover_median", dict(median=float(mid), count=len(above)),
            f"成交额中位数为 {mid} 亿元，严格超过中位数的有 {len(above)} 期。", above)
    if {"stock_count", "up_count"} <= fields:
        sizes = [r["stock_count"] for r in rows]
        if not all(sizes):
            return {"status": "insufficient"}
        ratios = [Fraction(r["up_count"], r["stock_count"]) for r in rows]
        majority = [v > Fraction(1, 2) for v in ratios]
        longest = max((len(list(g)) for ok, g in groupby(majority) if ok), default=0)
        add("majority", dict(count=sum(majority), max=longest),
            f"上涨家数严格过半的有 {sum(majority)} 期，最长连续 {longest} 个有效观测。")
        low, high = min(ratios), max(ratios)
        add("breadth_range", dict(min=float(low), max=float(high)),
            f"上涨家数占比最低为 {low}，最高为 {high}。下列日期对应最低值。",
            [i for i, r in enumerate(ratios) if r == low])
        if "turnover" in fields and n >= 2:
            volume_up = [i for i in range(1, n) if volume[i] > volume[i-1]]
            both = [i for i in volume_up if ratios[i] > ratios[i-1]]
            add("both_up", dict(count=len(both)),
                f"{n-1} 对相邻观测中，成交额和上涨家数占比同时严格上升 {len(both)} 次。", both)
            events = [i for i in volume_up if ratios[i] < ratios[i-1]]
            changes = [ratios[i+1]-ratios[i] for i in events if i+1 < n]
            rises = sum(x > 0 for x in changes)
            falls = sum(x < 0 for x in changes)
            flat = changes.count(0)
            inc = sum(a < b for a, b in zip(sizes, sizes[1:]))
            dec = sum(a > b for a, b in zip(sizes, sizes[1:]))
            observed = len(changes)
            metrics = dict(count=len(events), observed=observed, rises=rises, falls=falls, flat=flat,
                           pairs=n-1, increased=inc, decreased=dec, unchanged=n-1-inc-dec)
            summary = (f"{n-1} 对相邻观测中，成交额严格增加、上涨家数占比严格下降的有 {len(events)} 次。"
                       f"可观察到下一期的有 {observed} 次，其中占比回升 {rises} 次、下降 {falls} 次、持平 {flat} 次。")
            if observed:
                summary += f"回升比例为 {rises}/{observed}。"
            if falls:
                i = next(i for i in events if i+1 < n and ratios[i+1] < ratios[i])
                summary += (f"\n\n例如，{dates[i]} 触发后，{dates[i+1]} 的上涨家数占比"
                            f"从 {ratios[i]} 进一步降至 {ratios[i+1]}。")
            if observed < len(events):
                summary += f"末期 {dates[-1]} 也触发了条件，但没有后续，未计入后续分母。"
            summary += f"\n\n在全部 {n-1} 对观测中，样本家数增加 {inc} 次、减少 {dec} 次、未变 {n-1-inc-dec} 次。家数相同也可能换股。"
            add("volume_breadth", metrics, summary, events)
    for topic, expected, text in candidates:
        if expected == result:
            return dict(status="corroborated", topic=topic, summary=text,
                        dates=expected.get("dates", []))
    if any(set(expected["metrics"]) == set(result["metrics"]) for _, expected, _ in candidates):
        return {"status": "inconsistent"}
    return {"status": "unsupported"}
