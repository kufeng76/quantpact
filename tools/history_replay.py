"""Private, matched round 14/15 editorial replay. Never read working copies."""

import argparse
import csv
import json
import os
from collections import Counter
from decimal import Decimal
from itertools import combinations, pairwise
from pathlib import Path
from statistics import median

from cross_replay import ROOT as PREVIOUS
from cross_replay import audit_cells, evaluate, prepare
from series_replay import KEYS, freeze_comparison, mask, masked_overlap

from quantpact import market
from quantpact.common import checksum
from quantpact.cross_article import build_feature
from quantpact.cross_stories import choose_focus
from quantpact.history_article import build_issue, validate_issue
from quantpact.history_stories import choose_history
from quantpact.local_io import _write_json

ROOT = PREVIOUS.parent / "editorial-review-15"
REFERENCE = PREVIOUS / "comparison-e137e7c61607"


def control(data):
    group, signals = {}, {}
    for d in sorted(data["days"])[-10:]:
        s = market.analyze(data, d)
        focus = choose_focus(s, s["cross"]["prior"], [])
        signals[d] = focus
        group[d] = {k: build_feature(s, focus, dict(topic=k, mode="deep"))["text"] for k in KEYS}
    return dict(digest=data["digest"], group=group, signals=signals)


def freeze_history(root: Path, data: dict, report: dict) -> dict:
    return freeze_comparison(
        root, data, report, control=control, version=14,
        selections=[(5, "volume"), (9, "volume"), (1, "board"), (4, "board"), (2, "breadth"), (8, "breadth")],
    )


def baseline():
    base = freeze_history(
        ROOT, market.load(PREVIOUS), json.loads((REFERENCE / "report.json").read_bytes())
    )
    print(base["digest"][:12], len(base["days"]), len(base["pairs"]))


def timing(pairs):
    for j, i in enumerate([1, 2, 5]):
        day, key = pairs[i]
        for order, version in enumerate(([14, 15] if j != 1 else [15, 14]), 1):
            yield [day, key, str(order), str(version)]


def prepare_history(root, base, result):
    dest = prepare(root, base, result, schedule=timing, edition="R15-")
    blind = dest / "blind"
    recall = blind / "recall.csv"
    if not recall.exists():
        lines = [
            [
                "日期",
                "对象正确",
                "方向正确",
                "限制正确",
                "识别两档反向",
                "复述",
                "独立用时（分钟，可选）",
            ]
        ]
        for i in [5, 6, 9]:
            d = base["days"][i]
            raw = result["group"][d]["history"]
            path = blind / (d + ".md")
            if not path.exists():
                path.write_text(raw.split("## 数据范围与复核")[0])
            lines.append([d, "", "", "", "" if i == 5 else "不适用", "", ""])
        with recall.open("x", encoding="utf-8-sig", newline="") as fp:
            csv.writer(fp).writerows(lines)
        with (blind / "说明.md").open("a") as fp:
            fp.write(
                "\n按日期阅读另三篇分组稿，在 recall.csv 先复述，再自查对象、方向、限制是否正确。正确填 1，错误填 0。首篇另核是否区分相反的两档。"
            )
        _write_json(dest / "manifest.json", {"proof": manifest(dest)})
    return dest


def manifest(folder):
    immutable = [folder / n for n in ("ready", "key.json", "report.json")] + sorted(
        (folder / "blind").glob("*.md")
    )
    if any(p.is_symlink() or not p.is_file() for p in immutable):
        raise ValueError("试读材料缺失")
    return checksum([[p.name, p.read_text()] for p in immutable])


def evaluate_history(folder: Path) -> dict:
    if (
        folder.is_symlink()
        or (folder / "blind").is_symlink()
        or manifest(folder) != json.loads((folder / "manifest.json").read_bytes())["proof"]
    ):
        raise ValueError("试读版本、正文或随机映射不符")
    key = json.loads((folder / "key.json").read_bytes())
    prefix = "R15-" + checksum([(folder / "ready").read_text(), key["answers"]])[:12] + "-"
    report = json.loads((folder / "report.json").read_bytes())
    days = sorted(report["group"])
    if key["pairs"] != [
        [days[i], k]
        for i, k in [
            (5, "volume"),
            (9, "volume"),
            (1, "board"),
            (4, "board"),
            (2, "breadth"),
            (8, "breadth"),
        ]
    ]:
        raise ValueError("评测版本不一致")
    path = folder / "blind/recall.csv"
    if path.is_symlink():
        raise ValueError("无效复述路径")
    with path.open(encoding="utf-8-sig") as fp:
        rows = list(csv.reader(fp))[1:]
    if len(rows) != 3 or any(len(r) != 7 or r[0] != days[i] for r, i in zip(rows, [5, 6, 9])):
        raise ValueError("复述顺序错误")
    completed = 0
    for j, row in enumerate(rows):
        fields = row[1 : 4 if j else 5]
        if any(x not in ("", "0", "1") for x in fields):
            raise ValueError("无效复述结果")
        completed += int(all(fields) and bool(row[5].strip()))
    result = evaluate(folder, schedule=timing, versions=("14", "15"), min_recall=0, prefix=prefix)
    if completed < 3 or not result["complete"]:
        return dict(
            complete=False,
            scores=12 if result["complete"] else result["scores"],
            timings=6 if result["complete"] else result["timings"],
            recall_rows=completed,
        )
    result["history_recall"] = sum(row[1:4] == ["1"] * 3 for row in rows)
    result["passed"] &= result["history_recall"] >= 2 and rows[0][4] == "1"
    return result


def audit_rows(data, s):
    days = data["days"]
    v = s["history_groups"]
    dates = sorted(t for t in days if t <= s["day"])[-7:]
    expected = [
        [i, t, role, data["digest"], checksum(days[t])]
        for i, (t, role) in enumerate(zip(dates, ["base"] * 5 + ["before", "after"]))
    ]
    if v["slots"] != expected or v["dates"] != dates:
        raise ValueError("位置或内容不一致")
    pair = set(days[dates[-1]]) & set(days[dates[-2]])
    groups = {
        k: {} for k in ("low", "mid", "high", "pair", "total", "excluded", "0", "1", "2", "3", "4", "5")
    }
    for c in pair:
        bits = []
        for t in dates:
            row = days[t].get(c)
            bits.append(None if row is None else int(Decimal(row[0]) > Decimal(row[1])))
        keys = ["pair"]
        if None in bits:
            keys.append("excluded")
        else:
            n = sum(bits[:5])
            keys.extend(["total", str(n), ("low", "mid", "high")[n // 2]])
        for k in keys:
            groups[k][c] = tuple(bits[5:])
    fields = {
        **v["bands"],
        **{str(i): g for i, g in enumerate(v["buckets"])},
        **{k: v[k] for k in ("total", "excluded", "pair")},
    }

    def check(key, fact, display):
        expected = checksum(
            [data["digest"], dates[-1], data["source"], key, dates, fact.scope, fact.formula, 1]
        )
        if (
            fact.fact_id != expected
            or fact.display != display
            or fact.metric != key
            or fact.day != dates[-1]
            or fact.digest != data["digest"]
            or fact.source != data["source"]
            or list(fact.dates) != dates
        ):
            raise ValueError("显示值或证据标识错配")

    net = {}
    for k, items in groups.items():
        count = Counter(items.values())
        before = count[1, 0] + count[1, 1]
        after = count[0, 1] + count[1, 1]
        net[k] = after - before
        if fields[k]["members"] != checksum(sorted(items)):
            raise ValueError("成员错配")
        for field, value in dict(
            n=len(items),
            before=before,
            after=after,
            entered=count[0, 1],
            exited=count[1, 0],
            held=count[1, 1],
            neither=count[0, 0],
            net=net[k],
        ).items():
            key = f"history.{k}.{field}"
            fact = s["facts"][key]
            check(key, fact, ("+" if field == "net" and value > 0 else "") + str(value) + "家")
            if (
                fields[k][field] != value
                or fact.raw != value
                or fact.metric != key
                or fact.digest != data["digest"]
                or list(fact.dates) != dates
            ):
                raise ValueError("计数与引用不一致")
        rate = s["facts"][f"history.{k}.rate"]
        if rate.raw != (Decimal(100 * net[k]) / len(items) if items else None):
            raise ValueError("组内比例错误")
        if items:
            digits = 5 if rate.raw and abs(rate.raw) < Decimal(".005") else 2
            display = ("+" if rate.raw > 0 else "") + format(rate.raw, f".{digits}f") + "个百分点"
        else:
            display = "—"
        check(f"history.{k}.rate", rate, display)
    opposite = [k for k in ("low", "mid", "high") if net[k] * net["total"] < 0]
    sig = (opposite[0], 1 if net[opposite[0]] > 0 else -1) if len(opposite) == 1 else ()
    if sig != v["signature"]:
        raise ValueError("方向不一致")
    missing = Counter(groups["excluded"].values())
    for i, k in enumerate(("low", "mid", "high")):
        if fields[k]["bounds"] != [net[k] - missing[1, 0], net[k] + missing[0, 1]] or fields[k][
            "split_conflict"
        ] != (net[str(i * 2)] * net[str(i * 2 + 1)] < 0):
            raise ValueError("缺失边界或拆分错误")

    return groups


def audit_follow(data, s, groups, target):
    from quantpact.history_followup import pin_history, resolve_history

    end = data["days"][target]
    for band in ("low", "mid", "high"):
        if not groups[band]:
            continue
        actual = resolve_history(pin_history(data, s["day"], band), data, target)
        if actual.get("target") != target:
            raise ValueError("回访日期错误")
        for k, origin in (("fixed", band), ("whole", "total")):
            original = groups[origin]
            seen = original.keys() & end.keys()
            before = sum(original[c][1] for c in seen)
            after = sum(Decimal(end[c][0]) > Decimal(end[c][1]) for c in seen)
            g = actual[k]
            if (g["members"], g["before"], g["after"], g["net"], g["missing"]) != (
                checksum(sorted(seen)),
                before,
                after,
                after - before,
                len(original) - len(seen),
            ):
                raise ValueError("回访名单或方向错误")


def audit_history(data: dict, baseline: dict) -> dict:
    if checksum(control(data)) != checksum({k: baseline[k] for k in ["digest", "group", "signals"]}):
        raise ValueError("第十四轮原稿已经变化")
    groups, signals = {}, {}
    count = 0
    for d in baseline["days"]:
        s = market.analyze(data, d)
        members = audit_rows(data, s)
        if d != baseline["days"][-1]:
            audit_follow(data, s, members, baseline["days"][baseline["days"].index(d) + 1])
        count += audit_cells(data, s)
        older = choose_focus(s, s["cross"]["prior"], [])
        focus = signals[d] = choose_history(s, older, [])
        groups[d] = {}
        for k in [*KEYS, "history"]:
            edits = dict(topic=k, mode="deep")
            r = build_issue(s, focus, edits)
            validate_issue(s, focus, edits, r)
            if r["pending"] or not all(
                r.get(x) for x in ("claim", "counter", "next_check", "chart", "title_refs")
            ):
                raise ValueError("稿件缺少事实或对照")
            if (
                focus["primary"] == k
                and focus["mode"] == "deep"
                and build_issue(s, focus, dict(topic=k)) != r
            ):
                raise ValueError("自然主稿不符")
            if k == "history":
                v = s["history_groups"]
                for name in ("total", r["band"]):
                    codes = members[name]
                    before = sum(x for x, y in codes.values())
                    after = sum(y for x, y in codes.values())
                    if (
                        f"{len(codes)} 只" not in r["claim"]
                        or f"从 {before} 家变为 {after} 家" not in r["claim"]
                    ):
                        raise ValueError("导语错引")
                if len(r["chart"]["rows"]) != 3 or r["chart"]["refs"] != [
                    s["facts"][k].fact_id for k in r["chart"]["keys"]
                ]:
                    raise ValueError("图表依据不符")
                for row, (key, g) in zip(r["chart"]["rows"], v["bands"].items()):
                    if (
                        row[3] != s["facts"][f"history.{key}.rate"].display
                        or int(row[2]) != g["n"]
                        or (g["n"] and int(row[1].rstrip("家")) != g["net"])
                    ):
                        raise ValueError("主图数值不一致")
                if v["bands"][r["band"]]["split_conflict"] and "两档方向不同" not in r["reader"]:
                    raise ValueError("缺失拆组反例")
            groups[d][k] = r["text"]
    rows = list(groups.values())
    stats = dict(
        cross=[masked_overlap(x, y) for r in rows for x, y in combinations(r.values(), 2)],
        masked={k: [masked_overlap(a[k], b[k]) for a, b in pairwise(rows)] for k in rows[0]},
        titles={k: max(Counter(mask(row[k].splitlines()[0]) for row in rows).values()) for k in rows[0]},
    )
    print(count, Counter(v["primary"] for v in signals.values()), stats)
    return dict(digest=data["digest"], group=groups, signals=signals, scores=stats, counts=count)


def compare():
    b = json.loads((ROOT / "baseline.json").read_bytes())
    if b.pop("proof") != checksum(b):
        raise ValueError("基线摘要错误")
    r = audit_history(market.load(ROOT), b)
    stats = r["scores"]
    for k, threshold in zip((*KEYS, "history"), [(0.2, 0.4), (0, 0.2), (0, 0.2), (0.2, 0.4)]):
        values = stats["masked"][k]
        if median(values) > threshold[0] or max(values) > threshold[1] or stats["titles"][k] > 3:
            raise ValueError("请复核重复度 " + k)
    if r["counts"] != 240 or max(stats["cross"]) > 0.3:
        raise ValueError("交叉复算或对照未通过")
    dest = prepare_history(ROOT, b, r)
    _write_json(ROOT / "current.json", dict(id=dest.name))
    print(dest)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    action = parser.add_mutually_exclusive_group(required=True)
    for name in ("baseline", "compare", "evaluate"):
        action.add_argument("--" + name, action="store_true")
    args = parser.parse_args()
    if args.baseline:
        baseline()
    elif args.compare:
        compare()
    else:
        dest = json.loads((ROOT / "current.json").read_bytes())["id"]
        import re

        if not re.fullmatch("comparison-[0-9a-f]{12}", dest):
            raise ValueError("无效目录")
        print(evaluate_history(ROOT / dest))
