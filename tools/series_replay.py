"""Offline matched series replay. Only public-style generated texts, never a user's drafts."""

import argparse
import json
import os
import re
from collections import Counter
from itertools import combinations, pairwise
from statistics import median

from editorial_replay import KEYS, overlap, render

from quantpact import market
from quantpact.common import checksum
from quantpact.local_io import _write_json
from quantpact.stories import rank_stories

ROOT = market.ROOT.parent / "editorial-review-12"


def mask(t):
    return re.sub(r"[-+]?\d+(?:\.\d+)?", "N", t)


def masked_overlap(a, b):
    return overlap(mask(a), mask(b))


def scores(group):
    rows = [group[d] for d in sorted(group)]
    if not rows or any(set(r) != set(KEYS) for r in rows):
        raise ValueError("选题缺失")
    return dict(
        cross=[overlap(a, b) for row in rows for a, b in combinations(row.values(), 2)],
        masked={k: [masked_overlap(a[k], b[k]) for a, b in pairwise(rows)] for k in KEYS},
        titles={k: max(Counter(mask(r[k].splitlines()[0]) for r in rows).values()) for k in KEYS},
    )


def freeze_comparison(root, data, report, *, control, version, selections):
    """Verify all ten control days and freeze the round-specific blind comparisons."""
    if root.exists():
        raise FileExistsError(root)
    days = sorted(data["days"])[-10:]
    if (
        len(days) != 10
        or report["digest"] != data["digest"]
        or set(report["signals"]) != set(days)
        or set(report["group"]) != set(days)
    ):
        raise ValueError("对照批次或日期错误")
    if checksum(control(data)) != checksum({k: report[k] for k in ("digest", "group", "signals")}):
        raise ValueError("上轮基线已改变")
    pairs = [(days[i], key) for i, key in selections]
    base = dict(
        version=version,
        days=days,
        pairs=pairs,
        digest=data["digest"],
        group=report["group"],
        signals=report["signals"],
        scores=scores(report["group"]),
    )
    root.mkdir(mode=0o700)
    _write_json(root / "latest.json", data)
    market.load(root)
    _write_json(root / "baseline.json", dict(base, proof=checksum(base)))
    return base


def freeze_series(root, data, days=10):
    if root.exists():
        raise FileExistsError("已保留基线，不能覆盖")
    dates = sorted(data["days"])[-days:]
    if len(dates) != days or days < 6:
        raise ValueError("回放期数不足")
    group = {d: render(data, d, False) for d in dates}
    signals = {
        d: [x["key"] for x in rank_stories(market.analyze(data, d)) if x["signal"]] for d in dates
    }
    pairs = [(dates[i], key) for i, key in zip((0, 1, 3, -4, -2, -1), KEYS * 2)]
    base = dict(version=11, digest=data["digest"], group=group, signals=signals, pairs=pairs)
    root.mkdir(mode=0o700)
    _write_json(root / "latest.json", data)
    if market.load(root)["digest"] != base["digest"]:
        raise ValueError("快照不匹配")
    _write_json(root / "baseline.json", base)
    (root / "timing.csv").write_text(
        "日期,题目,版本,用时分钟,抄数,改写,纠错,恢复\n", encoding="utf-8-sig"
    )
    return base


def audit(data, s):
    """Independent rational arithmetic from input rows, including missing outcomes."""
    from fractions import Fraction as Q

    f = s["facts"]
    if data["digest"] != f.digest or s["day"] != f.day:
        raise ValueError("错批")
    days = data["days"]
    dates = sorted(k for k in days if k <= s["day"])

    def test(key, x, den=None):
        item = f[key]
        if (
            item.raw is None
            or abs(Q(item.raw) - x) > Q(1, 10**20)
            or (den is not None and item.denominator != den)
        ):
            raise ValueError(key)

    def rose(r):
        return Q(str(r[0])) > Q(str(r[1]))

    from quantpact.followup import members

    # Walk each member independently of the production set intersections.
    rates = []
    for a, b, c in zip(dates, dates[1:], dates[2:]):
        groups = {key: Counter() for key in ("new", "held")}
        if c == s["day"]:
            actual = members(days[a], days[b], days[c])
        absent = 0
        for code, row in days[b].items():
            if not rose(row):
                continue
            if code not in days[a]:
                if c == s["day"] and code not in actual["unclassified"]:
                    raise ValueError("未分类成员不一致")
                absent += 1
                continue
            label = "held" if rose(days[a][code]) else "new"
            group = groups[label]
            if c == s["day"]:
                status = (
                    "missing" if code not in days[c] else "continued" if rose(days[c][code]) else "other"
                )
                if code not in actual[label][status]:
                    raise ValueError("结果成员不一致")
            group["total"] += 1
            if code not in days[c]:
                group["missing"] += 1
            else:
                group["observed"] += 1
                group["continued" if rose(days[c][code]) else "other"] += 1
        g = groups["new"]
        rates.append(Q(100 * g["continued"], g["observed"]) if g["observed"] else None)
        if c != s["day"]:
            continue
        test("cohort.unclassified", absent)
        if len(actual["unclassified"]) != absent or any(
            len(actual[k][status]) != groups[k][status]
            for k in groups
            for status in ("continued", "other", "missing")
        ):
            raise ValueError("额外成员")
        if len(rates) > 1 and rates[-2] is not None:
            test("cohort.previous", rates[-2])
        elif not f["cohort.previous"].reason:
            raise ValueError("上一窗口缺失")
        for label, g in groups.items():
            for k in ("total", "continued", "other", "observed", "missing"):
                test("cohort." + label + "." + k, g[k], g["total"])
            for k, den, extra in [
                ("rate", g["observed"], 0),
                ("low", g["total"], 0),
                ("high", g["total"], g["missing"]),
            ]:
                key = "cohort." + label + "." + k
                if den:
                    test(key, Q(100 * (g["continued"] + extra), den), den)
                elif not f[key].reason:
                    raise ValueError(key)
        h = groups["held"]
        if rates[-1] is not None and h["observed"]:
            test("cohort.gap", rates[-1] - Q(100 * h["continued"], h["observed"]))
    for window in (5, 20):
        seq = rates[-window - 1 : -1]
        key = "prior" + str(window)
        if len(seq) == window and None not in seq:
            test(key, median(seq))
        elif not f[key].reason:
            raise ValueError(key)
    left, right = map(days.get, dates[-2:])
    net, counts, cash = Counter(), Counter(), Counter()
    diff = []
    for code, row in right.items():
        if code not in left:
            continue
        group = (
            "科创板"
            if code[:3] == "688"
            else "创业板"
            if code[:2] == "30"
            else "沪市主板"
            if code[-2:] == "SH"
            else "深市主板"
        )
        counts[group] += 1
        net[group] += rose(row) - rose(left[code])
        diff.append((Q(str(row[2])) - Q(str(left[code][2]))) / 100000)
        cash[group] += diff[-1]
    n = len(diff)
    test("common2", n)
    test("net", sum(net.values()))
    test("delta", Q(100 * sum(net.values()), n))
    for name, count in counts.items():
        test("net." + name, net[name], count)
        test("impact." + name, Q(100 * net[name], n), n)
        test("internal." + name, Q(100 * net[name], count), count)
        test("money." + name, cash[name], count)
    test("amount.diff", sum(diff))
    more = sum(x > 0 for x in diff)
    test("cash.up", more, n)
    test("cash.down", sum(x < 0 for x in diff), n)
    test("cash.flat", diff.count(0), n)
    test("cash.share", Q(100 * more, n), n)
    test("cash.median", median(diff), n)


def verify_article(s, story, result):
    from quantpact.research import answer
    from quantpact.stories import update_detail

    f = s["facts"]
    detail = update_detail(s, story["key"])
    if (
        not detail
        or result.get("mode") != "deep"
        or not answer(s, story["ask"]).startswith(detail["summary"])
    ):
        raise ValueError("缺稿或回答不一致")
    if any(result["chart"][k] != v for k, v in detail["chart"].items()):
        raise ValueError("图文不一致")
    refs = {f[k].fact_id for k in story["keys"]}
    if not all(x in result["text"] for x in refs) or f.digest not in result["text"]:
        raise ValueError("复核信息不完整")
    from quantpact.outline import build_outline

    outline = build_outline(story, f, "deep")
    if (
        result["sections"] != outline["claims"]
        or result["chart"] != outline["chart"]
        or result["titles"] != outline["titles"]
    ):
        raise ValueError("段落证据错位")
    lookup = {f[k].fact_id: f[k] for k in story["keys"]}
    for item in result["sections"] + [result["chart"]]:
        if (
            not item["refs"]
            or not set(item["refs"]) <= refs
            or item.get("text", item.get("caption")) not in result["text"]
        ):
            raise ValueError("证据错配")
        values = [lookup[i] for i in item["refs"]]
        text = item.get("text", item.get("caption"))
        text = re.sub(r"\d{4}-\d\d-\d\d", "", text)
        for value in sorted(values, key=lambda v: -len(v.display)):
            text = text.replace(value.display, "")
        if re.search(r"\d", text):
            raise ValueError("段落数字缺少引用")


def require_quality(group):
    r = scores(group)
    if (
        len(group) != 10
        or max(r["cross"]) > 0.3
        or max(r["titles"].values()) > 3
        or any(median(v) > 0.4 for v in r["masked"].values())
    ):
        raise ValueError("样本不足或重复率超限")
    return r


def prepare(root, base, group, signals,versions=(11,12)):
    import secrets

    dest = root / ("comparison-" + checksum([group, signals])[:12])
    if dest.exists():
        if not (dest / "ready").exists():
            raise ValueError("评测目录不完整，保留现场")
        return dest
    dest.mkdir(mode=0o700)
    folder = dest / "blind"
    folder.mkdir(mode=0o700)
    key = {}
    rows = ["编号,标题兑现,发现价值,对照与局限,叙事可读性,次日可验证性,事实错误,备注"]
    for i, (day, topic) in enumerate(base["pairs"], 1):
        old, new = base["group"][day][topic], group[day][topic]
        flip = secrets.randbelow(2)
        key[i] = dict(day=day, topic=topic, new="AB"[1 - flip])
        for label, text in zip("AB", (new, old) if flip else (old, new)):
            (folder / f"{i}{label}.md").write_text(text, encoding="utf8")
            rows.append(f"{i}{label},,,,,,,")
    (folder / "scores.csv").write_text("\n".join(rows) + "\n", encoding="utf-8-sig")
    (folder / "说明.md").write_text(
        "仅供本机使用。依次阅读同编号的 A、B 两篇，各项独立打 0 至 2 分，事实错误单列并否决。完成前请勿查看上级目录的对照表。",
        encoding="utf8",
    )
    (dest / "timing.csv").write_text(
        "日期,题型,顺序,版本,分钟,抄数,改写,纠错,恢复\n"
        + "".join(
            f"{d},{k},{pos},{v},,,,,\n"
            for i, (d, k) in enumerate(list({k:(d,k) for d,k in reversed(base["pairs"])}.values())[::-1] if versions==(12,13) else base["pairs"][:3])
            for pos, v in enumerate((versions if i % 2 == 0 else versions[::-1]), 1)
        ),
        encoding="utf-8-sig",
    )
    _write_json(dest / "key.json", key)
    _write_json(
        dest / "report.json",
        dict(scores=scores(group), signals=signals, group=group, digest=base["digest"]),
    )
    (dest / "ready").touch()
    return dest


def compare(root):
    from quantpact.market_editorial import compose_series
    from quantpact.stories import rank_updates

    base = json.loads((root / "baseline.json").read_bytes())
    data = market.load(root)
    if data["digest"] != base["digest"] or len(base["pairs"]) != 6:
        raise ValueError("基线不一致")
    group, signals = {}, {}
    for d in sorted(base["group"]):
        if render(data, d, False) != base["group"][d]:
            raise ValueError("旧版回放漂移")
        s = market.analyze(data, d)
        audit(data, s)
        group[d] = {}
        signals[d] = []
        for item in rank_updates(s, s["depth"]["prior"], []):
            result = compose_series(item, s["facts"], {"mode": "deep"})
            verify_article(s, item, result)
            group[d][item["key"]] = result["text"]
            signals[d].append({k: item[k] for k in ["key", "signal", "reason", "summary"]})
    require_quality(group)
    print("blind", prepare(root, base, group, signals))
    print("signals", [sum(i["signal"] for i in day) for day in signals.values()])
    return group


def main():
    parser = argparse.ArgumentParser()
    flags = parser.add_mutually_exclusive_group(required=True)
    flags.add_argument("--baseline", action="store_true")
    flags.add_argument("--compare", action="store_true")
    opts = parser.parse_args()
    group = freeze_series(ROOT, market.load())["group"] if opts.baseline else compare(ROOT)
    stats = scores(group)
    print(
        "cross",
        len(stats["cross"]),
        max(stats["cross"]),
        "titles",
        stats["titles"],
        "median",
        {k: median(v) for k, v in stats["masked"].items()},
    )


if __name__ == "__main__":
    os.umask(0o077)
    main()
