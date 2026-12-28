"""Offline editorial controls. Inputs and generated manuscripts stay in the local review directory."""

import argparse
import csv
import json
import os
from pathlib import Path
from statistics import median

from quantpact import market
from quantpact.market_editorial import compose_series
from quantpact.local_io import _write_json
from quantpact.common import checksum
from quantpact.stories import rank_updates
from series_replay import ROOT as PREVIOUS, scores

ROOT = PREVIOUS.parent / "editorial-review-13"


def control(s):
    ranked = rank_updates(s, s["depth"]["prior"], [])
    group = {x["key"]: compose_series(x, s["facts"], dict(mode="deep"))["text"] for x in ranked}
    return group, [x["key"] for x in ranked if x["signal"]]


def freeze_leads(root: Path, data: dict) -> dict:
    root.mkdir(mode=0o700)
    days = sorted(data["days"])[-10:]
    if len(days) != 10:
        raise ValueError("不足十期")
    pairs = [
        (days[i], key)
        for key, indices in (("breadth", [0, 7]), ("board", [1, 6]), ("volume", [5, 9]))
        for i in indices
    ]
    group, signals = {}, {}
    for d in days:
        group[d], signals[d] = control(market.analyze(data, d))
    base = dict(version=12, digest=data["digest"], days=days, pairs=pairs, group=group, signals=signals)
    scores(group)
    _write_json(root / "latest.json", data)
    if market.load(root)["digest"] != base["digest"]:
        raise ValueError("批次不一致")
    _write_json(root / "baseline.json", dict(base, proof=checksum(base)))
    return base


def baseline():
    ref = PREVIOUS / "comparison-178340081789"
    for name, k in [("blind/scores.csv", 1), ("timing.csv", 4)]:
        path = ref / name
        if path.is_file():
            with path.open(encoding="utf-8-sig") as handle:
                print(
                    name,
                    sum(any(x.strip() for x in row[k:]) for row in list(csv.reader(handle))[1:]),
                    "filled",
                )
    data = market.load(PREVIOUS) or market.load()
    base = freeze_leads(ROOT, data)
    r = scores(base["group"])
    print(
        base["digest"][:12],
        len(r["cross"]),
        sum(map(len, r["masked"].values())),
        sum(map(len, base["signals"].values())),
    )
    print({k: (median(v), max(v)) for k, v in r["masked"].items()})


def audit_turnover(data, s):
    """Independent per-member classification, exact rational sums, tie-inclusive thresholds."""
    from fractions import Fraction as Q
    from quantpact.turnover import turnover_pair

    f = s["facts"]
    days = data["days"]
    ds = sorted(d for d in days if d <= s["day"])
    if s["turnover"].get("inputs") != [(d, checksum(days[d])) for d in ds[-2:]]:
        raise ValueError("两期逐只输入摘要不一致")
    if data["digest"] != f.digest or s["day"] != f.day:
        raise ValueError("异批证据")

    def test(k, value):
        x = f[k]
        if value is None:
            if x.raw is not None or not x.reason:
                raise ValueError(k)
        elif x.raw is None or abs(Q(x.raw) - value) > Q(1, 10**20):
            raise ValueError(k)

    history = []
    for a, b in zip(ds, ds[1:]):
        left, right = days[a], days[b]
        changes = {}
        cells = {k: [] for k in ("new", "held", "lost", "neither")}
        current = b == s["day"]
        for c, r in right.items():
            if c not in left:
                continue
            x = (Q(str(r[2])) - Q(str(left[c][2]))) / 100000
            changes[c] = x
            if current:
                old = Q(str(left[c][0])) > Q(str(left[c][1]))
                up = Q(str(r[0])) > Q(str(r[1]))
                k = ("held" if old else "new") if up else ("lost" if old else "neither")
                cells[k].append(x)
        n = len(changes)
        if not n:
            history.append(None)
            continue
        net = sum(changes.values())
        cash = sorted(x if net > 0 else -x for x in changes.values() if net * x > 0)
        if current:
            if changes != turnover_pair(left, right)["changes"]:
                raise ValueError("逐只金额不一致")
            test("amount.diff", net)
            test("flow.p", sum(x for x in changes.values() if x > 0))
            test("flow.m", -sum(x for x in changes.values() if x < 0))
            for k, values in cells.items():
                prefix = "cell." + k + "."
                test(k, len(values))
                test(prefix + "net", sum(values))
                test(prefix + "up", sum(x > 0 for x in values))
                test(prefix + "down", sum(x < 0 for x in values))
                test(prefix + "flat", values.count(0))
        for code, units in (("half", 1), ("main", 2), ("double", 4)):
            if not current and code != "main":
                continue
            k = (n * units + 199) // 200
            group = [v for v in cash if v >= cash[-min(k, len(cash))]]
            taken = sum(group) * (1 if net > 0 else -1)
            rest = net - taken if net and len(group) < n else None
            if current:
                prefix = "tail." + code + "."
                test(prefix + "k", k)
                test(prefix + "removed", len(group) if net else None)
                test(prefix + "taken", taken if net else None)
                test(prefix + "share", abs(taken) * 100 / sum(cash) if net else None)
                test(prefix + "rest", rest)
                if f[prefix + "rest"].denominator != n - len(group):
                    raise ValueError("剩余样本分母")
            elif code == "main":
                history.append((net, rest))
    for window in (5, 20):
        seq = history[-window:]
        valid = [x for x in seq if x and x[0] * net > 0 and x[1] is not None]
        hits = sum(v * r < 0 for v, r in valid)
        key = "tail.history" + str(window)
        test(key + ".count", len(valid))
        test(
            key,
            Q(100 * hits, len(valid))
            if len(valid) >= 3 and len(seq) == window and None not in seq
            else None,
        )
    if "previous.gap" in f:
        a, b, c = (days[k] for k in ds[-4:-1])
        groups = [[], []]
        for key, row in b.items():
            if key in a and key in c and Q(str(row[0])) > Q(str(row[1])):
                groups[Q(str(a[key][0])) > Q(str(a[key][1]))].append(
                    Q(str(c[key][0])) > Q(str(c[key][1]))
                )
        test(
            "previous.gap",
            Q(sum(groups[0]) * 100, len(groups[0])) - Q(sum(groups[1]) * 100, len(groups[1]))
            if all(groups)
            else None,
        )


def check_draft(s, decision, edits, result):
    import re
    from quantpact.lead_article import validate_lead

    validate_lead(s, decision, edits, result)
    f = s["facts"]
    refs = {v.fact_id: v for v in f.values()}
    if result["mode"] != "deep" or f.digest not in result["text"] or result["pending"]:
        raise ValueError("缺稿或无法审校")
    if set(c["role"] for c in result["sections"]) != {"answer", "check", "support", "next", "limit"}:
        raise ValueError("段落不完整")
    for c in result["sections"] + [result["chart"]]:
        text = c.get("text", c.get("caption"))
        if (
            not c["refs"]
            or text not in result["text"]
            or any(k not in refs or k not in result["text"] for k in c["refs"])
        ):
            raise ValueError("引用缺失")
        values = [refs[k] for k in c["refs"]]
        for date in re.findall(r"\d{4}-\d\d-\d\d", text):
            if date not in s["facts"].dates:
                raise ValueError("引用日期错误")
            text = text.replace(date, "")
        for num in re.findall(r"[-+]?\d+(?:\.\d+)?(?:%|只|亿元|个百分点| 只| 期)?", text):
            if num in {"0.5%", "1%", "2%"} and edits["topic"] == "volume":
                continue
            if not any(
                num
                in (
                    v.display,
                    str(v.denominator) + " 只",
                    str(v.denominator) + " 期",
                    str(v.numerator) + " 期",
                )
                or num in v.scope
                for v in values
            ):
                raise ValueError("段落数字引用不一致 " + c.get("role", "chart") + " " + num)


def audit_leads(data: dict, baseline: dict) -> dict:
    from series_replay import audit
    from quantpact.stories import daily_lead
    from quantpact.lead_article import build_lead

    if data["digest"] != baseline["digest"] or len(baseline["days"]) != 10:
        raise ValueError("对照批次不匹配")
    group, signals = {}, {}
    for d in baseline["days"]:
        s = market.analyze(data, d)
        if control(s)[0] != baseline["group"][d]:
            raise ValueError("第十二轮基线改变")
        audit(data, s)
        audit_turnover(data, s)
        updates = rank_updates(s, s["depth"]["prior"], [])
        decision = daily_lead(s, updates, s["turnover"]["prior"])
        signals[d] = decision
        group[d] = {}
        for key in ("breadth", "board", "volume"):
            edits = dict(topic=key, mode="deep")
            r = build_lead(s, decision, edits)
            check_draft(s, decision, edits, r)
            group[d][key] = r["text"]
    r = scores(group)
    if (
        max(r["cross"]) > 0.3
        or max(r["titles"].values()) > 3
        or any(median(v) > 0.2 or max(v) > 0.6 for v in r["masked"].values())
    ):
        raise ValueError("重复超限 " + str(r["masked"]))
    return dict(group=group, signals=signals, scores=r)


def compare():
    from series_replay import prepare
    from collections import Counter

    base = json.loads((ROOT / "baseline.json").read_bytes())
    if base.pop("proof") != checksum(base):
        raise ValueError("对照组校验失败")
    r = audit_leads(market.load(ROOT), base)
    path = prepare(ROOT, base, r["group"], r["signals"], versions=(12, 13))
    print("review", path)
    print("natural", Counter((v["mode"], v["primary"]) for v in r["signals"].values()))
    scores_ = r["scores"]
    print(
        "cross",
        max(scores_["cross"]),
        "titles",
        scores_["titles"],
        "masked",
        {k: (median(v), max(v)) for k, v in scores_["masked"].items()},
    )


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    opts = parser.add_mutually_exclusive_group(required=True)
    opts.add_argument("--baseline", action="store_true")
    opts.add_argument("--compare", action="store_true")
    if parser.parse_args().baseline:
        baseline()
    else:
        compare()
