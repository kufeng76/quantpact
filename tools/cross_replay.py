"""Private, matched round 13/14 editorial replay. Never read working copies."""

import argparse
import csv
import json
import os
import secrets
from pathlib import Path
from statistics import mean, median

from lead_replay import ROOT as PREVIOUS
from series_replay import KEYS, freeze_comparison, scores

from quantpact import market
from quantpact.common import checksum
from quantpact.lead_article import build_lead
from quantpact.local_io import _write_json
from quantpact.stories import daily_lead, rank_updates

ROOT = PREVIOUS.parent / "editorial-review-14"
REFERENCE = PREVIOUS / "comparison-83db6a974ec6"


def control(data):
    group, signals = {}, {}
    for d in sorted(data["days"])[-10:]:
        s = market.analyze(data, d)
        focus = daily_lead(s, rank_updates(s, s["depth"]["prior"], []), s["turnover"]["prior"])
        signals[d] = focus
        group[d] = {k: build_lead(s, focus, dict(topic=k, mode="deep"))["text"] for k in KEYS}
    return dict(digest=data["digest"], group=group, signals=signals)


def freeze_cross(root: Path, data: dict, report: dict) -> dict:
    return freeze_comparison(
        root, data, report, control=control, version=13,
        selections=[(3, "volume"), (4, "volume"), (5, "volume"), (9, "volume"), (1, "board"), (8, "breadth")],
    )


def baseline():
    for name, k in [("blind/scores.csv", 1), ("timing.csv", 4)]:
        with (REFERENCE / name).open(encoding="utf-8-sig") as f:
            print(
                name, sum(any(v.strip() for v in row[k:]) for row in list(csv.reader(f))[1:]), "filled"
            )
    b = freeze_cross(ROOT, market.load(PREVIOUS), json.loads((REFERENCE / "report.json").read_bytes()))
    print(b["digest"][:12], len(b["signals"]), sum(map(len, b["group"].values())), b["pairs"])


def timing(pairs):
    for i, index in enumerate([0, 4, 5]):
        d, k = pairs[index]
        for order, version in enumerate(([13, 14] if i % 2 == 0 else [14, 13]), 1):
            yield [d, k, str(order), str(version)]


def prepare(root, base, result, *, schedule=timing, edition=""):
    digest = checksum([base["group"], result["group"], result["signals"]])
    if edition:
        digest=checksum([edition,digest,base["pairs"],base["digest"]])
    dest = root / ("comparison-" + digest[:12])
    if dest.exists():
        if dest.is_symlink() or not (dest / "ready").is_file() or (dest / "ready").read_text() != digest:
            raise ValueError("评测目录不完整")
        return dest
    dest.mkdir(mode=0o700)
    blind = dest / "blind"
    blind.mkdir(mode=0o700)
    rows = [
        [
            "编号",
            "标题兑现",
            "发现价值",
            "对照与局限",
            "叙事可读性",
            "次日可验证性",
            "事实错误",
            "结论与限制复述正确",
            "复述与备注",
        ]
    ]
    answers = {str(i):secrets.choice("AB") for i in range(1,7)}
    prefix=edition+checksum([digest,answers])[:12]+"-" if edition else ""
    for i, (day, k) in enumerate(base["pairs"], 1):
        for ab in "AB":
            label = str(i) + ab
            raw = (result if ab == answers[str(i)] else base)["group"][day][k]
            text = raw.split("## 数据范围与复核")[0].rstrip()
            table = next((v for v in raw.split("\n\n") if v.startswith("| ")), "")
            (blind / (label + ".md")).write_text(text + "\n\n" + table + "\n")
            rows.append([prefix+label] + [""] * 8)
    (blind / "说明.md").write_text(
        "仅限本人本机试读。按编号阅读同一题的 A、B，分别在 scores.csv 五项各填 0 到 2 分。先独立复述结论和限制，再核对正文与表格，两者都对填 1，否则填 0。事实错误有填 1，无填 0。评分计时完成前不要打开上级目录的答案或报告。"
    )
    for path, lines in [
        (blind / "scores.csv", rows),
        (
            dest / "timing.csv",
            [["日期", "题型", "顺序", "版本", "分钟", "抄数", "改写", "纠错", "恢复"]]
            + [x + [""] * 5 for x in schedule(base["pairs"])],
        ),
    ]:
        with path.open("x", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerows(lines)
    _write_json(dest / "key.json", dict(pairs=base["pairs"], answers=answers))
    _write_json(dest / "report.json", result)
    (dest / "ready").write_text(digest)
    return dest


def evaluate(dest, *, schedule=timing, versions=("13","14"), min_recall=5, prefix=""):
    import math

    key = json.loads((dest / "key.json").read_bytes())

    def read(name, ids):
        p = dest / name
        if p.is_symlink():
            raise ValueError("无效评测路径")
        with p.open(encoding="utf-8-sig") as f:
            rows = list(csv.reader(f))[1:]
        if len(rows) != len(ids) or any(len(r) != 9 or r[: len(i)] != i for r, i in zip(rows, ids)):
            raise ValueError("评测行与预登记顺序不一致")
        return rows

    points = {}
    for row in read("blind/scores.csv", [[prefix+str(i) + v] for i in range(1, 7) for v in "AB"]):
        if not all(row[1:8]):
            continue
        if any(x not in ("0", "1", "2") for x in row[1:6]) or any(x not in ("0", "1") for x in row[6:8]):
            raise ValueError("评分超出范围")
        points[row[0].removeprefix(prefix)] = (sum(map(int, row[1:6])), int(row[6]), int(row[7]))
    times = []
    for row in read("timing.csv", list(schedule(key["pairs"]))):
        if not all(row[4:]):
            continue
        minutes = float(row[4])
        if not math.isfinite(minutes) or minutes <= 0 or any(not n.isdecimal() for n in row[5:]):
            raise ValueError("无效计时")
        times.append([row[1], row[3], minutes, *map(int, row[5:])])
    if (len(points), len(times)) != (12, 6):
        return dict(complete=False, scores=len(points), timings=len(times))
    new, old = [], []
    for i, ab in key["answers"].items():
        new.append(points[i + ab])
        old.append(points[i + ("B" if ab == "A" else "A")])
    wins = sum(a[0] > b[0] and not a[1] for a, b in zip(new, old))
    avg = mean(x[0] for x in new)
    errors = sum(x[1] for x in new)
    recall = sum(x[2] for x in new)
    duration = {k: median(r[2] for r in times if r[1] == k) for k in versions}
    copies = sum(r[3] for r in times if r[1] == versions[1])
    return dict(
        complete=True,
        average=avg,
        wins=wins,
        errors=errors,
        recall=recall,
        minutes=duration,
        rows=times,
        passed=avg >= 8
        and wins >= 4
        and not errors
        and recall >= min_recall
        and not copies
        and duration[versions[1]] <= duration[versions[0]],
    )


def audit_cells(data, s):
    from collections import defaultdict
    from fractions import Fraction as Q

    f = s["facts"]
    dates = sorted(d for d in data["days"] if d <= s["day"])[-2:]
    a, b = (data["days"][d] for d in dates)
    if data["digest"] != s["digest"] or s["cross"]["inputs"] != [
        (d, checksum(data["days"][d])) for d in dates
    ]:
        raise ValueError("交叉原始输入不匹配")
    labels = {(0, 0): "neither", (0, 1): "new", (1, 0): "lost", (1, 1): "held"}
    amounts = {}
    groups = {}
    for k in a:
        if k not in b:
            continue
        groups[k] = labels[Q(a[k][0]) > Q(a[k][1]), Q(b[k][0]) > Q(b[k][1])]
        amounts[k] = (Q(b[k][2]) - Q(a[k][2])) / 100000
    total = sum(amounts.values())
    if not total:
        if s["cross"]["ready"]:
            raise ValueError("净额为零")
        return 0
    ranking = sorted((k for k, x in amounts.items() if total * x > 0), key=lambda k: -abs(amounts[k]))
    for cut, div in (("half", 200), ("main", 100), ("double", 50)):
        head = set(ranking[: 1 + (len(amounts) - 1) // div])
        limit = min(abs(amounts[k]) for k in head)
        head.update(k for k in ranking if abs(amounts[k]) == limit)
        buckets = defaultdict(list)
        for k, x in amounts.items():
            buckets[groups[k], "head" if k in head else "rest"].append(x)
        for g in labels.values():
            for side in ("head", "rest", "other"):
                values = (
                    buckets[g, side]
                    if side != "other"
                    else [x for h in labels.values() if h != g for x in buckets[h, "rest"]]
                )
                expected = dict(n=len(values), net=sum(values))
                if side != "other":
                    expected.update(
                        up=sum(x > 0 for x in values),
                        down=sum(x < 0 for x in values),
                        flat=values.count(0),
                    )
                for field, want in expected.items():
                    key = f"cross.{cut}.{g}.{side}.{field}"
                    x = f[key]
                    if (
                        x.raw is None
                        or Q(x.raw) != want
                        or x.denominator != len(values)
                        or x.digest != data["digest"]
                        or list(x.dates) != dates
                        or x.metric != key
                    ):
                        raise ValueError(key)
        mapping = {k: (g, k in head) for k, g in groups.items()}
        if s["cross"]["members"][cut] != checksum(mapping):
            raise ValueError("逐只分组不符")
        v = s["cross"]["views"][cut]

        def status(x, y, n):
            if not n:
                return "na"
            if not y:
                return "zero"
            if not x:
                return "from_zero"
            return "same" if (x > 0) == (y > 0) else "reverse"

        def top(x):
            return {k for k in x if x[k] and abs(x[k]) == max(map(abs, x.values()))}

        rest = {g: sum(buckets[g, "rest"]) for g in labels.values()}
        original = {g: rest[g] + sum(buckets[g, "head"]) for g in rest}
        before, after = top(original), top(rest)
        if (
            set(v["leaders"]) != before
            or set(v["remaining"]) != after
            or s["cross"]["default"] != (next(iter(before)) if len(before) == 1 else None)
            or v["changed"] != (before != after if before and after else None)
            or v["total"] != status(total, sum(rest.values()), len(amounts) - len(head))
        ):
            raise ValueError("最大组或整体方向错误")
        for g in rest:
            if v["opposite"][g] != (rest[g] * sum(rest.values()) < 0) or v["groups"][g] != status(
                original[g], rest[g], len(buckets[g, "rest"])
            ):
                raise ValueError("分组方向错误")
        if v["n"] != len(amounts) - len(head) or Q(v["net"]) != total - sum(amounts[k] for k in head):
            raise ValueError("余量不符")
    return 24


def audit_feature(s, focus, edits, result):
    import re

    from quantpact.cross_article import validate_feature

    validate_feature(s, focus, edits, result)
    if result["mode"] != "deep" or result["pending"] or s["digest"] not in result["text"]:
        raise ValueError("稿件缺失")
    refs = {v.fact_id: v for v in s["facts"].values()}
    if {c["role"] for c in result["sections"]} != {"answer", "check", "support", "next", "limit"}:
        raise ValueError("反例缺失")
    for c in result["sections"] + [result["chart"]]:
        t = c.get("text", c.get("caption"))
        if (
            not c["refs"]
            or t not in result["text"]
            or any(r not in refs or r not in result["text"] for r in c["refs"])
        ):
            raise ValueError("缺少引用")
        values = [refs[r] for r in c["refs"]]
        for date in re.findall(r"\d{4}-\d\d-\d\d", t):
            if date not in s["facts"].dates:
                raise ValueError("日期不一致")
            t = t.replace(date, "")
        for number in re.findall(r"[-+]?\d+(?:\.\d+)?(?:%|只|亿元|个百分点| 只| 期)?", t):
            if edits["topic"] == "volume" and number in ("0.5%", "1%", "2%"):
                continue
            if not any(
                number == x.display or number == str(x.denominator) + " 只" or number in x.scope
                for x in values
            ):
                raise ValueError("事实错引 " + number + " " + c.get("role", "chart"))


def audit_cross(data: dict, baseline: dict) -> dict:
    from editorial_replay import body
    from lead_replay import audit_turnover
    from series_replay import audit

    from quantpact.cross_article import build_feature
    from quantpact.cross_stories import choose_focus

    if data["digest"] != baseline["digest"] or len(baseline["days"]) != 10:
        raise ValueError("对照不一致")
    group, signals, lengths = {}, {}, {}
    count = 0
    for d in baseline["days"]:
        s = market.analyze(data, d)
        audit(data, s)
        audit_turnover(data, s)
        count += audit_cells(data, s)
        old = daily_lead(s, rank_updates(s, s["depth"]["prior"], []), s["turnover"]["prior"])
        focus = signals[d] = choose_focus(s, s["cross"]["prior"], [])
        group[d] = {}
        lengths[d] = {}
        for k in KEYS:
            edits = dict(topic=k, mode="deep")
            if build_lead(s, old, edits)["text"] != baseline["group"][d][k]:
                raise ValueError("旧稿回归失败")
            result = build_feature(s, focus, edits)
            audit_feature(s, focus, edits, result)
            group[d][k] = result["text"]
            lengths[d][k] = sum(map(len, body(result["text"])))
            if (
                k == focus["primary"]
                and focus["mode"] == "deep"
                and build_feature(s, focus, dict(topic=k)) != result
            ):
                raise ValueError("自然稿内容不一致")
    r = scores(group)
    if (
        count != 240
        or max(r["cross"]) > 0.3
        or max(r["titles"].values()) > 3
        or any(median(v) > (0 if k == "volume" else 0.2) or max(v) > 0.4 for k, v in r["masked"].items())
    ):
        raise ValueError("格数或重复率不达标 " + str(r["masked"]))
    return dict(
        group=group, signals=signals, scores=r, counts=count, lengths=lengths, digest=data["digest"]
    )


def compare():
    from collections import Counter

    base = json.loads((ROOT / "baseline.json").read_bytes())
    if base.pop("proof") != checksum(base):
        raise ValueError("对照摘要不一致")
    result = audit_cross(market.load(ROOT), base)
    dest = prepare(ROOT, base, result)
    print("review", dest)
    print(result["counts"], Counter((v["mode"], v["primary"]) for v in result["signals"].values()))
    r = result["scores"]
    print({k: (median(v), max(v)) for k, v in r["masked"].items()}, max(r["cross"]), r["titles"])


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--baseline", action="store_true")
    group.add_argument("--compare", action="store_true")
    group.add_argument("--evaluate", action="store_true")
    opts = p.parse_args()
    if opts.baseline:
        baseline()
    elif opts.compare:
        compare()
    else:
        print(evaluate(max(ROOT.glob("comparison-*"), key=lambda p: p.stat().st_mtime)))
